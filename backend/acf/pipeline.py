"""Collection pipeline: discover -> fetch/validate -> equipment evidence -> matching -> dedup.

All state is persisted per step so a crash never leaves a listing claimed as verified without evidence.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime

from acf import db, dedup, equipment, knowledge, matching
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
_NZ_NEW = re.compile(r"\bNZ[\s-]*new\b|\bnew\s+zealand\s+new\b", re.I)
_JDM = re.compile(r"\b(japan(ese)?|jap)\s+(import|imported|spec)|\bimported\s+from\s+japan\b|\bex[\s-]*japan\b", re.I)


def detect_market(provider_market: str | None, title: str, description: str) -> str | None:
    """Provider market if fixed (e.g. 2 Cheap Cars = JDM); otherwise only explicit listing wording sets it."""
    if provider_market and provider_market != "unknown":
        return provider_market
    text = f"{title}\n{description}"
    nz, jp = bool(_NZ_NEW.search(text)), bool(_JDM.search(text))
    if nz and not jp:
        return "NZ-new"
    if jp and not nz:
        return "JDM"
    return "unknown"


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
            market=detect_market(getattr(p, "market", None), lst.title, lst.description),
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
    conn: sqlite3.Connection,
    lid: int,
    s: Settings,
    us: dict,
    now: datetime,
    run_id: int | None,
    market: str,
    tasks: dict | None = None,
) -> str:
    r = conn.execute("SELECT * FROM vehicle_listings WHERE id=?", (lid,)).fetchone()
    market = r["market"] or market
    evs, vm, facts = equipment.evaluate_full(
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
            "INSERT INTO vehicle_specifications(listing_id, feature, status, source, evidence, confidence, verified_at, state, variant_id)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (lid, ev.feature, ev.status, ev.source, ev.evidence[:700], ev.confidence, now_s, ev.state, ev.variant_id),
        )
    conn.execute(
        "INSERT INTO listing_variant_matches(listing_id, variant_ids, confidence, method, matched_at) VALUES (?,?,?,?,?) "
        "ON CONFLICT(listing_id) DO UPDATE SET variant_ids=excluded.variant_ids, confidence=excluded.confidence, "
        "method=excluded.method, matched_at=excluded.matched_at",
        (lid, json.dumps([v["id"] for v in vm.variants]), vm.confidence, vm.method, now_s),
    )
    conn.execute("UPDATE vehicle_listings SET identification_confidence=? WHERE id=?", (vm.confidence, lid))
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
        reliability=(knowledge.characteristics(vm).get(("reliability", "assessment")) or {}).get("value"),
        colour=r["colour"],
    )
    # Title + grade only: dealer descriptions carry boilerplate such as "service across hybrid, PHEV, SUV ... vehicles".
    text = " ".join(x for x in (r["title"], r["variant"]) if x)
    mi.powertrain, mi.powertrain_note, _src = knowledge.classify_powertrain(r["make"], r["model"], r["year"], text, r["fuel"])
    mi.dims = knowledge.dimensions(r["make"], r["model"], r["year"], r["variant"])
    mi.size, mi.size_note = knowledge.size_vs_reference(mi.dims)
    mi.reference = knowledge.reference_vehicle()
    mi.characteristics = knowledge.characteristics(vm)
    res = matching.evaluate(mi)
    conn.execute(
        """INSERT INTO vehicle_matching_results(listing_id, run_id, classification, reasons_json, score, evaluated_at,
           uncertainties_json, completeness, score_json, powertrain, size_check)
           VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(listing_id) DO UPDATE SET run_id=excluded.run_id,
           classification=excluded.classification, reasons_json=excluded.reasons_json, score=excluded.score,
           evaluated_at=excluded.evaluated_at, uncertainties_json=excluded.uncertainties_json,
           completeness=excluded.completeness, score_json=excluded.score_json, powertrain=excluded.powertrain,
           size_check=excluded.size_check""",
        (
            lid,
            run_id,
            res.classification,
            json.dumps(res.reasons),
            res.score,
            now_s,
            json.dumps(res.uncertainties),
            res.completeness,
            json.dumps(res.score_parts),
            mi.powertrain,
            json.dumps({"result": mi.size, "note": mi.size_note}),
        ),
    )
    # Advertised price + ORC when ORC is known: stored for display only (eligibility uses the advertised price).
    shown = matching.total_price(r["price_nzd"], r["orc_nzd"], mi.orc_included, 0)
    conn.execute("UPDATE vehicle_listings SET total_price_nzd=? WHERE id=?", (shown, lid))
    if tasks is not None and res.classification == "potential" and r["make"] and r["model"]:
        _collect_research_tasks(tasks, r, market, evs, vm, facts, len(res.uncertainties))
    return res.classification


def _collect_research_tasks(tasks: dict, r, market: str, evs: dict, vm, facts: dict, n_unc: int) -> None:
    """Every unresolved mandatory feature of a potential match becomes (or refreshes) a research task."""
    for f in equipment.MANDATORY:
        ev = evs[f]
        if ev.status == "confirmed" and ev.confidence == "high":
            continue
        if not any(v.get("equipment") for v in vm.variants):  # dimension-only entries are not equipment knowledge
            reason = "no_variant_knowledge"
        elif f in facts and facts[f].state == "OPTIONAL":
            reason = "optional_needs_listing_evidence"
        elif f in facts and facts[f].state == "UNKNOWN" and "conflicting" in facts[f].evidence:
            reason = "conflict"
        else:
            reason = "feature_unknown"
        key = knowledge.task_key(r["make"], r["model"], r["year"], r["variant"], market, f)
        t = tasks.setdefault(
            key,
            {
                "make": r["make"],
                "model": r["model"],
                "year": r["year"],
                "grade": r["variant"],
                "market": market,
                "feature": f,
                "reason": reason,
                "priority": 0,
                "listings": 0,
            },
        )
        t["listings"] += 1
        # one missing item away from confirmed = highest value; more listings = higher value
        t["priority"] = t["listings"] * 10 + (40 if n_unc == 1 else 20 if n_unc == 2 else 0)


def reevaluate_all(conn: sqlite3.Connection, s: Settings, providers: list[Provider], now: datetime, run_id: int | None) -> dict:
    """Re-apply knowledge + matching (e.g. after a budget or knowledge change) to every listing still advertised."""
    us = user_settings(conn)
    knowledge.sync_to_db(conn)
    markets = {p.id: getattr(p, "market", "unknown") for p in providers}
    counts = {"confirmed": 0, "potential": 0, "unverified": 0, "availability_unknown": 0, "rejected": 0}
    tasks: dict = {}
    rows = conn.execute(
        "SELECT id, source_id FROM vehicle_listings WHERE status NOT IN ('sold','expired','withdrawn')"
    ).fetchall()
    for lid, src in rows:
        with db.tx(conn):
            counts[evaluate_listing(conn, lid, s, us, now, run_id, markets.get(src, "unknown"), tasks)] += 1
    with db.tx(conn):
        conn.execute(
            "UPDATE vehicle_matching_results SET classification='rejected', reasons_json=? WHERE listing_id IN "
            "(SELECT id FROM vehicle_listings WHERE status IN ('sold','expired','withdrawn'))",
            (json.dumps(["listing no longer advertised"]),),
        )
    knowledge.upsert_research_tasks(conn, tasks)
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
    lists = current_lists(conn, s, now_fn(), include_synthetic=any(p.synthetic for p in providers))
    confirmed, potential = len(lists["confirmed"]), len(lists["potential"])
    overall = "failed" if ok == 0 else ("partial" if failed else "succeeded")
    with db.tx(conn):
        conn.execute(
            "UPDATE collection_runs SET status=?, finished_at=?, listings_collected=?, confirmed_matches=?, potential_matches=?, removed_listings=?, "
            "providers_ok=?, providers_failed=?, error=? WHERE id=?",
            (overall, db.iso(now_fn()), collected, confirmed, potential, removed, ok, failed, "; ".join(errors) or None, run_id),
        )
        db.event(
            conn,
            "collection",
            f"run {run_id} {overall}: {collected} active, {confirmed} confirmed, {potential} potential, {counts}",
        )
    progress("Finished")
    return run_id


def revalidate_confirmed(
    conn: sqlite3.Connection, s: Settings, providers: list[Provider], now_fn=db.utcnow, include_synthetic: bool = False
) -> dict:
    """Re-check every listing that could be emailed (confirmed and potential) right before an email is sent."""
    cars = current_cars(conn, s, now_fn(), include_synthetic=include_synthetic, dedupe=False, classes=SHOWN_CLASSES)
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


QUICK_MAX_ROUNDS = 5


def last_full_search(conn: sqlite3.Connection) -> str | None:
    """Finish time of the last full search (daily or forced), i.e. not a quick check."""
    r = conn.execute(
        "SELECT finished_at FROM collection_runs WHERE status IN ('succeeded','partial') AND kind!='quick' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return r[0] if r else None


def quick_check(
    conn: sqlite3.Connection,
    s: Settings,
    providers: list[Provider],
    *,
    now_fn: Callable[[], datetime] = db.utcnow,
    progress: Progress | None = None,
) -> int:
    """Refresh Now (owner choice A, 2026-12-01): re-check only the cars the app shows (all confirmed + the closest
    potential matches), so it takes about a minute instead of a full search of every listing. If a shown car is gone
    or changed, the next car moving up is checked too (a few rounds). The full search stays the daily job.
    Records a collection_runs row with kind='quick'."""
    progress = progress or (lambda _m: None)
    synthetic = any(p.synthetic for p in providers)
    with db.tx(conn):
        sync_sources(conn, providers)
        run_id = conn.execute(
            "INSERT INTO collection_runs(kind, status, started_at, settings_json) VALUES ('quick','running',?,?)",
            (db.iso(now_fn()), json.dumps(user_settings(conn))),
        ).lastrowid
    by_src = {p.id: p for p in providers}
    checked: set[int] = set()
    active = removed = 0
    errors: list[str] = []
    for _round in range(QUICK_MAX_ROUNDS):
        lists = current_lists(conn, s, now_fn(), include_synthetic=synthetic)
        shown = lists["confirmed"][: s.confirmed_shown] + lists["potential"][: s.potential_shown]
        todo = [c for c in shown if c["id"] not in checked]
        if not todo:
            break
        for src, plist in _group_by(todo, "source_id").items():
            p = by_src.get(src)
            if p is None:
                checked.update(c["id"] for c in plist)
                continue
            client = make_client(p, s)
            try:
                for c in plist:
                    progress(f"Checking shown car {len(checked) + 1}: {c['title']}"[:200])
                    ref = ListingRef(c["source_listing_id"], c["url"])
                    try:
                        res = p.fetch(client, ref)
                    except RobotsDisallowed as e:
                        res = PageResult(PageOutcome.VERIFICATION_FAILED, f"robots.txt: {e}", None, c["url"])
                    except Exception as e:  # network/provider error: record, keep checking the others
                        errors.append(f"{p.name}: {type(e).__name__}: {e}"[:300])
                        checked.add(c["id"])
                        continue
                    with db.tx(conn):
                        prev = apply_result(conn, p, ref, res, now_fn())
                    checked.add(c["id"])
                    if res.outcome == PageOutcome.ACTIVE:
                        active += 1
                    elif prev == "active" and res.outcome in (PageOutcome.SOLD, PageOutcome.EXPIRED, PageOutcome.WITHDRAWN):
                        removed += 1
            finally:
                client.close()
        reevaluate_all(conn, s, providers, now_fn(), run_id)
    lists = current_lists(conn, s, now_fn(), include_synthetic=synthetic)
    status = "partial" if errors else "succeeded"
    with db.tx(conn):
        conn.execute(
            "UPDATE collection_runs SET status=?, finished_at=?, listings_collected=?, confirmed_matches=?, potential_matches=?, "
            "removed_listings=?, providers_ok=?, providers_failed=?, error=? WHERE id=?",
            (
                status,
                db.iso(now_fn()),
                active,
                len(lists["confirmed"]),
                len(lists["potential"]),
                removed,
                len(providers),
                0,
                "; ".join(errors) or None,
                run_id,
            ),
        )
        db.event(conn, "collection", f"quick check {run_id} {status}: {len(checked)} shown cars re-checked, {removed} gone")
    progress("Finished")
    return run_id


def _group_by(rows: list[dict], key: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r[key], []).append(r)
    return out


SHOWN_CLASSES = ("confirmed", "potential")


def current_lists(
    conn: sqlite3.Connection,
    s: Settings,
    now: datetime,
    *,
    include_synthetic: bool = False,
    dedupe: bool = True,
    max_age_minutes: int | None = None,
) -> dict[str, list[dict]]:
    """Verified-active, recently verified, de-duplicated vehicles split into confirmed and potential, best first.
    A vehicle is listed once (dedup runs across both classes before splitting)."""
    max_age_h = (max_age_minutes / 60) if max_age_minutes is not None else s.verify_max_age_hours
    rows = conn.execute(
        """SELECT l.*, m.score, m.classification, m.uncertainties_json, m.completeness, m.score_json, m.powertrain
           FROM vehicle_listings l
           JOIN vehicle_matching_results m ON m.listing_id=l.id
           WHERE m.classification IN ('confirmed','potential') AND l.status='active' AND (? OR l.is_synthetic=0)""",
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
            conf = [r for r in g if r["classification"] == "confirmed"] or g  # prefer a confirmed listing of the vehicle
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
                for r in conf
            ]
            rep = dedup.representative(items)
            picked.append(next(r for r in conf if r["id"] == rep.listing_id))
        out = picked
    # Stable ranking (docs/MATCHING.md): confirmed by suitability, then evidence completeness, then price, then id;
    # potential by the number of unverified mandatory items first, then the same keys.
    confirmed = sorted(
        (r for r in out if r["classification"] == "confirmed"),
        key=lambda r: (-(r["score"] or 0), -(r["completeness"] or 0), r["price_nzd"] or 0, r["id"]),
    )
    potential = sorted(
        (r for r in out if r["classification"] == "potential"),
        key=lambda r: (
            len(json.loads(r["uncertainties_json"] or "[]")),
            -(r["score"] or 0),
            -(r["completeness"] or 0),
            r["price_nzd"] or 0,
            r["id"],
        ),
    )
    return {"confirmed": confirmed, "potential": potential}


def current_cars(
    conn: sqlite3.Connection,
    s: Settings,
    now: datetime,
    *,
    include_synthetic: bool = False,
    dedupe: bool = True,
    max_age_minutes: int | None = None,
    classes: tuple[str, ...] = ("confirmed",),
) -> list[dict]:
    lists = current_lists(conn, s, now, include_synthetic=include_synthetic, dedupe=dedupe, max_age_minutes=max_age_minutes)
    return [r for c in classes for r in lists[c]]


def car_public(r: dict) -> dict:
    """The six owner-facing fields (+ ids, timestamps, classification and uncertainty list for the app). No score."""
    name = " ".join(x for x in (r.get("make"), r.get("model"), r.get("variant")) if x) or r["title"]
    orc_known = r.get("orc_included") is not None or r.get("orc_nzd") is not None
    return {
        "id": r["id"],
        "name": name,
        "year": r["year"],
        "odometer_km": r["odometer_km"],
        "fuel": r["fuel"],
        # Upgrade 2026-12-01: the advertised price is what counts (ORC never added or subtracted for eligibility)
        "price_nzd": r["price_nzd"],
        "price_includes_orc": bool(r.get("orc_included")),
        "orc_nzd": r.get("orc_nzd") if orc_known and not r.get("orc_included") else None,
        "orc_known": orc_known,
        "advertised_price_nzd": r["price_nzd"],
        "score": r.get("score"),
        "evidence_completeness": r.get("completeness"),
        "powertrain": r.get("powertrain"),
        "url": r["url"],
        "source": r["source_id"],
        "verified_at": r["verified_at"],
        "classification": r.get("classification", "confirmed"),
        "uncertainties": json.loads(r.get("uncertainties_json") or "[]"),
    }


__all__ = [
    "run_collection",
    "revalidate_confirmed",
    "current_cars",
    "current_lists",
    "car_public",
    "user_settings",
    "reevaluate_all",
    "asdict",
]
