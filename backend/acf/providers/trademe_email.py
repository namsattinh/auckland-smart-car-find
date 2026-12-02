"""Trade Me Motors via the owner's own saved-search e-mail alerts (owner decision 2026-12-01; TRADEME_INTEGRATION_REPORT.md).

Why this route: Trade Me's site terms forbid robots/scrapers and its API is only for in-trade sellers (not personal or
buyer-side use). The owner creates saved searches on Trade Me with daily e-mail alerts delivered to a SEPARATE Gmail
mailbox used only for this purpose; this provider reads that mailbox over IMAP (read-only, app password stored on
the server, never in git) and extracts the listing links, titles, prices and odometers that Trade Me itself sent.

It NEVER requests trademe.co.nz. Consequences (enforced elsewhere, tested):
- availability evidence = the alert e-mail's own send time; a Trade Me listing is shown only within the 26-hour
  verification window after that e-mail, and only as a Closest Potential Match ("availability not re-checked");
- it is never Confirmed, never a My Car Search Match, never re-checked by Refresh Now (verifiable = False);
- equipment, colour and size come only from what the e-mail says (usually nothing) or the knowledge database.
"""

from __future__ import annotations

import contextlib
import email
import email.policy
import imaplib
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape

from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing, Provider

HOST = "www.trademe.co.nz"
SENDER_RX = re.compile(r"trademe\.co\.nz", re.I)
# Listing links as they appear in Trade Me pages/e-mails (modern and legacy forms)
LINK_RX = re.compile(
    r"https?://(?:www\.)?trademe\.co\.nz/(?:a/)?motors/[^\s\"'<>]*?/listing/(\d{6,12})|"
    r"https?://(?:www\.)?trademe\.co\.nz/[^\s\"'<>]*?[?&]id=(\d{6,12})",
    re.I,
)
PRICE_RX = re.compile(r"\$\s?([\d,]{3,9})")
KM_RX = re.compile(r"([\d,]{1,9})\s?km\b", re.I)
YEAR_RX = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")


def _text(msg) -> str:
    parts = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = part.get_content_type()
        if ctype in ("text/html", "text/plain"):
            try:
                parts.append(part.get_content())
            except (LookupError, ValueError):
                continue
    return "\n".join(parts)


def _strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|td|li|h\d)>", "\n", s)
    return unescape(re.sub(r"<[^>]+>", " ", s))


def parse_alert(raw: str, sent_at: datetime) -> list[ParsedListing]:
    """Listings in one alert e-mail. Text around each link (until the next link) is that listing's block."""
    out: dict[str, ParsedListing] = {}
    links = list(LINK_RX.finditer(raw))
    for i, m in enumerate(links):
        lid = m.group(1) or m.group(2)
        if lid in out:
            continue
        end = m.end()
        while end < len(raw) and raw[end] not in "\"'<> \t\r\n":
            end += 1  # skip the rest of the URL (tracking parameters such as ?rsqid=...)
        if end < len(raw) and raw[end] in "\"'":
            close = raw.find(">", end)  # the link was an attribute: continue after the end of its tag
            end = close + 1 if close != -1 else end
        block_html = raw[end : links[i + 1].start() if i + 1 < len(links) else end + 1500]
        block = re.sub(r"\s+", " ", _strip_html(block_html)).strip()
        title = re.split(r"\$|\d[\d,]*\s?km\b", block)[0].strip(" -|·")[:120] or f"Trade Me listing {lid}"
        price = PRICE_RX.search(block)
        km = KM_RX.search(block)
        year = YEAR_RX.search(title)
        url = m.group(0) if m.group(1) else f"https://{HOST}/a/motors/cars/listing/{lid}"
        auckland = "auckland" in block.lower()
        out[lid] = ParsedListing(
            source_listing_id=lid,
            url=url.split("?")[0] if m.group(1) else url,
            title=title,
            year=int(year.group(1)) if year else None,
            odometer_km=int(km.group(1).replace(",", "")) if km else None,
            price_nzd=int(price.group(1).replace(",", "")) if price else None,
            location="Auckland" if auckland else None,
            region="Auckland" if auckland else None,
            description=f"From a Trade Me saved-search alert e-mail sent {sent_at.isoformat()}: {block[:400]}",
            observed_at=sent_at,
        )
    return list(out.values())


