"""Listing validation engine (synthetic site)."""

import pytest

from acf.pipeline import make_client
from acf.providers.base import ListingRef, PageOutcome
from acf.providers.fixture import FixtureProvider
from acf.synthetic import SyntheticSite
from tests.conftest import good_car


def check(state, settings, **kw):
    car = good_car(state=state, **kw)
    p = FixtureProvider(SyntheticSite([car]))
    c = make_client(p, settings)
    return p.fetch(c, ListingRef(car.id, p.base_url + car.path))


@pytest.mark.parametrize(
    "state,outcome",
    [
        ("active", PageOutcome.ACTIVE),
        ("sold", PageOutcome.SOLD),
        ("withdrawn", PageOutcome.WITHDRAWN),
        ("removed", PageOutcome.EXPIRED),  # 301 to generic search page
        ("notfound", PageOutcome.EXPIRED),  # soft 404 with HTTP 200
        ("gone", PageOutcome.EXPIRED),  # HTTP 410
        ("home", PageOutcome.EXPIRED),  # redirect to dealer homepage
        ("error", PageOutcome.TEMPORARILY_UNAVAILABLE),  # 503 is never proof of sale
        ("timeout", PageOutcome.TEMPORARILY_UNAVAILABLE),
        ("wrongid", PageOutcome.VERIFICATION_FAILED),  # page shows another vehicle
        ("offsite", PageOutcome.VERIFICATION_FAILED),  # redirect to unrelated host refused
    ],
)
def test_page_classification(state, outcome, settings):
    assert check(state, settings).outcome == outcome


def test_http_200_alone_is_not_enough(settings):
    r = check("notfound", settings)
    assert r.http_status == 200 and r.outcome != PageOutcome.ACTIVE


def test_active_parses_details(settings):
    r = check("active", settings)
    lst = r.listing
    assert (lst.year, lst.odometer_km, lst.fuel, lst.price_nzd, lst.region) == (2019, 60000, "Hybrid", 27000, "Auckland")
    assert lst.orc_included is False and lst.orc_nzd == 755  # synthetic FAQ publishes $755


def test_missing_details_fail_verification(settings):
    car = good_car()
    p = FixtureProvider(SyntheticSite([car]))
    html = p.site.handler  # noqa: F841
    from acf.synthetic import render_listing

    page = render_listing(car).replace('<span class="location-pin__place">Greenlane, Auckland</span>', "")
    res = p.classify(ListingRef(car.id, p.base_url + car.path), 200, p.base_url + car.path, page, [], None)
    assert res.outcome == PageOutcome.VERIFICATION_FAILED and "location" in res.reason


def test_unknown_orc_label(settings):
    r = check("active", settings, orc_label="")
    assert r.listing.orc_included is None and r.listing.orc_nzd is None


def test_orc_unknown_when_faq_unreadable(settings):
    car = good_car()
    site = SyntheticSite([car])
    site.faq = "<html>no price here</html>"
    p = FixtureProvider(site)
    c = make_client(p, settings)
    p.discover(c)
    assert p.orc_nzd is None
    r = p.fetch(c, ListingRef(car.id, p.base_url + car.path))
    assert r.listing.orc_nzd is None
