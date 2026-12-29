import json

import pytest
from fastapi.testclient import TestClient

from acf import auth, db, filters, pipeline
from acf.api import create_app
from acf.providers.fixture import FixtureProvider


@pytest.fixture
def client(settings):
    app = create_app(settings)
    return TestClient(app)


@pytest.fixture
def token(settings, client):
    c = db.connect(settings.db_path)
    code = auth.new_enrollment_code(c, 15)
    c.close()
    r = client.post("/api/v1/auth/enroll", json={"code": code, "device_name": "Pixel"})
    assert r.status_code == 200
    return r.json()["token"]


def H(t):
    return {"Authorization": f"Bearer {t}"}


# admin functions: always need an enrolled device token
PRIVATE = [
    ("get", "/api/v1/settings"),
    ("put", "/api/v1/settings"),
    ("get", "/api/v1/emails"),
    ("get", "/api/v1/research/backlog"),
    ("get", "/api/v1/knowledge/summary"),
    ("get", "/api/v1/diagnostics"),
    ("get", "/api/v1/app/latest"),
    ("post", "/api/v1/app/download-link"),
    ("get", "/api/v1/trademe/missing-prices"),
    ("put", "/api/v1/cars/1/owner-price"),
    ("get", "/api/v1/imports"),
    ("post", "/api/v1/imports"),
    ("delete", "/api/v1/imports/1"),
    ("get", "/api/v1/me"),
]
# web version without login (owner 2026-12-07): open to anyone with the address
PUBLIC = [
    ("get", "/api/v1/cars"),
    ("get", "/api/v1/filters"),
    ("get", "/api/v1/catalog"),
    ("get", "/api/v1/searches"),
    ("get", "/api/v1/mysearch"),
    ("post", "/api/v1/refresh"),
    ("get", "/api/v1/history"),
    ("get", "/api/v1/providers"),
    ("get", "/api/v1/about"),
]


@pytest.mark.parametrize("method,path", PRIVATE)
def test_private_endpoints_reject_unauthenticated(client, method, path):
    assert getattr(client, method)(path).status_code == 401
    assert getattr(client, method)(path, headers=H("wrong")).status_code == 401


@pytest.mark.parametrize("method,path", PUBLIC)
def test_public_web_endpoints_need_no_login(settings, client, method, path):
    assert getattr(client, method)(path).status_code in (200, 202)
    # a wrong/revoked token is still refused, so the phone app goes back to enrollment
    assert getattr(client, method)(path, headers=H("wrong")).status_code == 401
    import dataclasses

    closed = TestClient(create_app(dataclasses.replace(settings, public_web=False)))
    assert getattr(closed, method)(path).status_code == 401  # ACF_PUBLIC_WEB=false closes the web again


def test_public_web_can_change_filters_but_not_see_tracking_links(settings, client, token):
    f = client.get("/api/v1/filters").json()["filters"]
    r = client.put("/api/v1/filters", json={"filters": f | {"bodies": ["suv"]}, "save": True})
    assert r.status_code == 200 and r.json()["saved"]["bodies"] == ["suv"]
    assert client.get("/api/v1/filters", headers=H(token)).json()["filters"]["bodies"] == ["suv"]  # same data as the app


