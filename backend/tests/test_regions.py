"""Owner decision 2026-12-28: the Cars-tab filter has a region checkbox list (default Auckland); Hamilton and
Waikato cars are assessed when selected. Other regions are always rejected."""

import pytest

from acf import filters, regions
from tests.test_matching import mi


@pytest.mark.parametrize(
    "town,expected",
    [
        ("Auckland", "auckland"),
        ("Hamilton", "hamilton"),
        ("Cambridge", "waikato"),
        ("Te Awamutu", "waikato"),
        ("Ngāruawāhia", "waikato"),
        ("Christchurch", "other"),
        (None, None),
    ],
)
def test_canonical_region(town, expected):
    assert regions.canonical(town) == expected


def test_default_region_is_auckland_and_validation_accepts_choices():
    assert filters.defaults()["regions"] == ["auckland"]
    out = filters.validate({"regions": ["hamilton", "waikato"]}, this_year=2026)
    assert out["regions"] == ["hamilton", "waikato"]
    with pytest.raises(filters.FilterError):
        filters.validate({"regions": ["mars"]}, this_year=2026)
    with pytest.raises(filters.FilterError):
        filters.validate({"regions": []}, this_year=2026)


def test_every_region_is_assessed_but_only_ticked_regions_are_shown():
    from acf import matching, pipeline

    # the server assesses a car in any region; the region choice only decides what the app shows and e-mails
    for town in ("Hamilton", "Cambridge", "Christchurch"):
        assert matching.evaluate(mi(region=town)).classification == "confirmed"
    rows = [{"region": "Auckland"}, {"region": "Hamilton"}, {"region": "Christchurch"}, {"region": None}]
    assert [r["region"] for r in pipeline.in_selected_regions(rows, {"auckland"})] == ["Auckland"]
    assert [r["region"] for r in pipeline.in_selected_regions(rows, {"auckland", "hamilton"})] == ["Auckland", "Hamilton"]


def test_other_regions_are_assessed_and_hidden_unless_ticked():
    from acf import matching

    flt = filters.defaults()
    flt["regions"] = ["auckland", "hamilton", "waikato"]
    assert matching.evaluate(mi(region="Christchurch", filters=flt)).classification == "confirmed"


def test_waikato_yard_suburbs_are_known_for_the_guide():
    # a Hamilton or Waikato source needs a known yard suburb (sourcefinder rejects it otherwise)
    from acf import areas, sourcefinder

    assert sourcefinder._suburb("Ebbett Toyota, 12 Example Road, Te Awamutu") == "Te Awamutu"
    assert sourcefinder._suburb("Te Rapa, Hamilton 3200") == "Hamilton"
    assert sourcefinder._suburb("Hamilton") == "Hamilton"
    assert "Taupo" in areas.SUBURBS
    assert sourcefinder.areas.SUBURBS["Hamilton"]


def test_waikato_choice_is_its_own_region_not_other():
    # the saved Cars-tab choice is "waikato"; it must not fall into "other" (which would show every other region)
    from acf import regions

    assert regions.canonical("waikato") == "waikato"
    assert regions.canonical("Waikato") == "waikato"
    assert regions.canonical("Cambridge") == "waikato"
    assert regions.canonical("Christchurch") == "other"
