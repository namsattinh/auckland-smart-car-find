"""Shortlist (owner request 2026-12-07): cars a viewer ticks in the results are kept in their own tab, shared by the
web and the Android app, and re-checked during each daily search through their known link (no discovery, no extra
email).

A shortlisted car stays in the shortlist when it leaves the results (price change, sold, filter change): the tab shows
its current availability, so the viewer can see that it was sold instead of it silently disappearing."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from acf import db, exclusions, pipeline, timeutil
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
    for r in exclusions.keep(
        conn, rows, age=False
    ):  # the listing limit never drops a picked car  # owner 2026-12-09: excluded names are hidden here too
        d = dict(r)
        if (d.get("is_synthetic") and not include_synthetic) or d["status"] in GONE:
            continue  # owner 2026-12-09: no longer advertised = not in the Shortlist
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


def due(conn: sqlite3.Connection, before: str) -> list[tuple[int, str]]:
    """Shortlisted cars still worth checking (not known to be gone) not checked since `before` (ISO time)."""
    return [
        (r[0], r[1])
        for r in conn.execute(
            """SELECT l.id, l.source_id FROM shortlist sl JOIN vehicle_listings l ON l.id = sl.listing_id
               WHERE l.status NOT IN ('sold','expired','withdrawn') AND (l.last_checked_at IS NULL OR l.last_checked_at < ?)""",
            (before,),
        )
    ]


def check(conn: sqlite3.Connection, s: Settings, providers: list[Provider], since: datetime, now_fn=db.utcnow) -> int:
    """Daily search only (owner 2026-12-07): re-check the shortlisted cars the search itself did not check since
    `since` (its start), through their known link, rate limits kept; returns how many were fetched. Sources that
    cannot be re-checked (Trade Me alert e-mails) keep their last state; cars known to be sold are not fetched."""
    verifiable = {p.id for p in providers if p.verifiable}
    todo = [i for i, src in due(conn, db.iso(since)) if src in verifiable]
    n = pipeline.revalidate_listings(conn, s, providers, todo, now_fn, fast=True) if todo else 0
    with db.tx(conn):
        db.kv_set(conn, "shortlist_last_check", db.iso(now_fn()))
        # owner 2026-12-09: a car whose listing is no longer advertised leaves the Shortlist
        gone = conn.execute(
            "DELETE FROM shortlist WHERE listing_id IN (SELECT id FROM vehicle_listings WHERE status IN ({}))".format(
                ",".join("?" * len(GONE))
            ),
            tuple(sorted(GONE)),
        ).rowcount
    if gone:
        db.event(conn, "shortlist", f"{gone} shortlisted car(s) no longer advertised: removed from the Shortlist")
    if todo:
        db.event(conn, "shortlist", f"shortlist re-check after the daily search: {n} of {len(todo)} cars fetched")
    return n