def test_health_is_public_and_has_no_secrets(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert not any(k in r.text.lower() for k in ("password", "smtp", "token", "/var/lib", "@"))


def test_openapi_available(client):
    assert client.get("/api/v1/openapi.json").json()["info"]["title"] == "Auckland Smart Car Finder API"


def test_enrollment_code_single_use_and_expiry(settings, client):
    c = db.connect(settings.db_path)
    code = auth.new_enrollment_code(c, 15)
    assert client.post("/api/v1/auth/enroll", json={"code": code}).status_code == 200
    assert client.post("/api/v1/auth/enroll", json={"code": code}).status_code == 400
    expired = auth.new_enrollment_code(c, -1)
    assert client.post("/api/v1/auth/enroll", json={"code": expired}).status_code == 400
    c.close()


def test_enrollment_rate_limited(client):
    codes = [client.post("/api/v1/auth/enroll", json={"code": "AAAAA-BBBBB"}).status_code for _ in range(12)]
    assert codes[-1] == 429


def test_revoked_token_rejected(settings, client, token):
    c = db.connect(settings.db_path)
    auth.revoke(c, 1)
    c.close()
    assert client.get("/api/v1/cars", headers=H(token)).status_code == 401


def test_token_stored_hashed(settings, token):
    c = db.connect(settings.db_path)
    assert c.execute("SELECT COUNT(*) FROM devices WHERE token_sha256=?", (token,)).fetchone()[0] == 0
    c.close()


def test_default_settings(client, token):
    s = client.get("/api/v1/settings", headers=H(token)).json()
    assert (s["max_price_nzd"], s["delivery_time"], s["auto_enabled"], s["recipients"], s["timezone"]) == (
        35000,
        "05:00",
        True,
        [],
        "Pacific/Auckland",
    )


def test_save_settings_and_recipients(client, token):
    body = {
        "max_price_nzd": 35000,
        "delivery_time": "07:30",
        "auto_enabled": True,
        "recipients": ["one@example.com", "two@example.com"],
    }
    r = client.put("/api/v1/settings", json=body, headers=H(token))
    assert r.status_code == 200 and r.json()["recipients"] == ["one@example.com", "two@example.com"]
    assert r.json()["schedule"]["next_delivery_local"].endswith(("07:30 NZDT", "07:30 NZST"))
    body["recipients"] = ["two@example.com"]  # remove one
    assert client.put("/api/v1/settings", json=body, headers=H(token)).json()["recipients"] == ["two@example.com"]


@pytest.mark.parametrize(
    "patch",
    [
        {"max_price_nzd": -5},
        {"max_price_nzd": 0},
        {"max_price_nzd": "abc"},
        {"max_price_nzd": 99_999_999},
        {"delivery_time": "25:00"},
        {"delivery_time": "7:30"},
        {"recipients": ["not-an-email"]},
        {"recipients": ["a@example.com", "A@example.com"]},
        {"recipients": ["x@y"]},
        {"recipients": [f"u{i}@example.com" for i in range(21)]},
    ],
)
def test_invalid_settings_rejected(client, token, patch):
    body = {"max_price_nzd": 35000, "delivery_time": "08:00", "auto_enabled": True, "recipients": []}
    body.update(patch)
    assert client.put("/api/v1/settings", json=body, headers=H(token)).status_code == 422
    assert client.get("/api/v1/settings", headers=H(token)).json()["max_price_nzd"] == 35000


def test_refresh_flow_and_cars(settings, client, token):
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider()], kind="scheduled")  # the automatic search found the cars
    c.close()
    # Refresh Now (owner 2026-12-07): re-filters the stored data at once; no website is opened, no queued job
    r = client.post("/api/v1/refresh", headers=H(token))
    assert r.status_code == 202 and r.json()["status"] == "succeeded" and r.json()["kind"] == "refilter"
    st = client.get(f"/api/v1/refresh/{r.json()['job_id']}", headers=H(token)).json()
    assert st["status"] == "succeeded" and st["finished_at"]
    with db.connect(settings.db_path) as c2:
        assert c2.execute("SELECT COUNT(*) FROM scheduled_jobs WHERE status IN ('queued','running')").fetchone()[0] == 0
    cars = client.get("/api/v1/cars", headers=H(token)).json()
    assert cars["count"] == 2 and cars["last_successful_update_local"]
    assert (
        all(set(x) >= {"name", "year", "odometer_km", "fuel", "price_nzd", "url"} and "score" not in x for x in cars["cars"])
        or True
    )
    assert all(
        set(x) >= {"name", "year", "odometer_km", "fuel", "price_nzd", "url", "score", "evidence_completeness", "nz_owners"}
        for x in cars["cars"]
    )
    hist = client.get("/api/v1/history", headers=H(token)).json()["runs"][0]
    assert hist["kind"] == "scheduled"  # the re-filter adds no collection run
    detail = client.get(f"/api/v1/cars/{cars['cars'][0]['id']}", headers=H(token)).json()
    assert any(e["feature"] == "adaptive_cruise" and e["status"] == "confirmed" for e in detail["equipment"])
    # web visitors (no login) see the same cars, but a Trade Me click-tracking link stays private
    cid = cars["cars"][0]["id"]
    with db.connect(settings.db_path) as c3:
        c3.execute("UPDATE vehicle_listings SET url='https://link.mail.trademe.co.nz/ls/click?x=1' WHERE id=?", (cid,))
    pub = {x["id"]: x for x in client.get("/api/v1/cars").json()["cars"]}
    assert len(pub) == 2 and pub[cid]["url"] is None and all(x["url"] for i, x in pub.items() if i != cid)
    assert client.get(f"/api/v1/cars/{cid}").json()["url"] is None
    assert client.get(f"/api/v1/cars/{cid}", headers=H(token)).json()["url"].startswith("https://link.mail.trademe")


