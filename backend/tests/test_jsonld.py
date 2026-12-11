"""schema.org Car JSON-LD dealer websites (MotorCom, Motor Traders, Kaitiaki Cars) against SYNTHETIC pages in the same
shape as the real ones (owner request 2026-12-11)."""

import json

import httpx

from acf.config import Settings
from acf.pipeline import make_client
from acf.providers import jsonld
from acf.providers.base import ListingRef, PageOutcome
from acf.providers.jsonld import SITES, JsonLdDealer
from acf.providers.registry import build_providers

MC = next(s for s in SITES if s.id == "motorcom")
MT = next(s for s in SITES if s.id == "motortraders")
KT = next(s for s in SITES if s.id == "kaitiakicars")
S = Settings(http_min_interval_s=0)


def car_ld(**over):
    car = {
        "@context": "https://schema.org",
        "@type": ["Car", "Product"],
        "name": "2019 Toyota C-HR G Hybrid",
        "sku": "9001",
        "brand": {"@type": "Brand", "name": "Toyota"},
        "model": "C-HR",
        "vehicleModelDate": "2019",
        "bodyType": "SUV",
        "fuelType": "Hybrid",
        "vehicleTransmission": "CVT",
        "color": "White",
        "seatingCapacity": 5,
        "mileageFromOdometer": {"@type": "QuantitativeValue", "value": 48000, "unitCode": "KMT"},
        "vehicleEngine": {
            "@type": "EngineSpecification",
            "engineDisplacement": {"@type": "QuantitativeValue", "value": 1800, "unitCode": "CMQ"},
        },
        "offers": {"@type": "Offer", "price": 23850, "priceCurrency": "NZD", "availability": "https://schema.org/InStock"},
    }
    car.update(over)
    return car


def motorcom_page(car=None, yard="1 Synthetic Road, Takanini, Auckland 2105", price="$23,850 + $650 ORC"):
    return f"""<html><head><script type="application/ld+json">{json.dumps({"@type": "AutoDealer", "name": "x"})}</script>
<script type="application/ld+json">{json.dumps(car or car_ld())}</script></head><body>
<nav>Value my trade Vehicles</nav><p>Highlights In stock at Takanini</p><p>Our price {price} T&amp;Cs apply</p>
<p>Value my trade Takanini {yard} Get directions</p>
<h2>About this vehicle</h2><p>Synthetic text. Features include adaptive cruise control.</p>
<h2>Why buy from MotorCom</h2><p>Boilerplate about blind spot monitoring on other cars.</p></body></html>"""


class P(JsonLdDealer):
    def __init__(self, site, pages, list_pages, min_year=2016):
        super().__init__(site, min_year)
        self.calls = []

        def h(req: httpx.Request):
            self.calls.append(str(req.url))
            path = req.url.path
            if path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /account\n")
            if path == site.list_path:
                n = int(req.url.params.get("page", "1"))
                links = list_pages[min(n, len(list_pages)) - 1]  # a page past the end repeats the last one
                return httpx.Response(200, text="".join(f'<a href="{u}">x</a>' for u in links))
            if path in pages:
                return httpx.Response(200, text=pages[path])
            return httpx.Response(404, text="not found")

        self._t = httpx.MockTransport(h)

    def transport(self):
        return self._t


CHR = "/vehicles/9001-2019-toyota-c-hr"


def test_discovery_pages_until_nothing_new_skips_old_years_and_other_hosts():
    lists = [
        [CHR, "/vehicles/9002-2012-toyota-aqua", "https://elsewhere.example/vehicles/9009-2020-x"],
        ["/vehicles/9003-2020-toyota-rav4", CHR],
    ]
    p = P(MC, {}, lists)
    refs = p.discover(make_client(p, S))
    assert [r.source_listing_id for r in refs] == ["9001", "9003"]
    assert sum("/vehicles?" in u or u.endswith("/vehicles") for u in p.calls) == 3  # page 3 adds nothing -> stop


