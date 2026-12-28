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


def test_hamilton_rejected_by_default_and_assessed_when_selected():
    from acf import matching

    default_result = matching.evaluate(mi(region="Hamilton"))
    assert default_result.classification == "rejected"
    flt = filters.defaults()
    flt["regions"] = ["auckland", "hamilton"]
    selected = matching.evaluate(mi(region="Hamilton", filters=flt))
    assert not any("selected regions" in h for h in selected.reasons)


def test_other_regions_stay_rejected_even_when_all_selected():
    from acf import matching

    flt = filters.defaults()
    flt["regions"] = ["auckland", "hamilton", "waikato"]
    assert matching.evaluate(mi(region="Christchurch", filters=flt)).classification == "rejected"
