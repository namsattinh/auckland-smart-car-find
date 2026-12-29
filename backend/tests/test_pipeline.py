import json

from acf import db, filters, pipeline
from acf.providers.fixture import FixtureProvider
from acf.synthetic import SyntheticSite
from tests.conftest import good_car


def run(conn, settings, providers, clock):
    return pipeline.run_collection(conn, settings, providers, kind="manual", now_fn=clock)


def cars(conn, settings, clock):
    return pipeline.current_cars(conn, settings, clock(), include_synthetic=True)


def test_collect_confirm_and_public_fields(conn, settings, provider, clock):
    rid = run(conn, settings, [provider], clock)
    r = conn.execute("SELECT * FROM collection_runs WHERE id=?", (rid,)).fetchone()
    assert r["status"] == "succeeded" and r["listings_collected"] == 1 and r["confirmed_matches"] == 1
    pub = pipeline.car_public(cars(conn, settings, clock)[0])
    assert (
        set(pub) >= {"name", "year", "odometer_km", "fuel", "price_nzd", "url"}
        and "score" in pub
        and "evidence_completeness" in pub
    )
    # upgrade 2026-12-01: the advertised price is shown and used; the known ORC is reported separately
    assert pub["price_nzd"] == 27000 and pub["orc_nzd"] == 755 and pub["price_includes_orc"] is False


def test_confirmed_and_potential_ranking_prioritises_price_after_open_items():
    # Among equally complete matches, the cheaper advertised price is the primary ranking key.
    confirmed = [
        {"id": 1, "price_nzd": 28000, "score": 95, "completeness": 80},
        {"id": 2, "price_nzd": 24000, "score": 70, "completeness": 60},
        {"id": 3, "price_nzd": 24000, "score": 90, "completeness": 80},
    ]
    assert [r["id"] for r in pipeline._rank_confirmed(confirmed)] == [3, 2, 1]

    # For Potential, fewer unresolved mandatory items remains the first priority; price breaks that grouping.
    potential = [
        {"id": 4, "price_nzd": 22000, "score": 90, "completeness": 80, "uncertainties_json": '["ACC", "BSM"]'},
        {"id": 5, "price_nzd": 26000, "score": 90, "completeness": 80, "uncertainties_json": '["ACC"]'},
        {"id": 6, "price_nzd": 23000, "score": 70, "completeness": 60, "uncertainties_json": '["ACC"]'},
    ]
    assert [r["id"] for r in pipeline._rank_potential(potential)] == [6, 5, 4]


def test_daily_collection_keeps_yesterdays_matches_and_adds_new_ones(conn, settings, site, provider, clock):
    run(conn, settings, [provider], clock)
    assert len(cars(conn, settings, clock)) == 1

    # Next day's discovery includes the same still-active listing plus a newly matching vehicle.
    site.cars["20002"] = good_car("20002", km=65000, price=26000)
    clock.advance(hours=24)
    run(conn, settings, [provider], clock)

    active = cars(conn, settings, clock)
    assert len(active) == 2
    assert {r["source_listing_id"] for r in active} == {"20001", "20002"}


def test_sold_listing_removed_on_next_run(conn, settings, site, provider, clock):
    run(conn, settings, [provider], clock)
    site.cars["20001"].state = "removed"
    clock.advance(hours=1)
    rid = run(conn, settings, [provider], clock)
    assert cars(conn, settings, clock) == []
    assert conn.execute("SELECT removed_listings FROM collection_runs WHERE id=?", (rid,)).fetchone()[0] == 1
    assert conn.execute("SELECT status FROM vehicle_listings").fetchone()[0] == "expired"


