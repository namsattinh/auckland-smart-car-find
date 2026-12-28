"""Automatic source finder (owner request 2026-12-11: after the daily search the server keeps adding new Auckland
dealer sources by itself, as many as possible, without asking).

The server cannot search the web (no free search API), so it works through a list of candidate dealer websites
(``acf/data/dealer_candidates.json``, extended in every development session) and adds each candidate that passes
EVERY check below - the same policy used when sources are added by hand:

1. robots.txt permits our user agent on the home page and the stock pages, and does not block AI crawlers
   (ClaudeBot / anthropic-ai / GPTBot "Disallow: /" is read as "the site does not want automated use");
2. no bot challenge (Cloudflare "Just a moment" / cf-mitigated);
3. the site's terms of use (any linked page whose address mentions terms, legal or conditions) say nothing about
   robots, scraping, crawling, automated access, data mining, harvesting, extraction, copying or reproduction - if
   they do, or cannot be read, the candidate is rejected (ambiguity is never read as permission);
4. the stock is on a platform the app already parses (MotorCentral, Autostock, JSON-LD "/stock" sites);
5. a live test: at least MIN_CARS cars from the minimum year are listed, and the first car pages checked parse into
   complete adverts (year, price, km, fuel, location) at an Auckland yard.

Rejected candidates are re-checked after RECHECK_DAYS. Runs at most once a day after the daily e-mail, within a time
budget, one site at a time at <= 1 page / 3 s (PoliteClient). Every decision is logged as an application event.
"""

from __future__ import annotations

import html
import json
import logging
import re
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from acf import areas, db
from acf import regions as regions_mod
from acf.config import Settings
from acf.http import PoliteClient, RobotsDisallowed, UnsafeURLError
from acf.providers.base import PageOutcome, Provider

log = logging.getLogger(__name__)

# a candidate is usable when its complete adverts are at an Auckland, Hamilton or Waikato yard (2026-12-29)
_SOURCE_REGIONS = frozenset({"auckland", "hamilton", "waikato"})

CANDIDATES_FILE = Path(__file__).parent / "data" / "dealer_candidates.json"
RECHECK_DAYS = 30
MIN_CARS = 3
CHECK_CARS = 3
_AI_BLOCK = re.compile(
    r"User-agent:\s*(ClaudeBot|anthropic-ai|Claude-Web|GPTBot)\s*\n(?:\s*#.*\n)*\s*Disallow:\s*/\s*$", re.I | re.M
)
_TERMS_LINK = re.compile(r'href="([^"]*(?:term|legal|condition)[^"]*)"', re.I)
_PROHIBITED = re.compile(
    r"\b(?:robots?|spiders?|scrap(?:e|er|ers|ing)|crawl(?:er|ers|ing)?|automated|data[ -]mining|harvest(?:ing)?|"
    r"extract(?:ion|ing)?|reproduc(?:e|ed|tion)|cop(?:y|ied|ies|ying))\b",
    re.I,
)


