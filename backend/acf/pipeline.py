"""Collection pipeline: discover -> fetch/validate -> equipment evidence -> matching -> dedup.

All state is persisted per step so a crash never leaves a listing claimed as verified without evidence.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timedelta
from importlib import resources
from urllib.parse import urlsplit

from acf import db, dedup, equipment, exclusions, filters, knowledge, learning, matching
from acf import regions as regions_mod
from acf.config import Settings
from acf.http import PoliteClient, RobotsDisallowed
from acf.providers.base import ListingRef, PageOutcome, PageResult, Provider
from acf.providers.registry import UNAVAILABLE

log = logging.getLogger("acf.pipeline")
Progress = Callable[[str], None]
CONFIRMED_STATES = {PageOutcome.ACTIVE, PageOutcome.SOLD, PageOutcome.EXPIRED, PageOutcome.WITHDRAWN}


def user_settings(conn: sqlite3.Connection) -> dict:
    r = conn.execute(
        "SELECT max_price_nzd, delivery_time, auto_enabled, updated_at, filters_json FROM user_settings WHERE id=1"
    ).fetchone()
    return {"max_price_nzd": r[0], "delivery_time": r[1], "auto_enabled": bool(r[2]), "updated_at": r[3], "filters_json": r[4]}


def selected_regions(conn: sqlite3.Connection) -> set[str]:
    """The canonical regions ticked in the Cars-tab filter (owner 2026-12-29: default Auckland)."""
    us = user_settings(conn)
    chosen = filters.load(us.get("filters_json"), 2016).get("regions") or regions_mod.DEFAULT
    return {regions_mod.canonical(x) for x in chosen} - {None}


def in_selected_regions(rows: list, allowed: set[str]) -> list:
    """Only the cars whose yard region is ticked are shown or e-mailed; every region is still stored and assessed."""
    return [r for r in rows if regions_mod.canonical(r["region"]) in allowed]


def effective_max_price(us: dict, min_year: int = 2016) -> int:
    """The Cars-tab filter's price "To" (owner 2026-12-08, default 35,000). The Settings price is no longer shown; it is
    used only for a filter saved by v3.7.0 with an empty "To"."""
    to = filters.load(us.get("filters_json"), min_year).get("price_to")
    return to if isinstance(to, int) and not isinstance(to, bool) else us["max_price_nzd"]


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


def set_owner_price(
    conn: sqlite3.Connection, s: Settings, lid: int, price: int | None, dev: int | None, now: datetime
) -> dict | None:
    """Store (or clear, price=None) the owner's price for a Trade Me alert listing whose alert had no price, then
    re-evaluate that listing. Returns the listing row, or None when it is not eligible for an owner price."""
    r = conn.execute("SELECT id, source_id, price_source, market FROM vehicle_listings WHERE id=?", (lid,)).fetchone()
    if not r or r["source_id"] not in OWNER_PRICE_SOURCES or r["price_source"] == "source":
        return None  # dealer prices and prices present in the alert are never overridden
    with db.tx(conn):
        if price is None:
            conn.execute("DELETE FROM owner_prices WHERE listing_id=?", (lid,))
            conn.execute("UPDATE vehicle_listings SET price_nzd=NULL, total_price_nzd=NULL, price_source=NULL WHERE id=?", (lid,))
        else:
            conn.execute(
                "INSERT INTO owner_prices(listing_id, price_nzd, entered_at, device_id) VALUES (?,?,?,?) "
                "ON CONFLICT(listing_id) DO UPDATE SET price_nzd=excluded.price_nzd, entered_at=excluded.entered_at, device_id=excluded.device_id",
                (lid, price, db.iso(now), dev),
            )
            conn.execute("UPDATE vehicle_listings SET price_nzd=?, price_source='owner' WHERE id=?", (price, lid))
        db.event(conn, "owner_price", f"listing {lid}: owner price {price} (device {dev})")
        evaluate_listing(conn, lid, s, user_settings(conn), now, None, r["market"] or "unknown")
    assign_vehicles(conn)
    return dict(conn.execute("SELECT * FROM vehicle_listings WHERE id=?", (lid,)).fetchone())


def missing_prices(conn: sqlite3.Connection, include_synthetic: bool) -> list[dict]:
    """Trade Me alert listings still advertised whose alert had no price (or whose price the owner typed in)."""
    rows = conn.execute(
        "SELECT l.*, o.entered_at AS owner_price_at FROM vehicle_listings l LEFT JOIN owner_prices o ON o.listing_id=l.id "
        "WHERE l.source_id IN ({}) AND (l.price_source IS NULL OR l.price_source='owner') "
        "AND l.status NOT IN ('sold','expired','withdrawn') AND (? OR l.is_synthetic=0) "
        "ORDER BY l.verified_at DESC, l.id".format(",".join("?" * len(OWNER_PRICE_SOURCES))),
        (*sorted(OWNER_PRICE_SOURCES), int(include_synthetic)),
    ).fetchall()
    rows = exclusions.keep(conn, rows)
    from acf import shortlist  # local import: shortlist imports this module

    since = last_full_search_started(conn)
    picked = shortlist.ids(conn)
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "year": r["year"],
            "odometer_km": r["odometer_km"],
            "fuel": r["fuel"],
            "body": r["body"],
            "location": r["location"],
            "url": r["url"],
            "alert_at": r["verified_at"],
            "owner_price_nzd": r["price_nzd"] if r["price_source"] == "owner" else None,
            "owner_price_at": r["owner_price_at"],
            # same marks as the Cars tab (owner 2026-12-09): new in the latest daily search, ticked into the Shortlist
            "is_new": bool(since and r["first_seen_at"] and r["first_seen_at"] >= since),
            "shortlisted": r["id"] in picked,
        }
        for r in rows
    ]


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
                if k == "price_nzd" and new is None:
                    continue
                if old is not None and new is not None and old != new:
                    changes[k] = [old, new]
        price, price_source = lst.price_nzd, ("source" if lst.price_nzd is not None else None)
        if row and p.id in OWNER_PRICE_SOURCES:
            op = conn.execute("SELECT price_nzd FROM owner_prices WHERE listing_id=?", (row["id"],)).fetchone()
            if op and price is None:
                price, price_source = op[0], "owner"  # the alert still has no price: keep the owner's
            elif op:
                conn.execute("DELETE FROM owner_prices WHERE listing_id=?", (row["id"],))  # the alert's price wins
                db.event(conn, "owner_price", f"listing {row['id']}: alert price {price} replaces owner price {op[0]}")
        total = matching.total_price(price, lst.orc_nzd, lst.orc_included, 0)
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
            engine_cc=lst.engine_cc or filters.engine_cc(lst.title, lst.variant),
            nz_owners=lst.nz_owners,
            price_nzd=price,
            price_source=price_source,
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
        if (
            row is None
            and conn.execute(
                "SELECT 1 FROM expired_listings WHERE source_id=? AND source_listing_id=?", (p.id, ref.source_listing_id)
            ).fetchone()
        ):
            return None  # deleted by the listing limit (owner 2026-12-11): never stored again as a "new" car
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
    if verified and lst is not None and lst.observed_at is not None:
        verified = db.iso(lst.observed_at)  # e-mail alert: availability evidence is the e-mail's own time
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


UNVERIFIABLE_SOURCES = {"trademe_email", "autotrader_email"}
OWNER_PRICE_SOURCES = {"trademe_email"}  # alerts may omit the price; the owner can type it in


def evaluate_listing(
    conn: sqlite3.Connection,
    lid: int,
    s: Settings,
    us: dict,
    now: datetime,
    run_id: int | None,
    market: str,
    tasks: dict | None = None,
    *,
    stored_evidence: bool = False,
) -> str:
    """stored_evidence=True (Refresh Now / filter Update): re-use the equipment evidence already stored for this
    listing instead of re-reading its whole advert text. The evidence depends only on the advert and the knowledge
    data, never on the owner's filter, and is rebuilt by every collection (full evaluation)."""
    r = conn.execute("SELECT * FROM vehicle_listings WHERE id=?", (lid,)).fetchone()
    market = r["market"] or market
    now_s = db.iso(now)
    evs = None
    if stored_evidence:
        rows = conn.execute(
            "SELECT feature, status, source, evidence, confidence, state, variant_id FROM vehicle_specifications WHERE listing_id=?",
            (lid,),
        ).fetchall()
        got = {x["feature"]: equipment.Evidence(*tuple(x)) for x in rows}
        if all(f in got for f in equipment.MANDATORY + equipment.OPTIONAL):
            evs = got
            vm = knowledge.match(r["make"], r["model"], r["year"], r["variant"], market)
            facts = {}
    if evs is None:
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
    # Title + grade only: dealer descriptions carry boilerplate such as "service across hybrid, PHEV, SUV ... vehicles".
    text = " ".join(x for x in (r["title"], r["variant"]) if x)
    pt = knowledge.classify_powertrain(r["make"], r["model"], r["year"], text, r["fuel"])
    # what the listing does not state is taken from sourced model-code facts (knowledge "specs"), never guessed
    spec = knowledge.specs(r["make"], r["model"], r["year"], r["variant"], pt[0])
    engine_cc = r["engine_cc"] or filters.engine_cc(r["title"], r["variant"])
    seat_n = filters.seats(r["body"], r["title"], r["variant"])
    learned = learning.lookup(conn, r["make"], r["model"], r["year"], pt[0]) if engine_cc is None or seat_n is None else {}
    if engine_cc is None:
        engine_cc = spec["engine_cc"][0] if "engine_cc" in spec else learned.get("engine_cc")
    if seat_n is None:
        seat_n = spec["seats"][0] if "seats" in spec else learned.get("seats")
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
        max_price_nzd=effective_max_price(us, s.min_year),
        min_year=s.min_year,
        preferred_max_km=s.preferred_max_km,
        evidence=evs,
        reliability=(knowledge.characteristics(vm).get(("reliability", "assessment")) or {}).get("value"),
        colour=r["colour"],
        seats=seat_n,
        origin=filters.origin(r["make"]),
        engine_cc=engine_cc,
        filters=filters.load(us.get("filters_json"), s.min_year),
    )
    mi.powertrain, mi.powertrain_note, _src = pt
    mi.dims = knowledge.dimensions(r["make"], r["model"], r["year"], r["variant"])
    mi.size, mi.size_note = knowledge.size_vs_reference(mi.dims)
    mi.reference = knowledge.reference_vehicle()
    mi.characteristics = knowledge.characteristics(vm)
    if r["source_id"] in UNVERIFIABLE_SOURCES:
        who = "AutoTrader" if r["source_id"] == "autotrader_email" else "Trade Me"
        mi.availability_note = f"{who}: availability not re-checked (seen in an alert e-mail; open the link to confirm)"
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
    if (
        tasks is not None
        and facts is not None
        and not stored_evidence
        and res.classification == "potential"
        and r["make"]
        and r["model"]
    ):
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


