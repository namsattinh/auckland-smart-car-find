"""My Car Search: the owner's own saved searches (docs/REQUIREMENTS.md §6-7). Full implementation follows in this
module; until saved searches exist nothing is tracked or matched by them."""

from __future__ import annotations

import sqlite3


def _has_table(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='saved_searches'").fetchone() is not None


def tracked_by_any(conn: sqlite3.Connection, row) -> bool:
    if not _has_table(conn):
        return False
    return False
