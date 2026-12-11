"""Duplicate detection across providers (strict; owner rule 2026-12-03: never merge different cars merely because
their titles, prices or mileage look alike).

1. Hard identifiers decide when both listings have them: same VIN -> same car, different VIN -> different cars;
   same NZ plate -> same car, different plate -> different cars.
2. Two listings from the same source are never the same car (different stock numbers / listing ids).
3. Without a shared identifier, listings from different sources are merged only when ALL of these hold:
   make, model and year equal; both odometers known and close; and an independent corroboration:
   - the same advertised price exactly and odometers within 1,000 km (dealers and marketplaces round or update the
     odometer differently; added 2026-12-11 for cars a dealer also advertises elsewhere), or
   - the same basic exterior colour and odometers within 100 km.
   Colours are compared by basic family (owner colour filter: "Pearl White" and "White" are the same colour, so a
   different shade name is not a conflict); a different family, plate or VIN always vetoes. Similar prices (e.g.
   within 10 %) are NOT evidence.
4. Groups are formed with complete linkage: two groups join only if every cross pair is compatible, so two
   different cars can never be chained together through a third listing.
When several listings form one vehicle, the representative is the most reliable verified direct
listing: confirmed-active first, most recently verified, then lowest drive-away price.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from acf import colour as colour_mod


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


ODOMETER_TOLERANCE_KM = 100  # with only the colour as corroboration
ODOMETER_TOLERANCE_SAME_PRICE_KM = 1000  # with the exact same advertised price


def _colours(a: DedupItem, b: DedupItem) -> tuple[bool, bool]:
    """(conflict, same) for the two exterior colours, compared by basic colour family."""
    if not a.colour or not b.colour:
        return False, False
    if _norm(a.colour) == _norm(b.colour):
        return False, True
    fa, fb = colour_mod.families(a.colour), colour_mod.families(b.colour)
    if fa and fb:
        return not (fa & fb), fa == fb
    return False, False  # a colour name without a recognisable family proves nothing either way


def _conflict(a: DedupItem, b: DedupItem) -> bool:
    """Facts that prove two listings are different cars."""
    if a.vin and b.vin and _norm(a.vin) != _norm(b.vin):
        return True
    if a.registration and b.registration and _norm(a.registration) != _norm(b.registration):
        return True
    return _colours(a, b)[0]


def same_vehicle(a: DedupItem, b: DedupItem) -> bool:
    if a.vin and b.vin:
        return _norm(a.vin) == _norm(b.vin) and not (
            a.registration and b.registration and _norm(a.registration) != _norm(b.registration)
        )
    if a.registration and b.registration:
        return _norm(a.registration) == _norm(b.registration)
    if a.source_id == b.source_id or _conflict(a, b):
        return False
    if fingerprint(a) != fingerprint(b) or not a.make or not a.model or not a.year:
        return False
    if a.odometer_km is None or b.odometer_km is None:
        return False
    km = abs(a.odometer_km - b.odometer_km)
    same_price = a.price_nzd is not None and a.price_nzd == b.price_nzd
    same_colour = _colours(a, b)[1]
    return (same_price and km <= ODOMETER_TOLERANCE_SAME_PRICE_KM) or (same_colour and km <= ODOMETER_TOLERANCE_KM)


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
    members: dict[int, list[int]] = {i: [i] for i in range(len(items))}
    for idxs in buckets.values():
        for x in range(len(idxs)):
            for y in range(x + 1, len(idxs)):
                i, j = idxs[x], idxs[y]
                ri, rj = find(i), find(j)
                if ri == rj or not same_vehicle(items[i], items[j]):
                    continue
                # complete linkage: every listing of one group must be compatible with every listing of the other
                if all(same_vehicle(items[p], items[q]) for p in members[ri] for q in members[rj]):
                    parent[ri] = rj
                    members[rj] += members.pop(ri)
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
