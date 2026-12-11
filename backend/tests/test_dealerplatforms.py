"""Autostock and vdetail dealer websites against SYNTHETIC pages in the same shape as the real ones
(owner request 2026-12-11: more sources)."""

import httpx
import pytest

from acf.config import Settings
from acf.pipeline import make_client
from acf.providers import dealerplatforms
from acf.providers.base import ListingRef, PageOutcome
from acf.providers.dealerplatforms import SITES, PlatformDealer
from acf.providers.registry import build_providers

AS = next(s for s in SITES if s.id == "gmcars")
VD = next(s for s in SITES if s.id == "osakacarz")
S = Settings(http_min_interval_s=0)


def autostock_page(title="2019 Toyota C-hr G Hybrid", price="$23,990 <span>+ORC</span>", fuel="Petrol Hybrid", sold=""):
    return f"""<html><body><div class="{sold}"></div>
<h2 class="title_prodetail">{title}</h2>
<div class="proddetails_ppri"><div class="p">{price}</div></div>
<table><tr><td>Engine</td><td>1798 cc, {fuel}</td></tr><tr><td>Body</td><td>SUV</td></tr>
<tr><td>Odometer</td><td>48,000 km</td></tr><tr><td>Ext Colour</td><td>White</td></tr>
<tr><td>Transmission</td><td>Automatic</td></tr></table><p>Stock # GM123</p>
<h4>Feature Highlights</h4><i class="fa fa-check"></i><span class="f">Adaptive Cruise Control</span>
<h4 class="title_prodetail">Comments</h4>
<div class="repeat_ddi">Synthetic comment with blind spot monitor.</div>
<iframe src="https://maps.google.com/maps?q=1 Synthetic Road, Otahuhu, Auckland&amp;z=15"></iframe></body></html>"""


def vdetail_page(status="Available", price="$ 26,995", fuel="Hybrid"):
    return f"""<html><body><h3 class="product-name color1-f">2019 Toyota Prius S</h3>
<span class="new-price">{price}</span> <i class="orc">+ORC</i>
<ul><li><span>Make</span>Toyota</li><li><span>Model</span>Prius</li><li><span>Year</span>2019</li>
<li><span>Body</span>Hatchback</li><li><span>Fuel</span>{fuel}</li><li><span>Engine</span>1800cc</li>
<li><span>Transmission</span>Automatic</li><li><span>Color</span>Silver</li><li><span>Mileage</span>61,000 km</li>
<li><span>Seats</span>5</li><li><span>Status</span>{status}</li><li><span>Stock No</span>7001</li></ul>
<h3><i class="fa fa-bullseye"></i>Overview</h3><div><p class="color1-9">Synthetic overview text.</p></div>
</body></html>"""


class P(PlatformDealer):
    def __init__(self, site, pages, list_pages, min_year=2016):
        super().__init__(site, min_year)
        self.calls = []

        def h(req: httpx.Request):
            self.calls.append(str(req.url))
            path = req.url.path
            if path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow:\n")
            if path in ("/vehicles.xhtml", "/vehicles.php"):
                if path == "/vehicles.xhtml":
                    n = int(req.url.params.get("page", "1"))
                else:
                    n = int(req.url.params.get("pageNum", "0")) + 1
                links = list_pages[min(n, len(list_pages)) - 1]
                return httpx.Response(200, text="".join(f'<a href="{u}">x</a>' for u in links))
            full = path + (f"?{req.url.query.decode()}" if req.url.query else "")
            if full in pages:
                return httpx.Response(200, text=pages[full])
            return httpx.Response(404, text="not found")

        self._t = httpx.MockTransport(h)

    def transport(self):
        return self._t


CHR = "/vehicle/2019-Toyota-C-hr-5501"


def test_autostock_discovery_pages_skips_old_years_and_other_hosts():
    lists = [
        [CHR, "/vehicle/2012-Toyota-Aqua-5502", "https://elsewhere.example/vehicle/2020-Toyota-Rav4-5509"],
        ["/vehicle/2020-Toyota-Rav4-5503", CHR],
    ]
    p = P(AS, {}, lists)
    refs = p.discover(make_client(p, S))
    assert [r.source_listing_id for r in refs] == ["5501", "5503"]
    assert refs[0].url == f"https://{AS.host}{CHR}"


