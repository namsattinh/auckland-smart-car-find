"""Exterior colour rule (docs/REQUIREMENTS.md §2; docs/MATCHING.md §Colour).

System-wide mandatory rule, including My Car Search: Black and Blue cars (every variant: Jet Black, Navy Blue, Dark
Blue, Light Blue, Midnight Blue, ...) are excluded; other colours are accepted. The colour comes ONLY from the car's
own listing (its colour field), never from a trim or model name. A colour that cannot be normalised is UNKNOWN: such a
car can be a Closest Potential Match but never a Confirmed or My Car Search Match.
"""

from __future__ import annotations

import re

EXCLUDED = "excluded"  # black or blue family
ACCEPTED = "accepted"
UNKNOWN = "unknown"  # no colour, or a name without a recognisable colour word
TWO_TONE = "two_tone_excluded_part"  # e.g. "Red with Black Roof": body colour accepted, but black/blue present

# Words that name the black or blue family. Brand colour names usually contain one of these words
# ("Abyss Black Pearl", "Phantom Black", "Sapphire Blue"); a few colour words mean black/blue on their own.
_BLACK = r"black|ebony|onyx|obsidian|jet|noir|nero|negro|kuro"
_BLUE = r"blue|navy|azure|cobalt|sapphire|indigo|cerulean|ultramarine|blu|azul|azzurro"
_EXCLUDED_RX = re.compile(rf"\b({_BLACK}|{_BLUE})\b", re.I)
_OTHER_RX = re.compile(
    r"\b(white|pearl|ivory|cream|silver|grey|gray|graphite|charcoal|gunmetal|titanium|platinum|steel|red|maroon|"
    r"burgundy|crimson|orange|copper|bronze|gold|champagne|beige|sand|khaki|brown|yellow|green|olive|purple|"
    r"violet|pink|magenta|aqua|teal|turquoise|brass|"
    # Italian/Spanish colour words used in manufacturer colour names (Bianco Astro, Grigio Maratea, Rosso ...)
    r"bianco|blanco|grigio|gris|rosso|rojo|argento|plata|verde|giallo|arancio)\b",
    re.I,
)
# Explicit two-tone / contrast roof wording ("Red with Black Roof", "White/Black", "two tone")
_TWO_TONE_RX = re.compile(r"\broof\b|/|\btwo[\s-]?tone\b|\bwith\b|&|\band\b", re.I)
# Colour words that are blue-adjacent: never treated as accepted on their own (could be called blue by a seller)
_AMBIGUOUS_ALONE = re.compile(r"^\s*(aqua|teal|turquoise|midnight|dark)\s*$", re.I)


def classify(colour: str | None) -> tuple[str, str]:
    """(status, normalised family/explanation) for the listing's own colour text."""
    c = re.sub(r"\s+", " ", (colour or "").strip())
    if not c or c.lower() in ("-", "n/a", "na", "unknown", "other", "tba"):
        return UNKNOWN, "colour not stated"
    if _AMBIGUOUS_ALONE.match(c):
        return UNKNOWN, f"'{c}' does not clearly name a colour family"
    excluded = _EXCLUDED_RX.search(c)
    other = _OTHER_RX.search(c)
    if excluded and other and _TWO_TONE_RX.search(c):
        return TWO_TONE, f"'{c}' is two-tone and includes {excluded.group(1).lower()}"
    if excluded:
        fam = "black" if re.fullmatch(_BLACK, excluded.group(1), re.I) else "blue"
        return EXCLUDED, f"{fam} ('{c}')"
    if other:
        return ACCEPTED, f"{other.group(1).lower()} ('{c}')"
    return UNKNOWN, f"'{c}' does not name a recognisable colour"


# ---- Owner colour filter (2026-12-09): 7 basic colours, mode "include" (only these) or "exclude" (not these) ----
BASIC = {
    "black": "Black",
    "white": "White",
    "grey": "Grey / Silver",
    "red": "Red",
    "blue": "Blue",
    "green": "Green",
    "brown": "Brown / Beige / Gold",
}
ANY = "any"
MODES = ("include", "exclude")
DEFAULT_MODE = "exclude"
DEFAULT_COLOURS = ["black", "blue"]  # the long-standing rule: no black or blue cars

# A word anywhere in the colour text (also inside run-together names such as "BLUEGREY" or "Blackblue") names the
# family: "Light Blue", "Black Blue" and "Navy" are all blue. Pearl/ivory/cream mean white only when no other colour
# word is present ("Black Pearl" is black).
_FAMILY_WORDS = {
    "black": ("black", "ebony", "onyx", "obsidian", "noir", "nero", "negro", "kuro", "jet"),
    "white": ("white", "bianco", "blanco", "blanc"),
    "grey": (
        "grey",
        "gray",
        "silver",
        "graphite",
        "charcoal",
        "gunmetal",
        "titanium",
        "platinum",
        "steel",
        "grigio",
        "gris",
        "argento",
        "plata",
        "slate",
    ),
    "red": ("red", "maroon", "burgundy", "crimson", "rosso", "rojo", "scarlet", "ruby", "wine"),
    "blue": ("blue", "navy", "azure", "cobalt", "sapphire", "indigo", "cerulean", "ultramarine", "azul", "azzurro", "blu"),
    "green": ("green", "olive", "verde", "emerald", "jade", "lime"),
    "brown": ("brown", "beige", "bronze", "copper", "gold", "champagne", "sand", "khaki", "tan", "mocha", "chocolate", "caramel"),
}
_WEAK_WHITE = ("pearl", "ivory", "cream")


def families(colour: str | None) -> set[str]:
    """The basic colours named in the listing's own colour text (empty = colour unknown or another colour)."""
    t = re.sub(r"[^a-z]", "", (colour or "").casefold())
    if not t:
        return set()
    out = {fam for fam, words in _FAMILY_WORDS.items() if any(w in t for w in words)}
    if "brown" in out and not any(w in t for w in _FAMILY_WORDS["brown"] if w != "tan") and not re.search(r"(^|[^i])tan", t):
        out.discard("brown")  # "titanium" contains "tan" but is grey
    if not out and any(w in t for w in _WEAK_WHITE):
        out.add("white")
    return out


def check(colour: str | None, mode: str, chosen: list[str]) -> str | None:
    """None when the car passes the owner's colour filter, else the reason it does not (a confirmed failure)."""
    fams = families(colour)
    picked = set(chosen) - {ANY}
    label = (colour or "").strip() or "not stated"
    if mode == "include":
        if ANY in chosen or not picked:
            return None
        if fams & picked:
            return None
        return f"exterior colour {label} not among the chosen colours"
    hit = fams & picked
    if hit:
        return f"exterior colour excluded: {', '.join(sorted(hit))} ('{label}')"
    return None


__all__ = ["classify", "EXCLUDED", "ACCEPTED", "UNKNOWN", "TWO_TONE", "families", "check", "BASIC", "ANY", "MODES"]
