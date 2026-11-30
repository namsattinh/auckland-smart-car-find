"""Collection pipeline: discover -> fetch/validate -> equipment evidence -> matching -> dedup.

All state is persisted per step so a crash never leaves a listing claimed as verified without evidence.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime

from acf import db, dedup, equipment, matching
from acf.config import Settings
from acf.http import PoliteClient, RobotsDisallowed
from acf.providers.base import ListingRef, PageOutcome, PageResult, Provider
from acf.providers.registry import UNAVAILABLE

log = logging.getLogger("acf.pipeline")
Progress = Callable[[str], None]
CONFIRMED_STATES = {PageOutcome.ACTIVE, PageOutcome.SOLD, PageOutcome.EXPIRED, PageOutcome.WITHDRAWN}


def user_settings(conn: sqlite3.Connection) -> dict:
    r = conn.execute("SELECT max_price_nzd, delivery_time, auto_enabled, updated_at FROM user_settings WHERE id=1").fetchone()
    return {"max_price_nzd": r[0], "delivery_time": r[1], "auto_enabled": bool(r[2]), "updated_at": r[3]}


def sync_sources(conn: sqlite3.Connection, providers: list[Provider]) -> None:
    for p in providers:
        conn.execute(
            """INSERT INTO listing_sources(id, name, base_url, integration, availability, permission_basis, coverage_note)
               VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, base_url=excluded.base_url,
               integration=excluded.integration, availability=excluded.availability,
               permission_basis=excluded.permission_basis, coverage_note=excluded.coverage_note""",
            (p.id, p.name, p.base_url, p.integration, "working", p.permission_basis, p.coverage_note),
        )
    for u in UNAVAILABLE:
        conn.execute(
            """INSERT INTO listing_sources(id, name, base_url, integration, availability, permission_basis, coverage_note)
               VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET availability=excluded.availability,
               permission_basis=excluded.permission_basis, coverage_note=excluded.coverage_note""",
            (u.id, u.name, u.base_url, "none", u.availability, u.reason, u.evidence),
        )


def make_client(p: Provider, s: Settings) -> PoliteClient:
    transport = p.transport() if hasattr(p, "transport") else None
    return PoliteClient(
        p.allowed_hosts,
        user_agent=s.user_agent,
        timeout_s=s.http_timeout_s,
        min_interval_s=0 if p.synthetic else s.http_min_interval_s,
        transport=transport,
        sleep=(lambda _x: None) if p.synthetic else __import__("time").sleep,
    )


# ---------------------------------------------------------------------------------------------------
def apply_result(conn: sqlite3.Connection, p: Provider, ref: ListingRef, res: PageResult, now: datetime) -> str | None:
    """Persist one fetch outcome. Returns the previous status (to count removals)."""
    now_s = db.iso(now)
    row = conn.execute(
        "SELECT id, status, price_nzd, odometer_km, year FROM vehicle_listings WHERE source_id=? AND source_listing_id=?",
        (p.id, ref.source_listing_id),
    ).fetchone()
    prev_status = row["status"] if row else None
    lst = res.listing
    changes: dict = {}
    if lst is not None:
        if row:
            for k in ("price_nzd", "odometer_km", "year"):
                old, new = row[k], getattr(lst, k)
                if old is not None and new is not None and old != new:
                    changes[k] = [old, new]
        total = matching.total_price(lst.price_nzd, lst.orc_nzd, lst.orc_included, 0)
        vals = dict(
            url=ref.url,
            title=lst.title,
            make=lst.make,
            model=lst.model,
            variant=lst.variant,
            year=lst.year,
            odometer_km=lst.odometer_km,
            fuel=lst.fuel,
            body=lst.body,
            transmission=lst.transmission,
            colour=lst.colour,
            price_nzd=lst.price_nzd,
            orc_nzd=lst.orc_nzd,
            orc_included=None if lst.orc_included is None else int(lst.orc_included),
            total_price_nzd=total,
            location=lst.location,
            region=lst.region,
            dealer=lst.dealer,
            vin=lst.vin,
            registration=lst.registration,
            stock_number=lst.stock_number,
            features_json=json.dumps(lst.features),
            description=lst.description,
        )
        if row:
            sets = ", ".join(f"{k}=:{k}" for k in vals)
            conn.execute(
                f"UPDATE vehicle_listings SET {sets}, last_seen_at=:now WHERE id=:id", {**vals, "now": now_s, "id": row["id"]}
            )
            lid = row["id"]
        else:
            cols = ", ".join(vals)
            ph = ", ".join(f":{k}" for k in vals)
            cur = conn.execute(
                f"INSERT INTO vehicle_listings(source_id, source_listing_id, is_synthetic, first_seen_at, last_seen_at, {cols}) "
                f"VALUES (:src, :sid, :syn, :now, :now, {ph})",
                {**vals, "src": p.id, "sid": ref.source_listing_id, "syn": int(p.synthetic), "now": now_s},
            )
            lid = cur.lastrowid
    elif row:
        lid = row["id"]
    else:
        return None  # never-seen listing that is already gone: nothing to record
    verified = now_s if res.outcome in CONFIRMED_STATES else None
    conn.execute(
        "UPDATE vehicle_listings SET status=?, status_reason=?, last_checked_at=?, verified_at=COALESCE(?, verified_at) WHERE id=?",
        (res.outcome.value, res.reason, now_s, verified, lid),
    )
    conn.execute(
        "INSERT INTO listing_verifications(listing_id, checked_at, http_status, final_url, outcome, reason, price_seen, changes_json) VALUES (?,?,?,?,?,?,?,?)",
        (
            lid,
            now_s,
            res.http_status,
            res.final_url,
            res.outcome.value,
            res.reason,
            lst.price_nzd if lst else None,
            json.dumps(changes),
        ),
    )
    if "price_nzd" in changes:
        db.event(conn, "price_change", f"listing {lid}: price {changes['price_nzd'][0]} -> {changes['price_nzd'][1]}")
    return prev_status


def evaluate_listing(
    conn: sqlite3.Connection, lid: int, s: Settings, us: dict, now: datetime, run_id: int | None, market: str
) -> str:
    r = conn.execute("SELECT * FROM vehicle_listings WHERE id=?", (lid,)).fetchone()
    evs = equipment.evaluate(
        title=r["title"],
        features=json.loads(r["features_json"]),
        description=r["description"],
        make=r["make"],
        model=r["model"],
        year=r["year"],
        variant=r["variant"],
        market=market,
    )
    now_s = db.iso(now)
    conn.execute("DELETE FROM vehicle_specifications WHERE listing_id=?", (lid,))
    for ev in evs.values():
        conn.execute(
            "INSERT INTO vehicle_specifications(listing_id, feature, status, source, evidence, confidence, verified_at) VALUES (?,?,?,?,?,?,?)",
            (lid, ev.feature, ev.status, ev.source, ev.evidence[:500], ev.confidence, now_s),
        )
    mi = matching.MatchInput(
        status=r["status"],
        verified_at=db.parse_iso(r["verified_at"]),
        now=now,
        verify_max_age_hours=s.verify_max_age_hours,
        make=r["make"],
        model=r["model"],
        year=r["year"],
        odometer_km=r["odometer_km"],
        fuel=r["fuel"],
        body=r["body"],
        region=r["region"],
        price_nzd=r["price_nzd"],
        orc_nzd=r["orc_nzd"],
        orc_included=None if r["orc_included"] is None else bool(r["orc_included"]),
        extra_fee_allowance_nzd=s.extra_fee_allowance_nzd,
        max_price_nzd=us["max_price_nzd"],
        min_year=s.min_year,
        preferred_max_km=s.preferred_max_km,
        evidence=evs,
    )
    res = matching.evaluate(mi)
    conn.execute(
        """INSERT INTO vehicle_matching_results(listing_id, run_id, classification, reasons_json, score, evaluated_at)
           VALUES (?,?,?,?,?,?) ON CONFLICT(listing_id) DO UPDATE SET run_id=excluded.run_id,
           classification=excluded.classification, reasons_json=excluded.reasons_json, score=excluded.score,
           evaluated_at=excluded.evaluated_at""",
        (lid, run_id, res.classification, json.dumps(res.reasons), res.score, now_s),
    )
    # Stored/displayed drive-away price = advertised price + ORC; the fee allowance only pads the budget check.
    shown = matching.total_price(r["price_nzd"], r["orc_nzd"], mi.orc_included, 0)
    conn.execute("UPDATE vehicle_listings SET total_price_nzd=? WHERE id=?", (shown, lid))
    return res.classification


def reevaluate_all(conn: sqlite3.Connection, s: Settings, providers: list[Provider], now: datetime, run_id: int | None) -> dict:
    """Re-apply matching (e.g. after a budget change) to every listing seen in the retention window."""
    us = user_settings(conn)
    markets = {p.id: getattr(p, "market", "unknown") for p in providers}
    counts = {"confirmed": 0, "unverified": 0, "rejected": 0}
    ids = [
        r[0]
        for r in conn.execute("SELECT id, source_id FROM vehicle_listings WHERE status NOT IN ('sold','expired','withdrawn')")
    ]
    for lid in ids:
        src = conn.execute("SELECT source_id FROM vehicle_listings WHERE id=?", (lid,)).fetchone()[0]
        with db.tx(conn):
            counts[evaluate_listing(conn, lid, s, us, now, run_id, markets.get(src, "unknown"))] += 1
    with db.tx(conn):
        conn.execute(
            "UPDATE vehicle_matching_results SET classification='rejected', reasons_json=? WHERE listing_id IN "
            "(SELECT id FROM vehicle_listings WHERE status IN ('sold','expired','withdrawn'))",
            (json.dumps(["listing no longer advertised"]),),
        )
    assign_vehicles(conn)
    return counts


def assign_vehicles(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT id, source_id, make, model, year, odometer_km, price_nzd, colour, vin, registration, status, verified_at, total_price_nzd "
        "FROM vehicle_listings WHERE status NOT IN ('sold','expired','withdrawn')"
    ).fetchall()
    items = [
        dedup.DedupItem(
            r["id"],
            r["source_id"],
            r["make"],
            r["model"],
            r["year"],
            r["odometer_km"],
            r["price_nzd"],
            r["colour"],
            r["vin"],
            r["registration"],
            r["status"] == "active",
            r["verified_at"],
            r["total_price_nzd"],
        )
        for r in rows
    ]
    now_s = db.now_iso()
    with db.tx(conn):
        for g in dedup.group(items):
            ids = [it.listing_id for it in g]
            q = ",".join("?" * len(ids))
            existing = conn.execute(
                f"SELECT MIN(vehicle_id) FROM vehicle_listings WHERE id IN ({q}) AND vehicle_id IS NOT NULL", ids
            ).fetchone()[0]
            if existing is None:
                rep = g[0]
                existing = conn.execute(
                    "INSERT INTO vehicles(vin, registration, fingerprint, created_at) VALUES (?,?,?,?)",
                    (rep.vin, rep.registration, dedup.fingerprint(rep), now_s),
                ).lastrowid
            conn.execute(f"UPDATE vehicle_listings SET vehicle_id=? WHERE id IN ({q})", [existing, *ids])


# ---------------------------------------------------------------------------------------------------
def run_collection(
    conn: sqlite3.Connection,
    s: Settings,
    providers: list[Provider],
    *,
    kind: str,
    report_date: str | None = None,
    now_fn: Callable[[], datetime] = db.utcnow,
    progress: Progress | None = None,
) -> int:
    progress = progress or (lambda _m: None)
    us = user_settings(conn)
    with db.tx(conn):
        sync_sources(conn, providers)
        run_id = conn.execute(
            "INSERT INTO collection_runs(kind, report_date, status, started_at, settings_json) VALUES (?,?,?,?,?)",
            (kind, report_date, "running", db.iso(now_fn()), json.dumps(us)),
        ).lastrowid
    ok = failed = collected = removed = 0
    errors: list[str] = []
    for p in providers:
        started = db.iso(now_fn())
        client = make_client(p, s)
        n = 0
        try:
            progress(f"{p.name}: discovering listings")
            refs = p.discover(client)
            known = {ref.source_listing_id for ref in refs}
            # Listings we published before but the source no longer lists: revalidate (they may be sold).
            for r in conn.execute(
                "SELECT source_listing_id, url FROM vehicle_listings WHERE source_id=? AND status NOT IN ('sold','expired','withdrawn')",
                (p.id,),
            ):
                if r[0] not in known:
                    refs.append(ListingRef(r[0], r[1]))
            refs = refs[: s.max_detail_pages_per_run]
            for i, ref in enumerate(refs, 1):
                if i % 10 == 1:
                    progress(f"{p.name}: checking listing {i}/{len(refs)}")
                try:
                    res = p.fetch(client, ref)
                except RobotsDisallowed as e:
                    res = PageResult(PageOutcome.VERIFICATION_FAILED, f"robots.txt: {e}", None, ref.url)
                with db.tx(conn):
                    prev = apply_result(conn, p, ref, res, now_fn())
                if res.outcome == PageOutcome.ACTIVE:
                    n += 1
                if prev == "active" and res.outcome in (PageOutcome.SOLD, PageOutcome.EXPIRED, PageOutcome.WITHDRAWN):
                    removed += 1
            status, err = "succeeded", None
            ok += 1
        except Exception as e:  # provider-level failure: isolate, record, continue with other providers
            log.warning("provider %s failed: %s", p.id, e)
            status, err = "failed", f"{type(e).__name__}: {e}"[:500]
            failed += 1
            errors.append(f"{p.name}: {err}")
        finally:
            client.close()
        collected += n
        with db.tx(conn):
            conn.execute(
                "INSERT INTO provider_runs(run_id, source_id, status, started_at, finished_at, listings, error) VALUES (?,?,?,?,?,?,?)",
                (run_id, p.id, status, started, db.iso(now_fn()), n, err),
            )
            if status == "succeeded":
                conn.execute(
                    "UPDATE listing_sources SET last_success_at=?, last_listing_count=? WHERE id=?", (db.iso(now_fn()), n, p.id)
                )
            else:
                conn.execute("UPDATE listing_sources SET last_error=?, last_error_at=? WHERE id=?", (err, db.iso(now_fn()), p.id))
    progress("Evaluating and filtering vehicles")
    counts = reevaluate_all(conn, s, providers, now_fn(), run_id)
    confirmed = len(current_cars(conn, s, now_fn(), include_synthetic=any(p.synthetic for p in providers)))
    overall = "failed" if ok == 0 else ("partial" if failed else "succeeded")
    with db.tx(conn):
        conn.execute(
            "UPDATE collection_runs SET status=?, finished_at=?, listings_collected=?, confirmed_matches=?, removed_listings=?, "
            "providers_ok=?, providers_failed=?, error=? WHERE id=?",
            (overall, db.iso(now_fn()), collected, confirmed, removed, ok, failed, "; ".join(errors) or None, run_id),
        )
        db.event(conn, "collection", f"run {run_id} {overall}: {collected} active, {confirmed} confirmed, {counts}")
    progress("Finished")
    return run_id


def revalidate_confirmed(
    conn: sqlite3.Connection, s: Settings, providers: list[Provider], now_fn=db.utcnow, include_synthetic: bool = False
) -> dict:
    """Re-check every currently confirmed listing right before an email is sent."""
    cars = current_cars(conn, s, now_fn(), include_synthetic=include_synthetic, dedupe=False)
    by_src = {p.id: p for p in providers}
    checked = changed = 0
    for src, plist in _group_by(cars, "source_id").items():
        p = by_src.get(src)
        if p is None:
            continue
        client = make_client(p, s)
        try:
            for c in plist:
                try:
                    res = p.fetch(client, ListingRef(c["source_listing_id"], c["url"]))
                except RobotsDisallowed as e:
                    res = PageResult(PageOutcome.VERIFICATION_FAILED, f"robots.txt: {e}", None, c["url"])
                with db.tx(conn):
                    apply_result(conn, p, ListingRef(c["source_listing_id"], c["url"]), res, now_fn())
                checked += 1
                if res.outcome != PageOutcome.ACTIVE:
                    changed += 1
        finally:
            client.close()
    reevaluate_all(conn, s, providers, now_fn(), None)
    return {"checked": checked, "no_longer_active": changed}


def _group_by(rows: list[dict], key: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r[key], []).append(r)
    return out


def current_cars(
    conn: sqlite3.Connection,
    s: Settings,
    now: datetime,
    *,
    include_synthetic: bool = False,
    dedupe: bool = True,
    max_age_minutes: int | None = None,
) -> list[dict]:
    """Confirmed, active, recently verified, de-duplicated vehicles, best first."""
    max_age_h = (max_age_minutes / 60) if max_age_minutes is not None else s.verify_max_age_hours
    rows = conn.execute(
        """SELECT l.*, m.score, m.classification FROM vehicle_listings l JOIN vehicle_matching_results m ON m.listing_id=l.id
           WHERE m.classification='confirmed' AND l.status='active' AND (? OR l.is_synthetic=0)""",
        (int(include_synthetic),),
    ).fetchall()
    out = []
    for r in rows:
        v = db.parse_iso(r["verified_at"])
        if v is None or (now - v).total_seconds() > max_age_h * 3600:
            continue
        out.append(dict(r))
    if dedupe:
        by_vehicle: dict = {}
        for r in out:
            by_vehicle.setdefault(r["vehicle_id"] or f"l{r['id']}", []).append(r)
        picked = []
        for g in by_vehicle.values():
            items = [
                dedup.DedupItem(
                    r["id"],
                    r["source_id"],
                    r["make"],
                    r["model"],
                    r["year"],
                    r["odometer_km"],
                    r["price_nzd"],
                    r["colour"],
                    r["vin"],
                    r["registration"],
                    True,
                    r["verified_at"],
                    r["total_price_nzd"],
                )
                for r in g
            ]
            rep = dedup.representative(items)
            picked.append(next(r for r in g if r["id"] == rep.listing_id))
        out = picked
    out.sort(key=lambda r: (-(r["score"] or 0), r["total_price_nzd"] or 0, r["id"]))
    return out


def car_public(r: dict) -> dict:
    """The six owner-facing fields (+ ids/timestamps for the app). No score, no internals."""
    name = " ".join(x for x in (r.get("make"), r.get("model"), r.get("variant")) if x) or r["title"]
    return {
        "id": r["id"],
        "name": name,
        "year": r["year"],
        "odometer_km": r["odometer_km"],
        "fuel": r["fuel"],
        "price_nzd": r["total_price_nzd"],
        "advertised_price_nzd": r["price_nzd"],
        "url": r["url"],
        "source": r["source_id"],
        "verified_at": r["verified_at"],
    }


__all__ = ["run_collection", "revalidate_confirmed", "current_cars", "car_public", "user_settings", "reevaluate_all", "asdict"]