def apply_new_knowledge(conn: sqlite3.Connection, s: Settings, providers: list[Provider], now: datetime) -> bool:
    """Owner 2026-12-07: once the knowledge database (or the matching code) changes, re-score every car with the full
    evaluation right away, so cars whose open items are now evidenced move to Confirmed without waiting for the next
    daily search (Refresh Now re-uses stored evidence). Runs once per knowledge/code version (worker start-up)."""
    import hashlib

    from . import __version__

    raw = resources.files("acf.data").joinpath("vehicle_knowledge.json").read_bytes()
    mark = f"{__version__}:{hashlib.sha256(raw).hexdigest()[:16]}"
    if db.kv_get(conn, "knowledge_applied") == mark:
        return False
    learning.learn(conn, db.iso(now))  # learned model facts are available at once, not only after the next search
    reevaluate_all(conn, s, providers, now, None)
    with db.tx(conn):
        db.kv_set(conn, "knowledge_applied", mark)
    return True


def reevaluate_all(
    conn: sqlite3.Connection,
    s: Settings,
    providers: list[Provider],
    now: datetime,
    run_id: int | None,
    *,
    fast: bool = False,
) -> dict:
    """Re-apply knowledge + matching (e.g. after a budget or knowledge change) to every listing still advertised.
    fast=True (Refresh Now, filter Update): re-use the stored equipment evidence and commit in batches, so it takes
    about a second even on the 1-OCPU VM; collections run the full evaluation."""
    us = user_settings(conn)
    if not fast:
        knowledge.sync_to_db(conn)
    markets = {p.id: getattr(p, "market", "unknown") for p in providers}
    counts = {"confirmed": 0, "potential": 0, "unverified": 0, "availability_unknown": 0, "rejected": 0}
    tasks: dict = {}
    rows = conn.execute(
        "SELECT id, source_id FROM vehicle_listings WHERE status NOT IN ('sold','expired','withdrawn')"
    ).fetchall()
    batch = 500 if fast else 1  # one commit per batch: each commit is a disk sync on the VM
    for i in range(0, len(rows), batch):
        with db.tx(conn):
            for lid, src in rows[i : i + batch]:
                cls = evaluate_listing(
                    conn, lid, s, us, now, run_id, markets.get(src, "unknown"), None if fast else tasks, stored_evidence=fast
                )
                counts[cls] += 1
    with db.tx(conn):
        conn.execute(
            "UPDATE vehicle_matching_results SET classification='rejected', reasons_json=? WHERE listing_id IN "
            "(SELECT id FROM vehicle_listings WHERE status IN ('sold','expired','withdrawn'))",
            (json.dumps(["listing no longer advertised"]),),
        )
    if not fast:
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
# ---- tracked listings (Refresh Now scope; scheduled incremental skip) -------------------------------
STABLE_FAIL = "stable_fail"