def test_motorcom_page_parses_json_ld_orc_yard_and_own_text_only():
    p = P(MC, {CHR: motorcom_page()}, [[CHR]])
    c = make_client(p, S)
    r = p.fetch(c, p.discover(c)[0])
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.title, lst.make, lst.model, lst.variant, lst.year) == (
        "2019 Toyota C-HR G Hybrid",
        "Toyota",
        "C-HR",
        "G Hybrid",
        2019,
    )
    assert (lst.odometer_km, lst.fuel, lst.engine_cc, lst.colour) == (48000, "Hybrid", 1800, "White")
    assert (lst.price_nzd, lst.orc_nzd, lst.orc_included) == (23850, 650, False)
    assert lst.body == "SUV, 5 seats" and lst.stock_number == "9001"
    assert (lst.location, lst.region) == ("1 Synthetic Road, Takanini, Auckland 2105", "Auckland")
    assert "adaptive cruise control" in lst.description and "blind spot" not in lst.description  # no site boilerplate


def test_wellington_yard_sold_missing_price_and_removed():
    out = JsonLdDealer(MC)
    ref = ListingRef("9001", f"https://{MC.host}{CHR}")
    url = ref.url
    r = out.classify(ref, 200, url, motorcom_page(yard="5 Synthetic Street, Lower Hutt, Wellington 5010"), [], None)
    assert r.outcome == PageOutcome.ACTIVE and r.listing.region == "Wellington"  # rejected later as outside Auckland
    sold = car_ld(offers={"@type": "Offer", "price": 23850, "availability": "https://schema.org/SoldOut"})
    assert out.classify(ref, 200, url, motorcom_page(sold), [], None).outcome == PageOutcome.SOLD
    no_price = car_ld(offers={"@type": "Offer", "availability": "https://schema.org/InStock"})
    r = out.classify(ref, 200, url, motorcom_page(no_price, price="POA"), [], None)
    assert r.outcome == PageOutcome.VERIFICATION_FAILED and "price_nzd" in r.reason  # a price is never guessed
    assert out.classify(ref, 404, url, "", [], None).outcome == PageOutcome.EXPIRED
    assert out.classify(ref, 200, f"https://{MC.host}/vehicles", "<html></html>", [url], None).outcome == PageOutcome.EXPIRED
    assert out.classify(ref, 200, url, "<html>no data</html>", [], None).outcome == PageOutcome.EXPIRED
    assert out.classify(ref, 503, url, "", [], None).outcome == PageOutcome.TEMPORARILY_UNAVAILABLE


def test_single_yard_sites_gasoline_year_in_name_and_plus_orc():
    path = "/used-cars/toyota/prius/2019-toyota-prius-81651"
    car = car_ld(
        **{"@type": "Car"},
        name="Toyota Prius 2019",
        model="Prius",
        fuelType="Gasoline",
        description="The 2019 Toyota Prius hybrid is available at Motor Traders in Wiri for $17,490 + ORC.",
    )
    page = f'<script type="application/ld+json">{json.dumps(car)}</script><p>$17,490 + ORC</p>'
    r = JsonLdDealer(MT).classify(
        ListingRef("81651", f"https://{MT.host}{path}"), 200, f"https://{MT.host}{path}", page, [], None
    )
    lst = r.listing
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    assert (lst.title, lst.variant, lst.fuel) == ("2019 Toyota Prius", None, "Petrol")  # dealer data says petrol
    assert (lst.orc_included, lst.orc_nzd, lst.region) == (False, None, "Auckland")
    kpath = "/stock/details/1566/2017-toyota-prius-used"
    kcar = car_ld(**{"@type": "Car"}, name="2017 Toyota PRIUS A Premium", fuelType=None, vehicleEngine={"fuelType": "Hybrid"})
    kpage = (
        f'<script type="application/ld+json">{json.dumps(kcar)}</script><p>$16,980 + ORC*</p>'
        "<p>Dealer Comments Adaptive Cruise Control, Blind Spot Monitoring View More</p><p>Contact Kaitiaki Cars</p>"
    )
    r = JsonLdDealer(KT).classify(
        ListingRef("1566", f"https://{KT.host}{kpath}"), 200, f"https://{KT.host}{kpath}", kpage, [], None
    )
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    assert (r.listing.fuel, r.listing.location) == ("Hybrid", "146 Railside Avenue, Henderson, Auckland 0612")
    assert "Blind Spot Monitoring" in r.listing.description


