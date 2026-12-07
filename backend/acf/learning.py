"""Self-learning model facts (owner 2026-12-07).

After every collection the server looks at the adverts it has already collected (no website is opened, no search
engine is used) and learns model-level facts that some adverts state and others leave out: engine size and seat
count, per make + model + year + powertrain. A fact is learned only when adverts from at least two different sources
state it and no advert states a different value; it is stored in `learned_specs` and re-used for every car of that
model whose own advert is silent, until new adverts contradict it (then it becomes 'conflict' and is not used).
Equipment (ACC, BSM, AEB, touchscreen) is never learned this way: it varies per grade and per car, so it still needs
the car's own advert or the curated Vehicle Knowledge Database (docs/MATCHING.md).
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict

from acf import db, filters, knowledge

MIN_SOURCES = 2
FACTS = ("engine_cc", "seats")


def model_key(make: str | None, model: str | None, year: int | None, powertrain: str | None) -> str | None:
    if not (make and model and year and powertrain) or powertrain in ("UNKNOWN", "HYBRID_UNVERIFIED"):
        return None
    return f"{make.strip().lower()}|{model.strip().lower()}|{year}|{powertrain}"


def _powertrain(r) -> str:
    text = " ".join(x for x in (r["title"], r["variant"]) if x)
    return knowledge.classify_powertrain(r["make"], r["model"], r["year"], text, r["fuel"])[0]


def learn(conn: sqlite3.Connection, now_iso: str | None = None) -> dict:
    """Re-derive learned_specs from every stored advert (streamed; small aggregate in memory)."""
    # key -> fact -> comparable value -> {source_id: example exact value}
    seen: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    listings: dict = defaultdict(lambda: defaultdict(int))
    cur = conn.execute("SELECT source_id, make, model, year, fuel, title, variant, body, engine_cc FROM vehicle_listings")
    for r in cur:
        key = model_key(r["make"], r["model"], r["year"], _powertrain(r))
        if key is None:
            continue
        cc = r["engine_cc"] or filters.engine_cc(r["title"], r["variant"])
        if cc:
            seen[key]["engine_cc"][filters.nominal_litres(cc)].setdefault(r["source_id"], cc)
            listings[key]["engine_cc"] += 1
        n = filters.seats(r["body"], r["title"], r["variant"])
        if n:
            seen[key]["seats"][n].setdefault(r["source_id"], n)
            listings[key]["seats"] += 1
    now_iso = now_iso or db.now_iso()
    out = {"learned": 0, "conflict": 0, "insufficient": 0}
    with db.tx(conn):
        conn.execute("DELETE FROM learned_specs")
        for key, facts in seen.items():
            for fact, values in facts.items():
                srcs = {s for per in values.values() for s in per}
                if len(values) > 1:
                    status, value = "conflict", None
                elif len(srcs) >= MIN_SOURCES:
                    per = next(iter(values.values()))
                    status, value = "learned", min(per.values())  # never optimistic for the 'at least' engine rule
                else:
                    status, value = "insufficient", None
                ev = "; ".join(f"{v}: {', '.join(sorted(per))}" for v, per in sorted(values.items(), key=lambda kv: str(kv[0])))
                conn.execute(
                    "INSERT INTO learned_specs(model_key, fact, value, status, listings, sources, evidence, updated_at)"
                    " VALUES (?,?,?,?,?,?,?,?)",
                    (key, fact, value, status, listings[key][fact], len(srcs), ev[:500], now_iso),
                )
                out[status] += 1
    return out


def lookup(conn: sqlite3.Connection, make, model, year, powertrain) -> dict:
    """{'engine_cc': value, 'seats': value} for learned (agreed, multi-source) facts of this model."""
    key = model_key(make, model, year, powertrain)
    if key is None:
        return {}
    return {
        r["fact"]: r["value"]
        for r in conn.execute("SELECT fact, value FROM learned_specs WHERE model_key=? AND status='learned'", (key,))
    }
