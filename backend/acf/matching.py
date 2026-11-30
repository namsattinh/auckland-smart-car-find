"""Matching engine: mandatory gates -> classification; preferences -> internal 0-100 score.

Classification:
- rejected   : a mandatory requirement is definitely not met (too old, over budget, outside Auckland,
               not an SUV, mandatory equipment known to be absent, listing not active).
- unverified : nothing definitely fails but something mandatory cannot be confirmed
               (on-road costs unknown, equipment not evidenced, stale verification).
- confirmed  : every mandatory requirement is met with evidence. Only these are shown/emailed.

The score is for internal sorting only and is never shown in the email. Subjective components
(comfort/size class) are documented estimates, not guarantees; reliability uses cited per-variant evidence only and is
neutral without it - never brand or country of origin (docs/MATCHING.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from acf.equipment import LABELS, MANDATORY, OPTIONAL, Evidence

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
    "kona hybrid",
    "niro",
    "niro hybrid",
    "niro phev",
    "palisade",
    "gv60",
    "gv70",
    "gv80",
    "ix35",
    "santa fe hybrid",
    "sorento hybrid",
    "sorento phev",
    "sportage hybrid",
    "tucson hybrid",
    "stonic",
    "venue",
    # other common SUVs/crossovers sold in NZ (dealers often list the body as "Station Wagon")
    "land cruiser",
    "fortuner",
    "pajero",
    "pajero sport",
    "terios",
    "rocky",
    "raize",
    "compass",
    "cherokee",
    "grand cherokee",
    "renegade",
    "escape",
    "everest",
    "kuga",
    "puma",
    "ecosport",
    "tiguan",
    "t-roc",
    "touareg",
    "t-cross",
    "q2",
    "q3",
    "q5",
    "q7",
    "q8",
    "x1",
    "x2",
    "x3",
    "x4",
    "x5",
    "glc",
    "gla",
    "glb",
    "gle",
    "xc40",
    "xc60",
    "xc90",
    "macan",
    "cayenne",
    "evoque",
    "range rover evoque",
    "discovery sport",
    "velar",
    "captur",
    "koleos",
    "kadjar",
    "3008",
    "5008",
    "2008",
    "ateca",
    "karoq",
    "kodiaq",
    "zs",
    "hs",
    "torrent",
    "rexton",
    "korando",
    "tivoli",
    "jolion",
    "h6",
}

# Reliability / ownership-cost component: EVIDENCE-BASED per variant (Vehicle Knowledge Database,
# variant_characteristics category "reliability", key "assessment"), never by brand or country of origin.
# Without evidence every vehicle gets the same neutral value; missing evidence is not proof of poor quality.
RELIABILITY_ASSESSMENT = {"good": 0.8, "average": 0.5, "concerns": 0.2}
RELIABILITY_NEUTRAL = 0.5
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
    # Korean SUVs (same physical-size basis; no brand adjustment)
    "santa fe hybrid": 0.85,
    "sorento hybrid": 0.85,
    "palisade": 0.95,
    "gv80": 1.0,
    "gv70": 0.9,
    "gv60": 0.75,
    "tucson hybrid": 0.75,
    "sportage hybrid": 0.75,
    "ix35": 0.6,
    "kona": 0.45,
    "kona hybrid": 0.45,
    "niro": 0.5,
    "niro hybrid": 0.5,
    "niro phev": 0.5,
    "seltos": 0.45,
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
    reliability: str | None = None  # good | average | concerns (cited variant evidence) or None


@dataclass
class MatchResult:
    classification: str  # confirmed | potential | rejected | unverified (basic facts unknown) | availability_unknown
    reasons: list[str] = field(default_factory=list)  # why rejected / why not shown
    total_price_nzd: int | None = None
    score: float | None = None
    uncertainties: list[str] = field(default_factory=list)  # what keeps a potential match from being confirmed


def total_price(price: int | None, orc: int | None, orc_included: bool | None, extra: int) -> int | None:
    """Drive-away cost used against the budget. Unknown ORC -> None (cannot confirm)."""
    if price is None:
        return None
    if orc_included is True:
        return price + extra
    if orc_included is False and orc is not None:
        return price + orc + extra
    return None


# Bodies that are definitely not SUVs/crossovers. "Station wagon" is NOT here: NZ dealers routinely list SUVs as
# "Station Wagon", so that label alone is ambiguous.
NON_SUV_ONLY_BODY = re.compile(
    r"\b(hatch(back)?|sedan|saloon|coupe|van|ute|utility|pick-?up|convertible|cab|people\s+mover|mpv)\b", re.I
)
MORE_SUV_MODELS = {
    "range rover sport",
    "range rover",
    "defender",
    "discovery",
    "h2",
    "h9",
    "model y",
    "model x",
    "sealion 6",
    "sealion 7",
    "atto 3",
    "ev6",
    "ev5",
    "ev9",
    "ev3",
    "ioniq 5",
    "levante",
    "x6",
    "x7",
    "dbx",
    "captiva",
    "tank 300",
    "jolion",
    "h6",
    "outlander phev",
    "eclipse cross phev",
    "rav4 hybrid",
    "harrier hybrid",
    "kluger",
    "c40",
    "ex30",
    "q4",
    "enyaq",
}


def is_suv(body: str | None, model: str | None) -> bool | None:
    """True = SUV/crossover, False = definitely another body type, None = cannot tell (shown nowhere, never rejected)."""
    b = (body or "").lower()
    if "suv" in b or "crossover" in b or "4x4" in b:
        return True
    m = re.sub(r"\s+", " ", (model or "").lower().strip())
    models = SUV_MODELS | MORE_SUV_MODELS
    if m in models or any(f" {k} " in f" {m} " for k in models if len(k) >= 2):
        return True  # also matches "HAVAL Jolion" -> "jolion", "RAV4 Hybrid" -> "rav4"
    if b and NON_SUV_ONLY_BODY.search(b):
        return False
    return None  # e.g. "Station Wagon" with a model we do not know: unknown, not rejected


def evaluate(mi: MatchInput) -> MatchResult:
    """Three-level classification (docs/MATCHING.md):
    confirmed - basics met, verified active, drive-away price known and within budget, all mandatory equipment evidenced;
    potential - basics met, verified active, advertised price within budget, no confirmed mandatory failure,
                but equipment and/or on-road costs remain uncertain after research (listed separately, never as confirmed);
    rejected  - a confirmed mandatory failure (incl. sold/expired/withdrawn, confirmed missing equipment).
    Listings whose basic facts or availability are unverified are neither confirmed nor potential.
    """
    hard: list[str] = []
    basic_unknown: list[str] = []
    availability: list[str] = []
    unc: list[str] = []
    if mi.status in ("sold", "expired", "withdrawn"):
        hard.append(f"listing no longer advertised ({mi.status})")
    elif mi.status != "active":
        availability.append(f"availability not verified ({mi.status})")
    elif mi.verified_at is None or (mi.now - mi.verified_at).total_seconds() > mi.verify_max_age_hours * 3600:
        availability.append("listing not verified recently")
    if mi.region is None:
        basic_unknown.append("location unknown")
    elif mi.region.strip().lower() != "auckland":
        hard.append(f"not in Auckland ({mi.region})")
    suv = is_suv(mi.body, mi.model)
    if suv is False:
        hard.append(f"not an SUV/crossover ({mi.body})")
    elif suv is None:
        basic_unknown.append("body type unknown")
    if mi.year is None:
        basic_unknown.append("manufacturing year unknown")
    elif mi.year < mi.min_year:
        hard.append(f"year {mi.year} older than {mi.min_year}")
    total = total_price(mi.price_nzd, mi.orc_nzd, mi.orc_included, mi.extra_fee_allowance_nzd)
    if mi.price_nzd is None:
        basic_unknown.append("price unknown")
    elif mi.price_nzd > mi.max_price_nzd:
        hard.append(f"price {mi.price_nzd} above budget {mi.max_price_nzd}")
    elif total is None:
        unc.append("on-road costs unknown")
    elif total > mi.max_price_nzd:
        hard.append(f"drive-away {total} above budget {mi.max_price_nzd}")
    for f in MANDATORY:
        ev = mi.evidence[f]
        if ev.status == "absent":
            hard.append(f"{LABELS[f]}: not fitted ({ev.evidence[:80]})")
        elif ev.status != "confirmed":
            unc.append(f"{LABELS[f]} not verified")
        elif ev.confidence != "high":
            unc.append(f"{LABELS[f]} only indirectly evidenced")
    if hard:
        return MatchResult("rejected", hard + basic_unknown + availability, total, uncertainties=unc)
    if basic_unknown:
        return MatchResult("unverified", basic_unknown + availability, total, uncertainties=unc)
    if availability:
        return MatchResult("availability_unknown", availability, total, uncertainties=unc)
    if unc:
        return MatchResult("potential", [], total, score(mi, total), unc)
    return MatchResult("confirmed", [], total, score(mi, total))


def score(mi: MatchInput, total: int | None) -> float:
    s = 0.0
    s += WEIGHTS["reliability"] * RELIABILITY_ASSESSMENT.get(mi.reliability or "", RELIABILITY_NEUTRAL)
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
