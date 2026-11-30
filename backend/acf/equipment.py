"""Equipment verification: evidence-based, never inferred from make/model names alone.

Evidence sources, in order:
1. The individual listing (dealer feature list, title, description) — explicit, specific wording only.
2. The curated knowledge base (acf/data/equipment_kb.json): standard equipment for an exact
   make/model/year range/grade/market, each entry with a cited source. Only entries with
   confidence 'high' can confirm a mandatory feature.

Deliberate non-equivalences (see docs/MATCHING.md):
- "Cruise Control" is NOT Adaptive Cruise Control.
- "Parking sensors" / "reversing camera" are NOT Blind Spot Monitoring.
- "Forward collision warning" is NOT Autonomous Emergency Braking.
- "Navigation" / "Apple CarPlay" / "Bluetooth" are NOT proof of a touchscreen.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

MANDATORY = ("touchscreen", "adaptive_cruise", "blind_spot", "aeb")
OPTIONAL = (
    "apple_carplay",
    "android_auto",
    "lane_keep_assist",
    "lane_departure_warning",
    "lane_centering",
    "camera_360",
    "hud",
    "premium_audio",
    "sunroof",
    "electric_seats",
    "memory_seats",
    "leather",
)

# Can be fitted after manufacture (aftermarket head units): "not standard" means unknown, not absent.
RETROFITTABLE = {"touchscreen", "apple_carplay", "android_auto", "premium_audio"}

LABELS = {
    "touchscreen": "Touchscreen infotainment",
    "adaptive_cruise": "Adaptive Cruise Control",
    "blind_spot": "Blind Spot Monitoring",
    "aeb": "Autonomous Emergency Braking",
}

# (feature, pattern, confidence). Patterns are case-insensitive and matched on word boundaries.
_POSITIVE: list[tuple[str, str, str]] = [
    ("touchscreen", r"touch[\s-]?screen|touch[\s-]panel|touch[\s-]display", "high"),
    (
        "adaptive_cruise",
        r"adaptive\s+cruise|radar\s+cruise|active\s+cruise\s+control|intelligent\s+cruise|"
        r"smart\s+cruise|distance[\s-]control(led)?\s+cruise|all[\s-]speed\s+(range\s+)?(following\s+)?cruise|"
        r"(?-i:\bACC\b)|pro\s?pilot|mazda\s+radar\s+cruise|(?-i:\bMRCC\b)|(?-i:\bDRCC\b)",
        "high",
    ),
    ("adaptive_cruise", r"honda\s+sensing|eyesight", "medium"),
    (
        "blind_spot",
        r"blind[\s-]?spot|(?-i:\bBSM\b)|(?-i:\bBLIS\b)|(?-i:\bBSW\b)|(?-i:\bBSI\b)|rear\s+vehicle\s+monitor(ing)?|(?-i:\bRVM\b)|"
        r"rear\s+vehicle\s+detection|(?-i:\bSRVD\b)|side\s+vision\s+assist",
        "high",
    ),
    (
        "aeb",
        r"autonomous\s+emergency\s+brak|automatic\s+emergency\s+brak|emergency\s+brak(e|ing)|(?-i:\bAEB\b)|"
        r"pre[\s-]?collision\s+brak|collision\s+mitigation\s+brak|(?-i:\bCMBS\b)|smart\s+city\s+brake|(?-i:\bSCBS\b)|"
        r"forward\s+collision\s+mitigation|(?-i:\bFCM\b)|intelligent\s+emergency\s+brak|collision\s+avoidance\s+brak|"
        r"smart\s+brake\s+support|(?-i:\bSBS\b)|autonomous\s+brak",
        "high",
    ),
    ("aeb", r"pre[\s-]?collision\s+(safety\s+)?system|(?-i:\bPCS\b)|honda\s+sensing|eyesight|safety\s+sense", "medium"),
    ("apple_carplay", r"apple\s*car\s*play", "high"),
    ("android_auto", r"android\s*auto", "high"),
    ("lane_keep_assist", r"lane\s+keep(ing)?\s+assist|(?-i:\bLKA\b)|(?-i:\bLKAS\b)", "high"),
    ("lane_departure_warning", r"lane\s+departure|(?-i:\bLDW\b)|(?-i:\bLDA\b)", "high"),
    ("lane_centering", r"lane\s+(centring|centering|trace)|lane\s+tracing", "high"),
    (
        "camera_360",
        r"360[\s°-]*(degree\s+)?(camera|view|monitor)|around\s+view|surround\s+view|panoramic\s+view\s+monitor|multi[\s-]?terrain\s+monitor",
        "high",
    ),
    ("hud", r"head[\s-]?up\s+display|(?-i:\bHUD\b)|active\s+driving\s+display", "high"),
    ("premium_audio", r"(?-i:\bJBL\b)|\bBose\b|mark\s+levinson|harman|premium\s+(audio|sound)|rockford", "high"),
    ("sunroof", r"sun[\s-]?roof|moon[\s-]?roof|panoramic\s+roof|glass\s+roof", "high"),
    ("electric_seats", r"(electric|power)(ed)?\s+(adjust(able)?\s+)?(driver'?s?\s+)?seats?", "high"),
    ("memory_seats", r"memory\s+seats?|seat\s+memory|memory\s+(driver|function)", "high"),
    ("leather", r"\bleather\b", "high"),
]
_NEGATION = re.compile(r"\b(no|without|not\s+(fitted|equipped|included)|non)\b[\s\w-]{0,12}$", re.I)
_COMPILED = [(f, re.compile(p, re.I), c) for f, p, c in _POSITIVE]


@dataclass
class Evidence:
    feature: str
    status: str  # confirmed | absent | unknown
    source: str  # listing_features | listing_description | knowledge_base | none
    evidence: str
    confidence: str  # high | medium | low | none


def _scan(text: str, source: str) -> dict[str, Evidence]:
    found: dict[str, Evidence] = {}
    for feature, rx, conf in _COMPILED:
        for m in rx.finditer(text):
            before = text[max(0, m.start() - 20) : m.start()]
            snippet = text[max(0, m.start() - 30) : m.end() + 30].replace("\n", " ").strip()
            if _NEGATION.search(before):
                ev = Evidence(feature, "absent", source, snippet, conf)
            else:
                ev = Evidence(feature, "confirmed", source, snippet, conf)
            cur = found.get(feature)
            rank = {"high": 2, "medium": 1, "low": 0}
            if (
                cur is None
                or (ev.status == "absent" and cur.status != "absent")
                or (ev.status == cur.status and rank[ev.confidence] > rank[cur.confidence])
            ):
                found[feature] = ev
            break
    return found


@lru_cache(maxsize=1)
def knowledge_base() -> list[dict]:
    raw = resources.files("acf.data").joinpath("equipment_kb.json").read_text(encoding="utf-8")
    return json.loads(raw)["entries"]


def kb_lookup(make: str | None, model: str | None, year: int | None, variant: str | None, market: str) -> list[dict]:
    if not (make and model and year):
        return []
    out = []
    for e in knowledge_base():
        if e["make"].lower() != make.lower() or e["model"].lower() != (model or "").lower():
            continue
        if not (e["year_from"] <= year <= e["year_to"]) or e["market"] != market:
            continue
        grade = e.get("grade_regex")
        if grade and not re.search(grade, variant or "", re.I):
            continue
        out.append(e)
    return out


def evaluate(
    *,
    title: str,
    features: list[str],
    description: str,
    make: str | None,
    model: str | None,
    year: int | None,
    variant: str | None,
    market: str,
) -> dict[str, Evidence]:
    """Return per-feature evidence for mandatory and optional features."""
    result: dict[str, Evidence] = {}
    feat_text = "\n".join(features)
    from_features = _scan(feat_text, "listing_features")
    from_desc = _scan(title + "\n" + description, "listing_description")
    kb = kb_lookup(make, model, year, variant, market)
    for feature in MANDATORY + OPTIONAL:
        ev = from_features.get(feature) or from_desc.get(feature)
        if ev is None or ev.status == "unknown":
            for e in kb:
                val = e["features"].get(feature)
                if val is True:
                    ev = Evidence(
                        feature,
                        "confirmed",
                        "knowledge_base",
                        f"{e['source']} ({e['source_url']}, retrieved {e['retrieved']})",
                        e["confidence"],
                    )
                    break
                if val is False:
                    ev = Evidence(
                        feature,
                        "unknown" if feature in RETROFITTABLE else "absent",
                        "knowledge_base",
                        f"not standard: {e['source']} ({e['source_url']})",
                        e["confidence"],
                    )
                    break
        result[feature] = ev or Evidence(feature, "unknown", "none", "no explicit evidence found", "none")
    return result


def mandatory_confirmed(evs: dict[str, Evidence]) -> tuple[bool, list[str]]:
    """Mandatory features need status 'confirmed' with HIGH confidence (medium = package-name inference)."""
    problems = []
    for f in MANDATORY:
        ev = evs[f]
        if ev.status == "absent":
            problems.append(f"{LABELS[f]}: not fitted ({ev.evidence[:80]})")
        elif ev.status != "confirmed":
            problems.append(f"{LABELS[f]}: not verified")
        elif ev.confidence != "high":
            problems.append(f"{LABELS[f]}: only indirect evidence ({ev.evidence[:60]})")
    return (not problems, problems)
