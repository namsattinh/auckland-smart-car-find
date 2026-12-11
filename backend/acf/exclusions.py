"""Owner exclusion list (owner 2026-12-09, My Search tab "Exclude").

The owner types a car name (e.g. "Mazda MX-30", "Mitsubishi Eclipse Cross", "Toyota C-HR"); every listing whose name
contains it is hidden from every app list (Cars, My Search, Still tracking, Trade Me without a price, Shortlist) and
from the daily e-mail. Nothing is deleted: removing the name from the list shows those cars again at once.

Matching ignores case, spaces and punctuation, so "Toyota C-HR" also hides "TOYOTA CHR Hybrid" and "Toyota C HR".
Stored server-side in the kv table (shared by the web and the Android app); no re-filter job is needed because the
lists are filtered when they are read.

Listing age limit (owner 2026-12-09, Cars tab "Listing limit: [30] days"): a car first seen more than that many days
ago is hidden from the same lists and the e-mail even while its advert is still live. Cars the owner moved to the
Shortlist are kept (a deliberate pick). Default 30 days.

Since 2026-12-11 (owner) such cars are also DELETED from the server (``purge_expired``, after each daily search and
once a day), so the database stays small; Shortlist cars and cars the owner added stay. Only the source key is
kept (``expired_listings``) so a car that is still advertised is not downloaded again and shown as "new".
Raising the limit later does not bring deleted cars back.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta

from acf import db

KEY = "excluded_names"
MAX_NAMES = 100
MAX_LEN = 60


AGE_KEY = "listing_max_age_days"
DEFAULT_AGE_DAYS = 30
MAX_AGE_DAYS = 3650


class ExclusionError(ValueError):
    pass


def norm(text: str | None) -> str:
    """Lower-case letters and digits only ("Toyota C-HR" -> "toyotachr")."""
    return re.sub(r"[^0-9a-z]", "", (text or "").casefold())


def names(conn: sqlite3.Connection) -> list[str]:
    return list(db.kv_get(conn, KEY, []) or [])


def _patterns(conn: sqlite3.Connection) -> list[str]:
    return [p for p in (norm(n) for n in names(conn)) if p]


def listing_text(r: Mapping) -> str:
    """Every name the listing is known by: make + model + variant, and the advert title."""
    get = r.get if hasattr(r, "get") else (lambda k: r[k] if k in r.keys() else None)  # dict or sqlite3.Row
    parts = [get("make"), get("model"), get("variant")]
    return norm(" ".join(x for x in parts if x)) + "|" + norm(get("title"))


def is_excluded(r: Mapping, patterns: Iterable[str]) -> bool:
    text = listing_text(r)
    return any(p in text for p in patterns)


def max_age_days(conn: sqlite3.Connection) -> int:
    v = db.kv_get(conn, AGE_KEY, DEFAULT_AGE_DAYS)
    return v if isinstance(v, int) and 1 <= v <= MAX_AGE_DAYS else DEFAULT_AGE_DAYS


def set_max_age_days(conn: sqlite3.Connection, days: object) -> int:
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_AGE_DAYS:
        raise ExclusionError(f"listing limit must be a whole number of days from 1 to {MAX_AGE_DAYS}")
    if days != max_age_days(conn):
        with db.tx(conn):
            db.kv_set(conn, AGE_KEY, days)
            db.event(conn, "exclusions", f"listing limit set to {days} days")
    return days


def age_cutoff(conn: sqlite3.Connection, now: datetime | None = None) -> str:
    """Cars first seen before this ISO time are older than the listing limit."""
    return db.iso((now or db.utcnow()) - timedelta(days=max_age_days(conn)))


def _first_seen(r) -> str | None:
    try:
        return r["first_seen_at"]
    except (KeyError, IndexError):
        return None


def keep(conn: sqlite3.Connection, rows: list, *, age: bool = True, now: datetime | None = None) -> list:
    """The rows not hidden by the exclusion list or (``age``) the listing limit; rows unchanged and in order."""
    pats = _patterns(conn)
    cutoff = age_cutoff(conn, now) if age else None
    out = []
    for r in rows:
        if pats and is_excluded(r, pats):
            continue
        seen = _first_seen(r) if cutoff else None
        if seen and seen < cutoff:
            continue
        out.append(r)
    return out


def too_old(conn: sqlite3.Connection, *, include_synthetic: bool = False, now: datetime | None = None) -> int:
    """How many currently advertised listings the listing limit hides."""
    return conn.execute(
        "SELECT COUNT(*) FROM vehicle_listings WHERE status='active' AND first_seen_at < ? AND (? OR is_synthetic=0)",
        (age_cutoff(conn, now), int(include_synthetic)),
    ).fetchone()[0]


def add(conn: sqlite3.Connection, name: str) -> list[str]:
    clean = " ".join(str(name or "").split())
    if not norm(clean):
        raise ExclusionError("type a car name, e.g. Toyota C-HR")
    if len(clean) > MAX_LEN:
        raise ExclusionError(f"at most {MAX_LEN} characters")
    cur = names(conn)
    if any(norm(n) == norm(clean) for n in cur):
        return cur  # already excluded: nothing to do
    if len(cur) >= MAX_NAMES:
        raise ExclusionError(f"at most {MAX_NAMES} excluded names")
    cur.append(clean)
    with db.tx(conn):
        db.kv_set(conn, KEY, cur)
        db.event(conn, "exclusions", f"excluded from the lists: {clean}")
    return cur


def remove(conn: sqlite3.Connection, to_remove: Iterable[str]) -> list[str]:
    gone = {norm(n) for n in to_remove}
    cur = names(conn)
    left = [n for n in cur if norm(n) not in gone]
    if len(left) != len(cur):
        with db.tx(conn):
            db.kv_set(conn, KEY, left)
            db.event(conn, "exclusions", "shown again: " + ", ".join(n for n in cur if norm(n) in gone))
    return left


def summary(conn: sqlite3.Connection, *, include_synthetic: bool = False) -> list[dict]:
    """Each excluded name with how many currently advertised listings it hides."""
    rows = conn.execute(
        "SELECT make, model, variant, title FROM vehicle_listings WHERE status='active' AND (? OR is_synthetic=0)",
        (int(include_synthetic),),
    ).fetchall()
    texts = [listing_text(r) for r in rows]
    out = []
    for n in names(conn):
        p = norm(n)
        out.append({"name": n, "hidden": sum(1 for t in texts if p and p in t)})
    return out


TOMBSTONE_KEEP_DAYS = 365


def purge_expired(conn: sqlite3.Connection, now: datetime | None = None) -> int:
    """Delete every listing first seen before the listing limit, except Shortlist cars and cars linked to an owner
    import; remember their source keys. Returns the number of listings deleted."""
    now = now or db.utcnow()
    cutoff, now_s = age_cutoff(conn, now), db.iso(now)
    where = (
        "first_seen_at < ? AND id NOT IN (SELECT listing_id FROM shortlist) "
        "AND id NOT IN (SELECT listing_id FROM manual_imports WHERE listing_id IS NOT NULL)"
    )
    with db.tx(conn):
        conn.execute(
            "INSERT OR IGNORE INTO expired_listings(source_id, source_listing_id, first_seen_at, removed_at) "
            f"SELECT source_id, source_listing_id, first_seen_at, ? FROM vehicle_listings WHERE {where}",
            (now_s, cutoff),
        )
        n = conn.execute(f"DELETE FROM vehicle_listings WHERE {where}", (cutoff,)).rowcount
        conn.execute("DELETE FROM expired_listings WHERE removed_at < ?", (db.iso(now - timedelta(days=TOMBSTONE_KEEP_DAYS)),))
        conn.execute(
            "DELETE FROM vehicles WHERE id NOT IN (SELECT vehicle_id FROM vehicle_listings WHERE vehicle_id IS NOT NULL)"
        )
        if n:
            db.event(conn, "exclusions", f"listing limit: {n} car(s) older than {max_age_days(conn)} days deleted")
    return n


def expired_keys(conn: sqlite3.Connection, source_id: str) -> set[str]:
    """Source listing ids deleted by the listing limit (never fetched or stored again while remembered)."""
    return {r[0] for r in conn.execute("SELECT source_listing_id FROM expired_listings WHERE source_id=?", (source_id,))}