class TradeMeEmail(Provider):
    id = "trademe_email"
    name = "Trade Me Motors (saved-search e-mail alerts)"
    base_url = f"https://{HOST}"
    host = HOST
    allowed_hosts = frozenset()  # never fetched
    market = "unknown"
    verifiable = False
    integration = "owner's Trade Me saved-search alert e-mails, read over IMAP from a dedicated Gmail mailbox"
    permission_basis = (
        "Owner's own alert e-mails (owner decision 2026-12-01); trademe.co.nz is never requested (site terms forbid "
        "robots/scrapers; API not available for personal use)"
    )
    coverage_note = "Only listings Trade Me puts in the owner's alerts (new listings matching the owner's saved searches)"

    def __init__(self, host: str, user: str, password: str, folder: str = "INBOX", days: int = 3, imap_factory=None):
        self.imap_host, self.user, self.password, self.folder, self.days = host, user, password, folder, days
        self.imap_factory = imap_factory or (lambda h: imaplib.IMAP4_SSL(h, 993, timeout=30))
        self._cache: dict[str, ParsedListing] = {}
        # counters of the last discover() (no personal data): used by `acf-admin trademe-check`
        self.stats: dict[str, int] = {"messages": 0, "trademe_messages": 0, "alerts_with_listings": 0}

    def discover(self, client=None) -> list[ListingRef]:
        imap = self.imap_factory(self.imap_host)
        try:
            imap.login(self.user, self.password)
            imap.select(self.folder, readonly=True)  # read-only: never deletes or marks mail
            since = (datetime.now(UTC) - timedelta(days=self.days)).strftime("%d-%b-%Y")
            typ, data = imap.search(None, f'(SINCE "{since}")')
            if typ != "OK":
                raise RuntimeError(f"IMAP search failed: {typ}")
            self.stats = {"messages": 0, "trademe_messages": 0, "alerts_with_listings": 0}
            for num in data[0].split():
                self.stats["messages"] += 1
                typ, msg_data = imap.fetch(num, "(BODY.PEEK[])")
                if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                msg = email.message_from_bytes(msg_data[0][1], policy=email.policy.default)
                if not SENDER_RX.search(str(msg.get("From", ""))):
                    continue  # only Trade Me's own alerts are read
                try:
                    sent = parsedate_to_datetime(str(msg.get("Date"))).astimezone(UTC)
                except (TypeError, ValueError):
                    continue
                self.stats["trademe_messages"] += 1
                found = parse_alert(_text(msg), sent)
                if found:
                    self.stats["alerts_with_listings"] += 1
                for lst in found:
                    prev = self._cache.get(lst.source_listing_id)
                    if prev is None or lst.observed_at > prev.observed_at:
                        self._cache[lst.source_listing_id] = lst
        finally:
            with contextlib.suppress(Exception):  # logout errors are irrelevant after reading
                imap.logout()
        return [ListingRef(lid, lst.url, hint_title=lst.title, hint_year=lst.year) for lid, lst in self._cache.items()]

    def fetch(self, client, ref: ListingRef) -> PageResult:
        lst = self._cache.get(ref.source_listing_id)
        if lst is None:  # not in the recent alerts: nothing new is known; never treated as sold
            return PageResult(PageOutcome.TEMPORARILY_UNAVAILABLE, "not in recent Trade Me alert e-mails", None, ref.url)
        return PageResult(
            PageOutcome.ACTIVE, "listed in a Trade Me alert e-mail (availability not re-checked)", None, ref.url, lst
        )


__all__ = ["TradeMeEmail", "parse_alert"]
