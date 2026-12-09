"""My Car Search (docs/REQUIREMENTS.md §6-7): saved searches, matches, colour rule, email trigger, dedupe."""

from datetime import UTC, datetime

import pytest

from acf import db, emailer, mysearch, pipeline, worker
from acf.providers.fixture import FixtureProvider
from acf.synthetic import SyntheticSite
from tests.conftest import good_car
from tests.test_email import FakeSender


def _site():
    return SyntheticSite(
        [
            good_car("1"),  # automatic Confirmed (RAV4 hybrid)
            good_car("2", make="Mazda", model="CX-5", variant="25S", fuel="Petrol", colour="RED", km=90000, price=21000),
            good_car("3", make="Mazda", model="CX-5", variant="25S", fuel="Petrol", colour="Jet Black", km=50000, price=22000),
            good_car("4", make="Mazda", model="CX-5", variant="20S", fuel="Petrol", colour="Cardrona", km=50000, price=22000),
            good_car("5", make="Mazda", model="Demio", body="5 Doors, Hatchback", fuel="Petrol", colour="RED", price=9000),
        ]
    )


def _collect(conn, settings, site, now):
    return pipeline.run_collection(conn, settings, [FixtureProvider(site)], kind="scheduled", now_fn=lambda: now)


NOW = datetime(2026, 12, 1, 18, 30, tzinfo=UTC)


def test_validation_and_crud(conn):
    s = mysearch.save(
        conn,
        {
            "name": "Mazda SUV",
            "make": "Mazda",
            "model": "CX-5",
            "year_min": 2017,
            "price_max": 25000,
            "body": ["suv"],
            "fuel": ["PETROL"],
        },
    )
    assert s["id"] and s["enabled"] is True and s["body"] == ["suv"]
    s2 = mysearch.save(conn, {**s, "enabled": False}, s["id"])
    assert s2["enabled"] is False
    for bad in (
        {"name": ""},
        {"name": "x", "year_min": 2020, "year_max": 2018},
        {"name": "x", "price_min": 5, "price_max": 1},
        {"name": "x", "km_min": -1},
        {"name": "x", "model": "CX-5"},  # model needs a make
        {"name": "x", "body": ["spaceship"]},
        {"name": "x", "fuel": ["COAL"]},
    ):
        with pytest.raises(mysearch.SearchError):
            mysearch.save(conn, bad)
    assert mysearch.delete(conn, s["id"]) and mysearch.list_searches(conn) == []


def test_catalog_has_full_lists_and_grows_with_collected_listings(conn, settings):
    _collect(conn, settings, _site(), NOW)
    cat = {m["make"]: m["models"] for m in mysearch.catalog(conn)}
    assert len(cat) >= 40 and "RAV4" in cat["Toyota"] and "Demio" in cat["Mazda"]  # Demio added from listings


def test_matches_ignore_automatic_rules_but_keep_colour_and_auckland(conn, settings):
    _collect(conn, settings, _site(), NOW)
    mysearch.save(conn, {"name": "Petrol CX-5", "make": "Mazda", "model": "CX-5", "fuel": ["PETROL"], "km_max": 100000})
    got = {r["source_listing_id"]: r for r in mysearch.matches(conn, settings, NOW, include_synthetic=True)}
    # petrol accepted (user's choice); Jet Black excluded by the filter's colour list; an unknown colour ("Cardrona")
    # is no longer a reason to drop a car (owner 2026-12-09: only the colour list decides)
    assert set(got) == {"2", "4"}
    assert got["2"]["matched_searches"] == ["Petrol CX-5"]


def test_one_entry_per_vehicle_with_every_matched_search(conn, settings):
    _collect(conn, settings, _site(), NOW)
    mysearch.save(conn, {"name": "A", "make": "Mazda"})
    mysearch.save(conn, {"name": "B", "price_max": 21500})
    got = {r["source_listing_id"]: r for r in mysearch.matches(conn, settings, NOW, include_synthetic=True)}
    assert got["2"]["matched_searches"] == ["A", "B"] and got["5"]["matched_searches"] == ["A", "B"]


def test_email_sent_for_my_car_search_match_only_and_grouped_without_duplicates(conn, settings):
    site = _site()
    site.cars.pop("1")  # no automatic Confirmed match
    conn.execute("INSERT INTO email_recipients(email, created_at) VALUES ('a@example.com','x')")
    mysearch.save(conn, {"name": "Cheap hatch", "body": ["hatchback"], "price_max": 10000})
    s = FakeSender()
    w = worker.Worker(conn, settings, [FixtureProvider(site)], sender=s, now_fn=lambda: datetime(2026, 12, 1, 19, 0, tzinfo=UTC))
    w.tick()
    assert len(s.sent) == 1
    body = s.sent[0].get_body(("plain",)).get_content()
    assert emailer.MYSEARCH_TITLE in body and "Saved searches: Cheap hatch" in body and "Mazda Demio" in body
    assert body.count("Mazda Demio") == 1


def test_disabled_search_matches_nothing(conn, settings):
    _collect(conn, settings, _site(), NOW)
    mysearch.save(conn, {"name": "Off", "make": "Mazda", "enabled": False})
    assert mysearch.matches(conn, settings, NOW, include_synthetic=True) == []


def test_new_condition_has_no_source_yet(conn, settings):
    _collect(conn, settings, _site(), NOW)
    mysearch.save(conn, {"name": "New only", "condition": "new"})
    assert mysearch.matches(conn, settings, NOW, include_synthetic=True) == []
    assert db.utcnow()  # sanity