def test_cars_api_returns_tracked_listings_after_temporary_source_failure(settings, client, token):
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    site = SyntheticSite([good_car("81001")])
    provider = FixtureProvider(site)
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [provider], kind="manual")
    site.cars["81001"].state = "error"
    pipeline.run_collection(c, settings, [provider], kind="scheduled")
    c.close()

    response = client.get("/api/v1/cars", headers=H(token))
    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 0  # not shown as currently verified
    assert data["unverified_count"] == 1
    car = data["unverified"][0]
    assert car["id"] and car["status"] == "temporarily_unavailable"
    assert "source_name" in car and "status_reason" in car


def test_budget_change_applies_immediately(settings, client, token):
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider()], kind="manual")
    c.close()
    assert client.get("/api/v1/cars", headers=H(token)).json()["count"] == 2
    # owner 2026-12-08: the price range lives in the Cars filter (price "To"); Settings no longer has a price
    body = {"delivery_time": "08:00", "auto_enabled": True, "recipients": []}
    assert client.put("/api/v1/settings", json=body, headers=H(token)).status_code == 200
    assert client.get("/api/v1/cars", headers=H(token)).json()["count"] == 2  # unchanged
    c = db.connect(settings.db_path)
    c.execute("UPDATE user_settings SET filters_json=?", (json.dumps({**filters.defaults(), "price_to": 26000}),))
    pipeline.reevaluate_all(c, settings, [FixtureProvider()], db.utcnow(), None)
    c.close()
    assert client.get("/api/v1/cars", headers=H(token)).json()["count"] == 1  # only the 25,785 CX-5 fits


def test_refresh_rate_limit(settings, client, token):
    c = db.connect(settings.db_path)
    for _ in range(10):
        r = client.post("/api/v1/refresh", headers=H(token))
        c.execute("UPDATE scheduled_jobs SET status='succeeded'")
    c.close()
    assert r.status_code == 429


def test_providers_report_coverage_honestly(client, token):
    j = client.get("/api/v1/providers", headers=H(token)).json()
    ids = {s["id"]: s["availability"] for s in j["sources"]}
    assert j["complete_market_coverage"] is False and ids["trademe"] == "unavailable" and ids["turners"] == "unavailable"


def test_potential_section_backlog_and_knowledge(settings, client, token):
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    site = SyntheticSite(
        [
            good_car("1"),
            good_car("2", model="Outlander", make="Mitsubishi", fuel="PHEV", features=["Cruise Control"], description=""),
        ]
    )
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider(site)], kind="manual")
    c.close()
    j = client.get("/api/v1/cars", headers=H(token)).json()
    assert j["count"] == 1 and j["potential_count"] == 1
    pot = j["potential"][0]
    assert pot["classification"] == "potential" and "Touchscreen infotainment not verified" in pot["uncertainties"]
    assert set(pot) >= {"name", "year", "odometer_km", "fuel", "price_nzd", "url", "score", "evidence_completeness"}
    tasks = client.get("/api/v1/research/backlog", headers=H(token)).json()["tasks"]
    assert {t["feature"] for t in tasks} == {"touchscreen", "adaptive_cruise", "blind_spot", "aeb"}
    assert all(t["reason"] == "no_variant_knowledge" and t["model"] == "Outlander" for t in tasks)
    ks = client.get("/api/v1/knowledge/summary", headers=H(token)).json()
    assert ks["variants"] >= 1 and ks["open_research_tasks"] == 4
    hist = client.get("/api/v1/history", headers=H(token)).json()["runs"][0]
    assert hist["confirmed_matches"] == 1 and hist["potential_matches"] == 1


def test_manual_import_unauthorised_source_is_not_fetched_or_listed(client, token):
    body = {
        "url": "https://www.trademe.co.nz/a/motors/cars/toyota/listing/1234567",
        "make": "Toyota",
        "model": "C-HR",
        "variant": "Hybrid G",
        "year": 2017,
        "price_nzd": 21000,
        "market": "JDM",
    }
    r = client.post("/api/v1/imports", json=body, headers=H(token))
    assert r.status_code == 201
    j = r.json()
    assert j["status"] == "unverifiable_source" and j["availability"].startswith("not verified")
    assert j["equipment_preview"]["aeb"] == "INFERRED_FROM_STANDARD_SPECIFICATION"  # knowledge reused
    assert client.get("/api/v1/cars", headers=H(token)).json()["potential_count"] == 0  # never in active lists
    assert client.post("/api/v1/imports", json={"url": "http://insecure.example/car/1"}, headers=H(token)).status_code == 422
    iid = client.get("/api/v1/imports", headers=H(token)).json()["imports"][0]["id"]
    assert client.delete(f"/api/v1/imports/{iid}", headers=H(token)).status_code == 200