def test_registry_defaults_and_disable():
    ids = [x.id for x in build_providers(Settings())]
    assert jsonld.SITE_IDS <= set(ids)
    legacy = [x.id for x in build_providers(Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms"))]
    assert jsonld.SITE_IDS <= set(legacy)  # enabled on the VM without an env change
    off = [x.id for x in build_providers(Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms,-motorcom"))]
    assert "motorcom" not in off and "kaitiakicars" in off


def test_region_from_auckland_suburb_without_the_word_auckland():
    from acf.providers.andrewsimms import _region

    assert _region("10 Norman Spencer Drive, Manukau 2104") == "Auckland"  # Trust Motors' yard address
    assert _region("12 Mt Wellington Hwy, Mt Wellington") == "Auckland"
    assert _region("190 Wordsworth Street, Sydenham, Christchurch") == "Christchurch"
    assert _region("400 Te Rapa Road, Te Rapa, Hamilton") == "Hamilton"
    assert _region("5 Synthetic Street, Lower Hutt, Wellington 5010") == "Wellington"


def test_empty_first_list_page_fails_the_source_instead_of_emptying_it():
    import pytest

    p = P(MC, {}, [["/about"]])
    with pytest.raises(RuntimeError):
        p.discover(make_client(p, S))


def test_dealer_platform_drive_away_price_and_yard_address():
    sam = next(s for s in SITES if s.id == "southaucklandmotors")
    path = "/stock/details/4096257/2021-toyota-rav4-used"
    car = car_ld(**{"@type": "Car"}, name="2021 Toyota RAV4 GXL 2.5PH", model="RAV4", seatingCapacity=None)
    car["vehicleSeatingCapacity"] = 5
    page = (
        f'<script type="application/ld+json">{json.dumps(car)}</script><p>$23,850 Drive Away (Was $24,995)</p>'
        "<p>Contact South Auckland Motors Manukau P: 0800 000 000 A: 2 Synthetic Place, Manukau, Auckland, 2104 "
        "Get Directions</p>"
    )
    url = f"https://{sam.host}{path}"
    r = JsonLdDealer(sam).classify(ListingRef("4096257", url), 200, url, page, [], None)
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.price_nzd, lst.orc_included, lst.orc_nzd) == (23850, True, 0)
    assert (lst.location, lst.region, lst.body) == ("2 Synthetic Place, Manukau, Auckland, 2104", "Auckland", "SUV, 5 seats")
    assert JsonLdDealer(sam)._path.match("/stock/details/1/2021-toyota-rav4-demo") is None  # demo/new stock skipped


def test_stock_site_with_uuid_ids():
    from dataclasses import replace

    mb = replace(next(s for s in SITES if s.id == "motorbrothers"), list_path="/stock")  # the fake server ignores ?query
    uid = "224f92d2-fbf8-4cde-82e6-aec082d83e88"
    lists = [
        [
            f"/stock/details/{uid}/2017-mazda-cx-5-used",
            "/stock/details/0b0b0b0b-0000-4000-8000-000000000000/2012-mazda-demio-used",
        ]
    ]
    p = P(mb, {}, lists)
    refs = p.discover(make_client(p, S))
    assert [r.source_listing_id for r in refs] == [uid]
