"""Guide: sources grouped by yard suburb, nearest to Forrest Hill first (owner request 2026-12-11)."""

from acf import areas
from acf.config import Settings
from acf.providers.registry import build_providers


def test_every_default_source_has_a_known_auckland_suburb():
    for p in build_providers(Settings()):
        subs = areas.source_suburbs(p.id, p.name)
        assert subs, f"{p.id} ({p.name}) has no yard suburb: add it to areas.YARDS"
        assert all(s in areas.SUBURBS for s in subs)


def test_groups_sorted_by_distance_multi_yard_sources_in_each_group_unknown_last():
    g = areas.grouped(
        [
            ("a", "Infinity Cars (Wairau Valley)"),
            ("b", "Champion Motors (Ōtāhuhu)"),
            ("c", "Jan Japan (Wairau Valley, East Tamaki, Henderson)"),
            ("d", "Mr Motors (Mount Wellington, Milford)"),
            ("e", "Mystery Cars"),
        ]
    )
    assert [x["area"] for x in g] == ["Wairau Valley", "Milford", "Henderson", "Mt Wellington", "Otahuhu", "East Tamaki", None]
    assert g[0]["sources"] == ["Infinity Cars", "Jan Japan"] and g[0]["distance_km"] < 3
    assert g[-1] == {"area": None, "distance_km": None, "sources": ["Mystery Cars"]}
    assert [x["distance_km"] for x in g[:-1]] == sorted(x["distance_km"] for x in g[:-1])