def test_autostock_page_parses_details_sale_price_and_yard():
    page = autostock_page(price="$25,990 Now $23,990 <span>+ORC</span>")
    p = P(AS, {CHR: page}, [[CHR]])
    c = make_client(p, S)
    r = p.fetch(c, p.discover(c)[0])
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.make, lst.model, lst.year, lst.odometer_km, lst.fuel) == ("Toyota", "C-hr", 2019, 48000, "Hybrid")
    assert (lst.price_nzd, lst.orc_included, lst.engine_cc, lst.colour) == (23990, False, 1798, "White")
    assert (lst.location, lst.region) == ("1 Synthetic Road, Otahuhu, Auckland", "Auckland")
    assert lst.features == ["Adaptive Cruise Control"] and "blind spot" in lst.description
    assert lst.stock_number == "GM123"


def test_autostock_poa_sold_and_removed():
    out = PlatformDealer(AS)
    ref = ListingRef("5501", f"https://{AS.host}{CHR}")
    r = out.classify(ref, 200, ref.url, autostock_page(price="POA"), [], None)
    assert r.outcome == PageOutcome.VERIFICATION_FAILED and "price_nzd" in r.reason  # a price is never guessed
    assert out.classify(ref, 200, ref.url, autostock_page(title="2019 Toyota C-hr SOLD"), [], None).outcome == (PageOutcome.SOLD)
    assert out.classify(ref, 200, ref.url, "<html></html>", [], None).outcome == PageOutcome.EXPIRED
    assert out.classify(ref, 404, ref.url, "", [], None).outcome == PageOutcome.EXPIRED
    assert out.classify(ref, 200, f"https://{AS.host}/vehicles.xhtml", "", [ref.url], None).outcome == (PageOutcome.EXPIRED)
    assert out.classify(ref, 503, ref.url, "", [], None).outcome == PageOutcome.TEMPORARILY_UNAVAILABLE


def test_vdetail_discovery_and_page_with_fixed_yard():
    path = "/vehicle-detail.php?VehicleID=7001"
    p = P(VD, {path: vdetail_page()}, [[path], [path]])
    c = make_client(p, S)
    refs = p.discover(c)
    assert [r.source_listing_id for r in refs] == ["7001"]
    r = p.fetch(c, refs[0])
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.make, lst.model, lst.variant, lst.year) == ("Toyota", "Prius", "S", 2019)
    assert (lst.odometer_km, lst.fuel, lst.engine_cc, lst.body) == (61000, "Hybrid", 1800, "Hatchback, 5 seats")
    assert (lst.price_nzd, lst.orc_included, lst.colour) == (26995, False, "Silver")
    assert (lst.location, lst.region) == (VD.location, "Auckland")


def test_vdetail_sold_poa_and_empty_page():
    out = PlatformDealer(VD)
    ref = ListingRef("7001", f"https://{VD.host}/vehicle-detail.php?VehicleID=7001")
    assert out.classify(ref, 200, ref.url, vdetail_page(status="Sold"), [], None).outcome == PageOutcome.SOLD
    r = out.classify(ref, 200, ref.url, vdetail_page(price="POA"), [], None)
    assert r.outcome == PageOutcome.VERIFICATION_FAILED and "price_nzd" in r.reason
    assert out.classify(ref, 200, ref.url, "<html><body></body></html>", [], None).outcome == PageOutcome.EXPIRED
    other = f"https://{VD.host}/vehicle-detail.php?VehicleID=9999"
    assert out.classify(ref, 200, other, vdetail_page(), [], None).outcome == PageOutcome.VERIFICATION_FAILED


def test_empty_first_list_page_fails_the_source():
    p = P(AS, {}, [["/about"]])
    with pytest.raises(RuntimeError):
        p.discover(make_client(p, S))


