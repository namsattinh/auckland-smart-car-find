from datetime import UTC, datetime, timedelta

from acf import equipment, matching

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
    )
    base.update(kw)
    return matching.MatchInput(**base)


def test_confirmed_baseline_and_default_budget():
    r = matching.evaluate(mi())
    assert r.classification == "confirmed" and r.total_price_nzd == 25795 and 0 <= r.score <= 100


def test_budget_includes_on_road_costs():
    assert matching.evaluate(mi(price_nzd=29300)).classification == "rejected"  # 29300+755+40 > 30000
    assert matching.evaluate(mi(price_nzd=29200)).classification == "confirmed"  # 29995


def test_changed_budget_applies():
    assert matching.evaluate(mi(price_nzd=33000)).classification == "rejected"
    assert matching.evaluate(mi(price_nzd=33000, max_price_nzd=35000)).classification == "confirmed"


def test_unknown_orc_is_not_confirmed():
    r = matching.evaluate(mi(orc_nzd=None, orc_included=None))
    assert r.classification == "potential" and "on-road costs unknown" in r.uncertainties


def test_orc_included_price():
    assert matching.evaluate(mi(price_nzd=29950, orc_nzd=0, orc_included=True)).classification == "confirmed"


def test_older_than_2016_rejected():
    assert matching.evaluate(mi(year=2015)).classification == "rejected"


def test_location_filter():
    assert matching.evaluate(mi(region="Wellington")).classification == "rejected"
    assert matching.evaluate(mi(region=None)).classification == "unverified"


def test_not_suv_rejected_but_7_seat_suv_model_accepted():
    assert matching.evaluate(mi(body="5 Doors, Hatchback", model="Prius")).classification == "rejected"
    assert matching.evaluate(mi(body="People Mover", model="X-Trail")).classification == "confirmed"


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


def test_over_100k_km_allowed_but_ranked_lower():
    lo = matching.evaluate(mi(odometer_km=60000))
    hi = matching.evaluate(mi(odometer_km=140000))
    assert hi.classification == "confirmed" and hi.score < lo.score


def test_hybrid_preferred_petrol_accepted():
    h = matching.evaluate(mi(fuel="Hybrid"))
    p = matching.evaluate(mi(fuel="Petrol"))
    ph = matching.evaluate(mi(fuel="PHEV"))
    assert p.classification == "confirmed" and h.score > p.score and ph.score == h.score


def test_inactive_or_stale_not_confirmed():
    assert matching.evaluate(mi(status="sold")).classification == "rejected"
    assert matching.evaluate(mi(verified_at=NOW - timedelta(hours=30))).classification == "availability_unknown"
    assert matching.evaluate(mi(status="temporarily_unavailable")).classification == "availability_unknown"
    assert matching.evaluate(mi(status="verification_failed")).classification == "availability_unknown"


def test_potential_requires_basics_and_advertised_price_within_budget():
    unknown_eq = ["Cruise Control"]
    assert matching.evaluate(mi(features=unknown_eq)).classification == "potential"
    assert matching.evaluate(mi(features=unknown_eq, price_nzd=31000)).classification == "rejected"
    assert matching.evaluate(mi(features=unknown_eq, region="Hamilton")).classification == "rejected"
    assert matching.evaluate(mi(features=unknown_eq, year=2015)).classification == "rejected"
    assert matching.evaluate(mi(features=unknown_eq, region=None)).classification == "unverified"
    assert matching.evaluate(mi(features=unknown_eq, body=None, model="Unknownmobile")).classification == "unverified"


def test_unknown_orc_with_advertised_price_over_budget_rejected():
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
    nissan = matching.evaluate(mi(make="Nissan", model="X-Trail", fuel="Hybrid"))
    assert toyota.score == kia.score == hyundai.score  # same size class, same facts -> same score
    assert nissan.classification == kia.classification == "confirmed"


def test_reliability_uses_cited_variant_evidence_only():
    base = matching.evaluate(mi(make="Kia", model="Sorento")).score
    good = matching.evaluate(mi(make="Kia", model="Sorento", reliability="good")).score
    concerns = matching.evaluate(mi(make="Toyota", model="RAV4", reliability="concerns")).score
    assert good > base and concerns < matching.evaluate(mi(make="Toyota", model="RAV4")).score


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
