"""Polite, SSRF-safe HTTP fetching for provider adapters.

- HTTPS only; every hop (including redirects) must be on the provider's host allowlist.
- IP-literal hosts and credentials in URLs are refused.
- robots.txt is honoured (Google-style '*' and '$' wildcards, longest-match wins, Allow beats Disallow on ties).
- A minimum interval is enforced between requests to the same host.
"""

from __future__ import annotations

import ipaddress
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

MAX_BODY = 3_000_000  # bytes; listing pages are ~200 KB


class UnsafeURLError(ValueError):
    pass


class RobotsDisallowed(RuntimeError):
    pass


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int | None
    text: str
    redirects: list[str] = field(default_factory=list)
    error: str | None = None  # network-level error (timeout, DNS, reset)

    @property
    def network_error(self) -> bool:
        return self.error is not None


def check_url(url: str, allowed_hosts: frozenset[str]) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise UnsafeURLError(f"only https is allowed: {url!r}")
    if parts.username or parts.password:
        raise UnsafeURLError("credentials in URL are not allowed")
    host = (parts.hostname or "").lower()
    try:
        ipaddress.ip_address(host)
        raise UnsafeURLError("IP-literal hosts are not allowed")
    except ValueError:
        pass
    if parts.port not in (None, 443):
        raise UnsafeURLError("non-standard port")
    if host not in allowed_hosts:
        raise UnsafeURLError(f"host not on allowlist: {host}")
    return host


class Robots:
    """Minimal robots.txt evaluator for one user-agent group ('*' or a matching token)."""

    def __init__(self, text: str, agent: str = "*", note: str | None = None):
        self.note = note  # why the rules were synthesised (e.g. robots.txt unreachable)
        self.rules: list[tuple[bool, str]] = []
        self.crawl_delay: float | None = None
        groups: list[tuple[list[str], list[tuple[str, str]]]] = []
        agents: list[str] = []
        lines: list[tuple[str, str]] = []
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            k, v = (s.strip() for s in line.split(":", 1))
            k = k.lower()
            if k == "user-agent":
                if not last_was_agent and (agents or lines):
                    groups.append((agents, lines))
                    agents, lines = [], []
                agents.append(v.lower())
                last_was_agent = True
            else:
                lines.append((k, v))
                last_was_agent = False
        if agents or lines:
            groups.append((agents, lines))
        token = agent.lower().split("/")[0]
        chosen = [g for g in groups if any(a != "*" and a in token for a in g[0])]
        if not chosen:
            chosen = [g for g in groups if "*" in g[0]]
        for _, ls in chosen:
            for k, v in ls:
                if k in ("allow", "disallow") and v:
                    self.rules.append((k == "allow", v))
                elif k == "crawl-delay":
                    try:
                        self.crawl_delay = float(v)
                    except ValueError:
                        pass

    @staticmethod
    def _pattern(rule: str) -> re.Pattern[str]:
        anchored = rule.endswith("$")
        body = rule[:-1] if anchored else rule
        rx = "".join(".*" if ch == "*" else re.escape(ch) for ch in body)
        return re.compile("^" + rx + ("$" if anchored else ""))

    def allowed(self, path_and_query: str) -> bool:
        best: tuple[int, bool] | None = None
        for allow, rule in self.rules:
            if self._pattern(rule).match(path_and_query):
                cand = (len(rule), allow)
                if best is None or cand[0] > best[0] or (cand[0] == best[0] and allow):
                    best = cand
        return True if best is None else best[1]


class PoliteClient:
    def __init__(
        self,
        allowed_hosts: set[str] | frozenset[str],
        *,
        user_agent: str,
        timeout_s: float = 25.0,
        min_interval_s: float = 3.0,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
        clock=time.monotonic,
        respect_robots: bool = True,
    ):
        self.allowed = frozenset(h.lower() for h in allowed_hosts)
        self.ua = user_agent
        self.min_interval = min_interval_s
        self._sleep, self._clock = sleep, clock
        self._last: dict[str, float] = {}
        self._robots: dict[str, Robots] = {}
        self.respect_robots = respect_robots
        self.requests_made = 0
        self.client = httpx.Client(
            timeout=timeout_s,
            follow_redirects=False,
            headers={"User-Agent": user_agent, "Accept": "text/html,application/xml;q=0.9,*/*;q=0.5"},
            transport=transport,
        )

    def close(self) -> None:
        self.client.close()

    def interval(self, host: str) -> float:
        """Seconds between two requests to this host (our minimum, or the site's Crawl-delay, at most 30 s)."""
        delay = self.min_interval
        rb = self._robots.get(host.lower())
        if rb and rb.crawl_delay:
            delay = max(delay, min(rb.crawl_delay, 30.0))
        return delay

    def _throttle(self, host: str) -> None:
        delay = self.interval(host)
        last = self._last.get(host)
        if last is not None:
            wait = delay - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last[host] = self._clock()

    def _robots_for(self, host: str) -> Robots:
        if host not in self._robots:
            self._throttle(host)
            note = None
            try:
                r = self.client.get(f"https://{host}/robots.txt")
                self.requests_made += 1
                text = r.text if r.status_code == 200 else ""
                if r.status_code >= 500:
                    # RFC 9309: server error -> assume complete disallow
                    text, note = "User-agent: *\nDisallow: /", f"robots.txt returned HTTP {r.status_code}"
            except httpx.HTTPError as e:
                text, note = "User-agent: *\nDisallow: /", f"robots.txt unreachable ({type(e).__name__})"
            self._robots[host] = Robots(text, self.ua, note)
        return self._robots[host]

    def get(self, url: str, max_redirects: int = 5) -> FetchResult:
        current = url
        redirects: list[str] = []
        for _ in range(max_redirects + 1):
            host = check_url(current, self.allowed)
            parts = urlsplit(current)
            pq = parts.path + (("?" + parts.query) if parts.query else "")
            rb = self._robots_for(host) if self.respect_robots else None
            if rb is not None and not rb.allowed(pq or "/"):
                why = f"{rb.note}; treated as disallow-all" if rb.note else f"robots.txt disallows {pq}"
                raise RobotsDisallowed(why)
            self._throttle(host)
            try:
                with self.client.stream("GET", current) as r:
                    self.requests_made += 1
                    if r.status_code in (301, 302, 303, 307, 308) and "location" in r.headers:
                        nxt = urljoin(current, r.headers["location"])
                        redirects.append(nxt)
                        current = nxt
                        continue
                    body = b""
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) > MAX_BODY:
                            break
                    enc = r.encoding or "utf-8"
                    return FetchResult(url, current, r.status_code, body.decode(enc, "replace"), redirects)
            except UnsafeURLError:
                raise
            except httpx.HTTPError as e:
                return FetchResult(url, current, None, "", redirects, error=type(e).__name__)
        return FetchResult(url, current, None, "", redirects, error="TooManyRedirects")
