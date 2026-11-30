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


def test_fuzzy_merge_across_sources_only():
    assert len(group([it(1, "a"), it(2, "b", odometer_km=60150, price_nzd=26500)])) == 1
    assert len(group([it(1, "a"), it(2, "a")])) == 2  # same dealer, different stock numbers


def test_fuzzy_conservative_thresholds():
    assert len(group([it(1, "a"), it(2, "b", odometer_km=62000)])) == 2
    assert len(group([it(1, "a"), it(2, "b", price_nzd=20000)])) == 2
    assert len(group([it(1, "a"), it(2, "b", colour="Black")])) == 2
    assert len(group([it(1, "a"), it(2, "b", year=2018)])) == 2


def test_representative_prefers_active_recent_then_cheapest():
    g = [
        it(1, "a", active=False),
        it(2, "b", verified_at="2026-11-30T00:00:00Z"),
        it(3, "c", total_price_nzd=27000),
        it(4, "d", total_price_nzd=28000),
    ]
    assert representative(g).listing_id == 3
