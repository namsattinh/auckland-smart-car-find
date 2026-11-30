"""Owner-submitted listings (manual import / Android share fallback, master prompt V2 §23).

- URL on a host served by a working, permitted provider (e.g. 2 Cheap Cars): fetched and verified through that
  provider like any collected listing, then classified normally.
- Any other URL (e.g. Trade Me, where automated retrieval is not authorised): NOT fetched. The owner-provided details
  are stored as unverified, evaluated against the knowledge database for an equipment preview, and kept in a separate
  imports list. They never appear in the confirmed/potential active lists or the daily email.
"""

from __future__ import annotations

import json
import sqlite3
from urllib.parse import urlsplit

from acf import db, equipment
from acf.http import RobotsDisallowed, UnsafeURLError, check_url
from acf.providers.base import ListingRef, PageOutcome, PageResult, Provider

MAX_IMPORTS = 200


def _provider_for(url: str, providers: list[Provider]) -> Provider | None:
    host = (urlsplit(url).hostname or "").lower()
    for p in providers:
        if host in p.allowed_hosts:
            return p
    return None


def submit(conn: sqlite3.Connection, url: str, details: dict, providers: list[Provider], settings) -> dict:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("listing URL must be https")
    if conn.execute("SELECT COUNT(*) FROM manual_imports").fetchone()[0] >= MAX_IMPORTS:
        raise ValueError("too many imports; remove old ones first")
    p = _provider_for(url, providers)
    status, listing_id = "unverifiable_source", None
    if p is not None:
        from acf import pipeline

        check_url(url, p.allowed_hosts)
        m = [seg for seg in parts.path.split("/") if seg.isdigit()]
        if not m:
            raise ValueError("URL does not identify a specific listing")
        ref = ListingRef(m[0], url)
        client = pipeline.make_client(p, settings)
        try:
            try:
                res = p.fetch(client, ref)
            except (RobotsDisallowed, UnsafeURLError) as e:
                res = PageResult(PageOutcome.VERIFICATION_FAILED, str(e), None, url)
        finally:
            client.close()
        with db.tx(conn):
            pipeline.apply_result(conn, p, ref, res, db.utcnow())
        row = conn.execute(
            "SELECT id FROM vehicle_listings WHERE source_id=? AND source_listing_id=?", (p.id, ref.source_listing_id)
        ).fetchone()
        listing_id = row[0] if row else None
        status = "verified_via_provider" if res.outcome == PageOutcome.ACTIVE else f"provider_check_{res.outcome.value}"
        pipeline.reevaluate_all(conn, settings, providers, db.utcnow(), None)
    with db.tx(conn):
        conn.execute(
            "INSERT INTO manual_imports(url, submitted_at, details_json, listing_id, status) VALUES (?,?,?,?,?) "
            "ON CONFLICT(url) DO UPDATE SET details_json=excluded.details_json, listing_id=excluded.listing_id, status=excluded.status",
            (url, db.now_iso(), json.dumps(details), listing_id, status),
        )
    return get(conn, url)


def get(conn: sqlite3.Connection, url: str) -> dict:
    r = conn.execute("SELECT * FROM manual_imports WHERE url=?", (url,)).fetchone()
    return _view(conn, r)


def list_all(conn: sqlite3.Connection) -> list[dict]:
    return [_view(conn, r) for r in conn.execute("SELECT * FROM manual_imports ORDER BY id DESC")]


def _view(conn: sqlite3.Connection, r) -> dict:
    d = json.loads(r["details_json"])
    out = {
        "id": r["id"],
        "url": r["url"],
        "submitted_at": r["submitted_at"],
        "status": r["status"],
        "details": d,
        "availability": "not verified (owner-provided)",
        "classification": None,
        "uncertainties": [],
    }
    if r["listing_id"]:
        m = conn.execute(
            "SELECT l.status, l.verified_at, m.classification, m.uncertainties_json FROM vehicle_listings l "
            "LEFT JOIN vehicle_matching_results m ON m.listing_id=l.id WHERE l.id=?",
            (r["listing_id"],),
        ).fetchone()
        if m:
            out.update(
                availability=f"{m['status']} (verified {m['verified_at']})",
                classification=m["classification"],
                uncertainties=json.loads(m["uncertainties_json"] or "[]"),
            )
    else:
        evs = equipment.evaluate(
            title=d.get("title", ""),
            features=[],
            description=d.get("notes", ""),
            make=d.get("make"),
            model=d.get("model"),
            year=d.get("year"),
            variant=d.get("variant"),
            market=d.get("market") or "unknown",
        )
        out["equipment_preview"] = {f: evs[f].state for f in equipment.MANDATORY}
    return out


def delete(conn: sqlite3.Connection, import_id: int) -> bool:
    with db.tx(conn):
        return conn.execute("DELETE FROM manual_imports WHERE id=?", (import_id,)).rowcount == 1