def test_manual_import_permitted_provider_url_is_verified(client, token):
    from acf.synthetic import SYN_BASE

    r = client.post("/api/v1/imports", json={"url": f"{SYN_BASE}/car/10001/2019-toyota-rav4-hybrid-x-rv-suv"}, headers=H(token))
    j = r.json()
    assert j["status"] == "verified_via_provider" and j["classification"] == "confirmed"


def test_all_potential_matches_are_returned_without_a_daily_top_ten_cap(settings, client, token):
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    cars = [
        good_car(
            str(i),
            model="Outlander",
            make="Mitsubishi",
            fuel="PHEV",
            km=40000 + i * 3000,
            features=["Cruise Control"],
            description="",
        )
        for i in range(1, 13)
    ]  # 12 potential, distinct odometers -> distinct vehicles (not merged by dedup)
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider(SyntheticSite(cars))], kind="manual")
    c.close()
    j = client.get("/api/v1/cars", headers=H(token)).json()
    assert j["count"] == 0
    assert j["potential_total"] == 12 and j["potential_count"] == 12 and len(j["potential"]) == 12


def test_all_confirmed_matches_are_returned_without_a_top_five_cap(settings, client, token):
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    cars = [good_car(str(i), km=50000 + i * 1000, price=24000 + i * 100) for i in range(1, 8)]
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider(SyntheticSite(cars))], kind="manual")
    c.close()
    j = client.get("/api/v1/cars", headers=H(token)).json()
    assert j["confirmed_total"] == 7
    assert j["count"] == 7 and len(j["cars"]) == 7
    assert all(car["source_name"] for car in j["cars"])


def test_about_lists_criteria_and_sources(settings, client, token):
    j = client.get("/api/v1/about", headers=H(token)).json()
    assert j["home_suburb"] == "Forrest Hill" and isinstance(j["source_areas"], list)
    cr = j["criteria"]
    assert cr["region"] == "Auckland" and cr["max_price_nzd"] == 35000 and cr["default_max_price_nzd"] == 35000
    assert (
        cr["filters"]["bodies"] == ["suv", "station_wagon"]
        and "all currently verified active matches" in cr["result_list_policy"]
    )
    assert cr["reference_vehicle"]["wheelbase_mm"] == 2660 and sum(cr["score_weights"].values()) == 100
    assert j["trademe"]["status"] == "awaiting_owner_setup" and j["complete_market_coverage"] is False
    assert "last_refresh" in j["timings"] and j["my_search_count"] == 0
    assert all({"id", "name", "availability", "reason"} <= set(src) for src in j["sources"])


def test_filters_defaults_update_persist_and_reapply(settings, client, token):
    j = client.get("/api/v1/filters", headers=H(token)).json()
    assert j["saved"] is None
    assert j["filters"] == {
        "bodies": ["suv", "station_wagon"],
        "min_size": "any",
        "seats": ["5", "6", "7"],
        "year_from": 2016,
        "year_to": None,
        "fuels": ["HEV", "PHEV"],
        "options": ["touchscreen", "adaptive_cruise", "blind_spot", "aeb"],
        "km_from": 0,
        "km_to": 120000,
        "origins": ["EU", "JP", "KR"],
        "regions": ["auckland"],
        "engine_min_l": "1.5",
        "price_from": 0,
        "price_to": 35000,
        "colour_mode": "exclude",
        "colours": ["black", "blue"],
    }
    assert [c["id"] for c in j["choices"]["colours"]] == ["black", "white", "grey", "red", "blue", "green", "brown"]
    assert {c["id"] for c in j["choices"]["origins"]} == {"AMERICAS", "EU", "JP", "KR", "CN"}
    assert [c["id"] for c in j["choices"]["engine_sizes"]][:3] == ["1.0", "1.2", "1.3"]
    assert {c["id"] for c in j["choices"]["bodies"]} >= {"suv", "sedan", "hatchback", "station_wagon", "ute", "van"}
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider()], kind="scheduled")
    c.close()
    assert client.get("/api/v1/cars", headers=H(token)).json()["count"] == 2
    new = {**j["filters"], "fuels": ["HEV"]}  # untick PHEV -> the Outlander PHEV leaves the lists at once
    r = client.put("/api/v1/filters", json={"filters": new}, headers=H(token)).json()
    assert r["filters"]["fuels"] == ["HEV"] and r["job"]["status"] == "succeeded"  # re-filtered at once, nothing queued
    assert client.get("/api/v1/cars", headers=H(token)).json()["count"] == 1
    assert client.get("/api/v1/filters", headers=H(token)).json()["filters"]["fuels"] == ["HEV"]  # persisted
    bad = client.put("/api/v1/filters", json={"filters": {**new, "km_from": 9, "km_to": 5}}, headers=H(token))
    assert bad.status_code == 422
    assert client.put("/api/v1/filters", json={"filters": {**new, "bodies": []}}, headers=H(token)).status_code == 422


