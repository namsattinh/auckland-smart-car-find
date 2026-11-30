"""Equipment verification: evidence-based, never inferred from make/model names alone.

Evidence sources, in order:
1. The individual listing (dealer feature list, title, description) — explicit, specific wording only.
2. The Vehicle Knowledge Database (acf/data/vehicle_knowledge.json, see knowledge.py): standard equipment for an exact
   make/model/year range/grade/market, each entry with a cited source. Only entries with
   confidence 'high' can confirm a mandatory feature.

Deliberate non-equivalences (see docs/MATCHING.md):
- "Cruise Control" is NOT Adaptive Cruise Control.
- "Parking sensors" / "reversing camera" are NOT Blind Spot Monitoring.
- "Forward collision warning" is NOT Autonomous Emergency Braking.
- "Navigation" / "Apple CarPlay" / "Bluetooth" are NOT proof of a touchscreen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from acf import knowledge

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
        r"smart\s+brake\s+support|(?-i:\bSBS\b)|autonomous\s+brak|"
        # Hyundai/Kia name for their AEB; official manuals: "Emergency braking ... braking is assisted with strong braking
        # power" (ownersmanual.kia.com MQ4 t00434, ownersmanual.hyundai.com SX2HEV id1ebffc4df2e). "FCA" alone is not
        # used: it is ambiguous on multi-brand dealer pages (Fiat Chrysler Automobiles).
        r"forward\s+collision[\s-]+avoidance",
        "high",
    ),
    ("aeb", r"pre[\s-]?collision\s+(safety\s+)?system|(?-i:\bPCS\b)|honda\s+sensing|eyesight|safety\s+sense", "medium"),
    ("apple_carplay", r"apple\s*car\s*play", "high"),
    ("android_auto", r"android\s*auto", "high"),
    ("lane_keep_assist", r"lane\s+keep(ing)?\s+assist|(?-i:\bLKA\b)|(?-i:\bLKAS\b)", "high"),
    ("lane_departure_warning", r"lane\s+departure|(?-i:\bLDW\b)|(?-i:\bLDA\b)", "high"),
    (
        "lane_centering",
        r"lane\s+(centring|centering|trace)|lane\s+tracing|lane\s+following\s+assist|highway\s+driving\s+assist",
        "high",
    ),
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


# Individual-vehicle equipment states (V2)
PRESENT = "CONFIRMED_PRESENT"  # the listing itself states it (explicit wording)
ABSENT = "CONFIRMED_ABSENT"  # listing says not fitted, or variant knowledge says NOT_AVAILABLE (non-retrofittable)
INFERRED = "INFERRED_FROM_STANDARD_SPECIFICATION"  # exact variant standard equipment (official source)
UNKNOWN = "UNKNOWN"


@dataclass
class Evidence:
    feature: str
    status: str  # confirmed | absent | unknown   (compact view of `state`)
    source: str  # listing_features | listing_description | knowledge_base | none
    evidence: str
    confidence: str  # high | medium | low | none
    state: str = UNKNOWN
    variant_id: str | None = None


def _scan(text: str, source: str) -> dict[str, Evidence]:
    found: dict[str, Evidence] = {}
    for feature, rx, conf in _COMPILED:
        for m in rx.finditer(text):
            before = text[max(0, m.start() - 20) : m.start()]
            snippet = text[max(0, m.start() - 30) : m.end() + 30].replace("\n", " ").strip()
            if _NEGATION.search(before):
                ev = Evidence(feature, "absent", source, snippet, conf, ABSENT)
            else:
                ev = Evidence(feature, "confirmed", source, snippet, conf, PRESENT)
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


def _from_fact(feature: str, fact: knowledge.EquipmentFact) -> Evidence | None:
    ref = f"{fact.evidence} [variant {fact.variant_id}; source {fact.source_url or fact.source_id}]"
    if fact.state == "STANDARD":
        return Evidence(feature, "confirmed", "knowledge_base", ref, fact.confidence, INFERRED, fact.variant_id)
    if fact.state == "NOT_AVAILABLE":
        if feature in RETROFITTABLE:  # could still be fitted later (aftermarket head unit)
            return Evidence(
                feature,
                "unknown",
                "knowledge_base",
                "not factory-fitted on this variant; aftermarket possible. " + ref,
                fact.confidence,
                UNKNOWN,
                fact.variant_id,
            )
        return Evidence(
            feature, "absent", "knowledge_base", "not available on this variant. " + ref, fact.confidence, ABSENT, fact.variant_id
        )
    if fact.state == "OPTIONAL":
        return Evidence(
            feature,
            "unknown",
            "knowledge_base",
            "optional on this variant; needs evidence for this vehicle. " + ref,
            "none",
            UNKNOWN,
            fact.variant_id,
        )
    return Evidence(feature, "unknown", "knowledge_base", ref, "none", UNKNOWN, fact.variant_id)


def evaluate_full(
    *,
    title: str,
    features: list[str],
    description: str,
    make: str | None,
    model: str | None,
    year: int | None,
    variant: str | None,
    market: str,
    data: dict | None = None,
) -> tuple[dict[str, Evidence], knowledge.VariantMatch, dict[str, knowledge.EquipmentFact]]:
    """Per-feature evidence from (1) the listing itself, (2) exact-variant knowledge. Missing ad text never means absent."""
    result: dict[str, Evidence] = {}
    from_features = _scan("\n".join(features), "listing_features")
    from_desc = _scan(title + "\n" + description, "listing_description")
    vm = knowledge.match(make, model, year, variant, market, data)
    facts = knowledge.equipment(vm, data) if vm.variants else {}
    for feature in MANDATORY + OPTIONAL:
        ev = from_features.get(feature) or from_desc.get(feature)
        kb = _from_fact(feature, facts[feature]) if feature in facts else None
        if ev is not None and ev.state == ABSENT:
            pass  # the listing explicitly says it is not fitted (e.g. removed/never fitted)
        elif kb is not None and kb.state == ABSENT and (ev is None or ev.confidence != "high"):
            ev = kb
        elif ev is None or ev.confidence != "high":
            if kb is not None and kb.state == INFERRED:
                ev = kb
            elif ev is None and kb is not None:
                ev = kb
        result[feature] = ev or Evidence(
            feature, "unknown", "none", "no evidence in listing or variant knowledge", "none", UNKNOWN
        )
    return result, vm, facts


def evaluate(**kw) -> dict[str, Evidence]:
    return evaluate_full(**kw)[0]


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