# Rejection reasons that can change on a re-check (price drops, facts that were simply unknown): such listings stay
# tracked. Every other rejection reason is a stable fact under the current owner filter.
_VOLATILE_REJECTIONS = (
    "price ",
    "location unknown",
    "body type unknown",
    "manufacturing year unknown",
    "availability",
    "listing not verified",
)


def auto_candidate(r, s: Settings) -> bool:
    """True while the listing can still appear in the automatic lists under the CURRENT owner filter: not yet
    evaluated, not rejected, or rejected only for reasons a re-check can change (price, unknown basics).
    Uses the stored evaluation, so it always follows the filter the owner selected."""
    keys = r.keys()
    cls = r["classification"] if "classification" in keys else None
    if cls is None or cls != "rejected":
        return True
    reasons = json.loads(r["reasons_json"] or "[]") if "reasons_json" in keys else []
    return all(x.startswith(_VOLATILE_REJECTIONS) for x in reasons)


def tracked_listings(conn: sqlite3.Connection, s: Settings, providers: list[Provider], extra=None) -> list[dict]:
    """Listings still followed at the start of a job: not sold/expired/withdrawn, from an enabled source, and still
    able to appear in a list (automatic candidate, or matching an enabled My Car Search on stable fields)."""
    ids = {p.id for p in providers}
    rows = conn.execute(
        """SELECT l.*, m.reasons_json, m.classification FROM vehicle_listings l
           LEFT JOIN vehicle_matching_results m ON m.listing_id=l.id WHERE l.status NOT IN ('sold','expired','withdrawn')"""
    ).fetchall()
    out = []
    for r in rows:
        if r["source_id"] not in ids:
            continue
        if auto_candidate(r, s) or (extra is not None and extra(r)):
            out.append(dict(r))
    return out


