"""Suitability score and evidence completeness (owner requirements, upgrade 2026-12-01; docs/MATCHING.md §Scoring).

Eligibility (mandatory rules) is decided in matching.evaluate(); this module only ranks vehicles that are already
eligible or potentially eligible. A high score never overrides a mandatory rule.

Rubric (weights sum to 100):
  reliability 25 · maintenance/repair cost 20 · ride stability ("đầm chắc") 15 · NVH/comfort 10 · interior 10 ·
  space 10 · additional technology 5 · odometer and value 5.
HEV/PHEV is mandatory and earns no points by itself.

Each dimension is a value in [0, 1] taken ONLY from evidence:
  - reliability, cost, stability, NVH, interior: cited Vehicle Knowledge Database characteristics of the identified
    variant (category/key "assessment"); subjective reviews are stored with subjective=1 and still need a source;
  - space: sourced body dimensions compared with the reference (Evoque 2013 TD4);
  - technology: listing/knowledge evidence for LKA (else LDW), 360° camera, HUD, premium audio;
  - odometer and value: the listing's odometer and advertised price vs the budget.
A dimension without evidence is UNKNOWN: it counts as the neutral midpoint 0.5 in the score (neither poor nor good)
and does not count towards evidence completeness. Both numbers are shown separately.
"""

from __future__ import annotations

from dataclasses import dataclass, field

WEIGHTS: dict[str, int] = {
    "reliability": 25,
    "running_cost": 20,
    "stability": 15,
    "nvh": 10,
    "interior": 10,
    "space": 10,
    "technology": 5,
    "km_value": 5,
}
LABELS_VI = {
    "reliability": "Độ tin cậy",
    "running_cost": "Chi phí bảo dưỡng/sửa chữa",
    "stability": "Độ đầm chắc/ổn định",
    "nvh": "Độ êm (NVH)",
    "interior": "Nội thất",
    "space": "Không gian",
    "technology": "Công nghệ bổ sung",
    "km_value": "Km và giá trị",
}
NEUTRAL = 0.5
# Allowed assessment values per evidence category (knowledge characteristics, category -> key "assessment").
ASSESSMENT = {
    "reliability": {"good": 0.85, "average": 0.5, "concerns": 0.2},
    "running_cost": {"low": 0.85, "average": 0.5, "high": 0.2},
    "stability": {"good": 0.85, "average": 0.5, "poor": 0.2},
    "nvh": {"good": 0.85, "average": 0.5, "poor": 0.2},
    "interior": {"good": 0.85, "average": 0.5, "poor": 0.2},
}
# Technology bonuses (LKA ranks above LDW; the same lane function is never counted twice).
TECH_POINTS = {"lane_keep_assist": 0.4, "lane_departure_warning": 0.2, "camera_360": 0.2, "hud": 0.2, "premium_audio": 0.2}


@dataclass
class ScoreResult:
    fit: float  # 0..100, unknown dimensions at the neutral midpoint
    completeness: float  # 0..100, share of the weight that is backed by evidence
    parts: dict[str, dict] = field(default_factory=dict)  # dimension -> {value|None, weight, basis}


def _space(dims: dict | None, ref: dict) -> tuple[float | None, str]:
    if not dims:
        return None, "body dimensions not sourced"
    rel = (dims["length_mm"] / ref["length_mm"] - 1) + (dims["wheelbase_mm"] / ref["wheelbase_mm"] - 1)
    v = max(0.0, min(1.0, NEUTRAL + rel * 2.5))
    return (
        v,
        f"length {dims['length_mm']} / wheelbase {dims['wheelbase_mm']} mm vs Evoque {ref['length_mm']}/{ref['wheelbase_mm']}",
    )


def _technology(confirmed: set[str]) -> tuple[float | None, str]:
    pts, used = 0.0, []
    if "lane_keep_assist" in confirmed or "lane_centering" in confirmed:
        pts += TECH_POINTS["lane_keep_assist"]
        used.append("LKA")
    elif "lane_departure_warning" in confirmed:
        pts += TECH_POINTS["lane_departure_warning"]
        used.append("LDW")
    for f, name in (("camera_360", "360° camera"), ("hud", "HUD"), ("premium_audio", "premium audio")):
        if f in confirmed:
            pts += TECH_POINTS[f]
            used.append(name)
    if not used:
        return None, "no optional technology evidenced (unknown, not absent)"
    # evidence only ever raises the value above the neutral midpoint (absence of evidence is not penalised)
    return NEUTRAL + NEUTRAL * min(1.0, pts), "evidenced: " + ", ".join(used)


def _km_value(odometer_km: int | None, price: int | None, max_price: int, preferred_max_km: int) -> tuple[float | None, str]:
    if odometer_km is None or price is None or not max_price:
        return None, "odometer or price unknown"
    km = (
        1.0 - odometer_km / preferred_max_km * 0.5
        if odometer_km <= preferred_max_km
        else max(0.0, 0.5 - (odometer_km - preferred_max_km) / preferred_max_km * 0.5)
    )
    value = max(0.0, min(1.0, 1.0 - price / max_price))
    return round((km * 0.7 + value * 0.3), 4), f"{odometer_km} km (preferred < {preferred_max_km}), price {price} of {max_price}"


def score(
    *,
    characteristics: dict[tuple[str, str], dict],
    dims: dict | None,
    reference: dict,
    confirmed_features: set[str],
    odometer_km: int | None,
    price_nzd: int | None,
    max_price_nzd: int,
    preferred_max_km: int,
) -> ScoreResult:
    parts: dict[str, dict] = {}
    for dim in ("reliability", "running_cost", "stability", "nvh", "interior"):
        c = characteristics.get((dim, "assessment"))
        v = ASSESSMENT[dim].get(str(c.get("value"))) if c else None
        basis = f"{c['value']} ({c.get('source')})" if v is not None else "no cited evidence yet"
        parts[dim] = {"value": v, "basis": basis}
    parts["space"] = dict(zip(("value", "basis"), _space(dims, reference), strict=True))
    parts["technology"] = dict(zip(("value", "basis"), _technology(confirmed_features), strict=True))
    parts["km_value"] = dict(
        zip(("value", "basis"), _km_value(odometer_km, price_nzd, max_price_nzd, preferred_max_km), strict=True)
    )
    fit = sum(WEIGHTS[k] * (p["value"] if p["value"] is not None else NEUTRAL) for k, p in parts.items())
    completeness = sum(WEIGHTS[k] for k, p in parts.items() if p["value"] is not None)
    for k, p in parts.items():
        p["weight"] = WEIGHTS[k]
    return ScoreResult(round(fit, 1), float(completeness), parts)


__all__ = ["WEIGHTS", "LABELS_VI", "ScoreResult", "score"]
