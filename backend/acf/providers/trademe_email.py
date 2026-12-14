"""Trade Me Motors via the owner's own saved-search e-mail alerts (owner decision 2026-12-01; TRADEME_INTEGRATION_REPORT.md).

Why this route: Trade Me's site terms forbid robots/scrapers and its API is only for in-trade sellers (not personal or
buyer-side use). The owner has Trade Me saved searches that e-mail a dedicated Gmail mailbox; this provider reads that
mailbox over IMAP (app password stored on the server only) and extracts what Trade Me itself wrote in each alert card:
title, year, odometer, body style, fuel, transmission, location, published price and the listing link.

It NEVER requests trademe.co.nz and never opens or resolves the e-mail tracking links (link.mail.trademe.co.nz/...?upn=):
those links are stored only so the owner can click them in the app/e-mail, and are never logged or shown in
diagnostics. Consequences (enforced elsewhere, tested):
- availability evidence = the alert e-mail's own send time; a listing is shown only within the 26-hour verification
  window after that e-mail and at most as a Closest Potential Match ("availability not re-checked");
- it is never Confirmed and never a My Car Search Match; a missing price stays unknown (the listing is then not shown);
- equipment, colour, seats, size and engine size come only from what the e-mail says (usually nothing) or the
  cited knowledge database, so most open items remain open.

Message selection (v3.3.0): only genuine saved-search alerts are read - sender address, subject and the
Authentication-Results header that Gmail adds (DKIM/DMARC pass for a trademe.co.nz domain) must all agree. Login,
security, verification and unrelated mail are never parsed, labelled, archived or trashed. The search is done on the
IMAP server (FROM + SINCE), so the rest of the mailbox (2,000+ messages) is never downloaded.

Mailbox housekeeping (owner requirement P1, Gmail only - needs the X-GM-EXT-1 capability):
- after the listings of a successfully parsed alert are durably stored in the database, the message gets the label
  `CarFinder/Processed` and leaves the Inbox (archive). Failed or empty messages stay in the Inbox for a retry;
- 30 days after successful processing a processed alert is moved to Gmail Trash (never permanently deleted); the
  mode is `ACF_TRADEME_TRASH_MODE` = off | dry-run (counts only) | on (default since v3.3.1, owner request);
- every state change is recorded in `trademe_messages` (durable, idempotent retries).
"""

from __future__ import annotations

import contextlib
import email
import email.policy
import hashlib
import imaplib
import json
import logging
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr, parsedate_to_datetime
from functools import lru_cache
from html import unescape
from importlib import resources
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from acf import db
from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing, Provider

log = logging.getLogger(__name__)

HOST = "www.trademe.co.nz"
TRACKING_HOST = "link.mail.trademe.co.nz"
SENDERS = ("motors-favourites@mail.trademe.co.nz", "favourites@trademe.co.nz")
# one alert per saved search ("Latest listings in Hatchback, Station Wagon, RV/SUV", "Latest listings in Toyota RAV4",
# "3 new listings in ..."); the sender + Gmail authentication checks are the real gate
SUBJECT_RX = re.compile(r"^\s*(\d+\s+)?(latest|new)\s+listings?\b", re.I)
AUTH_DOMAIN_RX = re.compile(r"(^|\.)trademe\.co\.nz$", re.I)
PROCESSED_LABEL = "CarFinder/Processed"
TRASH_AFTER_DAYS = 30
MAX_ATTEMPTS = 3  # failed messages are retried at most this many times by the late-arrival poll

# Listing links as they appear in Trade Me pages/e-mails (modern and legacy forms)
LINK_RX = re.compile(
    r"https?://(?:www\.)?trademe\.co\.nz/(?:a/)?motors/[^\s\"'<>]*?/listing/(\d{6,12})|"
    r"https?://(?:www\.)?trademe\.co\.nz/[^\s\"'<>]*?[?&]id=(\d{6,12})",
    re.I,
)
PRICE_RX = re.compile(r"\$\s?([\d,]{3,9})")
KM_RX = re.compile(r"([\d,]{1,9})\s?km\b", re.I)
YEAR_RX = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")
CLOSES_RX = re.compile(r"\|\s*closes?:.*$", re.I)


