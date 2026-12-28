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

from acf import colour
from acf import filters as filters_mod
from acf import regions as regions_mod
from acf.equipment import LABELS, MANDATORY, Evidence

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

# Suitability scoring lives in acf/scoring.py (evidence-only rubric; no brand, origin or model-name estimates).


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
    reliability: str | None = None  # kept for compatibility; scoring reads `characteristics`
    # upgrade 2026-12-01
    powertrain: str = (
        "UNKNOWN"  # FULL_HEV | PHEV | MHEV | NOT_HYBRID | HYBRID_UNVERIFIED | UNKNOWN (knowledge.classify_powertrain)
    )
    powertrain_note: str = ""
    size: str = "unknown"  # pass | fail | unknown (knowledge.size_vs_reference)
    size_note: str = ""
    dims: dict | None = None
    reference: dict | None = None
    characteristics: dict = field(default_factory=dict)
    colour: str | None = None  # the listing's own exterior colour text (acf/colour.py)
    seats: int | None = None  # seat count stated by the listing (acf/filters.py)
    filters: dict | None = None  # owner filter (acf/filters.py); None = defaults
    availability_note: str | None = None  # set for sources that cannot be re-checked: never confirmed
    origin: str | None = None  # AMERICAS | EU | JP | KR | CN | None (filters.origin: the brand's home region)
    engine_cc: int | None = None  # engine size stated by the listing (filters.engine_cc)


@dataclass
class MatchResult:
    classification: str  # confirmed | potential | rejected | unverified (basic facts unknown) | availability_unknown
    reasons: list[str] = field(default_factory=list)  # why rejected / why not shown
    total_price_nzd: int | None = None  # advertised price + ORC when ORC is known (display only, never eligibility)
    score: float | None = None  # suitability (0..100), unknown dimensions at the neutral midpoint
    uncertainties: list[str] = field(default_factory=list)  # what keeps a potential match from being confirmed
    completeness: float | None = None  # evidence completeness of the score (0..100)
    score_parts: dict = field(default_factory=dict)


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


HYBRID_OK = ("FULL_HEV", "PHEV")
POWERTRAIN_LABEL = {
    "MHEV": "mild hybrid (not accepted)",
    "NOT_HYBRID": "not a hybrid",
    "HYBRID_UNVERIFIED": "hybrid type (full/plug-in vs mild) not verified",
    "UNKNOWN": "powertrain (HEV/PHEV) not verified",
}


def evaluate(mi: MatchInput) -> MatchResult:
    """Eligibility (docs/MATCHING.md, upgrade 2026-12-01). Mandatory: Auckland; selected body style (the Evoque size
    rule was dropped by the owner on 2026-12-07); year >= min; advertised price <= max (ORC not added or
    subtracted); full hybrid (HEV) or plug-in hybrid (PHEV); touchscreen, ACC, BSM and AEB each evidenced; verified
    currently advertised.
    confirmed - every mandatory rule evidenced;
    potential - no evidenced failure, basics known, verified active, but some mandatory item not yet evidenced;
    rejected  - an evidenced failure of a mandatory rule (incl. sold/expired/withdrawn).
    Listings whose basic facts or availability are unverified are neither confirmed nor potential."""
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
    flt = mi.filters or filters_mod.defaults(mi.min_year)
    if mi.region is None:
        basic_unknown.append("location unknown")
    elif regions_mod.canonical(mi.region) not in set(flt.get("regions") or regions_mod.DEFAULT):
        hard.append(f"not in the selected regions ({mi.region})")
    _body_rule(mi, flt, hard, basic_unknown, unc)
    if mi.seats is None:
        unc.append("Seats not verified")
    elif not filters_mod.seats_allowed(mi.seats, flt["seats"]):
        hard.append(f"{mi.seats} seats not selected")
    # owner 2026-12-09: only the colour list in the filter decides (no "colour not verified" item any more)
    bad_colour = colour.check(mi.colour, flt.get("colour_mode", "exclude"), flt.get("colours", ["black", "blue"]))
    if bad_colour:
        hard.append(bad_colour)
    if mi.year is None:
        basic_unknown.append("manufacturing year unknown")
    elif flt["year_from"] is not None and mi.year < flt["year_from"]:
        hard.append(f"year {mi.year} older than {flt['year_from']}")
    elif flt["year_to"] is not None and mi.year > flt["year_to"]:
        hard.append(f"year {mi.year} newer than {flt['year_to']}")
    if mi.odometer_km is None:
        unc.append("Odometer not verified")
    elif (flt["km_from"] is not None and mi.odometer_km < flt["km_from"]) or (
        flt["km_to"] is not None and mi.odometer_km > flt["km_to"]
    ):
        hard.append(f"odometer {mi.odometer_km} km outside {flt['km_from'] or 0}-{flt['km_to'] or 'any'} km")
    if mi.price_nzd is None:
        basic_unknown.append("price unknown")
    elif mi.price_nzd > mi.max_price_nzd:
        hard.append(f"price {mi.price_nzd} above maximum {mi.max_price_nzd}")
    elif flt.get("price_from") and mi.price_nzd < flt["price_from"]:
        hard.append(f"price {mi.price_nzd} below minimum {flt['price_from']}")
    _fuel_rule(mi, flt, hard, unc)
    origins = flt.get("origins")
    if origins:
        if mi.origin is None:
            unc.append("Country of origin not verified")
        elif mi.origin not in origins:
            hard.append(f"origin {filters_mod.ORIGINS[mi.origin]} not selected ({mi.make})")
    emin = flt.get("engine_min_l")
    if emin is not None and filters_mod.fuel_category(mi.powertrain, mi.fuel) != "EV":  # a BEV has no engine
        if mi.engine_cc is None:
            unc.append("Engine size not verified")
        elif filters_mod.nominal_litres(mi.engine_cc) < float(emin):
            hard.append(f"engine {filters_mod.nominal_litres(mi.engine_cc):.1f} L below {float(emin):.1f} L")
    if mi.availability_note:
        unc.append(mi.availability_note)
    for f in flt["options"]:
        ev = mi.evidence.get(f)
        label = LABELS.get(f) or filters_mod.OPTIONS.get(f, f)
        if ev is None or ev.status != "confirmed":
            if ev is not None and ev.status == "absent":
                hard.append(f"{label}: not fitted ({ev.evidence[:80]})")
            else:
                unc.append(f"{label} not verified")
        elif ev.confidence != "high":
            unc.append(f"{label} only indirectly evidenced")
    total = total_price(mi.price_nzd, mi.orc_nzd, mi.orc_included, 0)
    if hard:
        return MatchResult("rejected", hard + basic_unknown + availability, total, uncertainties=unc)
    if basic_unknown:
        return MatchResult("unverified", basic_unknown + availability, total, uncertainties=unc)
    if availability:
        return MatchResult("availability_unknown", availability, total, uncertainties=unc)
    sr = _score(mi)
    cls = "potential" if unc else "confirmed"
    return MatchResult(cls, [], total, sr.fit, unc, sr.completeness, sr.parts)