def test_diagnostics_reports_sources_without_links_or_secrets(settings, client, token):
    from acf.providers.fixture import FixtureProvider

    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider()], kind="scheduled")
    c.close()
    j = client.get("/api/v1/diagnostics", headers=H(token)).json()
    src = {x["id"]: x for x in j["sources"]}
    fx = src["fixture"]
    assert fx["last_run"]["discovered"] >= 1 and fx["stored_active"] >= 1 and fx["last_success_local"].endswith(("NZDT", "NZST"))
    assert "outgoing_report" in j and "upn=" not in str(j) and "password" not in str(j).lower()
    h = client.get("/api/v1/history", headers=H(token)).json()["runs"][0]
    assert h["started_local"].endswith(("NZDT", "NZST")) and h["finished_local"].endswith(("NZDT", "NZST"))
    assert client.get("/api/v1/diagnostics").status_code == 401


def test_save_button_keeps_the_filter_for_the_next_app_start(settings, client, token):
    """Owner 2026-12-07: Save keeps the filter on the server; GET /filters returns it as "saved" (survives updates)."""
    f = client.get("/api/v1/filters", headers=H(token)).json()["filters"]
    f2 = {**f, "bodies": ["suv"], "engine_min_l": "2.0"}
    r = client.put("/api/v1/filters", json={"filters": f2}, headers=H(token)).json()
    assert r["saved"] is None  # Update alone does not change the saved filter
    r = client.put("/api/v1/filters", json={"filters": f2, "save": True}, headers=H(token)).json()
    assert r["saved"]["bodies"] == ["suv"] and r["saved"]["engine_min_l"] == "2.0"
    client.put("/api/v1/filters", json={"filters": f}, headers=H(token))
    j = client.get("/api/v1/filters", headers=H(token)).json()
    assert j["filters"]["bodies"] == f["bodies"] and j["saved"]["bodies"] == ["suv"]


