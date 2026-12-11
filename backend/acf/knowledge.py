"""Vehicle Knowledge Database: variant identification and standard-equipment lookup.

Curated knowledge lives in acf/data/vehicle_knowledge.json (reviewable in git, every claim cited) and is synced
into SQLite (knowledge_sources, vehicle_variants, variant_equipment, variant_characteristics) for queries,
reports and the API. Listings are joined to variants by make/model/market/year range/grade pattern.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from acf import db

STATES = ("STANDARD", "OPTIONAL", "NOT_AVAILABLE", "UNKNOWN")
SOURCE_TYPES = (
    "manufacturer",
    "authorized_dealer",
    "independent_technical",
    "professional_review",
    "owner_experience",
    "unverified",
    "internal_definition",
)
POWERTRAIN_CLASSES = ("FULL_HEV", "PHEV", "MHEV")
HYBRID_HINT = r"hybrid|\bhev\b|\bphev\b|plug[\s-]?in|e[\s-]?power|e:\s?hev|\b4xe\b|\d{3}h\b|e-?boxer"


class KnowledgeError(ValueError):
    pass


@lru_cache(maxsize=1)
def load() -> dict:
    raw = resources.files("acf.data").joinpath("vehicle_knowledge.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    validate(data)
    return data


def validate(data: dict) -> None:
    sources = data.get("sources", {})
    for sid, s in sources.items():
        if not str(s.get("url", "")).startswith("https://") or not s.get("retrieved") or s.get("type") not in SOURCE_TYPES:
            raise KnowledgeError(f"source {sid}: needs https url, retrieved date and a known type")
    ids = set()
    for v in data.get("variants", []):
        if v["id"] in ids:
            raise KnowledgeError(f"duplicate variant id {v['id']}")
        ids.add(v["id"])
        if v["year_from"] > v["year_to"]:
            raise KnowledgeError(f"{v['id']}: year range")
        if v.get("match_regex"):
            re.compile(v["match_regex"])
        for f, e in v.get("equipment", {}).items():
            if e["state"] not in STATES:
                raise KnowledgeError(f"{v['id']}.{f}: bad state")
            if e["state"] != "UNKNOWN" and e.get("source") not in sources:
                raise KnowledgeError(f"{v['id']}.{f}: state {e['state']} must cite a known source")
            if not e.get("evidence"):
                raise KnowledgeError(f"{v['id']}.{f}: evidence text required")
        dims = v.get("dimensions")
        if dims:
            if dims.get("source") not in sources or not dims.get("evidence"):
                raise KnowledgeError(f"{v['id']}: dimensions need a known source and evidence")
            if not (3000 <= int(dims.get("length_mm", 0)) <= 6000 and 2000 <= int(dims.get("wheelbase_mm", 0)) <= 3500):
                raise KnowledgeError(f"{v['id']}: implausible dimensions")
        sp = v.get("specs")
        if sp:
            if sp.get("source") not in sources or not sp.get("evidence"):
                raise KnowledgeError(f"{v['id']}: specs need a known source and evidence")
            if sp.get("powertrain") not in POWERTRAIN_CLASSES:
                raise KnowledgeError(f"{v['id']}: specs need the powertrain they apply to")
            if "engine_cc" in sp and not 600 <= int(sp["engine_cc"]) <= 7000:
                raise KnowledgeError(f"{v['id']}: implausible engine_cc")
            if "seats" in sp and not 2 <= int(sp["seats"]) <= 9:
                raise KnowledgeError(f"{v['id']}: implausible seats")
        for c in v.get("characteristics", []):
            if c.get("source") not in sources or not c.get("value") or c.get("confidence") not in ("high", "medium", "low"):
                raise KnowledgeError(f"{v['id']}: characteristic {c.get('key')} needs a known source, value and confidence")
            if c["category"] == "reliability" and c["key"] == "assessment" and c["value"] not in ("good", "average", "concerns"):
                raise KnowledgeError(f"{v['id']}: reliability assessment must be good|average|concerns")
    ref = data.get("reference_vehicle")
    if ref is not None and (ref.get("source") not in sources or not ref.get("length_mm") or not ref.get("wheelbase_mm")):
        raise KnowledgeError("reference_vehicle needs a known source, length_mm and wheelbase_mm")
    for r in data.get("powertrain_rules", []):
        if r.get("class") not in POWERTRAIN_CLASSES or r.get("source") not in sources or not r.get("evidence"):
            raise KnowledgeError(f"powertrain rule {r.get('id')}: needs class, known source and evidence")
        re.compile(r["pattern"])


@dataclass
class EquipmentFact:
    feature: str
    state: str
    variant_id: str
    source_id: str | None
    source_url: str | None
    evidence: str
    confidence: str


@dataclass
class VariantMatch:
    variants: list[dict]
    confidence: str  # high (grade-specific variant matched) | medium (generic variant only) | none
    method: str


_MATCH_MEMO: dict[int, tuple[dict, dict]] = {}  # id(data) -> (data, {args: VariantMatch})


def match(
    make: str | None, model: str | None, year: int | None, grade_text: str | None, market: str, data: dict | None = None
) -> VariantMatch:
    """Memoised per knowledge-data object (the data only changes with a release): a re-filter asks the same
    make/model/year/grade many times, and scanning every variant took a third of Refresh Now on the VM."""
    data = data or load()
    slot = _MATCH_MEMO.get(id(data))
    if slot is None or slot[0] is not data:
        if len(_MATCH_MEMO) > 4:
            _MATCH_MEMO.clear()
        slot = _MATCH_MEMO[id(data)] = (data, {})
    memo = slot[1]
    key = (make, model, year, grade_text, market)
    hit = memo.get(key)
    if hit is None:
        if len(memo) > 20_000:
            memo.clear()
        hit = memo[key] = _match(make, model, year, grade_text, market, data)
    return hit


def _match(
    make: str | None, model: str | None, year: int | None, grade_text: str | None, market: str, data: dict
) -> VariantMatch:
    if not (make and model and year):
        return VariantMatch([], "none", "insufficient identification (make/model/year)")
    out = []
    for v in data["variants"]:
        if v["make"].lower() != make.lower() or v["model"].lower() != model.lower() or v["market"] not in (market, "any"):
            continue
        if not (v["year_from"] <= year <= v["year_to"]):
            continue
        rx = v.get("match_regex")
        if rx and not re.search(rx, grade_text or "", re.I):
            continue
        out.append(v)
    out.sort(key=lambda v: 1 if v.get("match_regex") else 0)  # generic first, specific last
    if not out:
        return VariantMatch([], "none", f"no {market} variant knowledge for {make} {model} {year}")
    conf = "high" if any(v.get("match_regex") for v in out) else "medium"
    return VariantMatch(out, conf, "make/model/market/year" + ("+grade pattern" if conf == "high" else ""))


def equipment(vm: VariantMatch, data: dict | None = None) -> dict[str, EquipmentFact]:
    """Merge equipment facts; specific variants override generic; equal-specificity conflicts -> UNKNOWN."""
    data = data or load()
    sources = data["sources"]
    facts: dict[str, EquipmentFact] = {}
    spec_level: dict[str, int] = {}
    for v in vm.variants:
        level = 1 if v.get("match_regex") else 0
        for f, e in v.get("equipment", {}).items():
            src = sources.get(e.get("source"), {})
            fact = EquipmentFact(
                f, e["state"], v["id"], e.get("source"), src.get("url"), e["evidence"], e.get("confidence", "high")
            )
            if f not in facts or level > spec_level[f]:
                facts[f], spec_level[f] = fact, level
            elif level == spec_level[f] and facts[f].state != fact.state:
                facts[f] = EquipmentFact(
                    f,
                    "UNKNOWN",
                    v["id"],
                    None,
                    None,
                    f"conflicting knowledge: {facts[f].variant_id}={facts[f].state} vs {v['id']}={fact.state}",
                    "none",
                )
    return facts


def reference_vehicle(data: dict | None = None) -> dict:
    return (data or load())["reference_vehicle"]


def dimensions(
    make: str | None, model: str | None, year: int | None, grade_text: str | None, data: dict | None = None
) -> dict | None:
    """Sourced body dimensions of the model generation (market-independent entries), or None if not researched."""
    data = data or load()
    if not (make and model and year):
        return None
    vm = match(make, model, year, grade_text, "any", data)
    found = [v["dimensions"] | {"variant_id": v["id"]} for v in vm.variants if v.get("dimensions")]
    if not found:
        return None
    # several entries (e.g. grade-specific): the smallest figures are used, never an optimistic one
    return min(found, key=lambda x: (x["wheelbase_mm"], x["length_mm"]))


def specs(
    make: str | None,
    model: str | None,
    year: int | None,
    grade_text: str | None,
    powertrain: str | None,
    data: dict | None = None,
) -> dict:
    """Sourced model-code facts (engine_cc, seats) for cars whose listing does not state them (owner 2026-12-07:
    "the server must look the information up and keep it"). Only entries for the car's own powertrain apply (a C-HR
    hybrid is 1797 cc, a C-HR petrol is not). Conflicting entries: the smaller engine (never optimistic for the
    'at least' rule) and no seat count."""
    data = data or load()
    if not (make and model and year and powertrain):
        return {}
    vm = match(make, model, year, grade_text, "any", data)
    found = [v["specs"] | {"variant_id": v["id"]} for v in vm.variants if (v.get("specs") or {}).get("powertrain") == powertrain]
    out: dict = {}
    ccs = [x for x in found if "engine_cc" in x]
    if ccs:
        best = min(ccs, key=lambda x: int(x["engine_cc"]))
        out["engine_cc"] = (int(best["engine_cc"]), best["source"], best["evidence"], best["variant_id"])
    seats = {int(x["seats"]) for x in found if "seats" in x}
    if len(seats) == 1:
        x = next(x for x in found if "seats" in x)
        out["seats"] = (seats.pop(), x["source"], x["evidence"], x["variant_id"])
    return out


def size_vs_reference(dims: dict | None, data: dict | None = None) -> tuple[str, str]:
    """('pass'|'fail'|'unknown', explanation). Rule (docs/MATCHING.md): length AND wheelbase >= the reference
    (Range Rover Evoque 2013 TD4 five-door). Luggage volume is not used for eligibility (methods differ)."""
    ref = reference_vehicle(data)
    if not dims:
        return "unknown", "body size not yet sourced for this model"
    length, wb = dims["length_mm"], dims["wheelbase_mm"]
    ok = length >= ref["length_mm"] and wb >= ref["wheelbase_mm"]
    msg = f"length {length} mm vs {ref['length_mm']}, wheelbase {wb} mm vs {ref['wheelbase_mm']} (Evoque 2013 TD4)"
    return ("pass" if ok else "fail"), msg


def classify_powertrain(
    make: str | None, model: str | None, year: int | None, text: str, fuel: str | None, data: dict | None = None
) -> tuple[str, str, str | None]:
    """Returns (class, explanation, source_id). Classes: FULL_HEV | PHEV | MHEV (from cited rules),
    NOT_HYBRID (listing says petrol/diesel/electric), HYBRID_UNVERIFIED (hybrid of unknown type), UNKNOWN (no fuel info)."""
    data = data or load()
    blob = " ".join(x for x in (model, text, fuel) if x)
    mk, md = (make or "").lower(), (model or "").lower()
    f = (fuel or "").lower()
    hint = re.search(HYBRID_HINT, " ".join(x for x in (model, text) if x), re.I)
    # The listing's structured fuel field decides unless the title/grade itself names a hybrid powertrain
    # (dealer fuel fields are sometimes wrong, e.g. "Grand Cherokee 4xe ... PHEV" listed as Petrol).
    if f in ("petrol", "diesel", "electric") and not hint:
        return "NOT_HYBRID", f"listed fuel type: {fuel}", None
    for r in data.get("powertrain_rules", []):
        if r.get("make") and not re.fullmatch(r["make"], mk):
            continue
        if r.get("model") and not re.fullmatch(r["model"], md):
            continue
        if r.get("year_from") and (year is None or year < r["year_from"]):
            continue
        if not re.search(r["pattern"], blob, re.I):
            continue
        if r.get("exclude") and re.search(r["exclude"], blob, re.I):
            continue
        return r["class"], r["evidence"], r["source"]
    if f in ("hybrid", "phev") or hint:
        return "HYBRID_UNVERIFIED", "hybrid, but full/plug-in vs mild hybrid not yet evidenced for this model", None
    return "UNKNOWN", "fuel/powertrain not stated", None


def characteristics(vm: VariantMatch) -> dict[tuple[str, str], dict]:
    """Merged characteristics (category, key) -> {value, source, confidence, subjective, variant_id}; specific wins."""
    out: dict[tuple[str, str], dict] = {}
    for v in vm.variants:  # generic first, specific last -> specific overrides
        for c in v.get("characteristics", []):
            out[(c["category"], c["key"])] = {**c, "variant_id": v["id"]}
    return out


def sync_to_db(conn: sqlite3.Connection, data: dict | None = None) -> dict:
    """Mirror the curated JSON into the knowledge tables (idempotent; curated file is authoritative)."""
    data = data or load()
    with db.tx(conn):
        conn.execute("DELETE FROM variant_characteristics")
        conn.execute("DELETE FROM variant_equipment")
        conn.execute("DELETE FROM vehicle_variants")
        conn.execute("DELETE FROM knowledge_sources")
        for sid, s in data["sources"].items():
            conn.execute(
                "INSERT INTO knowledge_sources VALUES (?,?,?,?,?,?)",
                (sid, s["url"], s["title"], s["type"], s.get("publisher"), s["retrieved"]),
            )
        for v in data["variants"]:
            conn.execute(
                "INSERT INTO vehicle_variants VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    v["id"],
                    v["make"],
                    v["model"],
                    v.get("generation"),
                    v["market"],
                    v["year_from"],
                    v["year_to"],
                    v.get("match_regex"),
                    v.get("body"),
                    v.get("notes"),
                ),
            )
            for f, e in v.get("equipment", {}).items():
                conn.execute(
                    "INSERT INTO variant_equipment VALUES (?,?,?,?,?,?)",
                    (v["id"], f, e["state"], e.get("source"), e["evidence"], e.get("confidence", "high")),
                )
            for c in v.get("characteristics", []):
                conn.execute(
                    "INSERT INTO variant_characteristics(variant_id, category, key, value, subjective, source_id, confidence) VALUES (?,?,?,?,?,?,?)",
                    (
                        v["id"],
                        c["category"],
                        c["key"],
                        c["value"],
                        int(c.get("subjective", False)),
                        c.get("source"),
                        c["confidence"],
                    ),
                )
    return {"sources": len(data["sources"]), "variants": len(data["variants"])}


def task_key(make: str, model: str, year: int | None, grade: str | None, market: str, feature: str) -> str:
    g = re.sub(r"\s+", " ", (grade or "").strip().lower())
    return f"{make.lower()}|{model.lower()}|{year or ''}|{g}|{market}|{feature}"


def upsert_research_tasks(conn: sqlite3.Connection, tasks: dict[str, dict]) -> int:
    """tasks: key -> {make, model, year, grade, market, feature, reason, priority, listings}. Reopens nothing that is done."""
    now = db.now_iso()
    with db.tx(conn):
        conn.execute("UPDATE research_tasks SET listings_affected=0 WHERE status IN ('open','in_progress')")
        for k, t in tasks.items():
            conn.execute(
                """INSERT INTO research_tasks(task_key, make, model, year, grade, market, feature, reason, priority,
                       listings_affected, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,'open',?,?)
                   ON CONFLICT(task_key) DO UPDATE SET reason=excluded.reason, priority=excluded.priority,
                       listings_affected=excluded.listings_affected, updated_at=excluded.updated_at""",
                (
                    k,
                    t["make"],
                    t["model"],
                    t["year"],
                    t["grade"],
                    t["market"],
                    t["feature"],
                    t["reason"],
                    t["priority"],
                    t["listings"],
                    now,
                    now,
                ),
            )
    return len(tasks)