def test_registry_defaults_and_disable():
    ids = {x.id for x in build_providers(Settings())}
    assert dealerplatforms.SITE_IDS <= ids
    legacy = {x.id for x in build_providers(Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms"))}
    assert dealerplatforms.SITE_IDS <= legacy
    off = {x.id for x in build_providers(Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms,-gmcars"))}
    assert "gmcars" not in off and "osakacarz" in off


def test_vdetail_second_template_section_title_current_price_and_orc_amount():
    nz = next(s for s in SITES if s.id == "nzautohub")
    ref = ListingRef("1816", f"https://{nz.host}/vehicle-detail.php?VehicleID=1816")
    page = """<h1>2019 Toyota C-HR</h1><div class="section-title" style="x">
<h2>2019 Toyota C-HR HYBRID S | Radar Cruise</h2></div>
<div class="veh-price"><span class="current-price">$29,950</span>
<br><span class="color-9 color1-9">plus $450 ORC <a data-tooltip="x">?</a></span></div>
<ul><li><span>Make</span>&nbsp;Toyota</li><li><span>Model</span>&nbsp;C-HR</li><li><span>Year</span>&nbsp;2019</li>
<li><span>Fuel</span>&nbsp;Hybrid</li><li><span>Mileage</span>&nbsp;92,300kms</li><li><span>Seats</span>&nbsp;5 seats</li>
<li><span>Status</span>&nbsp;Available</li></ul>
<h2> Popular Vehicles</h2><span class="f-18">$16,995</span>"""
    r = PlatformDealer(nz).classify(ref, 200, ref.url, page, [], None)
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.title, lst.model, lst.variant) == ("2019 Toyota C-HR HYBRID S | Radar Cruise", "C-HR", "HYBRID S | Radar Cruise")
    assert (lst.price_nzd, lst.orc_nzd, lst.orc_included, lst.odometer_km) == (29950, 450, False, 92300)
    no_amount = page.replace("plus $450 ORC", "plus ORC")
    lst = PlatformDealer(nz).classify(ref, 200, ref.url, no_amount, [], None).listing
    assert (lst.orc_nzd, lst.orc_included) == (None, False)


def test_vdetail_third_and_fourth_templates():
    gc = next(s for s in SITES if s.id == "gcmotors")
    ref = ListingRef("702", f"https://{gc.host}/vehicle-detail.php?VehicleID=702")
    facts = "<ul><li><span>Year</span>&nbsp;2019</li><li><span>Fuel</span>&nbsp;Hybrid</li>"
    facts += "<li><span>Mileage</span>&nbsp;50,000kms</li></ul>"
    page = (
        """<h2><i class="fa fa-car"></i> 2019 Toyota Aqua G Soft Leather</h2><div class="product-name">
<span class="current-price">$15,440</span>
<br><span class="color-9 color1-9">Excludes on road costs <a data-tooltip="x">?</a></span></div>"""
        + facts
    )
    lst = PlatformDealer(gc).classify(ref, 200, ref.url, page, [], None).listing
    assert (lst.title, lst.price_nzd, lst.orc_included, lst.fuel) == ("2019 Toyota Aqua G Soft Leather", 15440, False, "Hybrid")
    am = next(s for s in SITES if s.id == "automaxcars")
    ref = ListingRef("4692", f"https://{am.host}/vehicle-detail.php?VehicleID=4692")
    page = """<h3>2019 Toyota Aqua</h3><span class="old-price">$ 16,980</span>
<span class="new-price"><strong>$ 15,980</strong></span>

<span>Plus ORC</span>
<input type="hidden" name="VehicleDetail" id="VehicleDetail" value="2019 Toyota Aqua">
<ul><li> <span>Year</span> <strong class="text-right">2019</strong></li>
<li> <span>Fuel</span> <strong>Hybrid</strong></li><li> <span>Mileage</span> <strong>50,000 km</strong></li></ul>"""
    r = PlatformDealer(am).classify(ref, 200, ref.url, page, [], None)
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.title, lst.price_nzd, lst.orc_included, lst.odometer_km) == ("2019 Toyota Aqua", 15980, False, 50000)
