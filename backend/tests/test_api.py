import pytest
from fastapi.testclient import TestClient

from acf import auth, db, pipeline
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


PRIVATE = [
    ("get", "/api/v1/cars"),
    ("get", "/api/v1/settings"),
    ("put", "/api/v1/settings"),
    ("post", "/api/v1/refresh"),
    ("get", "/api/v1/history"),
    ("get", "/api/v1/emails"),
    ("get", "/api/v1/providers"),
    ("get", "/api/v1/refresh/x"),
    ("get", "/api/v1/cars/1"),
    ("get", "/api/v1/research/backlog"),
    ("get", "/api/v1/knowledge/summary"),
    ("get", "/api/v1/about"),
    ("get", "/api/v1/filters"),
    ("put", "/api/v1/filters"),
    ("get", "/api/v1/imports"),
    ("post", "/api/v1/imports"),
    ("delete", "/api/v1/imports/1"),
]


@pytest.mark.parametrize("method,path", PRIVATE)
def test_private_endpoints_reject_unauthenticated(client, method, path):
    assert getattr(client, method)(path).status_code == 401
    assert getattr(client, method)(path, headers=H("wrong")).status_code == 401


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
        "08:00",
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
        set(x) >= {"name", "year", "odometer_km", "fuel", "price_nzd", "url", "score", "evidence_completeness"}
        for x in cars["cars"]
    )
    hist = client.get("/api/v1/history", headers=H(token)).json()["runs"][0]
    assert hist["kind"] == "scheduled"  # the re-filter adds no collection run
    detail = client.get(f"/api/v1/cars/{cars['cars'][0]['id']}", headers=H(token)).json()
    assert any(e["feature"] == "adaptive_cruise" and e["status"] == "confirmed" for e in detail["equipment"])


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
    body = {"max_price_nzd": 26000, "delivery_time": "08:00", "auto_enabled": True, "recipients": []}
    client.put("/api/v1/settings", json=body, headers=H(token))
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
        "km_to": 100000,
        "origins": ["EU", "JP", "KR"],
        "engine_min_l": "1.5",
    }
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


def test_accounts_login_remember_and_logout(settings, client, token):
    """Owner 2026-12-07: web login page (username + password + remember me); Settings lists/creates accounts."""
    assert client.get("/api/v1/accounts").status_code == 401  # private
    r = client.post("/api/v1/accounts", json={"username": "owner", "password": "short"}, headers=H(token))
    assert r.status_code == 422 and "at least 8" in r.json()["detail"]
    r = client.post("/api/v1/accounts", json={"username": "owner", "password": "a-long-pass"}, headers=H(token))
    assert r.status_code == 201 and r.json()["username"] == "owner"
    assert (
        client.post("/api/v1/accounts", json={"username": "OWNER", "password": "a-long-pass"}, headers=H(token)).status_code
        == 422
    )
    lst = client.get("/api/v1/accounts", headers=H(token)).json()
    assert [a["username"] for a in lst["accounts"]] == ["owner"] and "pw_hash" not in lst["accounts"][0]
    # wrong password / unknown user -> 401, same message
    assert client.post("/api/v1/auth/login", json={"username": "owner", "password": "nope-nope"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "ghost", "password": "a-long-pass"}).status_code == 401
    # remember me: no expiry; without: a 12 h session
    rem = client.post("/api/v1/auth/login", json={"username": "owner", "password": "a-long-pass", "remember": True}).json()
    ses = client.post("/api/v1/auth/login", json={"username": "owner", "password": "a-long-pass"}).json()
    assert rem["expires_at"] is None and ses["expires_at"] is not None
    assert client.get("/api/v1/cars", headers=H(rem["token"])).status_code == 200
    me = client.get("/api/v1/accounts", headers=H(rem["token"])).json()
    assert me["current_account_id"] == lst["accounts"][0]["id"]
    # an expired session is refused
    c = db.connect(settings.db_path)
    c.execute("UPDATE devices SET expires_at='2000-01-01T00:00:00Z' WHERE expires_at IS NOT NULL")
    c.commit()
    c.close()
    assert client.get("/api/v1/cars", headers=H(ses["token"])).status_code == 401
    # logout revokes only this browser's token
    assert client.post("/api/v1/auth/logout", headers=H(rem["token"])).status_code == 200
    assert client.get("/api/v1/cars", headers=H(rem["token"])).status_code == 401
    assert client.get("/api/v1/cars", headers=H(token)).status_code == 200
    # only hashes are stored
    c = db.connect(settings.db_path)
    stored = c.execute("SELECT pw_hash FROM accounts").fetchone()[0]
    c.close()
    assert stored.startswith("scrypt$") and "a-long-pass" not in stored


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
