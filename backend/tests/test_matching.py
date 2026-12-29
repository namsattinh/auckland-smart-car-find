from datetime import UTC, datetime, timedelta

import pytest

from acf import equipment, filters, matching

NOW = datetime(2026, 12, 1, tzinfo=UTC)
FULL = ["Touchscreen", "Adaptive Cruise Control", "Blind Spot Monitor", "Autonomous Emergency Braking"]


def mi(**kw):
    feats = kw.pop("features", FULL)
    base = dict(
        status="active",
        verified_at=NOW - timedelta(hours=1),
        now=NOW,
        verify_max_age_hours=26,
        make="Toyota",
        model="RAV4",
        year=2019,
        odometer_km=60000,
        fuel="Hybrid",
        body="RV/SUV",
        region="Auckland",
        price_nzd=25000,
        orc_nzd=755,
        orc_included=False,
        extra_fee_allowance_nzd=40,
        max_price_nzd=30000,
        min_year=2016,
        preferred_max_km=100000,
        evidence=equipment.evaluate(
            title="", features=feats, description="", make=None, model=None, year=None, variant=None, market="JDM"
        ),
        powertrain="FULL_HEV",
        colour="Silver",
        seats=5,
        size="pass",
        dims={"length_mm": 4600, "wheelbase_mm": 2690},
        reference={"length_mm": 4355, "wheelbase_mm": 2660},
        origin="JP",
        engine_cc=2487,
    )
    base.update(kw)
    return matching.MatchInput(**base)


def test_confirmed_baseline_and_default_budget():
    r = matching.evaluate(mi())
    assert r.classification == "confirmed" and 0 <= r.score <= 100 and 0 <= r.completeness <= 100
    assert r.total_price_nzd == 25755  # advertised + ORC, stored for display only


def test_advertised_price_decides_orc_never_added_or_subtracted():
    # upgrade 2026-12-01: the advertised price is compared with the maximum; ORC (755) is not added
    assert matching.evaluate(mi(price_nzd=30000)).classification == "confirmed"  # boundary: equal is allowed
    assert matching.evaluate(mi(price_nzd=30001)).classification == "rejected"
    # a drive-away (ORC-included) price is not reduced either
    assert matching.evaluate(mi(price_nzd=30001, orc_nzd=0, orc_included=True)).classification == "rejected"


def test_changed_budget_applies():
    assert matching.evaluate(mi(price_nzd=33000)).classification == "rejected"
    assert matching.evaluate(mi(price_nzd=33000, max_price_nzd=35000)).classification == "confirmed"
    assert matching.evaluate(mi(price_nzd=35000, max_price_nzd=35000)).classification == "confirmed"
    assert matching.evaluate(mi(price_nzd=35001, max_price_nzd=35000)).classification == "rejected"


def test_unknown_orc_does_not_block_confirmation():
    r = matching.evaluate(mi(orc_nzd=None, orc_included=None))
    assert r.classification == "confirmed" and not any("on-road" in u for u in r.uncertainties)


def test_unknown_price_is_not_shown():
    assert matching.evaluate(mi(price_nzd=None)).classification == "unverified"


def test_older_than_2016_rejected():
    assert matching.evaluate(mi(year=2015)).classification == "rejected"


def test_location_filter():
    assert matching.evaluate(mi(region="Wellington")).classification == "confirmed"  # region never rejects (owner 2026-12-29)
    assert matching.evaluate(mi(region=None)).classification == "unverified"


def test_not_suv_rejected_but_7_seat_suv_model_accepted():
    only_suv = {**filters.defaults(), "bodies": ["suv"]}
    assert matching.evaluate(mi(body="5 Doors, Hatchback", model="Prius", filters=only_suv)).classification == "rejected"
    # since 2026-12-07 the default bodies are RV/SUV + Station wagon (no hatchback) and there is no size rule
    assert matching.evaluate(mi(body="5 Doors, Hatchback", model="Prius")).classification == "rejected"
    hatch = {**filters.defaults(), "bodies": ["hatchback"]}
    assert (
        matching.evaluate(mi(body="5 Doors, Hatchback", model="Prius", size="fail", filters=hatch)).classification == "confirmed"
    )
    assert (
        matching.evaluate(mi(body="5 Doors, Hatchback", model="Prius", engine_cc=1798, filters=hatch)).classification
        == "confirmed"
    )
    assert (
        matching.evaluate(mi(body="5 Doors, Hatchback", model="Prius", engine_cc=1197, filters=hatch)).classification
        == "rejected"
    )
    assert matching.evaluate(mi(body="People Mover", model="X-Trail")).classification == "confirmed"  # size evidenced


