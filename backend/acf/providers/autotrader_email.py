"""AutoTrader NZ via the owner's own saved-search e-mail alerts (owner request 2026-12-13).

Why this route: AutoTrader's terms (autotrader.co.nz/help/terms-and-conditions, read 2026-12-13) allow its content to
be viewed only "using an industry-standard Web browser" for personal use and forbid copying it without written
permission, and it has no buyer-side API. The owner therefore subscribed to AutoTrader saved-search alerts with the
same dedicated Gmail mailbox as the Trade Me alerts; this provider reads those e-mails over IMAP and extracts what
AutoTrader itself wrote in each card: title, odometer, engine size, transmission, fuel, location, price (an asterisk =
excludes on-road costs) and the listing link. It NEVER requests autotrader.co.nz (the links are only stored for the
owner to click; they are hidden from public web visitors like the Trade Me links).

Same rules as the Trade Me alerts (TradeMeEmail, whose mailbox handling, archiving and 30-day trash this class
reuses): only genuine alerts (sender + subject + Gmail DKIM/DMARC pass for autotrader.co.nz); availability = the
e-mail's send time (never re-checked); at most a Closest Potential Match, never Confirmed or a My Car Search Match.
Format learned from the first real alert (2026-12-14); a card that cannot be matched to its link is not guessed: the
whole e-mail is then left unparsed (retried, at most MAX_ATTEMPTS times).
"""

from __future__ import annotations

import re
from datetime import datetime
from email.utils import parseaddr

from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing
from acf.providers.trademe_email import TradeMeEmail, _strip_html, make_model

HOST = "autotrader.co.nz"
SENDERS = ("mailer@autotrader.co.nz",)
SUBJECT_RX = re.compile(r"saved search results", re.I)
AUTH_DOMAIN_RX = re.compile(r"(^|\.)autotrader\.co\.nz$", re.I)
LINK_RX = re.compile(
    r"https?://(?:www\.)?autotrader\.co\.nz/used-cars-for-sale/([a-z0-9-]+)/([a-z0-9-]+)/(\d{5,10})(?=[/?\"'<>\s#]|$)", re.I
)
TITLE_RX = re.compile(r"^(19[89]\d|20[0-4]\d)\s+\S")
DETAILS_RX = re.compile(r"^([\d,]{1,9})\s?km\b(.*)$", re.I)
CC_RX = re.compile(r"^(\d{3,5})\s?cc$", re.I)
PRICE_RX = re.compile(r"^\$\s?([\d,]{3,9})\s*(\*)?")


def _auth_ok(msg) -> tuple[bool, str]:
    """Gmail's own (topmost) Authentication-Results header must show DKIM or DMARC pass for autotrader.co.nz."""
    ars = msg.get_all("Authentication-Results") or []
    if not ars:
        return False, "no Authentication-Results header"
    top = str(ars[0])
    if not top.strip().lower().startswith("mx.google.com"):
        return False, "Authentication-Results not from Gmail"
    for m in re.finditer(r"dkim=pass\b[^;]*?header\.(?:i|d)=@?([A-Za-z0-9.-]+)", top, re.I):
        if AUTH_DOMAIN_RX.search(m.group(1)):
            return True, "dkim=pass"
    for m in re.finditer(r"dmarc=pass\b[^;]*?header\.from=([A-Za-z0-9.-]+)", top, re.I):
        if AUTH_DOMAIN_RX.search(m.group(1)):
            return True, "dmarc=pass"
    return False, "no DKIM/DMARC pass for autotrader.co.nz"


def classify_message(msg) -> tuple[bool, str]:
    """(is a genuine AutoTrader saved-search alert, reason)."""
    if parseaddr(str(msg.get("From", "")))[1].lower() not in SENDERS:
        return False, "sender is not the AutoTrader alert address"
    if not SUBJECT_RX.search(str(msg.get("Subject", ""))):
        return False, "subject is not a saved-search alert"
    return _auth_ok(msg)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.casefold())


