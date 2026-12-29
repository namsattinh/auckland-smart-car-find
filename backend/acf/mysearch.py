"""My Car Search (docs/REQUIREMENTS.md §6-7): the owner's own saved searches, stored on the server and run daily.

A saved search works like a Trade Me filter (New & Used, Make, Model, Year, Price, Odometer, Body style, Fuel type);
Location is fixed to Auckland. Its matches form a separate list (no 5/10 limit) that is NOT the automatic criteria:
the automatic four-feature, size and fuel rules are not applied. Rules that stay mandatory system-wide: Auckland,
verified currently advertised (26 h), and the exterior colour choice of the Cars-tab filter (owner 2026-12-09:
include/exclude a list of basic colours; default exclude black and blue).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from functools import lru_cache
from importlib import resources

from acf import colour, db, exclusions, filters, knowledge, matching
from acf.config import Settings

BODIES = [k for k in filters.BODIES if k != "suv_evoque"]  # standard body styles; Any = empty list
FUELS = {"PETROL": "Petrol", "DIESEL": "Diesel", "HYBRID": "Hybrid (any type)", "PHEV": "Plug-in hybrid", "EV": "Electric"}
CONDITIONS = ("any", "used", "new")
MAX_SEARCHES = 20


class SearchError(ValueError):
    pass


# ---- catalogue -------------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _base_catalog() -> dict[str, list[str]]:
    raw = resources.files("acf.data").joinpath("makes_models.json").read_text(encoding="utf-8")
    return json.loads(raw)["makes"]


def catalog(conn: sqlite3.Connection) -> list[dict]:
    """Every make with its models: the curated list plus every make/model found in collected listings."""
    cat = {m: set(v) for m, v in _base_catalog().items()}
    for make, model in conn.execute("SELECT DISTINCT make, model FROM vehicle_listings WHERE make IS NOT NULL"):
        key = next((k for k in cat if k.lower() == make.lower()), make)
        models = cat.setdefault(key, set())
        if model and not any(m.lower() == model.lower() for m in models):
            models.add(model)
    return [{"make": m, "models": sorted(v, key=str.lower)} for m, v in sorted(cat.items(), key=lambda x: x[0].lower())]


# ---- CRUD + validation -----------------------------------------------------------------------------
def _has_table(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='saved_searches'").fetchone() is not None


def validate(d: dict, *, this_year: int) -> dict:
    name = str(d.get("name") or "").strip()
    if not 1 <= len(name) <= 60:
        raise SearchError("name: 1-60 characters")
    cond = d.get("condition", "any")
    if cond not in CONDITIONS:
        raise SearchError("condition")
    make = (d.get("make") or "").strip() or None
    model = (d.get("model") or "").strip() or None
    if model and not make:
        raise SearchError("model needs a make")
    out = {"name": name, "enabled": bool(d.get("enabled", True)), "condition": cond, "make": make, "model": model}
    for lo, hi, a, b in (
        ("year_min", "year_max", 1980, this_year + 1),
        ("price_min", "price_max", 0, 2_000_000),
        ("km_min", "km_max", 0, 2_000_000),
    ):
        x, y = d.get(lo), d.get(hi)
        for k, v in ((lo, x), (hi, y)):
            if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not a <= v <= b):
                raise SearchError(f"{k}: out of range")
        if x is not None and y is not None and x > y:
            raise SearchError(f"{lo} > {hi}")
        out[lo], out[hi] = x, y
    body, fuel = d.get("body") or [], d.get("fuel") or []
    if not isinstance(body, list) or any(b_ not in BODIES for b_ in body):
        raise SearchError("body")
    if not isinstance(fuel, list) or any(f not in FUELS for f in fuel):
        raise SearchError("fuel")
    out["body"], out["fuel"] = body, fuel
    return out


def _row(r) -> dict:
    d = dict(r)
    d["enabled"] = bool(d["enabled"])
    d["body"], d["fuel"] = json.loads(d["body"]), json.loads(d["fuel"])
    return d


def list_searches(conn: sqlite3.Connection) -> list[dict]:
    if not _has_table(conn):
        return []
    return [_row(r) for r in conn.execute("SELECT * FROM saved_searches ORDER BY id")]


def save(conn: sqlite3.Connection, d: dict, search_id: int | None = None) -> dict:
    v = validate(d, this_year=db.utcnow().year)
    cols = (
        "name",
        "enabled",
        "condition",
        "make",
        "model",
        "year_min",
        "year_max",
        "price_min",
        "price_max",
        "km_min",
        "km_max",
        "body",
        "fuel",
    )
    vals = [v[c] if c not in ("body", "fuel", "enabled") else (json.dumps(v[c]) if c != "enabled" else int(v[c])) for c in cols]
    with db.tx(conn):
        if search_id is None:
            if conn.execute("SELECT count(*) FROM saved_searches").fetchone()[0] >= MAX_SEARCHES:
                raise SearchError(f"at most {MAX_SEARCHES} saved searches")
            search_id = conn.execute(
                f"INSERT INTO saved_searches({', '.join(cols)}, created_at, updated_at) VALUES ({', '.join('?' * len(cols))}, ?, ?)",
                (*vals, db.now_iso(), db.now_iso()),
            ).lastrowid
        else:
            n = conn.execute(
                f"UPDATE saved_searches SET {', '.join(c + '=?' for c in cols)}, updated_at=? WHERE id=?",
                (*vals, db.now_iso(), search_id),
            ).rowcount
            if n == 0:
                raise KeyError(search_id)
    return _row(conn.execute("SELECT * FROM saved_searches WHERE id=?", (search_id,)).fetchone())


def delete(conn: sqlite3.Connection, search_id: int) -> bool:
    with db.tx(conn):
        return conn.execute("DELETE FROM saved_searches WHERE id=?", (search_id,)).rowcount == 1


# ---- matching --------------------------------------------------------------------------------------
def _fuel_cat(r) -> str | None:
    text = " ".join(x for x in (r["title"], r["variant"]) if x)
    pt = knowledge.classify_powertrain(r["make"], r["model"], r["year"], text, r["fuel"])[0]
    if pt == "PHEV":
        return "PHEV"
    if pt in ("FULL_HEV", "MHEV", "HYBRID_UNVERIFIED"):
        return "HYBRID"
    return filters.fuel_category(pt, r["fuel"])  # PETROL | DIESEL | EV | None


DEFAULT_COLOUR_RULE = (colour.DEFAULT_MODE, tuple(colour.DEFAULT_COLOURS))


def colour_rule(conn: sqlite3.Connection) -> tuple[str, tuple[str, ...]]:
    """(mode, colours) from the owner's Cars-tab filter, which also applies to My Car Search."""
    r = conn.execute("SELECT filters_json FROM user_settings WHERE id=1").fetchone()
    f = filters.load(r[0] if r else None)
    return f["colour_mode"], tuple(f["colours"])