def test_missing_mandatory_equipment_unverified_and_absent_rejected():
    r = matching.evaluate(mi(features=["Touchscreen", "Cruise Control", "Blind Spot Monitor", "AEB"]))
    assert r.classification == "potential" and any("Adaptive Cruise" in x for x in r.uncertainties)
    ev = equipment.evaluate(
        title="",
        features=FULL[:3],
        description="no autonomous emergency braking",
        make=None,
        model=None,
        year=None,
        variant=None,
        market="JDM",
    )
    assert matching.evaluate(mi(evidence=ev)).classification == "rejected"


def test_optional_features_never_cause_rejection():
    r = matching.evaluate(mi())  # no lane keep, HUD, 360 camera, sunroof...
    assert r.classification == "confirmed"


def test_odometer_range_is_a_hard_filter_owner_amendment():
    # owner amendment 2026-12-01: Kms is a hard range; default 0-120,000 km since 2026-12-08
    assert matching.evaluate(mi(odometer_km=120000)).classification == "confirmed"  # boundary included
    assert matching.evaluate(mi(odometer_km=120001)).classification == "rejected"
    flt = {**filters.defaults(), "km_to": 150000}
    lo = matching.evaluate(mi(odometer_km=60000, filters=flt))
    hi = matching.evaluate(mi(odometer_km=140000, filters=flt))
    assert hi.classification == "confirmed" and hi.score < lo.score  # within a wider range: ranked lower
    r = matching.evaluate(mi(odometer_km=None))
    assert r.classification == "potential" and "Odometer not verified" in r.uncertainties


def test_hev_or_phev_mandatory_mild_hybrid_and_petrol_rejected():
    h = matching.evaluate(mi(powertrain="FULL_HEV"))
    ph = matching.evaluate(mi(powertrain="PHEV", fuel="PHEV"))
    assert h.classification == ph.classification == "confirmed" and h.score == ph.score  # no bonus for HEV/PHEV
    assert matching.evaluate(mi(powertrain="NOT_HYBRID", fuel="Petrol")).classification == "rejected"
    assert matching.evaluate(mi(powertrain="NOT_HYBRID", fuel="Electric")).classification == "rejected"  # BEV
    assert matching.evaluate(mi(powertrain="MHEV")).classification == "rejected"
    unv = matching.evaluate(mi(powertrain="HYBRID_UNVERIFIED"))
    assert unv.classification == "potential" and any("mild" in u for u in unv.uncertainties)
    assert matching.evaluate(mi(powertrain="UNKNOWN", fuel=None)).classification == "potential"


def test_size_vs_evoque_is_no_longer_a_condition():
    # owner decision 2026-12-07: the Evoque size rule neither rejects nor leaves an open item, even if stored
    evoque = {**filters.defaults(), "min_size": "evoque"}
    assert matching.evaluate(mi(size="fail", size_note="wheelbase 2630")).classification == "confirmed"
    assert matching.evaluate(mi(size="fail", size_note="wheelbase 2630", filters=evoque)).classification == "confirmed"
    r = matching.evaluate(mi(size="unknown", dims=None, filters=evoque))
    assert r.classification == "confirmed" and not any("Evoque" in u for u in r.uncertainties)
    # "crossover"/"station wagon" labels never reject on their own when the size is evidenced
    assert matching.evaluate(mi(body="Station Wagon", model="Somemodel", size="pass")).classification == "confirmed"


def test_inactive_or_stale_not_confirmed():
    assert matching.evaluate(mi(status="sold")).classification == "rejected"
    assert matching.evaluate(mi(verified_at=NOW - timedelta(hours=30))).classification == "availability_unknown"
    assert matching.evaluate(mi(status="temporarily_unavailable")).classification == "availability_unknown"
    assert matching.evaluate(mi(status="verification_failed")).classification == "availability_unknown"


def test_potential_requires_basics_and_advertised_price_within_budget():
    unknown_eq = ["Cruise Control"]
    assert matching.evaluate(mi(features=unknown_eq)).classification == "potential"
    assert matching.evaluate(mi(features=unknown_eq, price_nzd=31000)).classification == "rejected"
    assert matching.evaluate(mi(features=unknown_eq, region="Christchurch")).classification == "potential"
    assert matching.evaluate(mi(features=unknown_eq, year=2015)).classification == "rejected"
    assert matching.evaluate(mi(features=unknown_eq, region=None)).classification == "unverified"
    assert (
        matching.evaluate(mi(features=unknown_eq, body=None, model="Unknownmobile", size="unknown", dims=None)).classification
        == "unverified"
    )


