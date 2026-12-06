"""easyauto123 provider (AutoPlay platform, like Andrew Simms) against SYNTHETIC pages (no network)."""

import json

import httpx

from acf.config import Settings
from acf.pipeline import make_client
from acf.providers.andrewsimms import _region
from acf.providers.base import PageOutcome
from acf.providers.easyauto123 import EasyAuto123
from acf.providers.registry import build_providers

BASE = "https://easyauto123.co.nz"


def page(cid, yard):
    car = {
        "@context": "https://schema.org",
        "@type": "Car",
        "name": "2022 Toyota RAV4 GX 2.5PH/4WD",
        "vehicleIdentificationNumber": "SYNTHETICVIN0123",
        "url": f"{BASE}/stock/details/{cid}/2022-toyota-rav4-used",
        "offers": {"@type": "Offer", "availability": "https://schema.org/InStock", "price": 38988, "priceCurrency": "NZD"},
        "itemCondition": "https://schema.org/UsedCondition",
        "brand": {"@type": "Brand", "name": "Toyota"},
        "model": "RAV4",
        "vehicleConfiguration": "GX 2.5PH/4WD",
        "vehicleModelDate": 2022,
        "mileageFromOdometer": {"@type": "QuantitativeValue", "value": "52000", "unitCode": "KMT"},
        "color": "Silver",
        "bodyType": "SUV",
        "vehicleEngine": {"@type": "EngineSpecification", "fuelType": "Hybrid"},
    }
    return f"""<html><head><title>2022 Toyota RAV4 $38,988 - easyauto123</title>
<link rel="canonical" href="{BASE}/stock/details/{cid}/2022-toyota-rav4-used" />
<script type="application/ld+json">{json.dumps(car)}</script></head><body>
<div>Price:</div><div>$38,988 Drive Away</div><div>Stock #:</div><div>E{cid}</div>
<div>A:</div><div>{yard}</div></body></html>"""


class P(EasyAuto123):
    def __init__(self, pages):
        super().__init__()

        def h(req: httpx.Request):
            if req.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /administrator/\n")
            if req.url.path == "/stock":
                if req.url.params.get("page", "1") != "1":
                    return httpx.Response(200, text="<p>no results</p>")
                return httpx.Response(
                    200, text="".join(f'<a href="/stock/details/{c}/2022-toyota-rav4-used">c</a>' for c in pages)
                )
            return httpx.Response(200, text=pages[req.url.path.split("/")[3]])

        self._t = httpx.MockTransport(h)

    def transport(self):
        return self._t


S = Settings(http_min_interval_s=0)


def test_auckland_and_christchurch_yards():
    p = P(
        {
            "1": page("1", "11 Synthetic Drive, Manukau, Auckland, 2104"),
            "2": page("2", "1 Synthetic Road, Addington, Christchurch, 8011"),
        }
    )
    c = make_client(p, S)
    refs = p.discover(c)
    got = {r.source_listing_id: p.fetch(c, r) for r in refs}
    assert all(r.outcome == PageOutcome.ACTIVE for r in got.values())
    assert got["1"].listing.region == "Auckland" and got["1"].listing.fuel == "Hybrid"
    assert got["1"].listing.price_nzd == 38988 and got["1"].listing.orc_included is True
    assert got["2"].listing.region == "Christchurch"  # matching rejects region != Auckland


def test_region_helper():
    assert _region("271 Botany Road Golflands, Auckland 2013") == "Auckland"
    assert _region("1 Synthetic Road, Addington, Christchurch, 8011") == "Christchurch"
    assert _region(None) is None and _region("") is None


def test_enabled_by_default_and_on_legacy_list():
    assert "easyauto123" in [x.id for x in build_providers(Settings())]
    assert "easyauto123" in [x.id for x in build_providers(Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms"))]
    assert "easyauto123" not in [x.id for x in build_providers(Settings(providers_enabled="andrewsimms,-easyauto123"))]
