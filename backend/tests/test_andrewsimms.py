"""Andrew Simms provider against SYNTHETIC pages shaped like the real site (schema.org JSON-LD; no network)."""

import json

import httpx

from acf import equipment
from acf.config import Settings
from acf.pipeline import make_client
from acf.providers.andrewsimms import AndrewSimms
from acf.providers.base import ListingRef, PageOutcome

BASE = "https://www.andrewsimms.co.nz"


def page(
    cid="4086323",
    slug="2024-kia-sportage",
    avail="InStock",
    price_line="$47,800 Drive Away",
    comments=None,
    year=2024,
    canonical_id=None,
    condition="UsedCondition",
):
    car = {
        "@context": "https://schema.org",
        "@type": "Car",
        "name": f"{year} Kia Sportage Earth 1.6PHT/6AT",
        "vehicleIdentificationNumber": "SYNTHETICVIN0001",
        "url": f"{BASE}/stock/details/{cid}/{slug}-used",
        "offers": {"@type": "Offer", "availability": f"https://schema.org/{avail}", "price": 27800, "priceCurrency": "NZD"},
        "itemCondition": f"https://schema.org/{condition}",
        "brand": {"@type": "Brand", "name": "Kia"},
        "model": "Sportage",
        "vehicleConfiguration": "Earth 1.6PHT/6AT",
        "vehicleModelDate": year,
        "mileageFromOdometer": {"@type": "QuantitativeValue", "value": "31000", "unitCode": "KMT"},
        "bodyType": "Station Wagon",
        "vehicleEngine": {"@type": "EngineSpecification", "fuelType": "Hybrid"},
    }
    comments = (
        comments
        if comments is not None
        else (
            "Dual 12.3'' Panoramic Displays (Digital Cluster + Touchscreen) | Smart Cruise Control with Stop & Go | "
            "Blind Spot Collision-Avoidance Assist | Lane Keep Assist & Forward Collision Avoidance"
        )
    )
    can = canonical_id or cid
    return f"""<html><head><title>{year} Kia Sportage $27,800 - Andrew Simms</title>
<link rel="canonical" href="{BASE}/stock/details/{can}/{slug}-used" />
<script type="application/ld+json">{json.dumps(car)}</script></head><body>
<div class="sd-content sdc-dealer-comments">Dealer Comments {comments}</div>
<div>Price:</div><div>{price_line}</div><div>Reg Plate:</div><div>SYN123</div><div>Stock #:</div><div>2008766</div>
<div>Contact Andrew Simms Auckland Central Kia</div><div>A:</div><div>425 Broadway, Newmarket, Auckland, 1023</div>
</body></html>"""


class P(AndrewSimms):
    def __init__(self, pages: dict, list_pages: dict | None = None):
        super().__init__()

        def h(req: httpx.Request):
            path = req.url.path
            if path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /administrator/\n")
            if path == "/stock":
                pg = int(req.url.params.get("page", "1"))
                return httpx.Response(200, text="".join(f'<a href="{x}">c</a>' for x in (list_pages or {}).get(pg, [])))
            if path.startswith("/stock/details/"):
                cid = path.split("/")[3]
                if cid not in pages:
                    return httpx.Response(301, headers={"location": f"{BASE}/stock"})
                return httpx.Response(200, text=pages[cid])
            return httpx.Response(404)

        self._t = httpx.MockTransport(h)

    def transport(self):
        return self._t


S = Settings(http_min_interval_s=0)


def fetch(pages, cid="4086323"):
    p = P(pages)
    return p.fetch(make_client(p, S), ListingRef(cid, f"{BASE}/stock/details/{cid}/2024-kia-sportage-used"))


def test_active_parses_jsonld_and_drive_away():
    r = fetch({"4086323": page()})
    assert r.outcome == PageOutcome.ACTIVE
    lst = r.listing
    assert (lst.make, lst.model, lst.variant, lst.year, lst.odometer_km, lst.fuel, lst.price_nzd) == (
        "Kia",
        "Sportage",
        "Earth 1.6PHT/6AT",
        2024,
        31000,
        "Hybrid",
        27800,
    )
    assert lst.orc_included is True and lst.region == "Auckland" and lst.vin == "SYNTHETICVIN0001"
    assert lst.registration == "SYN123" and lst.dealer == "Andrew Simms Auckland Central Kia"


def test_dealer_comment_equipment_confirms_all_four():
    lst = fetch({"4086323": page()}).listing
    evs = equipment.evaluate(
        title=lst.title,
        features=[],
        description=lst.description,
        make=lst.make,
        model=lst.model,
        year=lst.year,
        variant=lst.variant,
        market="unknown",
    )
    assert all(evs[f].state == equipment.PRESENT for f in equipment.MANDATORY)


def test_sold_removed_canonical_and_condition():
    assert fetch({"4086323": page(avail="SoldOut")}).outcome == PageOutcome.SOLD
    assert fetch({}).outcome == PageOutcome.EXPIRED  # 301 to /stock
    assert fetch({"4086323": page(canonical_id="999")}).outcome == PageOutcome.VERIFICATION_FAILED
    assert fetch({"4086323": page(condition="NewCondition")}).outcome == PageOutcome.VERIFICATION_FAILED


def test_orc_wording():
    assert fetch({"4086323": page(price_line="$27,800 + ORC")}).listing.orc_included is False
    assert fetch({"4086323": page(price_line="$27,800")}).listing.orc_included is None


def test_discovery_pages_and_year_prefilter():
    lp = {
        1: ["/stock/details/1/2019-kia-sorento-used", "/stock/details/2/2014-kia-sportage-used"],
        2: ["/stock/details/3/2021-hyundai-tucson-used"],
        3: [],
    }
    p = P({}, lp)
    refs = p.discover(make_client(p, S))
    assert sorted(r.source_listing_id for r in refs) == ["1", "3"]


def test_unknown_fuel_field_falls_back_to_the_dealer_title():
    """Real case (2026-12-01): Haval H6 HEV / Tank 300 pages say "fuelType": "Unknown"; the title states it."""
    from acf.providers.andrewsimms import _fuel_from_title

    pg = (
        page()
        .replace('"fuelType": "Hybrid"', '"fuelType": "Unknown"')
        .replace("Kia Sportage Earth 1.6PHT/6AT", "Haval H6 Facelift Ultra HEV 1.5P 4X2 5Dr Wagon")
    )
    r = fetch({"4086323": pg})
    assert r.outcome == PageOutcome.ACTIVE and r.listing.fuel == "Hybrid"
    assert _fuel_from_title("2026 GWM Tank 300 Lux 2.4D 9A 5Dr SUV") == "Diesel"
    assert _fuel_from_title("2024 Outlander VRX PHEV 4WD") == "PHEV"
    assert _fuel_from_title("2023 Kona Elite 2.0P") == "Petrol"
    assert _fuel_from_title("2022 Seltos LX") is None  # nothing stated: stays unknown (not guessed)