def test_advertised_price_over_budget_rejected_whatever_the_orc():
    assert matching.evaluate(mi(price_nzd=30500, orc_nzd=None, orc_included=None)).classification == "rejected"


def test_indirect_evidence_is_potential_not_confirmed():
    r = matching.evaluate(mi(features=["Touchscreen", "EyeSight", "Blind Spot Monitor"]))
    assert r.classification == "potential" and any("indirectly" in u for u in r.uncertainties)


def test_confirmed_absence_rejects_even_with_other_uncertainty():
    ev = equipment.evaluate(
        title="",
        features=["Cruise Control"],
        description="no blind spot monitor",
        make=None,
        model=None,
        year=None,
        variant=None,
        market="JDM",
    )
    assert matching.evaluate(mi(evidence=ev)).classification == "rejected"


def test_potential_and_confirmed_are_scored_for_ranking():
    assert matching.evaluate(mi(features=["Cruise Control"])).score is not None


def test_no_brand_or_country_bias_without_evidence():
    toyota = matching.evaluate(mi(make="Toyota", model="RAV4"))
    kia = matching.evaluate(mi(make="Kia", model="Sportage"))
    hyundai = matching.evaluate(mi(make="Hyundai", model="Tucson"))
    assert toyota.score == kia.score == hyundai.score  # same facts -> same score
    assert toyota.completeness == kia.completeness


def test_score_uses_cited_evidence_only_and_completeness_is_separate():
    base = matching.evaluate(mi())
    good = matching.evaluate(mi(characteristics={("reliability", "assessment"): {"value": "good", "source": "s"}}))
    bad = matching.evaluate(mi(characteristics={("reliability", "assessment"): {"value": "concerns", "source": "s"}}))
    assert good.score > base.score > bad.score
    assert good.completeness == bad.completeness == base.completeness + 25  # reliability weight now evidenced
    # unknown is neutral: neither poor nor good
    assert base.score_parts["reliability"]["value"] is None


def test_lane_bonus_lka_over_ldw_never_double_counted():
    ldw = matching.evaluate(mi(features=FULL + ["Lane Departure Warning"]))
    lka = matching.evaluate(mi(features=FULL + ["Lane Keep Assist"]))
    both = matching.evaluate(mi(features=FULL + ["Lane Keep Assist", "Lane Departure Warning"]))
    none = matching.evaluate(mi())
    assert none.score < ldw.score < lka.score == both.score
    assert ldw.classification == lka.classification == none.classification == "confirmed"  # bonuses never required


def test_high_score_never_overrides_a_mandatory_rule():
    rich = dict(characteristics={(d, "assessment"): {"value": "good", "source": "s"} for d in ("reliability",)})
    assert matching.evaluate(mi(powertrain="MHEV", **rich)).classification == "rejected"


def test_korean_suv_models_recognised():
    for m in ("Santa Fe", "Sorento", "Tucson", "Sportage", "Kona", "Niro", "GV70", "Palisade"):
        assert matching.is_suv("5 Doors, Hatchback" if m in ("Kona", "Niro") else None, m) in (True,), m


def test_suv_detection_is_brand_neutral_and_never_rejects_unknown_wagons():
    assert matching.is_suv("Station Wagon, 5 doors", "HAVAL Jolion") is True
    assert matching.is_suv("Station Wagon", "Range Rover Sport") is True
    assert matching.is_suv("Station Wagon", "Model Y") is True
    assert matching.is_suv("Station Wagon", "Someunknownmodel") is None  # unknown, not rejected
    assert matching.is_suv("Utility", "Ranger") is False
    assert matching.is_suv("People Mover", "Carnival") is False
    assert matching.is_suv("Sedan", "Corolla") is False


def test_short_model_codes_and_saloon():
    from acf.matching import is_suv

    assert is_suv("Station Wagon, 5 seats", "HAVAL H6") is True
    assert is_suv("Saloon, 4 doors, 5 seats", "Sonata") is False


