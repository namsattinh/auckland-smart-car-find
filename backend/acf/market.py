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


def reference(conn: sqlite3.Connection, include_synthetic: bool = False, ids=None) -> dict[int, dict]:
    """listing id -> {"market_pct", "market_median_nzd", "market_count"} for every listing with enough similar cars.

    ``ids``: only these listings get a result (the cars a list actually shows) - comparing every stored car with every
    similar one took seconds on the 1 GB VM at each list load (owner report 2026-12-12)."""
    wanted = None if ids is None else set(ids)
    rows = conn.execute(
        "SELECT id, vehicle_id, make, model, fuel, year, odometer_km, price_nzd FROM vehicle_listings "
        "WHERE price_nzd > 0 AND year IS NOT NULL AND odometer_km IS NOT NULL AND make IS NOT NULL AND model IS NOT NULL "
        "AND status NOT IN ({}) AND (? OR is_synthetic=0)".format(",".join("?" * len(GONE))),
        (*GONE, int(include_synthetic)),
    ).fetchall()
    groups: dict[tuple, list] = {}
    for r in rows:  # plain tuples: (id, vehicle_id, year, km, price)
        key = (_key(r["make"]), _key(r["model"]), _fuel(r["fuel"]))
        groups.setdefault(key, []).append((r["id"], r["vehicle_id"], r["year"], r["odometer_km"], r["price_nzd"]))
    out: dict[int, dict] = {}
    for cars in groups.values():
        if len(cars) <= MIN_COMPARABLES:
            continue
        for cid, cveh, cyear, ckm, cprice in cars:
            if wanted is not None and cid not in wanted:
                continue
            by_vehicle: dict = {}
            for oid, oveh, oyear, okm, oprice in cars:
                if oid == cid or (cveh is not None and oveh == cveh):
                    continue
                if abs(oyear - cyear) > YEAR_WINDOW or abs(okm - ckm) > KM_WINDOW:
                    continue
                by_vehicle.setdefault(oveh if oveh is not None else f"l{oid}", oprice)
            if len(by_vehicle) < MIN_COMPARABLES:
                continue
            med = median(by_vehicle.values())
            out[cid] = {
                "market_pct": round((cprice - med) / med * 100),
                "market_median_nzd": round(med),
                "market_count": len(by_vehicle),
            }
    return out


def note(ref: dict[int, dict], listing_id: int) -> dict:
    return ref.get(listing_id) or {"market_pct": None, "market_median_nzd": None, "market_count": 0}
