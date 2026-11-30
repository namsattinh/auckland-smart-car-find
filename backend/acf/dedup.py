"""Duplicate detection (conservative).

1. Exact identifiers: same VIN, or same NZ registration plate -> same vehicle.
2. Same source + same source listing id -> same listing (enforced by a UNIQUE constraint).
3. Fuzzy (only across DIFFERENT sources, never within one dealer feed): same make, model and year,
   odometer within max(300 km, 0.5 %), price within 10 %, and colours equal when both known.
   Two listings from the same source with different stock numbers are never merged.
When several listings form one vehicle, the representative is the most reliable verified direct
listing: confirmed-active first, most recently verified, then lowest drive-away price.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class DedupItem:
    listing_id: int
    source_id: str
    make: str | None
    model: str | None
    year: int | None
    odometer_km: int | None
    price_nzd: int | None
    colour: str | None
    vin: str | None
    registration: str | None
    active: bool
    verified_at: str | None
    total_price_nzd: int | None


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def fingerprint(it: DedupItem) -> str:
    return f"{_norm(it.make)}|{_norm(it.model)}|{it.year or ''}"


def same_vehicle(a: DedupItem, b: DedupItem) -> bool:
    if a.vin and b.vin:
        return _norm(a.vin) == _norm(b.vin)
    if a.registration and b.registration:
        return _norm(a.registration) == _norm(b.registration)
    if a.source_id == b.source_id:
        return False
    if fingerprint(a) != fingerprint(b) or not a.make or not a.model or not a.year:
        return False
    if a.odometer_km is None or b.odometer_km is None or a.price_nzd is None or b.price_nzd is None:
        return False
    tol = max(300, int(0.005 * max(a.odometer_km, b.odometer_km)))
    if abs(a.odometer_km - b.odometer_km) > tol:
        return False
    if abs(a.price_nzd - b.price_nzd) > 0.10 * max(a.price_nzd, b.price_nzd):
        return False
    if a.colour and b.colour and _norm(a.colour) != _norm(b.colour):
        return False
    return True


def group(items: list[DedupItem]) -> list[list[DedupItem]]:
    """Union-find grouping; O(n^2) within fingerprint/VIN buckets (n is small: hundreds)."""
    parent = list(range(len(items)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    buckets: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        keys = {fingerprint(it)}
        if it.vin:
            keys.add("vin:" + _norm(it.vin))
        if it.registration:
            keys.add("reg:" + _norm(it.registration))
        for k in keys:
            buckets.setdefault(k, []).append(i)
    for idxs in buckets.values():
        for x in range(len(idxs)):
            for y in range(x + 1, len(idxs)):
                i, j = idxs[x], idxs[y]
                if find(i) != find(j) and same_vehicle(items[i], items[j]):
                    parent[find(i)] = find(j)
    groups: dict[int, list[DedupItem]] = {}
    for i, it in enumerate(items):
        groups.setdefault(find(i), []).append(it)
    return list(groups.values())


def representative(g: list[DedupItem]) -> DedupItem:
    """Active first, then most recently verified, then lowest drive-away price, then lowest id."""
    active = [it for it in g if it.active] or g
    newest = max((it.verified_at or "") for it in active)
    top = [it for it in active if (it.verified_at or "") == newest]
    return min(top, key=lambda it: (it.total_price_nzd if it.total_price_nzd is not None else 10**9, it.listing_id))