def _stable_match(r, q: dict, col: tuple = DEFAULT_COLOUR_RULE) -> bool:
    """Facts that do not change on a re-check (used for tracking): make/model/year/body/fuel/colour/region."""
    if colour.check(r["colour"], col[0], list(col[1])):
        return False
    if q["make"] and (r["make"] or "").lower() != q["make"].lower():
        return False
    if q["model"] and (r["model"] or "").lower() != q["model"].lower():
        return False
    y = r["year"]
    if (q["year_min"] is not None or q["year_max"] is not None) and y is None:
        return False
    if y is not None and ((q["year_min"] is not None and y < q["year_min"]) or (q["year_max"] is not None and y > q["year_max"])):
        return False
    if q["body"] and filters.body_category(r["body"], matching.is_suv(r["body"], r["model"])) not in q["body"]:
        return False
    if q["fuel"] and _fuel_cat(r) not in q["fuel"]:
        return False
    if q["condition"] == "new":
        return False  # every current source lists used vehicles only (documented in PROVIDER_COVERAGE.md)
    return True


def matches_search(r, q: dict, now: datetime, s: Settings, col: tuple = DEFAULT_COLOUR_RULE) -> bool:
    """A verified My Car Search Match: stable facts (incl. the filter's colour choice) + price/odometer ranges +
    verified active."""
    if not q["enabled"] or not _stable_match(r, q, col):
        return False
    if (r["region"] or "").strip().lower() != "auckland":
        return False  # unknown location is never a match
    if r["status"] != "active" or r["source_id"] in ("trademe_email", "autotrader_email"):
        return False  # unverifiable sources never make a My Car Search Match
    v = db.parse_iso(r["verified_at"])
    if v is None or (now - v).total_seconds() > s.verify_max_age_hours * 3600:
        return False
    for val, lo, hi in ((r["price_nzd"], q["price_min"], q["price_max"]), (r["odometer_km"], q["km_min"], q["km_max"])):
        if (lo is not None or hi is not None) and val is None:
            return False
        if val is not None and ((lo is not None and val < lo) or (hi is not None and val > hi)):
            return False
    return True


