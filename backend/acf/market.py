"""Price compared with the market (owner request 2026-12-11): how many percent a car's advertised price is above or
below the median advertised price of similar cars currently held in the database (every source, every stored car
still advertised - not only the ones that pass the owner's filter).

Similar = same make and model, same fuel type, model year within +/- YEAR_WINDOW and odometer within
+/- KM_WINDOW km. Each physical vehicle counts once (cross-listed duplicates share a vehicle id), the car itself is
never its own comparable. With fewer than MIN_COMPARABLES similar cars, or no price/odometer/year, the result is None
(insufficient data is never shown as "market price"). Advertised prices only; ORC is never added or subtracted.
"""

from __future__ import annotations

import re
import sqlite3
from statistics import median

YEAR_WINDOW = 1
KM_WINDOW = 30_000
MIN_COMPARABLES = 3
GONE = ("sold", "expired", "withdrawn")


def _key(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _fuel(f: str | None) -> str:
    f = (f or "").lower()
    if "plug" in f or "phev" in f:
        return "phev"
    if "hybrid" in f:
        return "hybrid"
    if "electric" in f:
        return "electric"
    if "diesel" in f:
        return "diesel"
    return "petrol" if "petrol" in f else f


def reference(conn: sqlite3.Connection, include_synthetic: bool = False) -> dict[int, dict]:
    """listing id -> {"market_pct", "market_median_nzd", "market_count"} for every listing with enough similar cars."""
    rows = conn.execute(
        "SELECT id, vehicle_id, make, model, fuel, year, odometer_km, price_nzd FROM vehicle_listings "
        "WHERE price_nzd > 0 AND year IS NOT NULL AND odometer_km IS NOT NULL AND make IS NOT NULL AND model IS NOT NULL "
        "AND status NOT IN ({}) AND (? OR is_synthetic=0)".format(",".join("?" * len(GONE))),
        (*GONE, int(include_synthetic)),
    ).fetchall()
    groups: dict[tuple, list] = {}
    for r in rows:
        groups.setdefault((_key(r["make"]), _key(r["model"]), _fuel(r["fuel"])), []).append(r)
    out: dict[int, dict] = {}
    for cars in groups.values():
        if len(cars) <= MIN_COMPARABLES:
            continue
        for c in cars:
            by_vehicle: dict = {}
            for o in cars:
                if o["id"] == c["id"] or (c["vehicle_id"] is not None and o["vehicle_id"] == c["vehicle_id"]):
                    continue
                if abs(o["year"] - c["year"]) > YEAR_WINDOW or abs(o["odometer_km"] - c["odometer_km"]) > KM_WINDOW:
                    continue
                by_vehicle.setdefault(o["vehicle_id"] if o["vehicle_id"] is not None else f"l{o['id']}", o["price_nzd"])
            if len(by_vehicle) < MIN_COMPARABLES:
                continue
            med = median(by_vehicle.values())
            out[c["id"]] = {
                "market_pct": round((c["price_nzd"] - med) / med * 100),
                "market_median_nzd": round(med),
                "market_count": len(by_vehicle),
            }
    return out


def note(ref: dict[int, dict], listing_id: int) -> dict:
    return ref.get(listing_id) or {"market_pct": None, "market_median_nzd": None, "market_count": 0}