def stale_tracked(conn: sqlite3.Connection, s: Settings, providers: list[Provider], extra, now: datetime) -> set[tuple[str, str]]:
    """Idle-time catch-up (owner 2026-12-22): tracked listings of re-checkable sources whose last check is older than
    ACF_CATCHUP_AGE_H (or never), oldest first, at most ACF_CATCHUP_BATCH in total and ACF_CATCHUP_PER_SOURCE per
    source. Cars that newly match after a filter change are among them, so they show up within minutes."""
    ok = {p.id for p in providers if p.verifiable}
    cutoff = db.iso(now - timedelta(hours=s.catchup_age_h))
    rows = [r for r in tracked_listings(conn, s, providers, extra) if r["source_id"] in ok and (r["verified_at"] or "") < cutoff]
    rows.sort(key=lambda r: r["verified_at"] or "")
    out: set[tuple[str, str]] = set()
    per: dict[str, int] = {}
    for r in rows:
        if len(out) >= s.catchup_batch:
            break
        if per.get(r["source_id"], 0) >= s.catchup_per_source:
            continue
        per[r["source_id"]] = per.get(r["source_id"], 0) + 1
        out.add((r["source_id"], r["source_listing_id"]))
    return out


def _snapshot(conn, source_id: str, sid: str) -> tuple | None:
    r = conn.execute(
        "SELECT status, price_nzd, odometer_km, colour, title FROM vehicle_listings WHERE source_id=? AND source_listing_id=?",
        (source_id, sid),
    ).fetchone()
    return tuple(r) if r else None


def _check_refs(s: Settings, p: Provider, refs: list[ListingRef], now_fn, prog, conn) -> dict:
    """Fetch and apply each ref (in the calling thread, own client and own DB connection)."""
    st = {"active": 0, "removed": 0, "changed": 0, "errors": 0, "new": 0}
    client = make_client(p, s)
    try:
        for ref in refs:
            before = _snapshot(conn, p.id, ref.source_listing_id)
            try:
                res = p.fetch(client, ref)
            except RobotsDisallowed as e:
                res = PageResult(PageOutcome.VERIFICATION_FAILED, f"robots.txt: {e}", None, ref.url)
            except Exception as e:  # network/provider error on one item: record, never treated as sold
                res = PageResult(PageOutcome.TEMPORARILY_UNAVAILABLE, f"{type(e).__name__}: {e}"[:200], None, ref.url)
            with db.tx(conn):
                prev = apply_result(conn, p, ref, res, now_fn())
            after = _snapshot(conn, p.id, ref.source_listing_id)
            if res.outcome == PageOutcome.ACTIVE:
                st["active"] += 1
            if res.outcome in (PageOutcome.TEMPORARILY_UNAVAILABLE, PageOutcome.VERIFICATION_FAILED):
                st["errors"] += 1
                prog.source(p.id, errors="+1")
            if prev == "active" and res.outcome in (PageOutcome.SOLD, PageOutcome.EXPIRED, PageOutcome.WITHDRAWN):
                st["removed"] += 1
                prog.source(p.id, expired="+1")
            if before is None and after is not None:
                st["new"] += 1
                prog.source(p.id, new="+1")
            elif before is not None and after is not None and before[:4] != after[:4]:
                st["changed"] += 1
                prog.source(p.id, changed="+1")
            prog.source(p.id, done="+1")
    finally:
        client.close()
    return st


def _mark_provider_unavailable(conn, p: Provider, reason: str, now_fn) -> None:
    """Mark existing listings as inconclusive when the source's discovery step fails.

    Without this, a discovery outage leaves old rows marked ACTIVE until their verification age expires,
    at which point they silently disappear from the app even though no listing page was checked.
    """
    rows = conn.execute(
        "SELECT source_listing_id, url FROM vehicle_listings WHERE source_id=? AND status NOT IN ('sold','expired','withdrawn')",
        (p.id,),
    ).fetchall()
    for row in rows:
        ref = ListingRef(row["source_listing_id"], row["url"])
        result = PageResult(
            PageOutcome.TEMPORARILY_UNAVAILABLE,
            f"source discovery failed: {reason}"[:500],
            None,
            row["url"],
        )
        with db.tx(conn):
            apply_result(conn, p, ref, result, now_fn())


