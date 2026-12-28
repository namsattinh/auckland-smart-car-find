"""Where each source's yards are, for the Guide (owner request 2026-12-11): source names grouped by suburb, the groups
sorted by straight-line distance from the owner's home suburb (Forrest Hill, North Shore).

Suburb coordinates are approximate suburb centres (WGS84), good to about 1 km - enough to order the groups, never
shown as a precise distance. A source with several Auckland yards is listed under each of them. The yard suburbs come
from the source name ("Infinity Cars (Wairau Valley)") or, where the name does not say, from YARDS below (each read from
the dealer's own website, 2026-12-11). Waikato yards (Hamilton and the towns of the Waikato region, see acf/regions.py) are listed too when the source
has them (2026-12-29); yards elsewhere are not listed.
"""

from __future__ import annotations

import math
import re
import unicodedata

HOME = "Forrest Hill"

# suburb -> (latitude, longitude), approximate centre
SUBURBS: dict[str, tuple[float, float]] = {
    "Forrest Hill": (-36.7605, 174.7445),
    "Wairau Valley": (-36.7735, 174.7430),
    "Milford": (-36.7713, 174.7655),
    "Takapuna": (-36.7871, 174.7700),
    "Rosedale": (-36.7470, 174.7180),
    "North Harbour": (-36.7400, 174.7150),
    "North Shore": (-36.7800, 174.7500),
    "Belmont": (-36.8026, 174.7870),
    "Albany": (-36.7280, 174.6970),
    "Grey Lynn": (-36.8607, 174.7390),
    "Eden Terrace": (-36.8650, 174.7560),
    "Newmarket": (-36.8700, 174.7770),
    "Sandringham": (-36.8880, 174.7370),
    "Greenlane": (-36.8890, 174.7960),
    "St Johns": (-36.8740, 174.8420),
    "Ellerslie": (-36.8980, 174.8080),
    "Avondale": (-36.8960, 174.6950),
    "Mt Roskill": (-36.9100, 174.7360),
    "Mt Wellington": (-36.9050, 174.8400),
    "Panmure": (-36.8980, 174.8590),
    "Penrose": (-36.9100, 174.8150),
    "New Lynn": (-36.9090, 174.6850),
    "Sylvia Park": (-36.9170, 174.8410),
    "Onehunga": (-36.9230, 174.7850),
    "Henderson": (-36.8790, 174.6310),
    "West Auckland": (-36.8790, 174.6310),
    "Otahuhu": (-36.9470, 174.8400),
    "East Tamaki": (-36.9480, 174.8960),
    "Botany": (-36.9330, 174.9120),
    "Mangere": (-36.9680, 174.7990),
    "Papatoetoe": (-36.9730, 174.8480),
    "Manukau": (-36.9930, 174.8800),
    "Wiri": (-37.0030, 174.8650),
    "Airport": (-37.0080, 174.7850),
    "Manurewa": (-37.0230, 174.8960),
    "Takanini": (-37.0480, 174.9010),
    "Pukekohe": (-37.2000, 174.9030),
    # Waikato region (owner 2026-12-28: Hamilton and Waikato are optional regions in the Cars filter)
    "Hamilton": (-37.7870, 175.2793),
    "Te Rapa": (-37.7460, 175.2700),
    "Ngaruawahia": (-37.6560, 175.1520),
    "Te Awamutu": (-37.7670, 175.3240),
    "Cambridge": (-37.8830, 175.4700),
    "Morrinsville": (-37.6580, 175.5300),
    "Matamata": (-37.8090, 175.7740),
    "Tokoroa": (-38.2270, 175.8700),
    "Thames": (-37.1390, 175.5440),
    "Taupo": (-38.6857, 176.0702),
}
_ALIASES = {"mount wellington": "Mt Wellington", "mount roskill": "Mt Roskill", "west city": "Henderson"}

# sources whose name does not name the yard suburbs (read from each dealer's website, 2026-12-11)
YARDS: dict[str, tuple[str, ...]] = {
    "twocheapcars": ("Wairau Valley", "Greenlane", "Sylvia Park", "Henderson", "Manukau"),
    "andrewsimms": ("Newmarket", "Botany"),
    "hyundainz": ("North Shore", "Greenlane", "West Auckland", "Pukekohe"),
    "motorcom": ("Takanini", "Greenlane"),
    "aucklandpetrolheads": ("Eden Terrace",),
    "auto4u": ("Rosedale", "Penrose"),
    "cmknz": ("Onehunga",),
    "fusioncars": ("Otahuhu",),
    "justqualitycars": ("Otahuhu",),
    "aucklandminigarage": ("Newmarket",),
    "manukauautos": ("Manukau",),
    "rogergillmotors": ("Pukekohe",),
    "forthingauckland": ("Mt Wellington",),
    "fasstauto": ("Mt Wellington",),
    "bestdeal0800": ("Panmure",),
    "carsconnect": ("New Lynn",),
    "thegarage": ("Otahuhu",),
    "auracars": ("Manukau",),
}


def _plain(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().strip()


def _suburb(word: str) -> str | None:
    w = _plain(word).lower()
    w = _ALIASES.get(w, w)
    return next((k for k in SUBURBS if k.lower() == w.lower()), None)


def source_suburbs(source_id: str, name: str) -> list[str]:
    if source_id in YARDS:
        return list(YARDS[source_id])
    found: list[str] = []
    for part in re.findall(r"\(([^)]*)\)", name):
        for w in re.split(r",|;|&|\band\b", part):
            sub = _suburb(w)
            if sub and sub not in found:
                found.append(sub)
    return found


def short_name(name: str) -> str:
    """ "Infinity Cars (Wairau Valley)" -> "Infinity Cars": the group heading already says where."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", name).strip() or name


def distance_km(a: str, b: str = HOME) -> float:
    (la1, lo1), (la2, lo2) = SUBURBS[a], SUBURBS[b]
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def grouped(sources: list[tuple[str, str]]) -> list[dict]:
    """[(id, name)] -> [{"area", "distance_km", "sources": [short names]}] nearest first; unknown yards last."""
    groups: dict[str, list[str]] = {}
    other: list[str] = []
    for sid, name in sources:
        subs = source_suburbs(sid, name)
        if not subs:
            other.append(name)
        for sub in subs:
            groups.setdefault(sub, []).append(short_name(name))
    out = [
        {"area": a, "distance_km": round(distance_km(a), 1), "sources": sorted(set(n), key=str.lower)} for a, n in groups.items()
    ]
    out.sort(key=lambda g: (g["distance_km"], g["area"]))
    if other:
        out.append({"area": None, "distance_km": None, "sources": sorted(set(other), key=str.lower)})
    return out
