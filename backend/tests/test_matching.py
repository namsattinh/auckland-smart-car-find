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
    assert r.classification == "unverified" and "mandatory on-road costs unknown" in r.reasons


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
    assert r.classification == "unverified" and any("Adaptive Cruise" in x for x in r.reasons)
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
    assert matching.evaluate(mi(verified_at=NOW - timedelta(hours=30))).classification == "unverified"
