"""Southern Autos provider (AutoPlay platform) against SYNTHETIC pages shaped like the real site (no network)."""

import json

import httpx

from acf.config import Settings
from acf.pipeline import make_client
from acf.providers.base import ListingRef, PageOutcome
from acf.providers.registry import build_providers
from acf.providers.southernautos import SouthernAutos

BASE = "https://southernautos.co.nz"


def page(cid="4000001", avail="InStock", price_line="$29,990 Driveaway"):
    car = {
        "@context": "https://schema.org",
        "@type": "Car",
        "name": "2021 Toyota RAV4 GX Hybrid",
        "vehicleIdentificationNumber": "SYNTHETICVIN0002",
        "url": f"{BASE}/stock/details/{cid}/2021-toyota-rav4-used",
        "offers": {"@type": "Offer", "availability": f"https://schema.org/{avail}", "price": 29990, "priceCurrency": "NZD"},
        "itemCondition": "https://schema.org/UsedCondition",
        "brand": {"@type": "Brand", "name": "Toyota"},
        "model": "RAV4",
        "vehicleConfiguration": "GX Hybrid",
        "vehicleModelDate": 2021,
        "mileageFromOdometer": {"@type": "QuantitativeValue", "value": "41000", "unitCode": "KMT"},
        "color": "Silver",
        "bodyType": "SUV",
        "vehicleEngine": {"@type": "EngineSpecification", "fuelType": "Hybrid"},
        "vehicleSeatingCapacity": 5,
    }
    return f"""<html><head><title>2021 Toyota RAV4 GX Hybrid $29,990 - Southern Autos Manukau &amp; Botany</title>
<link rel="canonical" href="{BASE}/stock/details/{cid}/2021-toyota-rav4-used" />
<script type="application/ld+json">{json.dumps(car)}</script></head><body>
<div class="sd-content sdc-dealer-comments">Features - Adaptive cruise control - Blind spot monitor</div>
<div>Price:</div><div>{price_line}</div><div>Reg Plate:</div><div>SYN456</div><div>Stock #:</div><div>5099</div>
<div>A:</div><div>271 Botany Road Golflands, Auckland 2013</div></body></html>"""


class P(SouthernAutos):
    def __init__(self, pages):
        super().__init__()

        def h(req: httpx.Request):
            if req.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /wp-admin/\n")
            if req.url.path == "/stock":
                if req.url.params.get("page", "1") != "1":
                    return httpx.Response(200, text="<p>no results</p>")
                return httpx.Response(
                    200, text="".join(f'<a href="/stock/details/{c}/2021-toyota-rav4-used">c</a>' for c in pages)
                )
            cid = req.url.path.split("/")[3]
            if cid not in pages:
                return httpx.Response(301, headers={"location": f"{BASE}/stock"})
            return httpx.Response(200, text=pages[cid])

        self._t = httpx.MockTransport(h)

    def transport(self):
        return self._t


S = Settings(http_min_interval_s=0)


def test_active_listing_parses_and_names_the_dealer():
    p = P({"4000001": page()})
    c = make_client(p, S)
    refs = p.discover(c)
    assert [r.source_listing_id for r in refs] == ["4000001"]
    r = p.fetch(c, refs[0])
    assert r.outcome == PageOutcome.ACTIVE
    lst = r.listing
    assert (lst.make, lst.model, lst.year, lst.odometer_km, lst.fuel, lst.price_nzd, lst.colour) == (
        "Toyota",
        "RAV4",
        2021,
        41000,
        "Hybrid",
        29990,
        "Silver",
    )
    assert lst.orc_included is True and lst.region == "Auckland" and lst.dealer == "Southern Autos"
    assert lst.vin == "SYNTHETICVIN0002" and lst.registration == "SYN456"


def test_sold_and_removed_listings():
    p = P({"4000001": page(avail="SoldOut")})
    c = make_client(p, S)
    assert p.fetch(c, ListingRef("4000001", f"{BASE}/stock/details/4000001/2021-toyota-rav4-used")).outcome == PageOutcome.SOLD
    assert p.fetch(c, ListingRef("4000002", f"{BASE}/stock/details/4000002/x-used")).outcome == PageOutcome.EXPIRED


def test_enabled_by_default_and_on_the_legacy_vm_provider_list():
    assert "southernautos" in [x.id for x in build_providers(Settings())]
    legacy = Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms")
    assert "southernautos" in [x.id for x in build_providers(legacy)]
    off = Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms,-southernautos")
    assert "southernautos" not in [x.id for x in build_providers(off)]
    assert [x.id for x in build_providers(Settings(providers_enabled="andrewsimms"))] == ["andrewsimms"]
