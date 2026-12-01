"""Owner-adjustable automatic filter (docs/REQUIREMENTS.md, owner amendment 2026-12-01).

The app shows these as drop-down checkbox lists on the Cars tab; the selection is stored on the server (user_settings.
filters_json) so it survives app restarts and drives the daily search, Refresh Now, the lists and the email.
Fixed rules that are NOT shown in the app stay mandatory: Auckland, exterior colour (no black/blue), the price
maximum from Settings (advertised price, ORC never added), verified-active listing.
"""

from __future__ import annotations

import json
import re

# Standard body styles (NZ/Trade Me style naming); "suv_evoque" is the owner's default size rule.
BODIES: dict[str, str] = {
    "suv_evoque": "SUV ≥ Evoque (SUV or equivalent at least the size of a Range Rover Evoque 2013 TD4)",
    "suv": "RV/SUV (any size)",
    "station_wagon": "Station wagon",
    "hatchback": "Hatchback",
    "sedan": "Sedan",
    "coupe": "Coupe",
    "convertible": "Convertible",
    "people_mover": "People mover",
    "ute": "Ute",
    "van": "Van",
}
SEATS: list[str] = ["2", "4", "5", "6", "7", "8+"]
FUELS: dict[str, str] = {
    "HEV": "Hybrid (HEV, full hybrid)",
    "PHEV": "Plug-in hybrid (PHEV)",
    "MHEV": "Mild hybrid",
    "PETROL": "Petrol",
    "DIESEL": "Diesel",
    "EV": "Electric (BEV)",
}
# Equipment the owner can make mandatory ("Options"); the rest stay score bonuses only.
OPTIONS: dict[str, str] = {
    "touchscreen": "Touchscreen",
    "adaptive_cruise": "Adaptive Cruise Control (ACC)",
    "blind_spot": "Blind Spot Monitoring (BSM)",
    "aeb": "Autonomous Emergency Braking (AEB)",
    "lane_keep_assist": "Lane Keep Assist (LKA)",
    "lane_departure_warning": "Lane Departure Warning (LDW)",
    "camera_360": "360° camera",
    "hud": "Head-up display (HUD)",
    "premium_audio": "Premium audio",
    "apple_carplay": "Apple CarPlay",
    "android_auto": "Android Auto",
    "sunroof": "Sunroof",
    "leather": "Leather seats",
    "electric_seats": "Electric seats",
}
MANDATORY_DEFAULT = ["touchscreen", "adaptive_cruise", "blind_spot", "aeb"]


def defaults(min_year: int = 2016) -> dict:
    return {
        "bodies": ["suv_evoque"],
        "seats": ["5", "7"],
        "year_from": min_year,
        "year_to": None,  # Any
        "fuels": ["HEV", "PHEV"],
        "options": list(MANDATORY_DEFAULT),
        "km_from": 0,
        "km_to": 100_000,
    }


class FilterError(ValueError):
    pass


def validate(f: dict, *, this_year: int) -> dict:
    """Normalised copy or FilterError (Vietnamese messages are produced by the app; these are short codes)."""
    out = defaults()
    for key, allowed in (("bodies", BODIES), ("seats", SEATS), ("fuels", FUELS), ("options", OPTIONS)):
        v = f.get(key, out[key])
        if not isinstance(v, list) or any(x not in allowed for x in v):
            raise FilterError(f"{key}: unknown value")
        if key in ("bodies", "seats", "fuels") and not v:
            raise FilterError(f"{key}: choose at least one")
        out[key] = [x for x in (list(allowed) if isinstance(allowed, dict) else allowed) if x in v]  # canonical order
    for lo, hi, lim_lo, lim_hi in (("year_from", "year_to", 1990, this_year + 1), ("km_from", "km_to", 0, 1_000_000)):
        a, b = f.get(lo, out[lo]), f.get(hi, out[hi])
        for name, x in ((lo, a), (hi, b)):
            if x is not None and (not isinstance(x, int) or isinstance(x, bool) or not lim_lo <= x <= lim_hi):
                raise FilterError(f"{name}: out of range")
        if a is not None and b is not None and a > b:
            raise FilterError(f"{lo} > {hi}")
        out[lo], out[hi] = a, b
    return out


def load(raw: str | None, min_year: int = 2016) -> dict:
    if not raw:
        return defaults(min_year)
    try:
        return {**defaults(min_year), **json.loads(raw)}
    except ValueError:
        return defaults(min_year)


# ---- facts of one listing ---------------------------------------------------------------------------
_BODY_RX = [
    ("people_mover", r"people\s*mover|\bmpv\b|minivan"),
    ("ute", r"\but(e|ility)\b|pick-?up|double\s+cab|\bcab\b"),
    ("van", r"\bvan\b"),
    ("convertible", r"convertible|cabriolet|roadster"),
    ("coupe", r"\bcoupe\b|coupé"),
    ("sedan", r"\bsedan\b|\bsaloon\b"),
    ("hatchback", r"\bhatch(back)?\b"),
    ("station_wagon", r"station\s*wagon|\bwagon\b|estate|touring"),
]


def body_category(body: str | None, suv: bool | None) -> str | None:
    """Standard body style of the listing (SUV recognition from matching.is_suv, brand-neutral)."""
    if suv:
        return "suv"
    b = (body or "").lower()
    for cat, rx in _BODY_RX:
        if re.search(rx, b):
            return cat
    return None


_SEATS_RX = re.compile(r"\b(\d{1,2})\s*[-\s]?(seats?|seater|seaters)\b", re.I)


def seats(body: str | None, title: str | None, variant: str | None) -> int | None:
    """Seat count stated by the listing itself (body field '7 seats', title '7 Seater'); None if not stated."""
    for txt in (body, title, variant):
        m = _SEATS_RX.search(txt or "")
        if m and 1 <= int(m.group(1)) <= 15:
            return int(m.group(1))
    return None


def seats_allowed(n: int, allowed: list[str]) -> bool:
    return ("8+" in allowed and n >= 8) or str(n) in allowed


def fuel_category(powertrain: str, fuel: str | None) -> str | None:
    """HEV | PHEV | MHEV | PETROL | DIESEL | EV | None (unknown / hybrid of unverified type)."""
    if powertrain == "FULL_HEV":
        return "HEV"
    if powertrain in ("PHEV", "MHEV"):
        return powertrain
    if powertrain == "NOT_HYBRID":
        return {"petrol": "PETROL", "diesel": "DIESEL", "electric": "EV"}.get((fuel or "").lower())
    return None


__all__ = [
    "BODIES",
    "SEATS",
    "FUELS",
    "OPTIONS",
    "MANDATORY_DEFAULT",
    "defaults",
    "validate",
    "load",
    "FilterError",
    "body_category",
    "seats",
    "seats_allowed",
    "fuel_category",
]
