"""Matching engine: mandatory gates -> classification; preferences -> internal 0-100 score.

Classification:
- rejected   : a mandatory requirement is definitely not met (too old, over budget, outside Auckland,
               not an SUV, mandatory equipment known to be absent, listing not active).
- unverified : nothing definitely fails but something mandatory cannot be confirmed
               (on-road costs unknown, equipment not evidenced, stale verification).
- confirmed  : every mandatory requirement is met with evidence. Only these are shown/emailed.

The score is for internal sorting only and is never shown in the email. Subjective components
(reliability tier, comfort/size class) are documented estimates, not guarantees (docs/MATCHING.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from acf.equipment import MANDATORY, OPTIONAL, Evidence, mandatory_confirmed

# Body-type evidence: dealer body field first; these model names are SUVs/crossovers even when a dealer
# labels a 7-seat variant "People Mover" (classification of the vehicle type, not of equipment).
SUV_MODELS = {
    "c-hr",
    "rav4",
    "harrier",
    "highlander",
    "kluger",
    "land cruiser prado",
    "corolla cross",
    "yaris cross",
    "rx450h",
    "rx350",
    "rx",
    "nx300h",
    "nx350h",
    "nx",
    "ux",
    "rx300",
    "nx200t",
    "cr-v",
    "zr-v",
    "vezel",
    "hr-v",
    "x-trail",
    "qashqai",
    "dualis",
    "kicks",
    "juke",
    "murano",
    "pathfinder",
    "cx-3",
    "cx-30",
    "cx-5",
    "cx-8",
    "cx-60",
    "cx-9",
    "outlander",
    "eclipse cross",
    "asx",
    "rvr",
    "forester",
    "xv",
    "crosstrek",
    "outback",
    "tucson",
    "santa fe",
    "kona",
    "sportage",
    "sorento",
    "seltos",
    "escudo",
    "vitara",
    "s-cross",
    "rush",
    "c-hr hybrid",
}
NON_SUV_BODY = re.compile(r"\b(hatch(back)?|sedan|coupe|van|ute|wagon|convertible|cab)\b", re.I)

# Estimated long-term reliability / maintenance-cost tier by make (0..1). Documented estimate.
RELIABILITY_TIER = {
    "lexus": 1.0,
    "toyota": 1.0,
    "honda": 0.9,
    "mazda": 0.9,
    "subaru": 0.75,
    "mitsubishi": 0.8,
    "hyundai": 0.8,
    "kia": 0.8,
    "suzuki": 0.8,
    "nissan": 0.7,
}
# Estimated cabin size / comfort class by model (0..1). Documented estimate; larger, quieter = higher.
COMFORT_CLASS = {
    "rx450h": 1.0,
    "rx350": 1.0,
    "rx": 1.0,
    "harrier": 0.9,
    "highlander": 0.95,
    "kluger": 0.95,
    "cx-8": 0.9,
    "cx-60": 0.9,
    "nx300h": 0.85,
    "nx350h": 0.85,
    "nx": 0.85,
    "santa fe": 0.85,
    "sorento": 0.85,
    "outlander": 0.75,
    "rav4": 0.75,
    "cr-v": 0.8,
    "cx-5": 0.8,
    "x-trail": 0.7,
    "forester": 0.75,
    "tucson": 0.75,
    "sportage": 0.75,
    "zr-v": 0.7,
    "eclipse cross": 0.65,
    "c-hr": 0.5,
    "vezel": 0.5,
    "hr-v": 0.5,
    "cx-30": 0.55,
    "cx-3": 0.4,
    "xv": 0.5,
    "kicks": 0.4,
}
POWERTRAIN = {"PHEV": 1.0, "Hybrid": 1.0, "Petrol": 0.7, "Electric": 0.6, "Diesel": 0.5}

WEIGHTS = {
    "reliability": 25,
    "powertrain": 15,
    "year": 15,
    "odometer": 15,
    "price": 10,
    "optional": 10,
    "comfort": 10,
}


@dataclass
class MatchInput:
    status: str
    verified_at: datetime | None
    now: datetime
    verify_max_age_hours: float
    make: str | None
    model: str | None
    year: int | None
    odometer_km: int | None
    fuel: str | None
    body: str | None
    region: str | None
    price_nzd: int | None
    orc_nzd: int | None
    orc_included: bool | None
    extra_fee_allowance_nzd: int
    max_price_nzd: int
    min_year: int
    preferred_max_km: int
    evidence: dict[str, Evidence]


@dataclass
class MatchResult:
    classification: str
    reasons: list[str] = field(default_factory=list)
    total_price_nzd: int | None = None
    score: float | None = None


def total_price(price: int | None, orc: int | None, orc_included: bool | None, extra: int) -> int | None:
    """Drive-away cost used against the budget. Unknown ORC -> None (cannot confirm)."""
    if price is None:
        return None
    if orc_included is True:
        return price + extra
    if orc_included is False and orc is not None:
        return price + orc + extra
    return None


def is_suv(body: str | None, model: str | None) -> bool | None:
    b = (body or "").lower()
    if "suv" in b or "crossover" in b or "4x4" in b:
        return True
    m = (model or "").lower().strip()
    if m in SUV_MODELS:
        return True
    if b and NON_SUV_BODY.search(b):
        return False
    if b:
        return False
    return None


def evaluate(mi: MatchInput) -> MatchResult:
    hard: list[str] = []
    soft: list[str] = []
    if mi.status != "active":
        hard.append(f"listing not active ({mi.status})")
    elif mi.verified_at is None or (mi.now - mi.verified_at).total_seconds() > mi.verify_max_age_hours * 3600:
        soft.append("listing not verified recently")
    if mi.region is None:
        soft.append("location unknown")
    elif mi.region.strip().lower() != "auckland":
        hard.append(f"not in Auckland ({mi.region})")
    suv = is_suv(mi.body, mi.model)
    if suv is False:
        hard.append(f"not an SUV/crossover ({mi.body})")
    elif suv is None:
        soft.append("body type unknown")
    if mi.year is None:
        soft.append("manufacturing year unknown")
    elif mi.year < mi.min_year:
        hard.append(f"year {mi.year} older than {mi.min_year}")
    total = total_price(mi.price_nzd, mi.orc_nzd, mi.orc_included, mi.extra_fee_allowance_nzd)
    if mi.price_nzd is None:
        soft.append("price unknown")
    elif mi.price_nzd > mi.max_price_nzd:
        hard.append(f"price {mi.price_nzd} above budget {mi.max_price_nzd}")
    elif total is None:
        soft.append("mandatory on-road costs unknown")
    elif total > mi.max_price_nzd:
        hard.append(f"drive-away {total} above budget {mi.max_price_nzd}")
    ok, problems = mandatory_confirmed(mi.evidence)
    for p in problems:
        (hard if "not fitted" in p else soft).append(p)
    if hard:
        return MatchResult("rejected", hard + soft, total)
    if soft:
        return MatchResult("unverified", soft, total)
    return MatchResult("confirmed", [], total, score(mi, total))


def score(mi: MatchInput, total: int | None) -> float:
    s = 0.0
    s += WEIGHTS["reliability"] * RELIABILITY_TIER.get((mi.make or "").lower(), 0.5)
    s += WEIGHTS["powertrain"] * POWERTRAIN.get(mi.fuel or "", 0.5)
    span = max(1, mi.now.year - mi.min_year)
    s += WEIGHTS["year"] * max(0.0, min(1.0, ((mi.year or mi.min_year) - mi.min_year) / span))
    if mi.odometer_km is not None:
        km = mi.odometer_km
        odo = (
            1.0 - min(km, mi.preferred_max_km) / mi.preferred_max_km * 0.6
            if km <= mi.preferred_max_km
            else max(0.0, 0.4 - (km - mi.preferred_max_km) / 100_000 * 0.4)
        )
        s += WEIGHTS["odometer"] * odo
    if total is not None and mi.max_price_nzd:
        # 2x the fraction of budget left over, capped at 1 (a car at <=50 % of budget gets full marks)
        s += WEIGHTS["price"] * min(1.0, max(0.0, (1.0 - total / mi.max_price_nzd) * 2))
    opt = sum(1 for f in OPTIONAL if mi.evidence.get(f) and mi.evidence[f].status == "confirmed")
    s += WEIGHTS["optional"] * min(1.0, opt / 6)
    s += WEIGHTS["comfort"] * COMFORT_CLASS.get((mi.model or "").lower(), 0.5)
    return round(max(0.0, min(100.0, s)), 2)


__all__ = ["MANDATORY", "MatchInput", "MatchResult", "evaluate", "total_price", "is_suv", "score"]