def matches(
    conn: sqlite3.Connection, s: Settings, now: datetime, *, include_synthetic: bool = False, max_age_minutes: int | None = None
) -> list[dict]:
    """All verified My Car Search Matches, one entry per vehicle (dedup) with every saved search it matches."""
    searches = [q for q in list_searches(conn) if q["enabled"]]
    if not searches:
        return []
    ss = s if max_age_minutes is None else _with_age(s, max_age_minutes)
    rows = conn.execute(
        "SELECT l.*, m.score, m.completeness, m.classification, m.uncertainties_json FROM vehicle_listings l "
        "LEFT JOIN vehicle_matching_results m ON m.listing_id=l.id WHERE l.status='active' AND (? OR l.is_synthetic=0)",
        (int(include_synthetic),),
    ).fetchall()
    col = colour_rule(conn)
    from acf.pipeline import in_selected_regions, selected_regions  # local import: pipeline imports mysearch

    by_vehicle: dict = {}
    for r in in_selected_regions(
        exclusions.keep(conn, rows, now=now), selected_regions(conn)
    ):  # owner 2026-12-09: excluded names / too old never shown
        names = [q["name"] for q in searches if matches_search(r, q, now, ss, col)]
        if not names:
            continue
        key = r["vehicle_id"] or f"l{r['id']}"
        cur = by_vehicle.get(key)
        if cur is None:
            by_vehicle[key] = {**dict(r), "matched_searches": names}
        else:  # same vehicle from another source: keep one entry, never lose a matched rule
            cur["matched_searches"] = sorted(set(cur["matched_searches"]) | set(names))
    out = list(by_vehicle.values())
    out.sort(key=lambda r: (r["price_nzd"] or 0, r["odometer_km"] or 0, r["id"]))
    return out


def _with_age(s: Settings, minutes: int) -> Settings:
    from dataclasses import replace

    return replace(s, verify_max_age_hours=minutes / 60)


def make_tracker(conn: sqlite3.Connection):
    """Callable(row) -> bool for job planning: listings that could match an enabled saved search stay tracked."""
    searches = [q for q in list_searches(conn) if q["enabled"]]
    if not searches:
        return lambda _r: False
    col = colour_rule(conn)
    return lambda r: any(_stable_match(r, q, col) for q in searches)


def tracked_by_any(conn: sqlite3.Connection, row) -> bool:
    return make_tracker(conn)(row)


__all__ = ["catalog", "validate", "save", "delete", "list_searches", "matches", "make_tracker", "SearchError", "BODIES", "FUELS"]