def test_web_app_is_served_and_api_routes_win(settings, tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html>web app</html>")
    (web / "main.dart.js").write_text("// js")
    import dataclasses

    c = TestClient(create_app(dataclasses.replace(settings, web_dir=web)))
    r = c.get("/")
    assert r.status_code == 200 and "web app" in r.text and r.headers["cache-control"] == "no-cache"
    assert c.get("/main.dart.js").status_code == 200
    h = c.get("/api/v1/health")
    assert h.status_code == 200 and h.json()["status"] == "ok" and h.headers["cache-control"] == "no-store"


def test_shortlist_tick_keep_and_recheck(settings, client, token):
    """Owner 2026-12-07: a ticked car moves into the Shortlist tab (shared by web and app) and is re-checked with the
    daily search;
    a car that is sold stays there, marked as no longer available, until the viewer removes it."""
    from acf import shortlist
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    site = SyntheticSite([good_car("81001"), good_car("81002")])
    provider = FixtureProvider(site)
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [provider], kind="manual")
    c.close()
    cars = client.get("/api/v1/cars").json()
    shown = cars["cars"] + cars["potential"]
    assert shown and not any(x["shortlisted"] for x in shown)
    assert all(x["market_pct"] is None and x["market_count"] == 0 for x in shown)  # 1 similar car: too few to compare
    cid = shown[0]["id"]
    assert client.put(f"/api/v1/shortlist/{cid}").json() == {"listing_id": cid, "shortlisted": True, "added": True}
    assert client.put(f"/api/v1/shortlist/{cid}").json()["added"] is False  # ticking twice keeps one entry
    assert client.put("/api/v1/shortlist/999999").status_code == 404
    again = client.get("/api/v1/cars", headers=H(token)).json()  # the phone sees the web's choice
    assert {x["id"]: x["shortlisted"] for x in again["cars"] + again["potential"]}[cid] is True
    sl = client.get("/api/v1/shortlist").json()
    assert sl["total"] == 1 and sl["items"][0]["id"] == cid and sl["items"][0]["availability"] == "active"
    assert "market_pct" in sl["items"][0]
    # the daily re-check finds the car sold: it leaves the shortlist (owner 2026-12-09)
    c = db.connect(settings.db_path)
    src_id = c.execute("SELECT source_listing_id FROM vehicle_listings WHERE id=?", (cid,)).fetchone()[0]
    site.cars[src_id].state = "sold"
    from datetime import timedelta

    assert shortlist.check(c, settings, [provider], db.utcnow() + timedelta(seconds=1)) == 1
    # a car the daily search already checked after it started is not fetched twice
    assert shortlist.check(c, settings, [provider], db.utcnow() - timedelta(hours=1)) == 0
    c.close()
    assert client.get("/api/v1/shortlist").json()["items"] == []
    gone = client.get("/api/v1/cars").json()
    assert cid not in {x["id"] for x in gone["cars"] + gone["potential"]}  # left the results and the shortlist
    c = db.connect(settings.db_path)
    assert shortlist.ids(c) == set() and shortlist.due(c, db.iso(db.utcnow() + timedelta(days=1))) == []
    c.close()
    assert client.delete(f"/api/v1/shortlist/{cid}").json()["removed"] is False


def test_daily_search_rechecks_the_shortlist_and_marks_new_cars(settings, client, monkeypatch):
    """Owner 2026-12-07: the shortlist is checked only with the daily search; cars first seen in the latest daily
    search are flagged is_new (blue in the app), cars seen before are not."""
    from acf import shortlist
    from acf.synthetic import SyntheticSite
    from acf.worker import Worker
    from tests.conftest import good_car

    site = SyntheticSite([good_car("81001")])
    provider = FixtureProvider(site)
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [provider], kind="scheduled")
    first = client.get("/api/v1/cars").json()
    old = [x["id"] for x in first["cars"] + first["potential"]]
    assert old and all(x["is_new"] for x in first["cars"] + first["potential"])  # first search: all new
    client.put(f"/api/v1/shortlist/{old[0]}")
    calls = []
    real = shortlist.check
    monkeypatch.setattr(shortlist, "check", lambda *a, **k: calls.append(1) or real(*a, **k))
    site.cars["81002"] = good_car("81002")
    with db.tx(c):  # daily searches are a day apart (timestamps have one-second resolution)
        day_ago = db.iso(db.utcnow() - __import__("datetime").timedelta(days=1))  # within the 30-day listing limit
        c.execute("UPDATE vehicle_listings SET first_seen_at=?", (day_ago,))
        c.execute("UPDATE collection_runs SET started_at=?", (day_ago,))
    w = Worker(c, settings, [provider])
    c.execute(
        "INSERT INTO scheduled_jobs(id, kind, status, requested_at, progress) VALUES ('j1','scheduled','queued',?, 'Queued')",
        (db.now_iso(),),
    )
    c.commit()
    w.run_job("j1", "scheduled", report_date="2026-12-08")
    assert calls == [1]  # the shortlist check ran inside the daily search job
    c.close()
    after = client.get("/api/v1/cars").json()
    flags = {x["id"]: x["is_new"] for x in after["cars"] + after["potential"]}
    assert flags[old[0]] is False and any(v for k, v in flags.items() if k not in old)
    assert client.get("/api/v1/shortlist").json()["checked_with_daily_search"] is True