# ---------------------------------------------------------------------------------------------------------------
# message identification
def _auth_ok(msg) -> tuple[bool, str]:
    """Gmail's own Authentication-Results header (the first one, authserv-id mx.google.com) must show DKIM or DMARC
    pass for a trademe.co.nz domain. Headers further down could be forged by a sender and are ignored."""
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
    return False, "no DKIM/DMARC pass for trademe.co.nz"


def classify_message(msg) -> tuple[bool, str]:
    """(is a genuine Trade Me saved-search alert, reason)."""
    sender = parseaddr(str(msg.get("From", "")))[1].lower()
    if sender not in SENDERS:
        return False, "sender is not a Trade Me saved-search address"
    if not SUBJECT_RX.search(str(msg.get("Subject", ""))):
        return False, "subject is not a saved-search alert"
    return _auth_ok(msg)


def _text(msg) -> str:
    parts = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() in ("text/html", "text/plain"):
            try:
                parts.append(part.get_content())
            except (LookupError, ValueError):
                continue
    return "\n".join(parts)


def _strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|td|li|h\d)>", "\n", s)
    return unescape(re.sub(r"<[^>]+>", " ", s))


# ---------------------------------------------------------------------------------------------------------------
# make / model from the card title (the e-mail has no separate fields)
@lru_cache(maxsize=1)
def _catalog() -> dict[str, list[str]]:
    raw = resources.files("acf.data").joinpath("makes_models.json").read_text(encoding="utf-8")
    return json.loads(raw)["makes"]


def make_model(title: str) -> tuple[str | None, str | None]:
    """'2017 Honda Vezel Hybrid X-Sensing' -> ('Honda', 'Vezel'); unknown words -> None (never guessed)."""
    words = YEAR_RX.sub("", title, count=1).strip()
    low = words.lower()
    cat = _catalog()
    make = next((m for m in sorted(cat, key=len, reverse=True) if low.startswith(m.lower() + " ") or low == m.lower()), None)
    if make is None:
        return None, None
    rest = words[len(make) :].strip()
    rl = rest.lower()
    model = next((m for m in sorted(cat[make], key=len, reverse=True) if rl.startswith(m.lower() + " ") or rl == m.lower()), None)
    return make, model


def _identity(title: str, year: int, odometer: int | None, body: str | None, fuel: str | None, location: str) -> str:
    """Synthetic identity when the e-mail has no real listing ID (tracking links are opaque and change per e-mail).
    Only attributes that do not change while a car is listed: title as published, year, odometer, body, fuel and the
    suburb/region. NOT the price (can drop) and NOT the closing time (Trade Me relists/extends)."""
    parts = [" ".join(title.casefold().split()), str(year), str(odometer), (body or "").casefold(), (fuel or "").casefold()]
    parts.append(" ".join(location.casefold().split()))
    return "email-" + hashlib.sha256("|".join(parts).encode()).hexdigest()[:32]


