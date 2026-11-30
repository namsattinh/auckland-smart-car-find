"""Hyundai NZ provider against SYNTHETIC pages shaped like the real site (no network)."""

import httpx

from acf.config import Settings
from acf.pipeline import make_client
from acf.providers.base import ListingRef, PageOutcome
from acf.providers.hyundainz import AUCKLAND_DEALERS, HyundaiNZ


def page(
    year=2019,
    model="Tucson",
    variant="Mpi 2.0p/6at",
    km="112211",
    price="$17990",
    fuel="Regular Petrol",
    dealer="Winger Motors Hyundai West Auckland",
    body="RV/SUV",
):
    return f"""<html><head><title>Used Hyundai at {dealer} | Hyundai NZ</title></head><body>
<div class="_heading"><h1>{year} Hyundai {model}</h1><div class="_price"> {price} </div></div>
<ul class="_parameters"><li><span>Manufacturer</span> Hyundai </li><li><span>Model</span> {model} </li>
<li><span>Variant</span> {variant} </li><li><span>Body Style</span> {body} </li><li><span>Year</span> {year} </li>
<li><span>Odometer</span> {km} </li><li><span>Fuel Type</span> {fuel} </li><li><span>Color</span> Silver </li></ul></body></html>"""


def make_site(listings: dict, list_pages: dict | None = None):
    def h(req: httpx.Request):
        p = req.url.path
        if p == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /admin/\n")
        if p == "/used-hyundai":
            loc = req.url.params.get("location")
            pg = int(req.url.params.get("page", "1"))
            hrefs = (list_pages or {}).get((loc, req.url.params.get("body"), pg), [])
            nxt = f'<a href="?page={pg + 1}">next</a>' if (loc, req.url.params.get("body"), pg + 1) in (list_pages or {}) else ""
            return httpx.Response(200, text="".join(f'<a href="{x}">c</a>' for x in hrefs) + nxt)
        if p.startswith("/used-cars/"):
            cid = p.rsplit("-", 1)[-1]
            if cid not in listings:
                return httpx.Response(301, headers={"location": "https://www.hyundai.co.nz/used-hyundai"})
            return httpx.Response(200, text=listings[cid])
        return httpx.Response(404)

    return httpx.MockTransport(h)


class P(HyundaiNZ):
    def __init__(self, transport):
        super().__init__()
        self._t = transport

    def transport(self):
        return self._t


S = Settings(http_min_interval_s=0)


def fetch(listings, cid, url_slug="2019-hyundai-tucson"):
    p = P(make_site(listings))
    c = make_client(p, S)
    return p.fetch(c, ListingRef(cid, f"https://www.hyundai.co.nz/used-cars/{url_slug}-{cid}"))


def test_active_listing_parsed():
    r = fetch({"70062": page()}, "70062")
    assert r.outcome == PageOutcome.ACTIVE
    lst = r.listing
    assert (lst.make, lst.model, lst.year, lst.odometer_km, lst.fuel, lst.price_nzd) == (
        "Hyundai",
        "Tucson",
        2019,
        112211,
        "Petrol",
        17990,
    )
    assert lst.region == "Auckland" and lst.orc_included is None  # on-road costs not stated -> unknown


def test_removed_listing_is_expired_and_mismatch_fails():
    assert fetch({}, "70062").outcome == PageOutcome.EXPIRED
    assert fetch({"70062": page(model="Kona")}, "70062").outcome == PageOutcome.VERIFICATION_FAILED


def test_non_auckland_dealer_has_no_auckland_region():
    r = fetch({"1": page(dealer="Rotorua Hyundai")}, "1")
    assert r.listing.region is None


def test_hybrid_fuel_and_missing_price():
    assert fetch({"5": page(fuel="Hybrid")}, "5").listing.fuel == "Hybrid"
    assert fetch({"6": page(price="POA")}, "6").outcome == PageOutcome.VERIFICATION_FAILED


def test_discovery_auckland_dealers_suv_with_pagination():
    pages = {
        ("114", "RV/SUV", 1): ["/used-cars/2019-hyundai-tucson-1", "/used-cars/2018-hyundai-santa-fe-2"],
        ("114", "RV/SUV", 2): ["/used-cars/2021-hyundai-kona-3"],
        ("92", "SUV", 1): ["/used-cars/2019-hyundai-tucson-1"],
    }
    p = P(make_site({}, pages))
    refs = p.discover(make_client(p, S))
    assert sorted(r.source_listing_id for r in refs) == ["1", "2", "3"]
    assert set(AUCKLAND_DEALERS) == {"114", "92", "117", "118"}


def test_discount_price_uses_current_amount_not_concatenation():
    r = fetch({"9": page(price='<span class="_discountPrice">$21590</span> $19911')}, "9")
    assert r.listing.price_nzd == 19911
