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
)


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
        for c in v.get("characteristics", []):
            if c.get("source") not in sources or not c.get("value") or c.get("confidence") not in ("high", "medium", "low"):
                raise KnowledgeError(f"{v['id']}: characteristic {c.get('key')} needs a known source, value and confidence")
            if c["category"] == "reliability" and c["key"] == "assessment" and c["value"] not in ("good", "average", "concerns"):
                raise KnowledgeError(f"{v['id']}: reliability assessment must be good|average|concerns")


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


def match(
    make: str | None, model: str | None, year: int | None, grade_text: str | None, market: str, data: dict | None = None
) -> VariantMatch:
    data = data or load()
    if not (make and model and year):
        return VariantMatch([], "none", "insufficient identification (make/model/year)")
    out = []
    for v in data["variants"]:
        if v["make"].lower() != make.lower() or v["model"].lower() != model.lower() or v["market"] != market:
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