def _parse_cards(raw: str, sent_at: datetime) -> list[ParsedListing]:
    """Current Trade Me alert layout: one card per listing (patch ACF_TRADEME_PATCH, based on a real alert)."""
    soup = BeautifulSoup(raw, "html.parser")
    out: list[ParsedListing] = []
    seen: dict[str, int] = {}
    for row in soup.select("table.row.row-3"):
        col = row.select_one("td.column-2")
        if col is None:
            continue
        anchor = col.select_one("table.html_block.block-2 a[href]")
        details = col.select_one("table.paragraph_block.block-3")
        place = col.select_one("table.paragraph_block.block-1")
        if anchor is None or details is None or place is None:
            continue
        title = anchor.get_text(" ", strip=True)
        url = str(anchor["href"]).strip()
        try:
            u = urlsplit(url)
        except ValueError:
            continue
        host = (u.hostname or "").lower()
        if u.scheme != "https" or host not in {TRACKING_HOST, HOST, "trademe.co.nz"}:
            continue
        direct = LINK_RX.fullmatch(url.split("?")[0])
        if host != TRACKING_HOST and direct is None:
            continue
        year = YEAR_RX.search(title)
        if not title or not year:
            continue
        detail_text = details.get_text(" ", strip=True)
        km = KM_RX.search(detail_text)
        fields = [x.strip() for x in detail_text[km.end() :].lstrip(" ,").split(",") if x.strip()] if km else []
        odometer = int(km.group(1).replace(",", "")) if km else None
        body = fields[0] if fields else None
        fuel = fields[1] if len(fields) > 1 else None
        transmission = fields[2] if len(fields) > 2 else None
        place_text = place.get_text(" ", strip=True)
        location = CLOSES_RX.sub("", place_text).strip(" |")
        price_block = col.select_one("table.html_block.block-4")
        price = None
        if price_block:
            for old in price_block.select('s, del, strike, [style*="line-through"]'):
                old.decompose()  # a struck-through old price is not the published price
            m = PRICE_RX.search(price_block.get_text(" ", strip=True))
            price = int(m.group(1).replace(",", "")) if m else None  # missing price stays unknown (never guessed)
        if direct:
            lid = direct.group(1) or direct.group(2)
        else:
            lid = _identity(title, int(year.group(1)), odometer, body, fuel, location)
            seen[lid] = seen.get(lid, 0) + 1
            if seen[lid] > 1:  # two identical-looking cards in one e-mail: keep both, never merge distinct cars
                lid = f"{lid}-{seen[lid]}"
        mk, md = make_model(title)
        out.append(
            ParsedListing(
                source_listing_id=lid,
                url=url,
                title=title,
                make=mk,
                model=md,
                year=int(year.group(1)),
                odometer_km=odometer,
                price_nzd=price,
                body=body,
                fuel=fuel,
                transmission=transmission,
                location=location,
                region="Auckland" if "auckland" in location.casefold() else None,
                description=f"Trade Me saved-search alert {sent_at.isoformat()}: {title}; {detail_text}",
                observed_at=sent_at,
            )
        )
    return out


def parse_alert(raw: str, sent_at: datetime) -> list[ParsedListing]:
    """Listings in one alert e-mail: the card layout first, then the legacy layout with direct listing links."""
    cards = _parse_cards(raw, sent_at)
    if cards or re.search(r'class=["\']row row-3["\']', raw):
        return cards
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
        title = re.split(r"\$|\d[\d,]*\s?km\b", block)[0].strip(" -|")[:120] or f"Trade Me listing {lid}"
        price = PRICE_RX.search(block)
        km = KM_RX.search(block)
        year = YEAR_RX.search(title)
        url = m.group(0) if m.group(1) else f"https://{HOST}/a/motors/cars/listing/{lid}"
        auckland = "auckland" in block.lower()
        mk, md = make_model(title)
        out[lid] = ParsedListing(
            source_listing_id=lid,
            url=url.split("?")[0] if m.group(1) else url,
            title=title,
            make=mk,
            model=md,
            year=int(year.group(1)) if year else None,
            odometer_km=int(km.group(1).replace(",", "")) if km else None,
            price_nzd=int(price.group(1).replace(",", "")) if price else None,
            location="Auckland" if auckland else None,
            region="Auckland" if auckland else None,
            description=f"From a Trade Me saved-search alert e-mail sent {sent_at.isoformat()}: {block[:400]}",
            observed_at=sent_at,
        )
    return list(out.values())


# ---------------------------------------------------------------------------------------------------------------
@dataclass
class AlertMessage:
    message_id: str
    gm_msgid: str | None
    uid: bytes
    folder: str
    sent_at: datetime
    subject: str
    listing_ids: list[str] = field(default_factory=list)
    status: str = "parsed"  # parsed | empty
    error: str | None = None


