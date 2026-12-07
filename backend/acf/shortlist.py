"""Shortlist (owner request 2026-12-07): cars a viewer ticks in the results are kept in their own tab, shared by the
web and the Android app, and re-checked regularly through their known link (no discovery, never an email).

A shortlisted car stays in the shortlist when it leaves the results (price change, sold, filter change): the tab shows
its current availability, so the viewer can see that it was sold instead of it silently disappearing."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from acf import db, pipeline, timeutil
from acf.config import Settings
from acf.providers.base import Provider

MAX_ITEMS = 100
GONE = {"sold", "expired", "withdrawn"}


class ShortlistError(ValueError):
    pass


def ids(conn: sqlite3.Connection) -> set[int]:
    return {r[0] for r in conn.execute("SELECT listing_id FROM shortlist")}


def add(conn: sqlite3.Connection, listing_id: int) -> bool:
    """True when added, False when it was already there. Raises ShortlistError for an unknown car or a full list."""
    if not conn.execute("SELECT 1 FROM vehicle_listings WHERE id=?", (listing_id,)).fetchone():
        raise ShortlistError("unknown car")
    with db.tx(conn):
        if conn.execute("SELECT 1 FROM shortlist WHERE listing_id=?", (listing_id,)).fetchone():
            return False
        if conn.execute("SELECT count(*) FROM shortlist").fetchone()[0] >= MAX_ITEMS:
            raise ShortlistError(f"the shortlist holds at most {MAX_ITEMS} cars")
        conn.execute("INSERT INTO shortlist(listing_id, added_at) VALUES (?,?)", (listing_id, db.now_iso()))
    return True


def remove(conn: sqlite3.Connection, listing_id: int) -> bool:
    with db.tx(conn):
        return conn.execute("DELETE FROM shortlist WHERE listing_id=?", (listing_id,)).rowcount > 0


def availability(status: str | None) -> str:
    """active (still advertised, verified) | gone (sold / no longer advertised) | unverified (last check inconclusive)."""
    if status == "active":
        return "active"
    if status in GONE:
        return "gone"
    return "unverified"


def items(conn: sqlite3.Connection, *, include_synthetic: bool = False) -> list[dict]:
    """The shortlisted cars, newest first, with their current availability and match level."""
    rows = conn.execute(
        """SELECT l.*, sl.added_at, m.classification, m.score, m.completeness, m.uncertainties_json, m.powertrain,
                  src.name AS source_name
           FROM shortlist sl JOIN vehicle_listings l ON l.id = sl.listing_id
           LEFT JOIN vehicle_matching_results m ON m.listing_id = l.id
           LEFT JOIN listing_sources src ON src.id = l.source_id
           ORDER BY sl.added_at DESC, sl.listing_id DESC"""
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("is_synthetic") and not include_synthetic:
            continue
        d["classification"] = d.get("classification") or "unverified"
        out.append(
            pipeline.car_public(d)
            | {
                "source_name": d.get("source_name") or d["source_id"],
                "added_at": d["added_at"],
                "status": d["status"],
                "status_reason": d["status_reason"],
                "last_checked_at": d["last_checked_at"],
                "last_checked_local": timeutil.fmt_local(db.parse_iso(d["last_checked_at"])) if d["last_checked_at"] else None,
                "availability": availability(d["status"]),
                "shortlisted": True,
            }
        )
    return out


def due(conn: sqlite3.Connection, now: datetime, every_hours: float) -> list[tuple[int, str]]:
    """Shortlisted cars still worth checking (not known to be gone) whose last check is older than every_hours."""
    cutoff = db.iso(now - timedelta(hours=every_hours))
    return [
        (r[0], r[1])
        for r in conn.execute(
            """SELECT l.id, l.source_id FROM shortlist sl JOIN vehicle_listings l ON l.id = sl.listing_id
               WHERE l.status NOT IN ('sold','expired','withdrawn') AND (l.last_checked_at IS NULL OR l.last_checked_at <= ?)""",
            (cutoff,),
        )
    ]


def check(conn: sqlite3.Connection, s: Settings, providers: list[Provider], now_fn=db.utcnow) -> int:
    """Re-check the shortlisted cars that are due (per source, rate limits kept); returns how many were fetched.
    Sources that cannot be re-checked (Trade Me alert e-mails) keep their last state."""
    now = now_fn()
    last = db.parse_iso(db.kv_get(conn, "shortlist_last_check"))
    if last is not None and (now - last).total_seconds() < 15 * 60:  # look at most every 15 minutes
        return 0
    with db.tx(conn):
        db.kv_set(conn, "shortlist_last_check", db.iso(now))
    verifiable = {p.id for p in providers if p.verifiable}
    todo = [i for i, src in due(conn, now, s.shortlist_check_hours) if src in verifiable]
    if not todo:
        return 0
    n = pipeline.revalidate_listings(conn, s, providers, todo, now_fn, fast=True)
    db.event(conn, "shortlist", f"shortlist re-check: {n} of {len(todo)} due cars fetched")
    return n