def test_colour_black_and_blue_rejected_unknown_only_potential():
    from acf import colour

    for c in (
        "Black",
        "BLACK",
        "Jet Black",
        "Phantom Black Pearl",
        "Abyss Black Pearl",
        "Navy Blue",
        "Dark Blue",
        "Light Blue",
        "Midnight Blue",
        "Sapphire",
        "Ebony",
        "Onyx",
        "Cobalt Blue Metallic",
    ):
        assert colour.classify(c)[0] == colour.EXCLUDED, c
        assert matching.evaluate(mi(colour=c)).classification == "rejected", c
    for c in ("White", "PEARL WHITE", "Ecotronic Grey Pearl", "Silver", "Red Diamond", "Mirage Green", "Gold", "Titanium"):
        assert colour.classify(c)[0] == colour.ACCEPTED, c
        assert matching.evaluate(mi(colour=c)).classification == "confirmed", c
    # owner 2026-12-09: only the colour list decides; an unknown colour is no longer an open item
    for c in (None, "", "Cardrona", "Midnight"):
        r = matching.evaluate(mi(colour=c))
        assert r.classification == "confirmed" and not any("olour" in u for u in r.uncertainties), c
    for c in ("Volcanic Red with Black Roof", "White/Black", "BLUEGREY"):  # any black/blue part counts
        assert matching.evaluate(mi(colour=c)).classification == "rejected", c


def test_colour_filter_include_and_exclude_modes():
    """Owner 2026-12-09: Include = only cars of the ticked colours (Any = every colour); Exclude = not those colours.
    A ticked colour matches every shade that names it ("Light Blue", "Black Blue" are blue)."""
    from acf import filters as f

    inc_blue = {**f.defaults(), "colour_mode": "include", "colours": ["blue"]}
    for c in ("Light Blue", "Black Blue", "Navy", "Sapphire Blue Metallic"):
        assert matching.evaluate(mi(colour=c, filters=inc_blue)).classification == "confirmed", c
    for c in ("White", "Red", None, "Cardrona"):  # not blue, or colour unknown: not shown
        r = matching.evaluate(mi(colour=c, filters=inc_blue))
        assert r.classification == "rejected" and any("chosen colours" in x for x in r.reasons), c
    inc_any = {**f.defaults(), "colour_mode": "include", "colours": ["any"]}
    for c in ("Jet Black", "Navy", None, "White"):
        assert matching.evaluate(mi(colour=c, filters=inc_any)).classification == "confirmed", c
    exc_white_red = {**f.defaults(), "colour_mode": "exclude", "colours": ["white", "red"]}
    assert matching.evaluate(mi(colour="Pearl White", filters=exc_white_red)).classification == "rejected"
    assert matching.evaluate(mi(colour="Jet Black", filters=exc_white_red)).classification == "confirmed"
    # validation: canonical order, Any only in Include, empty Include = Any
    v = f.validate({"colour_mode": "exclude", "colours": ["blue", "any", "black"]}, this_year=2026)
    assert (v["colour_mode"], v["colours"]) == ("exclude", ["black", "blue"])
    assert f.validate({"colour_mode": "include", "colours": []}, this_year=2026)["colours"] == ["any"]
    assert f.validate({"colour_mode": "include", "colours": ["red", "any"]}, this_year=2026)["colours"] == ["any"]
    for bad in ({"colour_mode": "only"}, {"colours": ["pink"]}, {"colours": "blue"}):
        try:
            f.validate(bad, this_year=2026)
        except f.FilterError:
            continue
        raise AssertionError(bad)


def test_colour_never_inferred_from_trim_or_model_name():
    # "Black Edition" / "Blue Line" in the grade says nothing about this car's paint
    r = matching.evaluate(mi(colour=None, model="RAV4 Black Edition", make="Toyota"))
    assert r.classification == "confirmed"


def test_origin_filter_default_eu_japan_korea():
    """Owner request 2026-12-01: country of origin = the brand's home region; default EU + Japan + Korea."""
    from acf import filters as f

    assert (f.origin("Toyota"), f.origin("Kia"), f.origin("Land Rover"), f.origin("GWM"), f.origin("Ford")) == (
        "JP",
        "KR",
        "EU",
        "CN",
        "AMERICAS",
    )
    assert matching.evaluate(mi(origin="KR", make="Kia")).classification == "confirmed"
    assert matching.evaluate(mi(origin="EU", make="Volvo")).classification == "confirmed"
    r = matching.evaluate(mi(origin="CN", make="GWM"))
    assert r.classification == "rejected" and any("origin" in x for x in r.reasons)
    assert matching.evaluate(mi(origin="AMERICAS", make="Jeep")).classification == "rejected"
    flt = {**f.defaults(), "origins": ["CN"]}
    assert matching.evaluate(mi(origin="CN", make="GWM", filters=flt)).classification == "confirmed"
    unk = matching.evaluate(mi(origin=None, make="Unheardof"))
    assert unk.classification == "potential" and "Country of origin not verified" in unk.uncertainties