def _body_rule(mi: MatchInput, flt: dict, hard: list, basic_unknown: list, unc: list) -> None:
    """Body style from the owner's selection. A car whose body cannot be read counts as a selected SUV only when SUV-like
    dimensions are evidenced (cited length/wheelbase at least those of the 2013 Evoque)."""
    suv = is_suv(mi.body, mi.model)
    cat = filters_mod.body_category(mi.body, suv)
    allowed = set(flt["bodies"])
    if filters_mod.LEGACY_SUV_EVOQUE in allowed:  # unsaved legacy value (validated filters are already converted)
        allowed = (allowed - {filters_mod.LEGACY_SUV_EVOQUE}) | {"suv"}
    if cat is None:
        if mi.size == "pass" and "suv" in allowed:
            cat = "suv"  # SUV-equivalent space evidenced by cited dimensions
        else:
            basic_unknown.append("body type unknown")
            return
    if cat not in allowed:
        hard.append(f"body '{mi.body}' ({cat}) not selected")
        return
    # Owner decision 2026-12-07: the size rule (at least a Range Rover Evoque 2013 TD4) is no longer a selection
    # condition and no longer an open item; a stored "min_size" is accepted (older apps send it) but ignored.


def _fuel_rule(mi: MatchInput, flt: dict, hard: list, unc: list) -> None:
    allowed = set(flt["fuels"])
    cat = filters_mod.fuel_category(mi.powertrain, mi.fuel)
    if cat is not None:
        if cat not in allowed:
            hard.append(f"fuel/powertrain {cat} not selected ({mi.powertrain_note[:80]})")
        return
    hybrids = {"HEV", "PHEV", "MHEV"}
    if mi.powertrain == "HYBRID_UNVERIFIED":
        if hybrids <= allowed:
            return  # any hybrid type accepted
        if allowed & hybrids:
            unc.append(POWERTRAIN_LABEL["HYBRID_UNVERIFIED"].capitalize())
        else:
            hard.append("hybrid not selected")
        return
    unc.append(POWERTRAIN_LABEL.get(mi.powertrain, "powertrain not verified").capitalize())


def _score(mi: MatchInput):
    from acf import scoring

    confirmed = {f for f, ev in mi.evidence.items() if ev.status == "confirmed"}
    return scoring.score(
        characteristics=mi.characteristics,
        dims=mi.dims,
        reference=mi.reference or {"length_mm": 4355, "wheelbase_mm": 2660},
        confirmed_features=confirmed,
        odometer_km=mi.odometer_km,
        price_nzd=mi.price_nzd,
        max_price_nzd=mi.max_price_nzd,
        preferred_max_km=mi.preferred_max_km,
    )


def score(mi: MatchInput, total: int | None = None) -> float:
    """Suitability score (kept as a function for callers/tests); see acf/scoring.py."""
    return _score(mi).fit


__all__ = ["MANDATORY", "MatchInput", "MatchResult", "evaluate", "total_price", "is_suv", "score"]