def _run_sources(conn, s: Settings, providers: list[Provider], run_id: int, now_fn, prog, plan) -> tuple[list, list]:
    """Run plan(p, conn_p) -> refs for each provider in parallel (bounded), each on its own DB connection."""
    from concurrent.futures import ThreadPoolExecutor

    results, errors = [], []

    def one(p: Provider):
        started = db.iso(now_fn())
        c = db.connect(s.db_path, cross_thread=True)
        try:
            prog.source(p.id, status="planning")
            refs = plan(p, c)
            prog.source(p.id, status="running", total=len(refs))
            st = _check_refs(s, p, refs, now_fn, prog, c)
            prog.source(p.id, status="done")
            return p, "succeeded", None, st, started
        except Exception as e:  # provider-level failure: isolate, record, continue with the others
            log.warning("provider %s failed: %s", p.id, e)
            err = f"{type(e).__name__}: {e}"[:500]
            _mark_provider_unavailable(c, p, err, now_fn)
            prog.source(p.id, status="failed", error=err)
            return p, "failed", err, {"active": 0, "removed": 0, "changed": 0, "errors": 1, "new": 0}, started
        finally:
            c.close()

    workers = max(1, min(s.max_parallel_sources, len(providers)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for p, status, err, st, started in ex.map(one, providers):
            results.append((p, status, err, st))
            if err:
                errors.append(f"{p.name}: {err}")
            with db.tx(conn):
                conn.execute(
                    "INSERT INTO provider_runs(run_id, source_id, status, started_at, finished_at, listings, error) VALUES (?,?,?,?,?,?,?)",
                    (run_id, p.id, status, started, db.iso(now_fn()), st["active"], err),
                )
    return results, errors


def _finish_run(conn, s, providers, run_id, now_fn, prog, results, errors, t0, kind_label) -> None:
    prog.phase("evaluating")
    # learn model facts (engine size, seats) from all collected adverts first, so they apply in this same run
    try:
        log.info("learned specs: %s", learning.learn(conn, db.iso(now_fn())))
    except Exception:  # noqa: BLE001 - learning is an aid; a failure never blocks the collection
        log.exception("learning model facts failed")
    counts = reevaluate_all(conn, s, providers, now_fn(), run_id)
    lists = current_lists(conn, s, now_fn(), include_synthetic=any(p.synthetic for p in providers))
    ok = sum(1 for _p, st, _e, _x in results if st == "succeeded")
    failed = len(results) - ok
    overall = "failed" if ok == 0 else ("partial" if failed else "succeeded")
    tot = {k: sum(x[3][k] for x in results) for k in ("active", "removed", "changed", "errors", "new")}
    checked = sum(prog.data["sources"][p.id]["done"] for p, *_ in results)
    prog.phase("finished")
    with db.tx(conn):
        conn.execute(
            "UPDATE collection_runs SET status=?, finished_at=?, listings_collected=?, confirmed_matches=?, potential_matches=?, "
            "removed_listings=?, providers_ok=?, providers_failed=?, error=?, checked=?, changed=?, errors=?, duration_s=?, "
            "sources_json=? WHERE id=?",
            (
                overall,
                db.iso(now_fn()),
                tot["active"],
                len(lists["confirmed"]),
                len(lists["potential"]),
                tot["removed"],
                ok,
                failed,
                "; ".join(errors) or None,
                checked,
                tot["changed"] + tot["new"],
                tot["errors"],
                round(time.monotonic() - t0, 1),
                json.dumps(prog.snapshot()["sources"]),
                run_id,
            ),
        )
        db.event(conn, "collection", f"{kind_label} {run_id} {overall}: {checked} checked, {tot}, {counts}")
    _mailbox_housekeeping(conn, providers, results, now_fn)


def _mailbox_housekeeping(conn, providers, results, now_fn) -> None:
    """After the run is committed: record Trade Me alert messages and archive/trash them (only messages whose
    listings are durably stored). Never fails the run; the audit is kept for the diagnostics."""
    ok_ids = {p.id for p, st, *_ in results if st == "succeeded"}
    for p in providers:
        if not hasattr(p, "record_and_cleanup") or p.id not in ok_ids:
            continue
        try:
            audit = p.record_and_cleanup(conn, now_fn())
        except Exception as e:  # noqa: BLE001
            audit = {"error": type(e).__name__}
        audit = {**audit, "stats": getattr(p, "stats", {}), "at": db.iso(now_fn())}
        with db.tx(conn):
            db.kv_set(conn, f"{p.id}_last_audit", audit)


def _new_run(conn, s, providers, kind, report_date, now_fn) -> int:
    with db.tx(conn):
        sync_sources(conn, providers)
        return conn.execute(
            "INSERT INTO collection_runs(kind, report_date, status, started_at, settings_json) VALUES (?,?,?,?,?)",
            (kind, report_date, "running", db.iso(now_fn()), json.dumps(user_settings(conn))),
        ).lastrowid


def run_collection(
    conn: sqlite3.Connection,
    s: Settings,
    providers: list[Provider],
    *,
    kind: str,
    report_date: str | None = None,
    now_fn: Callable[[], datetime] = db.utcnow,
    progress: Progress | None = None,
    job_progress=None,
    extra_tracked=None,
) -> int:
    """Automatic collection (daily schedule, or the first run on an empty database): DISCOVER listings on every
    enabled source, then fetch detail pages for new listings and for every tracked listing (verification within
    26 h); known listings that can no longer appear in any list are not re-fetched while they stay listed
    (incremental discovery). Listings that disappeared from a source's list are re-checked (sold vs still live).
    Sources run in parallel (bounded), each within its own rate limit."""
    from acf.jobs import JobProgress

    t0 = time.monotonic()
    prog = job_progress or JobProgress(None, None, kind, {p.id: p.name for p in providers})
    run_id = _new_run(conn, s, providers, kind, report_date, now_fn)
    # apply the current rules/filter first (no network, ~1 s): listings that a rule change made relevant again (e.g.
    # the dropped Evoque size rule, 2026-12-07) count as tracked and are re-verified in this same run
    # listing limit (owner 2026-12-11): cars first seen longer ago are deleted (Shortlist / owner-added cars stay)
    exclusions.purge_expired(conn, now_fn())
    reevaluate_all(conn, s, providers, now_fn(), None, fast=True)
    prog.phase("discovering and checking")

    def plan(p: Provider, c) -> list[ListingRef]:
        client = make_client(p, s)
        try:
            refs = p.discover(client)
            prog.source(p.id, discovered=len(refs))
            iv = getattr(client, "interval", None)
            interval = iv(urlsplit(p.base_url).hostname or "") if iv and getattr(p, "base_url", None) else 0.0
        finally:
            client.close()
        # a site asking for a long Crawl-delay gets fewer detail pages per run, so one slow site never holds up the
        # daily search (and the e-mail) for hours; the rest are fetched by the next runs
        bound = s.max_detail_pages_per_run
        if interval > 0:
            bound = max(1, min(bound, int(s.source_time_budget_s // interval)))
        known_rows = {
            r["source_listing_id"]: r
            for r in c.execute(
                "SELECT l.*, m.reasons_json, m.classification FROM vehicle_listings l "
                "LEFT JOIN vehicle_matching_results m ON m.listing_id=l.id WHERE l.source_id=?",
                (p.id,),
            )
        }
        listed = {ref.source_listing_id for ref in refs}
        expired = exclusions.expired_keys(c, p.id)
        todo, skipped = [], []
        for ref in refs:
            if ref.source_listing_id in expired:
                continue  # deleted by the listing limit: not fetched again
            r = known_rows.get(ref.source_listing_id)
            if not p.verifiable or r is None or r["status"] in ("sold", "expired", "withdrawn"):
                todo.append(ref)  # new/relisted -> full detail; e-mail sources: the alert copy is the evidence
            elif auto_candidate(r, s) or (extra_tracked is not None and extra_tracked(r)):
                todo.append(ref)  # tracked -> re-verify
            else:
                skipped.append(ref.source_listing_id)  # still listed, permanently out of every list
        if skipped:
            with db.tx(c):
                c.executemany(
                    "UPDATE vehicle_listings SET last_seen_at=? WHERE source_id=? AND source_listing_id=?",
                    [(db.iso(now_fn()), p.id, sid) for sid in skipped],
                )
        # previously published listings the source no longer lists: re-check (they may be sold)
        for sid, r in known_rows.items():
            if not p.verifiable:
                break  # cannot be re-checked at the source; the listing simply ages out of the 26 h window
            if sid not in listed and r["status"] not in ("sold", "expired", "withdrawn"):
                todo.append(ListingRef(sid, r["url"]))

        # Order before the batch bound (fix 2026-12-22: tracked cars left off a dealer's list page sat at the end
        # of the queue and were never re-checked, so live matches dropped out of the lists): new listings first, then
        # cars that can be in a list, then the rest - each group oldest check first, so every car gets its turn.
        def _rank(ref: ListingRef) -> tuple:
            r = known_rows.get(ref.source_listing_id)
            if r is None or r["status"] in ("sold", "expired", "withdrawn"):
                return (0, "")
            tracked = auto_candidate(r, s) or (extra_tracked is not None and extra_tracked(r))
            return (1 if tracked else 2, r["verified_at"] or "")

        todo.sort(key=_rank)
        # Batch bound (memory/time on the 1 GB VM), not a filter: listings over the bound stay "new" and are fetched by
        # the next run; the number deferred is recorded so nothing is silently dropped.
        deferred = max(0, len(todo) - bound)
        prog.source(p.id, skipped_unchanged=len(skipped), deferred=deferred)
        if deferred:
            with db.tx(c):
                db.event(c, "collection", f"{p.id}: {deferred} listing(s) deferred to the next run (batch bound {bound})")
        return todo[:bound]

    results, errors = _run_sources(conn, s, providers, run_id, now_fn, prog, plan)
    with db.tx(conn):
        for p, status, err, st in results:
            if status == "succeeded":
                conn.execute(
                    "UPDATE listing_sources SET last_success_at=?, last_listing_count=? WHERE id=?",
                    (db.iso(now_fn()), st["active"] + prog.data["sources"][p.id].get("skipped_unchanged", 0), p.id),
                )
            else:
                conn.execute("UPDATE listing_sources SET last_error=?, last_error_at=? WHERE id=?", (err, db.iso(now_fn()), p.id))
    if kind == "scheduled":  # owner 2026-12-11: sources failing several daily searches in a row are retired
        from acf import sourcehealth

        sourcehealth.record(conn, results, now_fn())
    _finish_run(conn, s, providers, run_id, now_fn, prog, results, errors, t0, "collection")
    if progress:
        progress("Finished")
    return run_id


def recheck_tracked(
    conn: sqlite3.Connection,
    s: Settings,
    providers: list[Provider],
    *,
    now_fn: Callable[[], datetime] = db.utcnow,
    job_progress=None,
    extra_tracked=None,
    only: set[tuple[str, str]] | None = None,
    kind: str = "refresh",
) -> int:
    """Refresh Now (docs/REQUIREMENTS.md §9): re-check every listing already in the database that is still tracked
    when the job starts (not only the cars on screen), through its known link/ID. No discovery, no list/search
    pages, never a full scan, never an email. Prices, odometer, colour, details and availability are updated; sold or
    expired listings leave the lists; temporary errors only mark the listing as not verified. All three lists are
    re-ranked at the end. Records a collection_runs row with kind='refresh'."""
    from acf.jobs import JobProgress

    t0 = time.monotonic()
    tracked = tracked_listings(conn, s, providers, extra_tracked)
    if only is not None:  # idle-time catch-up: just the given (source, listing) pairs
        tracked = [r for r in tracked if (r["source_id"], r["source_listing_id"]) in only]
    by_src = _group_by(tracked, "source_id")
    prog = job_progress or JobProgress(None, None, "refresh", {p.id: p.name for p in providers})
    run_id = _new_run(conn, s, providers, kind, None, now_fn)
    prog.phase("checking tracked listings")

    def plan(p: Provider, _c) -> list[ListingRef]:
        if only is not None and not by_src.get(p.id):
            return []  # catch-up: sources with nothing due are not contacted (mailboxes included)
        if hasattr(p, "record_and_cleanup"):
            # Trade Me alerts: Refresh Now reads the mailbox again, so alerts that arrived after the daily run are
            # ingested immediately (IMAP only; trademe.co.nz is never requested)
            refs = p.discover(None)
            prog.source(p.id, discovered=len(refs))
            return refs[: s.max_detail_pages_per_run]
        if not p.verifiable:
            return []
        return [ListingRef(r["source_listing_id"], r["url"]) for r in by_src.get(p.id, [])]

    results, errors = _run_sources(conn, s, providers, run_id, now_fn, prog, plan)
    with db.tx(conn):
        for p, status, err, st in results:
            if hasattr(p, "record_and_cleanup"):  # mailbox read during Refresh Now: record its status like a collection
                if status == "succeeded":
                    conn.execute(
                        "UPDATE listing_sources SET last_success_at=?, last_listing_count=? WHERE id=?",
                        (db.iso(now_fn()), st["active"], p.id),
                    )
                else:
                    conn.execute(
                        "UPDATE listing_sources SET last_error=?, last_error_at=? WHERE id=?", (err, db.iso(now_fn()), p.id)
                    )
    _finish_run(conn, s, providers, run_id, now_fn, prog, results, errors, t0, "refresh")
    return run_id


def revalidate_listings(
    conn: sqlite3.Connection,
    s: Settings,
    providers: list[Provider],
    ids: list[int],
    now_fn=db.utcnow,
    *,
    fast: bool = False,
) -> int:
    """Re-check the given listings now (per source in parallel, rate limits kept); returns how many were fetched."""
    from concurrent.futures import ThreadPoolExecutor

    from acf.jobs import JobProgress

    if not ids:
        return 0
    rows = conn.execute(
        f"SELECT id, source_id, source_listing_id, url FROM vehicle_listings WHERE id IN ({','.join('?' * len(ids))})", ids
    ).fetchall()
    by_src = _group_by([dict(r) for r in rows], "source_id")
    by_id = {p.id: p for p in providers}
    prog = JobProgress(None, None, "presend", {p.id: p.name for p in providers})

    def one(src: str) -> int:
        p = by_id.get(src)
        if p is None or not p.verifiable:
            return 0
        c = db.connect(s.db_path, cross_thread=True)
        try:
            refs = [ListingRef(r["source_listing_id"], r["url"]) for r in by_src[src]]
            _check_refs(s, p, refs, now_fn, prog, c)
            return len(refs)
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=max(1, min(s.max_parallel_sources, len(by_src)))) as ex:
        n = sum(ex.map(one, list(by_src)))
    reevaluate_all(conn, s, providers, now_fn(), None, fast=fast)
    return n


def email_selection(
    conn: sqlite3.Connection, s: Settings, now: datetime, *, include_synthetic: bool = False, max_age_minutes: int | None = None
) -> dict:
    """What the daily email lists: up to confirmed_shown Confirmed, every My Car Search Match, up to potential_shown
    Closest Potential; each vehicle once, in the highest group (Confirmed > My Car Search > Potential)."""
    from acf import mysearch

    lists = current_lists(conn, s, now, include_synthetic=include_synthetic, max_age_minutes=max_age_minutes)
    ms = mysearch.matches(conn, s, now, include_synthetic=include_synthetic, max_age_minutes=max_age_minutes)
    ms_by_vehicle = {(r["vehicle_id"] or f"l{r['id']}"): r for r in ms}
    key = lambda r: r["vehicle_id"] or f"l{r['id']}"  # noqa: E731
    confirmed = lists["confirmed"][: s.confirmed_shown]
    for r in confirmed:  # keep the saved-search names of a confirmed car
        if key(r) in ms_by_vehicle:
            r["matched_searches"] = ms_by_vehicle[key(r)]["matched_searches"]
    used = {key(r) for r in confirmed}
    my = [r for r in ms if key(r) not in used]
    used |= {key(r) for r in my}
    potential = [r for r in lists["potential"] if key(r) not in used][: s.potential_shown]
    return {"confirmed": confirmed, "mysearch": my, "potential": potential}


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


def last_full_search(conn: sqlite3.Connection) -> str | None:
    """Finish time of the last full search (daily or forced), i.e. not a quick check."""
    r = conn.execute(
        "SELECT finished_at FROM collection_runs WHERE status IN ('succeeded','partial') AND kind NOT IN ('quick','refresh','mail','catchup') ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return r[0] if r else None


def last_full_search_started(conn: sqlite3.Connection) -> str | None:
    """Start time of the last full search (daily or forced). A car first seen at or after it is "new" (shown in blue)."""
    r = conn.execute(
        "SELECT started_at FROM collection_runs WHERE status IN ('succeeded','partial') AND kind NOT IN ('quick','refresh','mail','catchup') ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return r[0] if r else None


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
    # owner 2026-12-09: excluded names and cars older than the listing limit are never shown or e-mailed
    out = exclusions.keep(conn, out, now=now)
    out = in_selected_regions(out, selected_regions(conn))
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
    # Owner priority: first satisfy the mandatory criteria (classification above), then show the lowest
    # advertised price first. Suitability/evidence are stable tie-breakers, not a reason to rank a pricier car above
    # a cheaper qualifying car. Potential matches still prioritise fewer unresolved mandatory items before price.
    confirmed = _rank_confirmed(r for r in out if r["classification"] == "confirmed")
    potential = _rank_potential(r for r in out if r["classification"] == "potential")
    return {"confirmed": confirmed, "potential": potential}


def _rank_confirmed(rows):
    return sorted(
        rows,
        key=lambda r: (
            r["price_nzd"] is None,
            r["price_nzd"] or 0,
            -(r["score"] or 0),
            -(r["completeness"] or 0),
            r["id"],
        ),
    )


def _rank_potential(rows):
    return sorted(
        rows,
        key=lambda r: (
            len(json.loads(r["uncertainties_json"] or "[]")),
            r["price_nzd"] is None,
            r["price_nzd"] or 0,
            -(r["score"] or 0),
            -(r["completeness"] or 0),
            r["id"],
        ),
    )


def availability_unknown_listings(
    conn: sqlite3.Connection,
    s: Settings,
    now: datetime | None = None,
    *,
    include_synthetic: bool = False,
    exclude_ids: set[int] | None = None,
) -> list[dict]:
    """Listings that match every rule but whose availability is not yet confirmed ("chưa rõ còn bán").

    Shown in the same car list, labelled. They are never counted as confirmed or potential, never e-mailed, and
    never counted in the confirmed/potential totals. ``exclude_ids`` removes listings already shown as
    confirmed or potential so no car appears twice.
    """
    now = now or db.utcnow()
    rows = conn.execute(
        """SELECT l.*, m.score, m.classification, m.reasons_json, m.uncertainties_json, m.completeness,
                  m.score_json, m.powertrain
           FROM vehicle_listings l
           JOIN vehicle_matching_results m ON m.listing_id=l.id
           WHERE m.classification='availability_unknown' AND l.status='active' AND (? OR l.is_synthetic=0)
           ORDER BY l.price_nzd IS NULL, l.price_nzd, l.id""",
        (int(include_synthetic),),
    ).fetchall()
    skip = exclude_ids or set()
    out = [dict(r) for r in rows if r["id"] not in skip]
    return in_selected_regions(exclusions.keep(conn, out, now=now), selected_regions(conn))


def unverified_listings(
    conn: sqlite3.Connection,
    s: Settings,
    now: datetime | None = None,
    *,
    include_synthetic: bool = False,
) -> list[dict]:
    """Return tracked listings whose latest source check was inconclusive, for the app's "Still tracking" section.

    A transient HTTP/network/provider failure or an identity-verification failure is not evidence that a vehicle
    was sold or removed, so a car that was a match keeps a visible place until a later successful check confirms
    ACTIVE or an explicit SOLD/EXPIRED/WITHDRAWN outcome retires it. Only listings that
      * were verified active at some point within ``unverified_keep_days`` (``verified_at``), and
      * were evaluated, and are not rejected for a stable reason under the current owner filter
    are returned. Listings never evaluated, or rejected for stable facts (fuel, colour, body, ...), are never shown,
    even when a whole source is temporarily unavailable. These cars are never emailed.
    """
    now = now or db.utcnow()
    cutoff = db.iso(now - timedelta(days=s.unverified_keep_days))
    rows = conn.execute(
        """SELECT l.*, m.score, m.classification, m.reasons_json, m.uncertainties_json, m.completeness,
                  m.score_json, m.powertrain
           FROM vehicle_listings l
           JOIN vehicle_matching_results m ON m.listing_id=l.id
           WHERE l.status IN ('temporarily_unavailable','verification_failed','unknown')
             AND l.verified_at IS NOT NULL AND l.verified_at >= ?
             AND (? OR l.is_synthetic=0)
           ORDER BY l.last_checked_at DESC, l.id""",
        (cutoff, int(include_synthetic)),
    ).fetchall()
    allowed = selected_regions(conn)
    return [dict(r) for r in in_selected_regions(exclusions.keep(conn, rows, now=now), allowed) if auto_candidate(r, s)]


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
        "nz_owners": r.get("nz_owners"),  # owner 2026-12-12: shown when the listing states it
        "fuel": r["fuel"],
        "colour": r.get("colour"),  # owner 2026-12-22: exterior colour as the listing states it (None = not stated)
        # Upgrade 2026-12-01: the advertised price is what counts (ORC never added or subtracted for eligibility)
        "price_nzd": r["price_nzd"],
        "price_includes_orc": bool(r.get("orc_included")),
        "orc_nzd": r.get("orc_nzd") if orc_known and not r.get("orc_included") else None,
        "orc_known": orc_known,
        "advertised_price_nzd": r["price_nzd"],
        "price_source": r.get("price_source"),  # "source" (advertised) | "owner" (typed in by the owner) | None
        "score": r.get("score"),
        "evidence_completeness": r.get("completeness"),
        "powertrain": r.get("powertrain"),
        "url": r["url"],
        "source": r["source_id"],
        "source_name": r.get("source_name"),
        "verified_at": r["verified_at"],
        "first_seen_at": r.get("first_seen_at"),  # owner 2026-12-23: "date listed" sort = when the server first found it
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
