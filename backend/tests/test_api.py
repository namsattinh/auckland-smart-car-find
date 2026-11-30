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
        30000,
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
    body = {"max_price_nzd": 30000, "delivery_time": "08:00", "auto_enabled": True, "recipients": []}
    body.update(patch)
    assert client.put("/api/v1/settings", json=body, headers=H(token)).status_code == 422
    assert client.get("/api/v1/settings", headers=H(token)).json()["max_price_nzd"] == 30000


def test_refresh_flow_and_cars(settings, client, token):
    r = client.post("/api/v1/refresh", headers=H(token))
    assert r.status_code == 202 and r.json()["status"] == "queued"
    again = client.post("/api/v1/refresh", headers=H(token)).json()
    assert again["job_id"] == r.json()["job_id"] and again["created"] is False  # no overlapping jobs
    from acf.worker import Worker

    c = db.connect(settings.db_path)
    Worker(c, settings, [FixtureProvider()]).process_manual()
    c.close()
    st = client.get(f"/api/v1/refresh/{r.json()['job_id']}", headers=H(token)).json()
    assert st["status"] == "succeeded"
    cars = client.get("/api/v1/cars", headers=H(token)).json()
    assert cars["count"] == 2 and cars["last_successful_update_local"]
    assert all(set(x) >= {"name", "year", "odometer_km", "fuel", "price_nzd", "url"} and "score" not in x for x in cars["cars"])
    hist = client.get("/api/v1/history", headers=H(token)).json()["runs"][0]
    assert hist["listings_collected"] == 3 and hist["confirmed_matches"] == 2
    detail = client.get(f"/api/v1/cars/{cars['cars'][0]['id']}", headers=H(token)).json()
    assert any(e["feature"] == "adaptive_cruise" and e["status"] == "confirmed" for e in detail["equipment"])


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