def test_temporary_failure_is_not_sold(conn, settings, site, provider, clock):
    run(conn, settings, [provider], clock)
    site.cars["20001"].state = "error"
    clock.advance(hours=1)
    run(conn, settings, [provider], clock)
    st = conn.execute("SELECT status, verified_at FROM vehicle_listings").fetchone()
    assert st[0] == "temporarily_unavailable" and st[1] is not None
    assert cars(conn, settings, clock) == []  # not shown as verified while it cannot be checked
    site.cars["20001"].state = "active"
    clock.advance(hours=1)
    run(conn, settings, [provider], clock)
    assert len(cars(conn, settings, clock)) == 1


def test_incomplete_discovery_and_transient_detail_failure_keep_tracked_car(conn, settings, site, provider, clock):
    run(conn, settings, [provider], clock)
    site.cars["20001"].state = "error"

    class IncompleteDiscoveryProvider(FixtureProvider):
        def discover(self, client):
            return []  # the source's inventory response omitted a previously tracked listing

    incomplete = IncompleteDiscoveryProvider(site)
    rid = run(conn, settings, [incomplete], clock)

    row = conn.execute(
        "SELECT status FROM vehicle_listings WHERE source_id=? AND source_listing_id=?",
        (incomplete.id, "20001"),
    ).fetchone()
    assert row["status"] == "temporarily_unavailable"
    assert conn.execute("SELECT removed_listings FROM collection_runs WHERE id=?", (rid,)).fetchone()[0] == 0
    retained = pipeline.unverified_listings(conn, settings, clock(), include_synthetic=True)
    assert len(retained) == 1 and retained[0]["source_listing_id"] == "20001"

    site.cars["20001"].state = "active"
    clock.advance(hours=1)
    run(conn, settings, [provider], clock)
    assert pipeline.unverified_listings(conn, settings, clock(), include_synthetic=True) == []
    assert len(cars(conn, settings, clock)) == 1


def test_source_discovery_failure_keeps_existing_tracked_car(conn, settings, site, provider, clock):
    run(conn, settings, [provider], clock)

    class DiscoveryFailureProvider(FixtureProvider):
        def discover(self, client):
            raise RuntimeError("HTTP 503 inventory temporarily unavailable")

    failed = DiscoveryFailureProvider(site)
    rid = run(conn, settings, [failed], clock)
    row = conn.execute(
        "SELECT status, status_reason, verified_at FROM vehicle_listings WHERE source_id=? AND source_listing_id=?",
        (failed.id, "20001"),
    ).fetchone()
    assert row["status"] == "temporarily_unavailable"
    assert "HTTP 503" in row["status_reason"]
    assert row["verified_at"] is not None  # preserve the last successful verification timestamp
    assert conn.execute("SELECT removed_listings FROM collection_runs WHERE id=?", (rid,)).fetchone()[0] == 0
    retained = pipeline.unverified_listings(conn, settings, clock(), include_synthetic=True)
    assert len(retained) == 1 and retained[0]["source_listing_id"] == "20001"


