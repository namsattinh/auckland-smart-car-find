"""Source health (owner request 2026-12-11): a source that does not work in RETIRE_AFTER daily searches in a row is
retired - left out of the daily search and the Guide. A failure is a source error (site down, list page without cars,
blocked by robots.txt...). Retired sources are re-tried once every RETRY_DAYS days inside the daily search; one
successful run brings a source back. Nothing is deleted: the listing rows stay (they age out normally) and the
source row keeps its history, so a temporary outage never loses data."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from acf import db

RETIRE_AFTER = 3
RETRY_DAYS = 7


def active(conn: sqlite3.Connection, providers: list, now: datetime) -> list:
    """The providers to use in today's daily search: all but the retired ones (unless their weekly re-try is due)."""
    rows = {
        r["id"]: r for r in conn.execute("SELECT id, retired_at, last_retry_at FROM listing_sources WHERE retired_at IS NOT NULL")
    }
    out = []
    for p in providers:
        r = rows.get(p.id)
        if r is None:
            out.append(p)
            continue
        last = db.parse_iso(r["last_retry_at"] or r["retired_at"])
        if now - last >= timedelta(days=RETRY_DAYS):
            out.append(p)
            with db.tx(conn):
                conn.execute("UPDATE listing_sources SET last_retry_at=? WHERE id=?", (db.iso(now), p.id))
    return out


def record(conn: sqlite3.Connection, results: list, now: datetime) -> None:
    """results: [(provider, status, error, stats)] of one daily search."""
    with db.tx(conn):
        for p, status, err, _st in results:
            r = conn.execute("SELECT consecutive_failures, retired_at FROM listing_sources WHERE id=?", (p.id,)).fetchone()
            if r is None:
                continue
            if status == "succeeded":
                conn.execute("UPDATE listing_sources SET consecutive_failures=0 WHERE id=?", (p.id,))
                if r["retired_at"]:
                    conn.execute(
                        "UPDATE listing_sources SET retired_at=NULL, retired_reason=NULL, last_retry_at=NULL WHERE id=?",
                        (p.id,),
                    )
                    db.event(conn, "source_health", f"{p.id}: works again - back in the source list")
                continue
            n = r["consecutive_failures"] + 1
            conn.execute("UPDATE listing_sources SET consecutive_failures=? WHERE id=?", (n, p.id))
            if n >= RETIRE_AFTER and not r["retired_at"]:
                reason = f"failed {n} daily searches in a row (last: {(err or 'error')[:200]})"
                conn.execute("UPDATE listing_sources SET retired_at=?, retired_reason=? WHERE id=?", (db.iso(now), reason, p.id))
                db.event(conn, "source_health", f"{p.id}: retired from the source list - {reason}")


def retired_ids(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM listing_sources WHERE retired_at IS NOT NULL")}
