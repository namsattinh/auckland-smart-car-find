"""Owner-adjustable automatic filter (docs/REQUIREMENTS.md, owner amendment 2026-12-01).

The app shows these as drop-down checkbox lists on the Cars tab; the selection is stored on the server (user_settings.
filters_json) so it survives app restarts and drives the daily search, Refresh Now, the lists and the email.
Fixed rules that are NOT shown in the app stay mandatory: Auckland and a verified-active listing. Since v3.10.0 the
exterior colour is a filter too (`colour_mode` include/exclude + `colours`, 7 basic colours; default exclude black and
blue, the long-standing rule).
"""

from __future__ import annotations

import json
import re

from acf import colour as colour_mod
from acf import regions as regions_mod

# Standard body styles (NZ/Trade Me naming). v3.3.0: the size rule is a separate filter (`min_size`), applied to every
# selected body style; the old combined choice "suv_evoque" is still accepted and converted (stored filters keep working).
LEGACY_SUV_EVOQUE = "suv_evoque"
BODIES: dict[str, str] = {
    "suv": "RV/SUV",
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
# Size rule: dropped as a selection condition by the owner on 2026-12-07 (matching ignores it). The values stay
# accepted because apps up to v3.3.5 still send "min_size".
MIN_SIZES: dict[str, str] = {
    "evoque": "At least the size of a Range Rover Evoque 2013 TD4 (length and wheelbase)",
    "any": "Any size",
}
# Country of origin = the home region of the brand (owner request 2026-12-01). "EU" covers European brands incl. UK.
ORIGINS: dict[str, str] = {
    "AMERICAS": "Americas (USA)",
    "EU": "Europe (EU + UK)",
    "JP": "Japan",
    "KR": "Korea",
    "CN": "China",
}
# Engine size in litres, single choice; a car qualifies when its nominal size is >= the choice. None = Any.
ENGINE_SIZES: list[str] = ["1.0", "1.2", "1.3", "1.4", "1.5", "1.6", "1.8", "2.0", "2.2", "2.4", "2.5", "3.0", "3.5", "4.0"]


DEFAULT_BODIES = ("suv", "station_wagon")  # owner 2026-12-07: RV/SUV + Station wagon
LEGACY_DEFAULT_BODIES = ("hatchback", "station_wagon", "suv")


def defaults(min_year: int = 2016) -> dict:
    return {
        "bodies": list(DEFAULT_BODIES),
        "min_size": "any",
        "seats": ["5", "6", "7"],
        "year_from": min_year,
        "year_to": None,  # Any
        "fuels": ["HEV", "PHEV"],
        "options": list(MANDATORY_DEFAULT),
        "km_from": 0,
        "km_to": 120_000,  # owner 2026-12-08 (was 100,000)
        "origins": ["EU", "JP", "KR"],
        "regions": list(regions_mod.DEFAULT),  # owner 2026-12-28: Auckland by default; Hamilton / Waikato optional
        "engine_min_l": "1.5",  # owner 2026-12-07 (was 2.0)
        # advertised price range (owner 2026-12-08): From 0, To 35,000; the price in Settings was removed
        "price_from": 0,
        "price_to": 35_000,
        # exterior colour (owner 2026-12-09): "exclude" = not these colours, "include" = only these ("any" = all)
        "colour_mode": colour_mod.DEFAULT_MODE,
        "colours": list(colour_mod.DEFAULT_COLOURS),
    }


class FilterError(ValueError):
    pass


def _legacy(f: dict) -> dict:
    """Stored filters from v3.0-v3.2 used the body choice "suv_evoque" ("SUV or equivalent, at least Evoque size").

    v3.3.0 splits it into body styles + a size rule. The old body default (exactly ["suv_evoque"]) becomes the new
    default body styles Hatchback, Station wagon, RV/SUV - the "or equivalent" part - with the size rule kept at
    "at least Evoque", so nothing smaller than before can match. Any other list keeps its other bodies and gets "suv".
    """
    f = dict(f)
    bodies = f.get("bodies")
    if isinstance(bodies, list) and LEGACY_SUV_EVOQUE in bodies:
        if bodies == [LEGACY_SUV_EVOQUE]:
            f["bodies"] = list(LEGACY_DEFAULT_BODIES)
        else:
            f["bodies"] = list(dict.fromkeys("suv" if b == LEGACY_SUV_EVOQUE else b for b in bodies))
        f.setdefault("min_size", "evoque")
    return f


def validate(f: dict, *, this_year: int) -> dict:
    """Normalised copy or FilterError (Vietnamese messages are produced by the app; these are short codes)."""
    f = _legacy(f)
    out = defaults()
    for key, allowed in (
        ("bodies", BODIES),
        ("seats", SEATS),
        ("fuels", FUELS),
        ("options", OPTIONS),
        ("origins", ORIGINS),
        ("regions", regions_mod.REGIONS),
    ):
        v = f.get(key, out[key])
        if not isinstance(v, list) or any(x not in allowed for x in v):
            raise FilterError(f"{key}: unknown value")
        if key in ("bodies", "seats", "fuels", "origins", "regions") and not v:
            raise FilterError(f"{key}: choose at least one")
        out[key] = [x for x in (list(allowed) if isinstance(allowed, dict) else allowed) if x in v]  # canonical order
    for lo, hi, lim_lo, lim_hi in (
        ("year_from", "year_to", 1990, this_year + 1),
        ("km_from", "km_to", 0, 1_000_000),
        ("price_from", "price_to", 0, 1_000_000),
    ):
        a, b = f.get(lo, out[lo]), f.get(hi, out[hi])
        for name, x in ((lo, a), (hi, b)):
            if x is not None and (not isinstance(x, int) or isinstance(x, bool) or not lim_lo <= x <= lim_hi):
                raise FilterError(f"{name}: out of range")
        if a is not None and b is not None and a > b:
            raise FilterError(f"{lo} > {hi}")
        out[lo], out[hi] = a, b
    e = f.get("engine_min_l", out["engine_min_l"])
    if isinstance(e, (int, float)) and not isinstance(e, bool):
        e = f"{float(e):.1f}"
    if e is not None and e not in ENGINE_SIZES:
        raise FilterError("engine_min_l: unknown value")
    out["engine_min_l"] = e
    mode = f.get("colour_mode", out["colour_mode"])
    if mode not in colour_mod.MODES:
        raise FilterError("colour_mode: unknown value")
    cols = f.get("colours", out["colours"])
    allowed_cols = [*colour_mod.BASIC, colour_mod.ANY]
    if not isinstance(cols, list) or any(c not in allowed_cols for c in cols):
        raise FilterError("colours: unknown value")
    if mode == "exclude":
        cols = [c for c in cols if c != colour_mod.ANY]  # "Any" belongs to Include only
    elif colour_mod.ANY in cols or not cols:
        cols = [colour_mod.ANY]  # Include + Any (or nothing ticked) = every colour
    out["colour_mode"] = mode
    out["colours"] = [c for c in allowed_cols if c in cols]  # canonical order
    ms = f.get("min_size", out["min_size"])
    if ms not in MIN_SIZES:
        raise FilterError("min_size: unknown value")
    out["min_size"] = ms
    return out


def load(raw: str | None, min_year: int = 2016) -> dict:
    if not raw:
        return defaults(min_year)
    try:
        stored = json.loads(raw)
        if LEGACY_SUV_EVOQUE in (stored.get("bodies") or []):
            stored = _legacy(stored)
        elif "min_size" not in stored:
            stored["min_size"] = "any"  # saved before v3.3.0 without the SUV-size choice: the size rule did not apply
        return {**defaults(min_year), **stored}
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


# Brand home regions. Brand ownership changes (e.g. Volvo/Polestar owned by Geely) do not change the region; MG is
# listed as China (SAIC-made today). A make not in this table is "not verified" (never guessed).
_ORIGIN_MAKES: dict[str, list[str]] = {
    "JP": [
        "toyota",
        "lexus",
        "nissan",
        "infiniti",
        "honda",
        "acura",
        "mazda",
        "mitsubishi",
        "subaru",
        "suzuki",
        "daihatsu",
        "isuzu",
    ],
    "KR": ["hyundai", "kia", "genesis", "ssangyong", "kgm"],
    "CN": [
        "gwm",
        "haval",
        "great wall",
        "tank",
        "mg",
        "byd",
        "chery",
        "omoda",
        "jaecoo",
        "ldv",
        "geely",
        "gac",
        "baic",
        "arcfox",
        "zeekr",
        "xpeng",
        "nio",
        "leapmotor",
        "jac",
        "foton",
        "dongfeng",
        "changan",
        "deepal",
        "skyworth",
        "maxus",
    ],
    "AMERICAS": [
        "ford",
        "jeep",
        "chevrolet",
        "holden",
        "tesla",
        "dodge",
        "ram",
        "cadillac",
        "chrysler",
        "gmc",
        "lincoln",
        "buick",
        "hummer",
    ],
    "EU": [
        "volkswagen",
        "vw",
        "audi",
        "bmw",
        "mercedes-benz",
        "mercedes",
        "porsche",
        "skoda",
        "seat",
        "cupra",
        "peugeot",
        "citroen",
        "citroën",
        "ds",
        "renault",
        "opel",
        "fiat",
        "abarth",
        "alfa romeo",
        "maserati",
        "ferrari",
        "lamborghini",
        "volvo",
        "polestar",
        "land rover",
        "range rover",
        "jaguar",
        "mini",
        "bentley",
        "rolls-royce",
        "aston martin",
        "lotus",
        "mclaren",
        "smart",
        "dacia",
        "ineos",
    ],
}
_ORIGIN_OF: dict[str, str] = {m: region for region, makes in _ORIGIN_MAKES.items() for m in makes}


def origin(make: str | None) -> str | None:
    return _ORIGIN_OF.get((make or "").strip().lower())


_CC_RX = re.compile(r"\b(\d{3,4})\s?cc\b", re.I)
# "2.0P", "1.5PEH", "2.4D", "1.6T", "2.5 PETROL", "2.0I", "1.4P/7AT"; not part of a larger number (e.g. "12.3")
_L_RX = re.compile(r"(?<![\d.])([1-6]\.\d)(?:\s?(?:l|litre|liter)\b|(?=[a-z/]|\s|$))", re.I)


def engine_cc(*texts: str | None) -> int | None:
    """Engine size stated in the listing's own text (title / grade / engine field); None if not stated."""
    for txt in texts:
        m = _CC_RX.search(txt or "")
        if m and 600 <= int(m.group(1)) <= 8000:
            return int(m.group(1))
    for txt in texts:
        m = _L_RX.search(txt or "")
        if m:
            return int(round(float(m.group(1)) * 1000))
    return None


def nominal_litres(cc: int) -> float:
    """1998 cc and 1990 cc are sold as 2.0 L; 2487 cc as 2.5 L; 1798 cc as 1.8 L."""
    return round(cc / 1000, 1)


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
    "ORIGINS",
    "ENGINE_SIZES",
    "origin",
    "engine_cc",
    "nominal_litres",
    "MIN_SIZES",
]
