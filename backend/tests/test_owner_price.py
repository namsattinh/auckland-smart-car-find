"""v3.3.2: the owner types in the price of a Trade Me alert car whose e-mail had no price (synthetic alerts only)."""

from fastapi.testclient import TestClient

from acf import api, auth, db, pipeline
from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing
from tests.test_trademe_email import _msg, _now, _provider


def _setup(settings):
    c = db.connect(settings.db_path)
    db.migrate(c)
    p, _ = _provider(_msg())
    pipeline.run_collection(c, settings, [p], kind="scheduled", now_fn=_now)
    code = auth.new_enrollment_code(c, 15)
    client = TestClient(api.create_app(settings))
    token = client.post("/api/v1/auth/enroll", json={"code": code, "device_name": "Pixel"}).json()["token"]
    return c, client, {"Authorization": f"Bearer {token}"}, p


def test_missing_prices_lists_only_alert_cars_without_a_price(settings):
    c, client, h, _ = _setup(settings)
    j = client.get("/api/v1/trademe/missing-prices", headers=h).json()
    assert len(j["listings"]) == 4 and all(x["owner_price_nzd"] is None for x in j["listings"])
    assert all(x["url"].startswith("https://") for x in j["listings"])  # user-click only; the server never opens it
    assert client.get("/api/v1/trademe/missing-prices").status_code == 401
    # same marks as the Cars tab (owner 2026-12-09): new in the latest daily search, shortlist tick
    assert all(x["is_new"] is True and x["shortlisted"] is False for x in j["listings"])
    lid = j["listings"][0]["id"]
    assert client.put(f"/api/v1/shortlist/{lid}", headers=h).status_code == 200
    again = client.get("/api/v1/trademe/missing-prices", headers=h).json()["listings"]
    assert next(x for x in again if x["id"] == lid)["shortlisted"] is True
    c.close()


def test_owner_price_is_stored_evaluated_and_shown_as_owner_entered(settings):
    c, client, h, _ = _setup(settings)
    lid = client.get("/api/v1/trademe/missing-prices", headers=h).json()["listings"][0]["id"]
    r = client.put(f"/api/v1/cars/{lid}/owner-price", json={"price_nzd": 21500}, headers=h)
    assert r.status_code == 200 and r.json()["price_nzd"] == 21500 and r.json()["price_source"] == "owner"
    assert r.json()["classification"] != "confirmed"  # Trade Me alert cars are at most potential
    row = c.execute("SELECT price_nzd, price_source FROM vehicle_listings WHERE id=?", (lid,)).fetchone()
    assert tuple(row) == (21500, "owner")
    reasons = c.execute("SELECT reasons_json FROM vehicle_matching_results WHERE listing_id=?", (lid,)).fetchone()[0]
    assert "price unknown" not in reasons
    item = next(x for x in client.get("/api/v1/trademe/missing-prices", headers=h).json()["listings"] if x["id"] == lid)
    assert item["owner_price_nzd"] == 21500 and item["owner_price_at"]
    # clearing it makes the price unknown again
    r = client.put(f"/api/v1/cars/{lid}/owner-price", json={"price_nzd": None}, headers=h)
    assert r.json()["price_nzd"] is None and r.json()["price_source"] is None
    c.close()


def test_owner_price_is_kept_when_the_alert_still_has_no_price_and_replaced_when_it_has_one(settings):
    c, client, h, p = _setup(settings)
    lid = client.get("/api/v1/trademe/missing-prices", headers=h).json()["listings"][0]["id"]
    client.put(f"/api/v1/cars/{lid}/owner-price", json={"price_nzd": 21500}, headers=h)
    pipeline.run_collection(c, settings, [p], kind="scheduled", now_fn=_now)  # same alert again, still no price
    assert tuple(c.execute("SELECT price_nzd, price_source FROM vehicle_listings WHERE id=?", (lid,)).fetchone()) == (
        21500,
        "owner",
    )
    sid, url, title = c.execute("SELECT source_listing_id, url, title FROM vehicle_listings WHERE id=?", (lid,)).fetchone()
    priced = ParsedListing(source_listing_id=sid, url=url, title=title, price_nzd=23990, observed_at=_now())
    res = PageResult(PageOutcome.ACTIVE, "alert", None, url, priced)
    with db.tx(c):
        pipeline.apply_result(c, p, ListingRef(sid, url), res, _now())
    assert tuple(c.execute("SELECT price_nzd, price_source FROM vehicle_listings WHERE id=?", (lid,)).fetchone()) == (
        23990,
        "source",
    )
    assert c.execute("SELECT count(*) FROM owner_prices").fetchone()[0] == 0  # the alert's own price wins
    assert all(x["id"] != lid for x in client.get("/api/v1/trademe/missing-prices", headers=h).json()["listings"])
    c.close()


def test_dealer_and_alert_prices_are_never_overridden(settings):
    c, client, h, _ = _setup(settings)
    priced = c.execute("SELECT id FROM vehicle_listings WHERE price_nzd IS NOT NULL").fetchone()[0]
    r = client.put(f"/api/v1/cars/{priced}/owner-price", json={"price_nzd": 1000}, headers=h)
    assert r.status_code == 409
    assert client.put("/api/v1/cars/999999/owner-price", json={"price_nzd": 20000}, headers=h).status_code == 404
    lid = client.get("/api/v1/trademe/missing-prices", headers=h).json()["listings"][0]["id"]
    assert client.put(f"/api/v1/cars/{lid}/owner-price", json={"price_nzd": 5}, headers=h).status_code == 422
    c.close()