def _text(page: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def _slug(host: str) -> str:
    return "auto_" + re.sub(r"[^a-z0-9]+", "", host.lower().removeprefix("www.").split(".")[0])[:30]


def _site_name(home: str, host: str) -> str:
    m = re.search(r'<meta[^>]+property="og:site_name"[^>]+content="([^"]{2,60})"', home, re.I)
    if m:
        return html.unescape(m.group(1)).strip()
    t = re.search(r"<title>([^<]{2,120})</title>", home, re.I)
    if t:
        parts = [p.strip() for p in re.split(r"\s[|\-–—]\s", html.unescape(t.group(1))) if p.strip()]
        named = [p for p in parts if not re.search(r"(?i)used cars?|for sale|home|welcome", p)]
        if named:
            return min(named, key=len)
    return host.removeprefix("www.")


def _suburb(location: str | None) -> str | None:
    if not location:
        return None
    plain = areas._plain(location).lower()
    for sub in sorted(areas.SUBURBS, key=len, reverse=True):
        if sub.lower() in plain or (sub.startswith("Mt ") and sub.lower().replace("mt ", "mount ") in plain):
            return sub
    return None


def load_candidates(conn: sqlite3.Connection, known_hosts: set[str]) -> None:
    """Add the candidate file's hosts to source_candidates (new ones only); hosts already used are marked known."""
    try:
        items = json.loads(CANDIDATES_FILE.read_text())
    except (OSError, ValueError):
        items = []
    with db.tx(conn):
        for it in items:
            host = str(it.get("host") or "").lower().strip()
            if not host:
                continue
            status = "known" if host.removeprefix("www.") in known_hosts else "new"
            conn.execute(
                "INSERT OR IGNORE INTO source_candidates(host, name, status) VALUES (?,?,?)", (host, it.get("name"), status)
            )


def _bare_hosts(providers: list[Provider]) -> set[str]:
    out = set()
    for p in providers:
        h = urlsplit(getattr(p, "base_url", "") or "").hostname
        if h:
            out.add(h.lower().removeprefix("www."))
    return out


def build_auto(row: sqlite3.Row | dict, min_year: int) -> Provider | None:
    """A provider for one auto_sources row (also used by the registry at start-up)."""
    from acf.providers import dealerplatforms, jsonld, motorcentral

    name = row["name"] + (f" ({row['suburb']})" if row["suburb"] else "")
    note = "Added automatically by the source finder."
    if row["platform"] == "motorcentral":
        p = motorcentral.MotorCentralDealer(motorcentral.Dealer(row["id"], name, row["host"], note), min_year)
    elif row["platform"] == "autostock":
        p = dealerplatforms.PlatformDealer(
            dealerplatforms.Site(row["id"], name, row["host"], "autostock", row["permission"], note), min_year
        )
    elif row["platform"] == "stock":
        p = jsonld.JsonLdDealer(
            jsonld.Site(
                row["id"],
                name,
                row["host"],
                "/stock?condition=Used",
                r"^/stock/details/(?P<id>\d+|[0-9a-f-]{36})/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
                row["permission"],
                note,
                location_rx=r"A: ([A-Z0-9][^:]{5,80}?) Get Directions",
                text_from=("Dealer Comments", "Features"),
                text_to=("Contact ", "View More", "Finance Information"),
            ),
            min_year,
        )
    else:
        return None
    p.permission_basis = row["permission"]
    return p


class Finder:
    def __init__(self, conn: sqlite3.Connection, s: Settings, providers: list[Provider], now_fn=db.utcnow, client_fn=None):
        self.conn, self.s, self.providers, self.now = conn, s, providers, now_fn
        self.client_fn = client_fn or (
            lambda hosts: PoliteClient(
                hosts, user_agent=s.user_agent, timeout_s=s.http_timeout_s, min_interval_s=s.http_min_interval_s
            )
        )

    def _reject(self, host: str, reason: str) -> None:
        with db.tx(self.conn):
            self.conn.execute(
                "UPDATE source_candidates SET status='rejected', reason=?, checked_at=? WHERE host=?",
                (reason[:300], db.iso(self.now()), host),
            )
            db.event(self.conn, "source_finder", f"{host}: not added - {reason}"[:500])

    def check(self, host: str) -> Provider | None:
        bare = host.removeprefix("www.")
        client = self.client_fn(frozenset({bare, f"www.{bare}"}))
        try:
            return self._check(host, bare, client)
        except RobotsDisallowed as e:
            return self._reject(host, f"robots.txt does not permit a needed page ({e})"[:300])
        except UnsafeURLError as e:
            return self._reject(host, f"the site sends visitors to another address ({e})"[:300])
        finally:
            client.close()

    def _check(self, host: str, bare: str, client) -> Provider | None:
        home = client.get(f"https://{host}/")
        if home.network_error or home.status != 200:
            return self._reject(host, f"home page unavailable (status={home.status}, error={home.error})")
        host = (urlsplit(home.final_url).hostname or host).lower()
        if "Just a moment" in home.text[:3000] or "cf-chl" in home.text[:5000]:
            return self._reject(host, "bot challenge on the home page")
        robots = client.get(f"https://{host}/robots.txt")
        if robots.status == 200 and _AI_BLOCK.search(robots.text or ""):
            return self._reject(host, "robots.txt blocks AI crawlers")
        # terms of use: any statement about automated access, scraping or copying -> not added
        for link in list(dict.fromkeys(_TERMS_LINK.findall(home.text)))[:2]:
            url = urljoin(home.final_url, html.unescape(link))
            if (urlsplit(url).hostname or "").lower().removeprefix("www.") != bare:
                continue
            t = client.get(url)
            if t.network_error or t.status != 200:
                return self._reject(host, f"terms page could not be read ({url})")
            hit = _PROHIBITED.search(_text(t.text))
            if hit:
                return self._reject(host, f"terms of use mention '{hit.group(0)}' ({url})")
        platform = self._platform(host, home.text, robots.text if robots.status == 200 else "", client)
        if platform is None:
            return self._reject(host, "stock is not on a platform the app can read")
        name = _site_name(home.text, host)
        row = {
            "id": _slug(host),
            "host": host,
            "platform": platform,
            "name": name,
            "suburb": None,
            "permission": f"robots.txt permits the stock pages; no AI-crawler block; terms of use checked "
            f"(nothing on automated access or copying); checked automatically {self.now().date().isoformat()}",
        }
        p = build_auto(row, self.s.min_year)
        try:
            refs = p.discover(client)
        except Exception as e:  # noqa: BLE001 - any failure means "not usable"
            return self._reject(host, f"stock list could not be read ({type(e).__name__}: {e})"[:300])
        if len(refs) < MIN_CARS:
            return self._reject(host, f"only {len(refs)} cars from {self.s.min_year} listed")
        good, regions = [], []
        for ref in refs[:CHECK_CARS]:
            res = p.fetch(client, ref)
            if res.listing is not None:
                regions.append(res.listing.region)
            if res.outcome == PageOutcome.ACTIVE and regions_mod.canonical(res.listing.region) in _SOURCE_REGIONS:
                good.append(res.listing)
        if not good:
            return self._reject(host, f"no complete Auckland/Waikato advert among the first car pages (regions {regions})")
        row["suburb"] = next((s for s in (_suburb(x.location) for x in good) if s), None)
        if row["suburb"] is None:  # every source needs a known yard suburb (Guide groups by suburb)
            return self._reject(host, f"yard suburb not recognised ({[x.location for x in good]})"[:300])
        with db.tx(self.conn):
            if self.conn.execute("SELECT 1 FROM auto_sources WHERE id=?", (row["id"],)).fetchone():
                row["id"] = f"{row['id']}_{abs(hash(host)) % 1000}"
            self.conn.execute(
                "INSERT INTO auto_sources(id, host, platform, name, suburb, permission, added_at) VALUES (?,?,?,?,?,?,?)",
                (row["id"], host, platform, name, row["suburb"], row["permission"], db.iso(self.now())),
            )
            self.conn.execute(
                "UPDATE source_candidates SET status='added', reason=?, checked_at=? WHERE host IN (?,?)",
                (f"added as {row['id']} ({platform}, {len(refs)} cars)", db.iso(self.now()), host, f"www.{bare}"),
            )
            db.event(self.conn, "source_finder", f"{host}: ADDED as {row['id']} - {name}, {platform}, {len(refs)} cars")
        return build_auto(row, self.s.min_year)

    def _platform(self, host: str, home: str, robots: str, client) -> str | None:
        if "motorcentral" in home.lower() or "/motorcentral/" in robots.lower():
            return "motorcentral"
        r = client.get(f"https://{host}/vehicles.xhtml")
        if r.status == 200 and re.search(r'href="[^"]*/?vehicle/(?:19|20)\d\d-[A-Za-z0-9-]+-\d+"', r.text):
            return "autostock"
        r = client.get(f"https://{host}/stock?condition=Used")
        if r.status == 200 and "/stock/details/" in r.text:
            return "stock"
        return None

    def run(self, budget_s: float = 900, max_checks: int = 10) -> list[Provider]:
        """Check due candidates within the time budget; returns the providers added."""
        load_candidates(self.conn, _bare_hosts(self.providers))
        due = db.iso(self.now() - timedelta(days=RECHECK_DAYS))
        rows = self.conn.execute(
            "SELECT host FROM source_candidates WHERE status='new' OR (status='rejected' AND checked_at < ?) "
            "ORDER BY status='rejected', checked_at, host LIMIT ?",
            (due, max_checks),
        ).fetchall()
        t0, added = time.monotonic(), []
        known = _bare_hosts(self.providers)
        for (host,) in rows:
            if time.monotonic() - t0 > budget_s:
                break
            if host.removeprefix("www.") in known:
                with db.tx(self.conn):
                    self.conn.execute("UPDATE source_candidates SET status='known' WHERE host=?", (host,))
                continue
            try:
                p = self.check(host)
            except Exception as e:  # noqa: BLE001 - one bad site never stops the others
                log.exception("source finder: %s", host)
                self._reject(host, f"check failed ({type(e).__name__})")
                continue
            if p is not None:
                added.append(p)
                known.add(host.removeprefix("www."))
        return added


def auto_providers(conn: sqlite3.Connection, min_year: int) -> list[Provider]:
    return [p for r in conn.execute("SELECT * FROM auto_sources ORDER BY added_at") if (p := build_auto(r, min_year))]


def ran_today(conn: sqlite3.Connection, day: str) -> bool:
    return db.kv_get(conn, "source_finder_day") == day


def mark_ran(conn: sqlite3.Connection, day: str, now: datetime) -> None:
    with db.tx(conn):
        db.kv_set(conn, "source_finder_day", day)
        db.kv_set(conn, "source_finder_at", db.iso(now))