def test_price_change_detected(conn, settings, site, provider, clock):
    run(conn, settings, [provider], clock)
    site.cars["20001"].price = 25500
    clock.advance(hours=1)
    run(conn, settings, [provider], clock)
    ch = conn.execute("SELECT changes_json FROM listing_verifications ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert json.loads(ch)["price_nzd"] == [27000, 25500]
    assert conn.execute("SELECT COUNT(*) FROM application_events WHERE kind='price_change'").fetchone()[0] == 1


def test_stale_listing_not_shown(conn, settings, provider, clock):
    run(conn, settings, [provider], clock)
    clock.advance(hours=27)
    assert cars(conn, settings, clock) == []


def test_budget_change_reevaluates(conn, settings, provider, clock):
    run(conn, settings, [provider], clock)
    conn.execute("UPDATE user_settings SET filters_json=?", (json.dumps({**filters.defaults(), "price_to": 20000}),))
    pipeline.reevaluate_all(conn, settings, [provider], clock(), None)
    assert cars(conn, settings, clock) == []


def test_partial_and_complete_provider_failure(conn, settings, clock):
    ok = FixtureProvider(SyntheticSite([good_car()]))
    bad_site = SyntheticSite([good_car("30001")])
    bad_site.sitemap_ok = False
    bad = FixtureProvider(bad_site)
    bad.id = "fixture2"
    rid = run(conn, settings, [ok, bad], clock)
    r = conn.execute("SELECT status, providers_ok, providers_failed FROM collection_runs WHERE id=?", (rid,)).fetchone()
    assert tuple(r) == ("partial", 1, 1)
    rid = run(conn, settings, [bad], clock)
    assert conn.execute("SELECT status FROM collection_runs WHERE id=?", (rid,)).fetchone()[0] == "failed"
    assert conn.execute("SELECT last_error FROM listing_sources WHERE id='fixture2'").fetchone()[0]


def test_duplicate_across_sources_listed_once(conn, settings, clock):
    a = FixtureProvider(SyntheticSite([good_car("1", price=27000)]))
    b_site = SyntheticSite([good_car("2", price=26800, km=60100)])
    b = FixtureProvider(b_site)
    b.id = "fixture_b"
    run(conn, settings, [a, b], clock)
    out = cars(conn, settings, clock)
    assert len(out) == 1 and out[0]["price_nzd"] == 26800  # cheapest verified listing chosen


def test_synthetic_hidden_unless_requested(conn, settings, provider, clock):
    run(conn, settings, [provider], clock)
    assert pipeline.current_cars(conn, settings, clock(), include_synthetic=False) == []


def test_revalidate_before_send_removes_sold(conn, settings, site, provider, clock):
    run(conn, settings, [provider], clock)
    site.cars["20001"].state = "sold"
    out = pipeline.revalidate_confirmed(conn, settings, [provider], clock, include_synthetic=True)
    assert out == {"checked": 1, "no_longer_active": 1}
    assert cars(conn, settings, clock) == []


def test_market_detection_from_explicit_listing_text():
    from acf.pipeline import detect_market

    assert detect_market("JDM", "", "NZ New") == "JDM"  # fixed provider market wins
    assert detect_market("unknown", "2019 Hyundai Tucson", "One owner, NZ New, full history") == "NZ-new"
    assert detect_market("unknown", "", "Japanese import, low km") == "JDM"
    assert detect_market("unknown", "", "NZ new? no - Japanese import") == "unknown"  # conflicting -> unknown
    assert detect_market("unknown", "", "") == "unknown"


def test_batch_bound_defers_new_listings_to_the_next_run_and_records_it(conn, settings, clock):
    """ACF_MAX_DETAIL_PAGES is a per-run batch bound (1 GB VM), never a filter: the rest come on the next run."""
    from dataclasses import replace

    site = SyntheticSite([good_car("30001"), good_car("30002"), good_car("30003")])
    s = replace(settings, max_detail_pages_per_run=2)
    run(conn, s, [FixtureProvider(site)], clock)
    assert conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 2
    ev = conn.execute("SELECT message FROM application_events WHERE message LIKE '%deferred to the next run%'").fetchone()
    assert ev is not None and "1 listing(s)" in ev[0]
    # next run (bound now covers the tracked + the deferred listing): the deferred listing is collected
    run(conn, replace(s, max_detail_pages_per_run=3), [FixtureProvider(site)], clock)
    assert conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 3


def test_unverified_section_excludes_stably_rejected_and_never_evaluated(conn, settings, clock):
    """A whole source going down must not flood the app with cars that never matched."""
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    site = SyntheticSite([good_car("30001"), good_car("30002", fuel="Diesel", variant="GX Diesel")])
    prov = FixtureProvider(site)
    run(conn, settings, [prov], clock)

    class DiscoveryFailureProvider(FixtureProvider):
        def discover(self, client):
            raise RuntimeError("HTTP 503 inventory temporarily unavailable")

    clock.advance(hours=1)
    run(conn, settings, [DiscoveryFailureProvider(site)], clock)
    statuses = {r[0]: r[1] for r in conn.execute("SELECT source_listing_id, status FROM vehicle_listings")}
    assert statuses == {"30001": "temporarily_unavailable", "30002": "temporarily_unavailable"}
    retained = pipeline.unverified_listings(conn, settings, clock(), include_synthetic=True)
    assert [r["source_listing_id"] for r in retained] == ["30001"]  # the diesel car was rejected for a stable reason


def test_unverified_section_drops_listings_after_keep_window(conn, settings, site, provider, clock):
    run(conn, settings, [provider], clock)
    site.cars["20001"].state = "error"
    clock.advance(hours=1)
    run(conn, settings, [provider], clock)
    assert len(pipeline.unverified_listings(conn, settings, clock(), include_synthetic=True)) == 1
    clock.advance(days=settings.unverified_keep_days + 1)
    run(conn, settings, [provider], clock)
    assert pipeline.unverified_listings(conn, settings, clock(), include_synthetic=True) == []


def test_fast_refilter_reuses_stored_evidence_and_matches_the_full_evaluation(tmp_path):
    """Refresh Now / filter Update (owner 2026-12-07) must give exactly the result of a full evaluation."""
    import json as _json

    from acf import db as _db
    from acf import pipeline as _p
    from acf.config import Settings as _S
    from acf.providers.fixture import FixtureProvider as _F
    from acf.synthetic import SynCar as _Car
    from acf.synthetic import SyntheticSite as _Site

    cars = [
        _Car(
            str(500 + i),
            2017 + i % 6,
            "Toyota",
            "RAV4",
            f"GX Hybrid {i}",
            30000 + i * 900,
            "Hybrid",
            20000 + i * 300,
            features=["Adaptive Cruise Control", "Blind Spot Monitor"] if i % 2 else ["Cruise Control"],
            description="Touchscreen and autonomous emergency braking. " * (i % 3),
        )
        for i in range(12)
    ]
    s = _S(db_path=tmp_path / "f.db", providers_enabled="fixture", allow_fixture_provider=True, http_min_interval_s=0)
    c = _db.connect(s.db_path)
    _db.migrate(c)
    p = _F(_Site(cars))
    _p.run_collection(c, s, [p], kind="manual")

    def snap():
        q = "SELECT listing_id, classification, reasons_json, uncertainties_json, score FROM vehicle_matching_results"
        return sorted(tuple(r) for r in c.execute(q))

    full = _p.reevaluate_all(c, s, [p], _db.utcnow(), None)
    a = snap()
    fast = _p.reevaluate_all(c, s, [p], _db.utcnow(), None, fast=True)
    assert fast == full and snap() == a
    # a filter change applies on the fast path too
    c.execute("UPDATE user_settings SET filters_json=? WHERE id=1", (_json.dumps({"fuels": ["PHEV"]}),))
    c.commit()
    after = _p.reevaluate_all(c, s, [p], _db.utcnow(), None, fast=True)
    assert after["confirmed"] == after["potential"] == 0


def test_gaps_report_aggregates_open_items_of_potential_matches(conn, settings, provider, clock):
    from acf import cli

    run(conn, settings, [provider], clock)
    out = cli.potential_gaps(conn)
    n = conn.execute("SELECT COUNT(*) FROM vehicle_matching_results WHERE classification='potential'").fetchone()[0]
    assert out["potential"] == n == sum(g["cars"] for g in out["groups"])
    assert all("http" not in g["vehicle"] for g in out["groups"])  # aggregate only: no links


def test_new_knowledge_rescores_everything_once(conn, settings, provider, clock):
    run(conn, settings, [provider], clock)
    assert pipeline.apply_new_knowledge(conn, settings, [provider], clock()) is True  # first start: full re-score
    assert pipeline.apply_new_knowledge(conn, settings, [provider], clock()) is False  # same knowledge: nothing to do
    db.kv_set(conn, "knowledge_applied", "old")
    assert pipeline.apply_new_knowledge(conn, settings, [provider], clock()) is True  # knowledge changed: once more


def test_server_learns_model_facts_from_other_adverts_and_reuses_them(conn, settings, clock):
    """Owner 2026-12-07: a fact stated consistently by adverts from >= 2 sources is stored and re-used for cars of the
    same make/model/year/powertrain whose own advert is silent; a contradiction stops it being used."""
    from acf import learning

    site = SyntheticSite(
        [
            good_car("1", variant="Hybrid G 2.5 7 Seater", features=[]),
            good_car("2", variant="Hybrid GX 2.5 7 Seater", features=[]),
            good_car("3", variant="Hybrid G"),  # silent: no engine size, no seats
        ]
    )
    run(conn, settings, [FixtureProvider(site)], clock)
    for sid in ("other_dealer", "third"):
        conn.execute(
            "INSERT INTO listing_sources(id, name, base_url, integration, availability, permission_basis)"
            " VALUES (?, ?, 'https://example.invalid', 'synthetic', 'working', 'test')",
            (sid, sid),
        )
    # the synthetic adverts all state 1990 cc / 5 seats: set what each advert states for this test
    conn.execute(
        "UPDATE vehicle_listings SET engine_cc=2487, body='5 Doors, RV/SUV, 7 seats' WHERE source_listing_id IN ('1','2')"
    )
    conn.execute("UPDATE vehicle_listings SET engine_cc=NULL, body='RV/SUV' WHERE source_listing_id='3'")
    conn.execute("UPDATE vehicle_listings SET source_id='other_dealer' WHERE source_listing_id='2'")
    out = learning.learn(conn, "2026-12-02T00:00:00Z")
    assert out["learned"] == 2
    got = learning.lookup(conn, "Toyota", "RAV4", 2019, "FULL_HEV")
    assert got == {"engine_cc": 2487, "seats": 7}
    assert learning.lookup(conn, "Toyota", "RAV4", 2020, "FULL_HEV") == {}  # other year: not assumed
    # the silent advert is now evaluated with the learned facts
    lid = conn.execute("SELECT id FROM vehicle_listings WHERE source_listing_id='3'").fetchone()[0]
    pipeline.evaluate_listing(conn, lid, settings, pipeline.user_settings(conn), clock(), None, "unknown")
    unc = json.loads(
        conn.execute("SELECT uncertainties_json FROM vehicle_matching_results WHERE listing_id=?", (lid,)).fetchone()[0]
    )
    assert "Engine size not verified" not in unc and "Seats not verified" not in unc
    # a third source contradicting the engine size -> conflict, no longer used
    conn.execute("UPDATE vehicle_listings SET source_id='third', engine_cc=1987 WHERE source_listing_id='3'")
    learning.learn(conn)
    assert learning.lookup(conn, "Toyota", "RAV4", 2019, "FULL_HEV") == {"seats": 7}


def test_one_source_alone_teaches_nothing(conn, settings, clock):
    from acf import learning

    site = SyntheticSite([good_car("1"), good_car("2")])
    run(conn, settings, [FixtureProvider(site)], clock)  # both adverts state 1990 cc / 5 seats, but one source
    assert learning.learn(conn)["learned"] == 0
    assert learning.lookup(conn, "Toyota", "RAV4", 2019, "FULL_HEV") == {}


def test_batch_bound_rechecks_tracked_cars_off_the_list_page_before_rejected_ones(conn, settings, clock):
    """Fix 2026-12-22 (owner: no Ford in the list): live matches that a dealer's list page no longer shows were queued
    behind permanently rejected cars and never re-checked, so they dropped out of the lists."""
    from dataclasses import replace

    from acf.synthetic import SYN_BASE

    a = good_car("40003")
    site = SyntheticSite(
        [good_car("40001", fuel="Diesel", variant="GX Diesel"), good_car("40002", fuel="Diesel", variant="GX Diesel"), a]
    )
    run(conn, settings, [FixtureProvider(site)], clock)
    first = conn.execute("SELECT verified_at FROM vehicle_listings WHERE source_listing_id='40003'").fetchone()[0]
    clock.advance(hours=30)
    site.cars["40004"] = good_car("40004")
    site.sitemap = lambda: (  # the list page now shows only the new car; the others are still live
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<url><loc>{SYN_BASE}{site.cars['40004'].path}</loc></url></urlset>"
    )
    run(conn, replace(settings, max_detail_pages_per_run=2), [FixtureProvider(site)], clock)
    again = conn.execute("SELECT verified_at FROM vehicle_listings WHERE source_listing_id='40003'").fetchone()[0]
    assert again > first  # the tracked car was re-checked within the bound
    assert conn.execute("SELECT count(*) FROM vehicle_listings WHERE source_listing_id='40004'").fetchone()[0] == 1


def test_gaps_report_includes_make_summary_without_prices_or_links(conn, settings, provider, clock):
    from acf import cli

    run(conn, settings, [provider], clock)
    out = cli.potential_gaps(conn)["hyundai"]
    assert out["make"] == "hyundai" and out["listings"] == sum(g["listings"] for g in out["by_model_year"])
    text = str(out)
    assert "http" not in text and "NZD" not in text and "price_nzd" not in text


def test_availability_unknown_is_listed_apart_and_never_confirmed_or_potential(conn, settings, provider, clock):
    run(conn, settings, [provider], clock)
    now = clock()
    target = conn.execute(
        "SELECT m.listing_id FROM vehicle_matching_results m JOIN vehicle_listings l ON l.id=m.listing_id "
        "WHERE l.status='active' AND l.is_synthetic=1 LIMIT 1"
    ).fetchone()[0]
    conn.execute("UPDATE vehicle_matching_results SET classification='availability_unknown' WHERE listing_id=?", (target,))
    conn.commit()
    after = pipeline.current_lists(conn, settings, now, include_synthetic=True)
    assert target not in {r["id"] for r in after["confirmed"] + after["potential"]}
    unknown = pipeline.availability_unknown_listings(conn, settings, now, include_synthetic=True)
    assert target in {r["id"] for r in unknown}
    excluded = pipeline.availability_unknown_listings(conn, settings, now, include_synthetic=True, exclude_ids={target})
    assert target not in {r["id"] for r in excluded}


def test_gaps_report_shows_saved_filter_rule_fields_only(conn, settings, provider, clock):
    from acf import cli

    assert "availability_unknown" in cli.potential_gaps(conn)
    out = cli.potential_gaps(conn)["saved_filter"]
    assert "price_to" in out and "effective_price_to" in out and "origins" in out and "regions" in out
    assert not any("token" in k or "key" in k for k in out)


def test_only_the_ticked_region_is_listed_in_the_cars_tab(conn, settings, provider, clock):
    # owner 2026-12-29: with Hamilton ticked alone, no Auckland car may appear in the Cars lists
    from acf import regions as regions_mod

    run(conn, settings, [provider], clock)
    now = clock()
    conn.execute(
        "UPDATE user_settings SET filters_json=json_set(COALESCE(filters_json,'{}'),'$.regions',json('[\"hamilton\"]')) WHERE id=1"
    )
    conn.execute("UPDATE vehicle_listings SET region='Auckland' WHERE is_synthetic=1")
    conn.execute(
        "UPDATE vehicle_listings SET region='Hamilton' WHERE id = (SELECT MIN(id) FROM vehicle_listings WHERE is_synthetic=1)"
    )
    conn.execute("UPDATE vehicle_matching_results SET classification='confirmed'")
    conn.commit()
    lists = pipeline.current_lists(conn, settings, now, include_synthetic=True)
    shown = lists["confirmed"] + lists["potential"]
    assert shown, "the Hamilton car should be listed"
    assert all(regions_mod.canonical(r["region"]) == "hamilton" for r in shown)
    assert not any(regions_mod.canonical(r["region"]) == "auckland" for r in shown)