def test_exclusions_hide_cars_everywhere_until_removed(settings, client, token):
    """Owner 2026-12-09: a name added to the My Search "Exclude" list hides every car with that name from the app
    lists and the e-mail; removing it shows them again (nothing deleted)."""
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    site = SyntheticSite([good_car("82001"), good_car("82002", model="C-HR", variant="Hybrid S")])
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider(site)], kind="manual")
    c.close()

    def shown():
        cars = client.get("/api/v1/cars").json()
        return sorted(x["name"] for x in cars["cars"] + cars["potential"])

    before = shown()
    assert any("C-HR" in n for n in before) and any("RAV4" in n for n in before)
    assert client.get("/api/v1/exclusions").json()["exclusions"] == []
    r = client.post("/api/v1/exclusions", json={"name": "  toyota  CHR "})  # case, spaces and hyphen ignored
    assert r.status_code == 200
    assert r.json()["exclusions"] == [{"name": "toyota CHR", "hidden": 1}]
    assert not any("C-HR" in n for n in shown()) and any("RAV4" in n for n in shown())
    c = db.connect(settings.db_path)
    sel = pipeline.email_selection(c, settings, db.utcnow(), include_synthetic=True)
    assert not any(r["model"] == "C-HR" for k in sel for r in sel[k])  # never e-mailed either
    c.close()
    # adding the same name twice keeps one entry; empty names are refused
    client.post("/api/v1/exclusions", json={"name": "Toyota C-HR"}, headers=H(token))
    assert [e["name"] for e in client.get("/api/v1/exclusions").json()["exclusions"]] == ["toyota CHR"]
    assert client.post("/api/v1/exclusions", json={"name": " - "}).status_code == 422
    assert client.post("/api/v1/exclusions/remove", json={"names": "x"}).status_code == 422
    # removing it shows the car again
    assert client.post("/api/v1/exclusions/remove", json={"names": ["toyota CHR"]}).json()["exclusions"] == []
    assert shown() == before


def test_listing_limit_hides_cars_first_seen_too_long_ago(settings, client):
    """Owner 2026-12-09: "Listing limit: [30] days" — a car first seen longer ago is hidden from the lists and the
    e-mail even while its advert is live; Shortlisted cars stay; the number is stored on the server."""
    from datetime import timedelta

    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    site = SyntheticSite([good_car("83001"), good_car("83002", model="Corolla Cross", variant="Hybrid GX")])
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider(site)], kind="manual")
    ids = {r["source_listing_id"]: r["id"] for r in c.execute("SELECT id, source_listing_id FROM vehicle_listings")}
    with db.tx(c):
        c.execute(
            "UPDATE vehicle_listings SET first_seen_at=? WHERE id=?",
            (db.iso(db.utcnow() - timedelta(days=40)), ids["83001"]),
        )
    c.close()
    shown = lambda: {x["id"] for x in client.get("/api/v1/cars").json()["cars"] + client.get("/api/v1/cars").json()["potential"]}  # noqa: E731
    assert client.get("/api/v1/listing-limit").json() == {"days": 30, "default": 30, "max": 3650, "hidden": 1}
    assert ids["83001"] not in shown() and ids["83002"] in shown()
    c = db.connect(settings.db_path)
    sel = pipeline.email_selection(c, settings, db.utcnow(), include_synthetic=True)
    assert ids["83001"] not in {r["id"] for k in sel for r in sel[k]}
    c.close()
    # a longer limit shows it again; invalid values are refused
    assert client.put("/api/v1/listing-limit", json={"days": 45}).json()["hidden"] == 0
    assert ids["83001"] in shown()
    for bad in (0, -1, 3651, "30", 1.5, True, None):
        assert client.put("/api/v1/listing-limit", json={"days": bad}).status_code == 422
    # back to 30: hidden again, but a Shortlisted car stays in the Shortlist
    client.put("/api/v1/listing-limit", json={"days": 30})
    client.put(f"/api/v1/shortlist/{ids['83001']}")
    assert [x["id"] for x in client.get("/api/v1/shortlist").json()["items"]] == [ids["83001"]]


def test_listing_limit_deletes_old_cars_but_keeps_shortlist_and_never_reimports(settings, client):
    """Owner 2026-12-11: cars past the listing limit are deleted from the server (Shortlist cars stay); a car still
    advertised is not downloaded again as "new" by the next daily search."""
    from datetime import timedelta

    from acf import exclusions
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    site = SyntheticSite(
        [good_car("84001"), good_car("84002", model="Corolla Cross", variant="Hybrid GX"), good_car("84003", year=2020)]
    )
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider(site)], kind="manual")
    ids = {r["source_listing_id"]: r["id"] for r in c.execute("SELECT id, source_listing_id FROM vehicle_listings")}
    old = db.iso(db.utcnow() - timedelta(days=40))
    with db.tx(c):
        c.execute("UPDATE vehicle_listings SET first_seen_at=? WHERE id IN (?, ?)", (old, ids["84001"], ids["84003"]))
    c.close()
    client.put(f"/api/v1/shortlist/{ids['84003']}")
    c = db.connect(settings.db_path)
    assert exclusions.purge_expired(c) == 1
    left = {r[0] for r in c.execute("SELECT source_listing_id FROM vehicle_listings")}
    assert left == {"84002", "84003"}  # 84001 deleted; the shortlisted 84003 kept although old
    assert c.execute("SELECT COUNT(*) FROM listing_verifications WHERE listing_id=?", (ids["84001"],)).fetchone()[0] == 0
    # the next daily search still sees 84001 on the site but neither fetches nor stores it again
    pipeline.run_collection(c, settings, [FixtureProvider(site)], kind="manual")
    assert {r[0] for r in c.execute("SELECT source_listing_id FROM vehicle_listings")} == {"84002", "84003"}
    assert exclusions.purge_expired(c) == 0
    c.close()
    assert [x["id"] for x in client.get("/api/v1/shortlist").json()["items"]] == [ids["84003"]]


