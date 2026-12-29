"""Which parts of New Zealand a car may be in (owner decision 2026-12-28).

Auckland is the default. The owner may also select Hamilton and the rest of Waikato in the Cars-tab filter; a car
elsewhere is still rejected. A car's region is the city or town its yard address names (see providers' _region).
"""

from __future__ import annotations

REGIONS: dict[str, str] = {
    "auckland": "Auckland",
    "hamilton": "Hamilton",
    "waikato": "Waikato (ngoài Hamilton)",
}
DEFAULT: list[str] = ["auckland"]  # the region the app shows by default (owner 2026-12-29)

# towns of the Waikato region other than Hamilton (lower case, macrons removed)
WAIKATO_TOWNS = frozenset(
    {
        "cambridge",
        "te awamutu",
        "tokoroa",
        "ngaruawahia",
        "huntly",
        "raglan",
        "otorohanga",
        "matamata",
        "morrinsville",
        "te kuiti",
        "taupo",
        "thames",
        "whitianga",
        "tirau",
        "pokeno",
    }
)


def canonical(region: str | None) -> str | None:
    """'Hamilton' -> 'hamilton', 'Cambridge' -> 'waikato', 'Auckland' -> 'auckland', 'Christchurch' -> 'other',
    unknown (None) -> None."""
    if region is None:
        return None
    r = region.strip().lower().replace("ā", "a").replace("ō", "o")
    if r == "auckland":
        return "auckland"
    if r == "hamilton":
        return "hamilton"
    if r == "waikato":  # the Cars-tab choice "Waikato (ngoài Hamilton)" (2026-12-30: was read as "other")
        return "waikato"
    if r in WAIKATO_TOWNS:
        return "waikato"
    return "other"