def _cards(text: str) -> list[dict]:
    """Cards in reading order: title / 'N km - N cc - transmission - fuel' / location / price."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    cards: list[dict] = []
    i = 0
    while i < len(lines):
        if not TITLE_RX.match(lines[i]) or i + 1 >= len(lines) or not DETAILS_RX.match(lines[i + 1]):
            i += 1
            continue
        card = {
            "title": re.sub(r"\s+", " ", lines[i]),
            "details": lines[i + 1],
            "location": None,
            "price": None,
            "orc_star": False,
        }
        j = i + 2
        if j < len(lines) and not PRICE_RX.match(lines[j]) and not TITLE_RX.match(lines[j]):
            card["location"] = lines[j]
            j += 1
        if j < len(lines) and (m := PRICE_RX.match(lines[j])):
            card["price"] = int(m.group(1).replace(",", ""))
            card["orc_star"] = bool(m.group(2))
            j += 1
        cards.append(card)
        i = j
    return cards


def parse_alert(raw: str, sent_at: datetime) -> list[ParsedListing]:
    """Listings in one AutoTrader alert. Cards and listing links are paired in document order; every pair must agree
    on the make (link path vs card title), otherwise nothing is returned (never a car with someone else's link)."""
    i = raw.lower().find("<html")
    html = raw[i:] if i >= 0 else raw
    ids: list[tuple[str, str, str]] = []
    for m in LINK_RX.finditer(html):
        if m.group(3) not in {x[2] for x in ids}:
            ids.append((m.group(1), m.group(2), m.group(3)))
    cards = _cards(_strip_html(html))
    if not ids or len(ids) != len(cards):
        return []
    out: list[ParsedListing] = []
    for (make_slug, model_slug, lid), c in zip(ids, cards, strict=True):
        title = c["title"]
        if _norm(make_slug) not in _norm(title):
            return []
        year = int(title[:4])
        parts = [p.strip() for p in DETAILS_RX.match(c["details"]).group(2).split(" - ") if p.strip()]
        km = int(DETAILS_RX.match(c["details"]).group(1).replace(",", ""))
        cc = next((int(m.group(1)) for p in parts if (m := CC_RX.match(p))), None)
        rest = [p for p in parts if not CC_RX.match(p)]
        transmission = rest[0] if rest else None
        fuel = rest[1] if len(rest) > 1 else None
        location = c["location"]
        region = location.rsplit(",", 1)[-1].strip() or None if location else None  # "North Shore, Auckland" -> Auckland
        mk, md = make_model(title)
        out.append(
            ParsedListing(
                source_listing_id=lid,
                url=f"https://{HOST}/used-cars-for-sale/{make_slug.lower()}/{model_slug.lower()}/{lid}",
                title=title,
                make=mk,
                model=md,
                year=year,
                odometer_km=km,
                engine_cc=cc,
                fuel=fuel,
                transmission=transmission,
                price_nzd=c["price"],  # missing price stays unknown (never guessed)
                orc_included=False if c["orc_star"] else None,  # "*" = excludes on-road costs; no "*" = not stated
                location=location,
                region=region,
                description=f"AutoTrader saved-search alert {sent_at.isoformat()}: {title}; {c['details']}",
                observed_at=sent_at,
            )
        )
    return out


def _search_criteria(since: str) -> str:
    return f'(SINCE "{since}" FROM "{SENDERS[0]}")'


class AutoTraderEmail(TradeMeEmail):
    id = "autotrader_email"
    name = "AutoTrader NZ (saved-search e-mail alerts)"
    base_url = f"https://{HOST}"
    host = HOST
    allowed_hosts = frozenset()  # never fetched
    integration = "owner's AutoTrader saved-search alert e-mails, read over IMAP from the same dedicated Gmail mailbox"
    permission_basis = (
        "Owner's own alert e-mails (owner request 2026-12-13); autotrader.co.nz is never requested (its terms allow "
        "browser viewing for personal use only and forbid copying without written permission; no buyer-side API)"
    )
    coverage_note = (
        "Partial: only the listings AutoTrader puts in the owner's saved-search alert e-mails (new matches of the "
        "owner's saved searches). Not the full AutoTrader inventory."
    )

    def _classify(self, msg) -> tuple[bool, str]:
        return classify_message(msg)

    def _parse(self, raw: str, sent_at: datetime) -> list[ParsedListing]:
        return parse_alert(raw, sent_at)

    def _criteria(self, since: str) -> str:
        return _search_criteria(since)

    def fetch(self, client, ref: ListingRef) -> PageResult:
        lst = self._cache.get(ref.source_listing_id)
        if lst is None:  # not in the recent alerts: nothing new is known; never treated as sold
            return PageResult(PageOutcome.TEMPORARILY_UNAVAILABLE, "not in recent AutoTrader alert e-mails", None, ref.url)
        return PageResult(
            PageOutcome.ACTIVE, "listed in an AutoTrader alert e-mail (availability not re-checked)", None, ref.url, lst
        )


__all__ = ["AutoTraderEmail", "parse_alert", "classify_message"]