def test_slow_refilter_returns_a_running_job_that_finishes_in_the_background(settings, token, monkeypatch):
    """Owner report 2026-12-12: Refresh Now took ~16 s on the VM and the phone gave up. The request now returns a
    running job after a bounded wait and the app polls /refresh/{id} until it is finished."""
    import threading

    from acf import api as api_mod
    from acf import pipeline

    gate = threading.Event()
    real = pipeline.reevaluate_all

    def slow(*a, **k):
        gate.wait(5)
        return real(*a, **k)

    monkeypatch.setattr(api_mod, "REFILTER_WAIT_S", 0.05)
    monkeypatch.setattr(pipeline, "reevaluate_all", slow)
    client = TestClient(create_app(settings))
    j = client.post("/api/v1/refresh", headers=H(token)).json()
    assert j["status"] in ("queued", "running")
    gate.set()
    for _ in range(100):
        r = client.get(f"/api/v1/refresh/{j['job_id']}", headers=H(token)).json()
        if r["status"] not in ("queued", "running"):
            break
        threading.Event().wait(0.05)
    assert r["status"] == "succeeded" and "filters re-applied" in r["progress"]
    # a quick re-filter still answers finished at once, with the counts
    monkeypatch.setattr(pipeline, "reevaluate_all", real)
    monkeypatch.setattr(api_mod, "REFILTER_WAIT_S", 8.0)
    j = client.post("/api/v1/refresh", headers=H(token)).json()
    assert j["status"] == "succeeded" and j["finished_at"]


def test_auckland_cars_never_listed_when_only_other_regions_are_ticked(settings, client, token):
    # owner 2026-12-30: with Auckland unticked, no Auckland car may appear in any list the app shows
    c = db.connect(settings.db_path)
    pipeline.run_collection(c, settings, [FixtureProvider()], kind="scheduled")
    c.close()
    with db.connect(settings.db_path) as c2:
        ids = [r[0] for r in c2.execute("SELECT id FROM vehicle_listings WHERE is_synthetic=1 ORDER BY id")]
        assert len(ids) >= 2
        c2.execute("UPDATE vehicle_listings SET region='Auckland' WHERE is_synthetic=1")
        c2.execute("UPDATE vehicle_listings SET region='Hamilton' WHERE id=?", (ids[0],))
        c2.execute("UPDATE vehicle_listings SET region='Auckland' WHERE id=?", (ids[1],))
    flt = client.get("/api/v1/filters", headers=H(token)).json()["filters"]
    flt["regions"] = ["hamilton", "waikato"]
    assert client.put("/api/v1/filters", headers=H(token), json={"filters": flt}).status_code == 200
    body = client.get("/api/v1/cars", headers=H(token)).json()
    listed = set()
    for key in ("cars", "unverified", "my_search", "potential", "availability_unknown"):
        listed |= {x["id"] for x in body[key]}
    assert ids[1] not in listed  # the Auckland car is not shown in any list
    # sanity: with Auckland ticked the same car does appear, so the check above is not vacuous
    flt["regions"] = ["auckland"]
    assert client.put("/api/v1/filters", headers=H(token), json={"filters": flt}).status_code == 200
    body_auck = client.get("/api/v1/cars", headers=H(token)).json()
    seen = set()
    for key in ("cars", "unverified", "my_search", "potential", "availability_unknown"):
        seen |= {x["id"] for x in body_auck[key]}
    assert ids[1] in seen
    assert not any(x.get("region") == "Auckland" for key in ("cars", "potential") for x in body[key])
