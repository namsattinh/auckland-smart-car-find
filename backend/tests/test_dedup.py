from acf.dedup import DedupItem, group, representative


def it(i, src, **kw):
    base = dict(
        make="Toyota",
        model="RAV4",
        year=2019,
        odometer_km=60000,
        price_nzd=27000,
        colour="White",
        vin=None,
        registration=None,
        active=True,
        verified_at="2026-12-01T00:00:00Z",
        total_price_nzd=27795,
    )
    base.update(kw)
    return DedupItem(i, src, **base)


def test_exact_vin_merges_across_sources():
    gs = group([it(1, "a", vin="JTM123", odometer_km=1), it(2, "b", vin="JTM123", odometer_km=99999)])
    assert len(gs) == 1


def test_different_vins_never_merge():
    assert len(group([it(1, "a", vin="A1"), it(2, "b", vin="B2")])) == 2


def test_fuzzy_merge_needs_same_car_evidence_across_sources_only():
    assert len(group([it(1, "a"), it(2, "b", odometer_km=60050)])) == 1  # same colour, odometer re-read
    assert len(group([it(1, "a", colour=None), it(2, "b", colour=None)])) == 1  # same exact price
    assert len(group([it(1, "a"), it(2, "a")])) == 2  # same dealer, different stock numbers


def test_similar_title_price_or_mileage_is_not_enough():
    # owner rule 2026-12-03: similar is not the same car
    assert len(group([it(1, "a", colour=None), it(2, "b", colour=None, price_nzd=26900)])) == 2  # price 0.4 % apart
    assert len(group([it(1, "a"), it(2, "b", odometer_km=60150, price_nzd=26500)])) == 2  # 150 km apart
    assert len(group([it(1, "a"), it(2, "b", odometer_km=None)])) == 2
    assert len(group([it(1, "a"), it(2, "b", odometer_km=62000)])) == 2
    assert len(group([it(1, "a"), it(2, "b", colour="Black")])) == 2  # colour conflict vetoes even an equal price
    assert len(group([it(1, "a"), it(2, "b", year=2018)])) == 2
    assert len(group([it(1, "a", registration="ABC123"), it(2, "b", registration="XYZ789")])) == 2


def test_no_chaining_of_different_cars_through_a_third_listing():
    # b matches a (colour) and c (price), but a and c are different cars (colours differ): nothing may chain them
    a = it(1, "a", colour="White", price_nzd=27000)
    b = it(2, "b", colour=None, price_nzd=27000)
    c = it(3, "c", colour="Silver", price_nzd=27000)
    gs = group([a, b, c])
    assert not any({1, 3} <= {x.listing_id for x in g} for g in gs)


def test_vin_with_conflicting_plate_is_not_merged():
    assert len(group([it(1, "a", vin="V1", registration="AAA111"), it(2, "b", vin="V1", registration="BBB222")])) == 2


def test_representative_prefers_active_recent_then_cheapest():
    g = [
        it(1, "a", active=False),
        it(2, "b", verified_at="2026-11-30T00:00:00Z"),
        it(3, "c", total_price_nzd=27000),
        it(4, "d", total_price_nzd=28000),
    ]
    assert representative(g).listing_id == 3


def test_cross_listed_car_with_rounded_odometer_or_shade_name_is_one_car():
    # owner 2026-12-11: a dealer car also advertised elsewhere must be shown once
    assert len(group([it(1, "a", odometer_km=98541), it(2, "b", odometer_km=98000, colour=None)])) == 1  # same price
    assert len(group([it(1, "a", colour="Pearl White"), it(2, "b", colour="WHITE", odometer_km=60040)])) == 1
    assert len(group([it(1, "a", colour="Pearl White"), it(2, "b", colour="Crystal White Pearl")])) == 1
    # still never: a different basic colour, a different price beyond 100 km, or more than 1,000 km apart
    assert len(group([it(1, "a", colour="Pearl White"), it(2, "b", colour="Silver Metallic")])) == 2
    assert len(group([it(1, "a"), it(2, "b", odometer_km=60500, price_nzd=26990)])) == 2
    assert len(group([it(1, "a", colour=None), it(2, "b", colour=None, odometer_km=61200)])) == 2