def test_engine_size_filter_single_choice_at_least():
    """Owner request 2026-12-01: single engine-size choice (default 1.5 L since 2026-12-07); cars >= the choice qualify."""
    from acf import filters as f

    assert f.nominal_litres(1998) == 2.0 and f.nominal_litres(1990) == 2.0 and f.nominal_litres(1798) == 1.8
    assert matching.evaluate(mi(engine_cc=1987)).classification == "confirmed"  # sold as 2.0 L
    assert matching.evaluate(mi(engine_cc=2487)).classification == "confirmed"
    assert matching.evaluate(mi(engine_cc=1598)).classification == "confirmed"
    r = matching.evaluate(mi(engine_cc=1598, filters={**f.defaults(), "engine_min_l": "2.0"}))
    assert r.classification == "rejected" and any("engine 1.6 L below 2.0 L" in x for x in r.reasons)
    assert matching.evaluate(mi(engine_cc=1197)).classification == "rejected"  # below the 1.5 L default
    unk = matching.evaluate(mi(engine_cc=None))
    assert unk.classification == "potential" and "Engine size not verified" in unk.uncertainties
    assert matching.evaluate(mi(engine_cc=1598, filters={**f.defaults(), "engine_min_l": "1.6"})).classification == "confirmed"
    assert matching.evaluate(mi(engine_cc=998, filters={**f.defaults(), "engine_min_l": None})).classification == "confirmed"
    with pytest.raises(f.FilterError):
        f.validate({"engine_min_l": "1.9"}, this_year=2026)
    with pytest.raises(f.FilterError):
        f.validate({"origins": []}, this_year=2026)
    # engine size is read only from the listing's own text
    assert f.engine_cc("2024 Kia Seltos IV LX 2.0P 5Dr Wagon") == 2000
    assert f.engine_cc("Facelift Ultra HEV 1.5P 4X2") == 1500 and f.engine_cc("1798 cc, Hybrid") == 1798
    assert f.engine_cc("Dual 12.3 inch display") is None and f.engine_cc("HYBRID S") is None


def test_v330_size_rule_is_separate_and_legacy_filters_are_migrated():
    d = filters.defaults()
    assert d["bodies"] == ["suv", "station_wagon"] and d["min_size"] == "any" and d["seats"] == ["5", "6", "7"]
    # stored v3.2 default ("SUV or equivalent >= Evoque") -> the new default body styles, size rule kept;
    # every other stored setting (seats, price elsewhere) is preserved
    old = filters.load('{"bodies": ["suv_evoque"], "seats": ["5", "7"]}')
    assert old["bodies"] == ["hatchback", "station_wagon", "suv"] and old["min_size"] == "evoque" and old["seats"] == ["5", "7"]
    # a customised v3.2 list keeps its other bodies; the combined choice becomes "suv"
    assert filters.load('{"bodies": ["suv_evoque", "ute"]}')["bodies"] == ["suv", "ute"]
    # stored v3.2 filter without the size choice -> no size rule, as before
    assert filters.load('{"bodies": ["suv", "ute"]}')["min_size"] == "any"
    assert sorted(filters.validate({"bodies": ["suv_evoque"]}, this_year=2026)["bodies"]) == ["hatchback", "station_wagon", "suv"]
    with pytest.raises(filters.FilterError):
        filters.validate({"min_size": "huge"}, this_year=2026)
    big_wagon = mi(body="Station Wagon", model="Unknownwagon", size="pass")
    assert matching.evaluate(big_wagon).classification == "confirmed"
    any_size = {**filters.defaults(), "min_size": "any", "bodies": ["hatchback", "station_wagon", "suv"]}
    assert matching.evaluate(mi(body="Hatchback", model="Swift", size="fail", filters=any_size)).classification == "confirmed"


def test_price_range_from_the_cars_filter_owner_2026_12_08():
    flt = {**filters.defaults(), "price_from": 20000}
    assert matching.evaluate(mi(price_nzd=20000, filters=flt)).classification == "confirmed"  # boundary included
    r = matching.evaluate(mi(price_nzd=19999, filters=flt))
    assert r.classification == "rejected" and any("below minimum 20000" in x for x in r.reasons)
    assert filters.validate({**filters.defaults(), "price_from": 5000, "price_to": 40000}, this_year=2026)["price_to"] == 40000
    import pytest

    with pytest.raises(filters.FilterError):
        filters.validate({**filters.defaults(), "price_from": 40000, "price_to": 30000}, this_year=2026)


def test_filter_price_to_overrides_the_settings_maximum():
    from acf import pipeline

    us = {"max_price_nzd": 35000, "filters_json": None}
    assert pipeline.effective_max_price(us) == 35000  # "To" = Any: the Settings maximum
    us["filters_json"] = '{"price_to": 45000}'
    assert pipeline.effective_max_price(us) == 45000