def _search_criteria(since: str) -> str:
    # server-side filter: only these senders, only recent mail (the rest of the mailbox is never downloaded)
    return f'(SINCE "{since}" OR FROM "{SENDERS[0]}" FROM "{SENDERS[1]}")'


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
    coverage_note = (
        "Partial: only the listings Trade Me puts in the owner's saved-search alert e-mails (at most 10 per e-mail; "
        "every saved search sends its own alert, all are read and merged). Not the full Trade Me inventory."
    )

    def __init__(
        self,
        host: str,
        user: str,
        password: str,
        folder: str = "INBOX",
        days: int = 3,
        imap_factory=None,
        archive: bool = True,
        trash_mode: str = "dry-run",
    ):
        self.imap_host, self.user, self.password, self.folder, self.days = host, user, password, folder, days
        self.imap_factory = imap_factory or (lambda h: imaplib.IMAP4_SSL(h, 993, timeout=30))
        self.archive, self.trash_mode = archive, trash_mode
        self._cache: dict[str, ParsedListing] = {}
        self.messages: list[AlertMessage] = []
        # counters of the last discover()/housekeeping (no personal data, no links): diagnostics + trademe-check
        self.stats: dict[str, int] = {}

    # ---- per-source hooks (AutoTraderEmail overrides them; same mailbox, same housekeeping) -------------------
    def _classify(self, msg) -> tuple[bool, str]:
        return classify_message(msg)

    def _parse(self, raw: str, sent_at: datetime) -> list[ParsedListing]:
        return parse_alert(raw, sent_at)

    def _criteria(self, since: str) -> str:
        return _search_criteria(since)

    # ---- IMAP helpers --------------------------------------------------------------------------------------
    def _connect(self):
        imap = self.imap_factory(self.imap_host)
        imap.login(self.user, self.password)
        return imap

    @staticmethod
    def _gmail(imap) -> bool:
        with contextlib.suppress(Exception):
            typ, data = imap.capability()
            return typ == "OK" and b"X-GM-EXT-1" in b" ".join(x for x in data if isinstance(x, bytes))
        return False

    def _read_folder(self, imap, folder: str, since: str) -> list[AlertMessage]:
        typ, _ = imap.select(f'"{folder}"' if " " in folder or "/" in folder else folder, readonly=True)  # EXAMINE
        if typ != "OK":
            return []
        typ, data = imap.uid("SEARCH", None, self._criteria(since))
        if typ != "OK":
            raise RuntimeError(f"IMAP search failed: {typ}")
        found: list[AlertMessage] = []
        for uid in (data[0] or b"").split():
            self.stats["fetched"] = self.stats.get("fetched", 0) + 1
            typ, msg_data = imap.uid("FETCH", uid, "(X-GM-MSGID BODY.PEEK[])")
            if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            meta = msg_data[0][0].decode("ascii", "replace") if isinstance(msg_data[0][0], bytes) else ""
            gm = re.search(r"X-GM-MSGID (\d+)", meta)
            msg = email.message_from_bytes(msg_data[0][1], policy=email.policy.default)
            ok, why = self._classify(msg)
            if not ok:
                self.stats["ignored"] = self.stats.get("ignored", 0) + 1
                log.info("trademe mailbox: message ignored (%s)", why)
                continue
            try:
                sent = parsedate_to_datetime(str(msg.get("Date"))).astimezone(UTC)
            except (TypeError, ValueError):
                self.stats["ignored"] = self.stats.get("ignored", 0) + 1
                continue
            mid = str(msg.get("Message-ID") or "").strip() or f"gm:{gm.group(1) if gm else uid.decode()}"
            am = AlertMessage(mid, gm.group(1) if gm else None, uid, folder, sent, str(msg.get("Subject", ""))[:120])
            try:
                listings = self._parse(_text(msg), sent)
            except Exception as e:  # noqa: BLE001 - a malformed message must not stop the others
                am.status, am.error = "empty", f"parse error {type(e).__name__}"
                listings = []
            if not listings:
                am.status = "empty"
            for lst in listings:
                am.listing_ids.append(lst.source_listing_id)
                prev = self._cache.get(lst.source_listing_id)
                if prev is None or lst.observed_at > prev.observed_at:
                    self._cache[lst.source_listing_id] = lst
            found.append(am)
        return found

    # ---- Provider interface ----------------------------------------------------------------------------------
    def discover(self, client=None) -> list[ListingRef]:
        self._cache.clear()
        self.messages = []
        self.stats = {"fetched": 0, "ignored": 0}
        since = (datetime.now(UTC) - timedelta(days=self.days)).strftime("%d-%b-%Y")
        imap = self._connect()
        try:
            self.messages += self._read_folder(imap, self.folder, since)  # new alerts (Inbox)
            # archived (already processed) alerts of the last days: their listings stay fresh within 26 h
            with contextlib.suppress(Exception):
                self.messages += self._read_folder(imap, PROCESSED_LABEL, since)
        finally:
            with contextlib.suppress(Exception):
                imap.logout()
        # Gmail shows one message in every label it carries (Inbox + CarFinder/Processed): count and process it once,
        # preferring the Inbox copy (that is the one to archive)
        unique: dict[str, AlertMessage] = {}
        for m in self.messages:
            if m.message_id not in unique or (m.folder == self.folder and unique[m.message_id].folder != self.folder):
                unique[m.message_id] = m
        self.messages = list(unique.values())
        cards = sum(len(m.listing_ids) for m in self.messages)
        # every saved search sends its own alert (Trade Me shows at most 10 listings per alert): there is no
        # limit on the number of alerts or listings; overlapping searches and repeated alerts are merged here
        self.stats["alerts"] = len(self.messages)
        self.stats["alerts_with_listings"] = sum(1 for m in self.messages if m.listing_ids)
        self.stats["parse_failures"] = sum(1 for m in self.messages if m.status != "parsed")
        self.stats["cards"] = cards
        self.stats["listings"] = len(self._cache)  # unique listings
        self.stats["duplicates"] = cards - len(self._cache)
        self.stats["saved_searches"] = len({m.subject.casefold() for m in self.messages})
        self.stats["without_price"] = sum(1 for x in self._cache.values() if x.price_nzd is None)
        return [ListingRef(lid, lst.url, hint_title=lst.title, hint_year=lst.year) for lid, lst in self._cache.items()]

    def fetch(self, client, ref: ListingRef) -> PageResult:
        lst = self._cache.get(ref.source_listing_id)
        if lst is None:  # not in the recent alerts: nothing new is known; never treated as sold
            return PageResult(PageOutcome.TEMPORARILY_UNAVAILABLE, "not in recent Trade Me alert e-mails", None, ref.url)
        return PageResult(
            PageOutcome.ACTIVE, "listed in a Trade Me alert e-mail (availability not re-checked)", None, ref.url, lst
        )

    # ---- durable state + mailbox housekeeping (called by the pipeline after the run has been committed) --------
    def record_and_cleanup(self, conn: sqlite3.Connection, now: datetime) -> dict:
        """1) record every alert seen; 2) archive Inbox alerts whose listings are all stored; 3) 30-day trash.
        Never raises: mailbox errors are recorded and the messages are simply retried next time."""
        audit = {"recorded": 0, "archived": 0, "archive_failed": 0, "trash_due": 0, "trashed": 0, "trash_mode": self.trash_mode}
        stored = {r[0] for r in conn.execute("SELECT source_listing_id FROM vehicle_listings WHERE source_id=?", (self.id,))}
        to_archive: list[AlertMessage] = []
        with db.tx(conn):
            for m in self.messages:
                complete = m.status == "parsed" and all(i in stored for i in m.listing_ids)
                row = conn.execute("SELECT status, attempts FROM trademe_messages WHERE message_id=?", (m.message_id,)).fetchone()
                status = "processed" if complete else ("failed" if m.status == "empty" else "pending")
                if row is None:
                    conn.execute(
                        "INSERT INTO trademe_messages(message_id, gm_msgid, sent_at, subject_hash, status, listings_found,"
                        " listing_ids_json, first_seen_at, processed_at, attempts, last_error) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            m.message_id,
                            m.gm_msgid,
                            db.iso(m.sent_at),
                            hashlib.sha256(m.subject.encode()).hexdigest()[:16],
                            status,
                            len(m.listing_ids),
                            json.dumps(m.listing_ids),
                            db.iso(now),
                            db.iso(now) if complete else None,
                            1,
                            m.error,
                        ),
                    )
                    audit["recorded"] += 1
                elif row[0] != "processed":
                    conn.execute(
                        "UPDATE trademe_messages SET status=?, listings_found=?, listing_ids_json=?, attempts=attempts+1,"
                        " processed_at=COALESCE(processed_at, ?), last_error=?, gm_msgid=COALESCE(gm_msgid, ?) WHERE message_id=?",
                        (
                            status,
                            len(m.listing_ids),
                            json.dumps(m.listing_ids),
                            db.iso(now) if complete else None,
                            m.error,
                            m.gm_msgid,
                            m.message_id,
                        ),
                    )
                if complete and m.folder == self.folder:
                    to_archive.append(m)
        if not self.archive and self.trash_mode == "off":
            return audit
        try:
            imap = self._connect()
        except Exception as e:  # noqa: BLE001
            log.warning("trademe mailbox housekeeping skipped: %s", type(e).__name__)
            return audit
        try:
            if not self._gmail(imap):
                audit["note"] = "mailbox is not Gmail: no labels, no archive, no trash"
                return audit
            if self.archive and to_archive:
                with contextlib.suppress(Exception):
                    imap.create(f'"{PROCESSED_LABEL}"')  # exists already -> harmless error
                all_mail = self._all_mail(imap)
                can_move = self._has_cap(imap, b"MOVE")
                typ, _ = imap.select(self.folder)  # read-write only for the label/archive step
                if typ == "OK":
                    for m in to_archive:
                        ok = False
                        try:
                            ok = self._archive_one(imap, m, all_mail if can_move else None)
                        except Exception as e:  # noqa: BLE001
                            log.warning("trademe archive step failed for one message: %s", type(e).__name__)
                        with db.tx(conn):
                            if ok:
                                conn.execute(
                                    "UPDATE trademe_messages SET archived_at=?, last_error=NULL WHERE message_id=?",
                                    (db.iso(now), m.message_id),
                                )
                            else:  # stays in the Inbox; retried on later runs (bounded by MAX_ATTEMPTS)
                                conn.execute(
                                    "UPDATE trademe_messages SET attempts=attempts+1, last_error='archive not confirmed'"
                                    " WHERE message_id=?",
                                    (m.message_id,),
                                )
                        audit["archived" if ok else "archive_failed"] += 1
            self._trash_old(conn, imap, now, audit)
        finally:
            with contextlib.suppress(Exception):
                imap.logout()
        return audit

    @staticmethod
    def _has_cap(imap, cap: bytes) -> bool:
        with contextlib.suppress(Exception):
            typ, data = imap.capability()
            return typ == "OK" and cap in b" ".join(x for x in data if isinstance(x, bytes)).split()
        return False

    @staticmethod
    def _all_mail(imap) -> str | None:
        """Gmail's archive folder, found by its special-use flag \\All (the name is localised, e.g. [Gmail]/All Mail)."""
        with contextlib.suppress(Exception):
            typ, data = imap.list()
            if typ == "OK":
                for line in data or []:
                    if isinstance(line, bytes):
                        m = re.match(rb'\((?P<flags>[^)]*)\) "[^"]*" (?P<name>.+)$', line)
                        if m and b"\\All" in m.group("flags").split():
                            return m.group("name").decode("utf-8", "replace").strip().strip('"')
        return None

    def _in_inbox(self, imap, m: AlertMessage) -> bool | None:
        """Is this alert still in the selected Inbox? None when it cannot be told (no Gmail message id)."""
        if not m.gm_msgid:
            return None
        with contextlib.suppress(Exception):
            imap.noop()
        typ, data = imap.uid("SEARCH", None, f"X-GM-MSGID {int(m.gm_msgid)}")
        if typ != "OK":
            return None
        return bool((data[0] or b"").split())

    def _archive_one(self, imap, m: AlertMessage, all_mail: str | None) -> bool:
        """Label + archive one stored alert. Archive = leave the Inbox; nothing is deleted. Gmail is asked to MOVE the
        message to its All Mail folder (Gmail's own meaning of archive); without MOVE the \\Inbox label is removed.
        Success is recorded only when the message is verified to be gone from the Inbox."""
        t1, _ = imap.uid("STORE", m.uid, "+X-GM-LABELS", f'("{PROCESSED_LABEL}")')
        if t1 != "OK":
            return False
        if all_mail:
            t2, _ = imap.uid("MOVE", m.uid, f'"{all_mail}"')
        else:
            t2, _ = imap.uid("STORE", m.uid, "-X-GM-LABELS", "(\\Inbox)")
        if t2 != "OK":
            return False
        still = self._in_inbox(imap, m)
        if still and all_mail:  # MOVE accepted but the message is still listed: try the label removal as well
            imap.uid("STORE", m.uid, "-X-GM-LABELS", "(\\Inbox)")
            still = self._in_inbox(imap, m)
        return still is False or (still is None and t2 == "OK")

    def _trash_old(self, conn: sqlite3.Connection, imap, now: datetime, audit: dict) -> None:
        cutoff = db.iso(now - timedelta(days=TRASH_AFTER_DAYS))
        due = conn.execute(
            "SELECT message_id, gm_msgid FROM trademe_messages WHERE status='processed' AND archived_at IS NOT NULL"
            " AND trashed_at IS NULL AND processed_at <= ? AND gm_msgid IS NOT NULL",
            (cutoff,),
        ).fetchall()
        audit["trash_due"] = len(due)
        if not due or self.trash_mode != "on":
            return  # off, or dry-run: count only
        typ, _ = imap.select(f'"{PROCESSED_LABEL}"')
        if typ != "OK":
            return
        for message_id, gm_msgid in due:
            try:
                typ, data = imap.uid("SEARCH", None, f"X-GM-MSGID {int(gm_msgid)}")
                uids = (data[0] or b"").split() if typ == "OK" else []
                if len(uids) != 1:
                    continue
                # verify again that this is a genuine Trade Me alert before touching it
                typ, msg_data = imap.uid("FETCH", uids[0], "(BODY.PEEK[HEADER])")
                if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                hdr = email.message_from_bytes(msg_data[0][1], policy=email.policy.default)
                if not self._classify(hdr)[0] or str(hdr.get("Message-ID") or "").strip() != message_id:
                    continue
                t, _ = imap.uid("STORE", uids[0], "+X-GM-LABELS", "(\\Trash)")  # Gmail: move to Trash (not deleted)
                if t == "OK":
                    with db.tx(conn):
                        conn.execute("UPDATE trademe_messages SET trashed_at=? WHERE message_id=?", (db.iso(now), message_id))
                    audit["trashed"] += 1
            except Exception as e:  # noqa: BLE001 - leave it for the next run
                log.warning("trademe trash step skipped for one message: %s", type(e).__name__)

    def pending_count(self, conn: sqlite3.Connection) -> int:
        """Late-arrival poll: number of genuine alerts in the Inbox not yet processed (bounded retries for failures).
        Header-only fetch of the server-side search result; no body download, no DB writes."""
        since = (datetime.now(UTC) - timedelta(days=self.days)).strftime("%d-%b-%Y")
        imap = self._connect()
        try:
            typ, _ = imap.select(self.folder, readonly=True)
            if typ != "OK":
                return 0
            typ, data = imap.uid("SEARCH", None, self._criteria(since))
            if typ != "OK":
                return 0
            n = 0
            for uid in (data[0] or b"").split():
                typ, msg_data = imap.uid("FETCH", uid, "(BODY.PEEK[HEADER])")
                if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                hdr = email.message_from_bytes(msg_data[0][1], policy=email.policy.default)
                if not self._classify(hdr)[0]:
                    continue
                mid = str(hdr.get("Message-ID") or "").strip()
                row = conn.execute("SELECT status, attempts FROM trademe_messages WHERE message_id=?", (mid,)).fetchone()
                # new, failed (bounded retries) or stored but still in the Inbox (archive retry, also bounded)
                # (it was found in the Inbox, so a processed one has not really been archived yet)
                if row is None or ((row[0] != "processed" or self.archive) and row[1] < MAX_ATTEMPTS):
                    n += 1
            return n
        finally:
            with contextlib.suppress(Exception):
                imap.logout()


__all__ = ["TradeMeEmail", "parse_alert", "classify_message", "make_model", "PROCESSED_LABEL"]
