"""Andrew Simms (www.andrewsimms.co.nz) — Auckland multi-franchise group incl. Auckland Central Kia (Newmarket) and Botany.

Permission basis (checked 2026-11-30, see PROVIDER_COVERAGE.md):
- robots.txt `User-agent: *` disallows only admin/system paths; /stock and /stock/details/ are allowed; a sitemap is
  published. The site publishes no website terms of use (only a privacy policy); no clause prohibiting automated
  access was found. We read <= 1 page / 3 s, once a day.
Data: schema.org JSON-LD `Car` (VIN, brand, model, vehicleConfiguration/trim, year, odometer, fuel, price,
availability), drive-away price wording, registration plate, stock number, dealer comments (often an explicit
equipment list).
Observed behaviour used by validation:
- live listing: HTTP 200, canonical = /stock/details/{id}/..., JSON-LD offers.availability InStock
- removed / invalid listing: HTTP 301 to the generic /stock search page
"""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from acf.http import PoliteClient, UnsafeURLError
from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing, Provider

HOST = "www.andrewsimms.co.nz"
BASE = f"https://{HOST}"
_CAR_PATH = re.compile(r"^/stock/details/(\d+)/((?:19|20)\d\d)-([a-z0-9-]+)-used$", re.I)
_MAX_PAGES = 30


def _int(v) -> int | None:
    digits = re.sub(r"[^\d]", "", str(v or ""))
    return int(digits) if digits else None


def _fuel(v: str | None) -> str | None:
    t = (v or "").lower()
    if "plug" in t or "phev" in t:
        return "PHEV"
    for k, out in (("hybrid", "Hybrid"), ("diesel", "Diesel"), ("electric", "Electric"), ("petrol", "Petrol")):
        if k in t:
            return out
    return None


def _fuel_from_title(*texts: str | None) -> str | None:
    """Fallback when the page's own fuel field says "Unknown": the dealer's title/badge states it
    ("Ultra HEV 1.5P", "Lux 2.4D", "PHEV"). Only explicit wording; nothing is guessed from the model."""
    t = " ".join(x for x in texts if x)
    if re.search(r"\bPHEV\b|plug-?in", t, re.I):
        return "PHEV"
    if re.search(r"\b(HEV|hybrid|e-?power|e:hev)\b", t, re.I):
        return "Hybrid"
    if re.search(r"\b(BEV|electric)\b", t, re.I):
        return "Electric"
    if re.search(r"\b\d\.\dD\b|\bdiesel\b|\bturbo-?diesel\b", t, re.I):
        return "Diesel"
    if re.search(r"\b\d\.\dP\b|\bpetrol\b", t, re.I):
        return "Petrol"
    return None


# Auckland suburbs used in dealer addresses that omit the word "Auckland". Names that also exist in other NZ cities
# (Avondale, Northcote, Sydenham, ...) are left out; an address naming another city is never treated as Auckland.
_AUCKLAND_SUBURB = re.compile(
    r"\b(Manukau|Penrose|Takanini|Papatoetoe|Otahuhu|Ōtāhuhu|Onehunga|Henderson|Wairau Valley|Albany|East Tamaki|"
    r"Mt\.? Wellington|Mount Wellington|Botany|Papakura|Glenfield|Takapuna|Ellerslie|Greenlane|Sylvia Park|Wiri|Mangere|"
    r"Māngere|Pukekohe|Orewa|Silverdale|New Lynn|Westgate|Highbrook|Mt\.? Roskill|Mount Roskill|Panmure|Glen Innes|"
    r"Rosedale|Grey Lynn|Ponsonby|Parnell|Newmarket|Mt\.? Eden|Mount Eden|Kumeu|Flat Bush|Manurewa)\b",
    re.I,
)
_OTHER_CITY = re.compile(
    r"\b(Christchurch|Hamilton|Wellington(?<!Mt Wellington)(?<!Mount Wellington)|Tauranga|Dunedin|Whangarei|Rotorua|"
    r"Napier|Hastings|Nelson|Palmerston North|New Plymouth|Whanganui|Invercargill|Lower Hutt|Upper Hutt|Porirua|"
    r"Queenstown|Taupo|Timaru|Blenheim|Gisborne)\b",
    re.I,
)


def _region(location: str | None) -> str | None:
    """'11 Cavendish Drive, Manukau, Auckland, 2104' -> 'Auckland'; a yard elsewhere -> its city (then rejected as
    outside Auckland); no address -> None (the listing is not verified)."""
    if not location:
        return None
    if "auckland" in location.lower():
        return "Auckland"
    if _AUCKLAND_SUBURB.search(location) and not _OTHER_CITY.search(location):
        return "Auckland"  # e.g. '10 Norman Spencer Drive, Manukau 2104' (address without the word Auckland)
    parts = [re.sub(r"\s*\b\d{4}$", "", p.strip()) for p in location.split(",") if p.strip() and not p.strip().isdigit()]
    parts = [p for p in parts if p]
    return parts[-1] if parts else None  # postcode dropped: "Lower Hutt, Wellington 5010" -> "Wellington"


class AndrewSimms(Provider):
    id = "andrewsimms"
    name = "Andrew Simms (Auckland Central Kia, Newmarket & Botany)"
    base_url = BASE
    host = HOST
    allowed_hosts = frozenset({HOST})
    market = "unknown"  # used stock may be NZ-new or imported; not stated consistently
    integration = "public pages (used-stock list + listing pages with schema.org JSON-LD), robots.txt-permitted"
    permission_basis = (
        "robots.txt allows /stock and /stock/details/ and publishes a sitemap; no website terms of use prohibiting "
        "automated access published (only a privacy policy) (checked 2026-11-30)"
    )
    coverage_note = (
        "Used stock of the Andrew Simms group (Kia, Mitsubishi, Jeep and other brands; Newmarket and Botany, Auckland). "
        "Drive-away prices; VIN and plate published; dealer comments often list equipment."
    )

    dealer_name = "Andrew Simms"  # fallback dealer label; AutoPlay-platform subclasses set their own

    def __init__(self, min_year: int = 2016):
        self.min_year = min_year

    def discover(self, client: PoliteClient) -> list[ListingRef]:
        refs: dict[str, ListingRef] = {}
        for page in range(1, _MAX_PAGES + 1):
            url = f"{self.base_url}/stock?condition=Used" + (f"&page={page}" if page > 1 else "")
            r = client.get(url)
            if r.network_error or r.status != 200:
                if page == 1:
                    raise RuntimeError(f"used-stock list unavailable (status={r.status}, error={r.error})")
                break
            new = 0
            for href in re.findall(r'href="(/stock/details/[^"?#]+)"', r.text):
                m = _CAR_PATH.match(href)
                if not m or m.group(1) in refs:
                    continue
                if int(m.group(2)) < self.min_year:
                    continue  # cheap pre-filter; the year is re-verified on the page
                refs[m.group(1)] = ListingRef(m.group(1), f"{self.base_url}{href}", hint_title=href, hint_year=int(m.group(2)))
                new += 1
            if new == 0 and not re.search(r'href="/stock/details/', r.text):
                break
        return list(refs.values())

    def fetch(self, client: PoliteClient, ref: ListingRef) -> PageResult:
        try:
            r = client.get(ref.url)
        except UnsafeURLError as e:
            return PageResult(PageOutcome.VERIFICATION_FAILED, f"redirected off-site: {e}", None, ref.url)
        return self.classify(ref, r.status, r.final_url, r.text, r.redirects, r.error)

    def classify(self, ref, status, final_url, text, redirects, error) -> PageResult:
        if error:
            return PageResult(PageOutcome.TEMPORARILY_UNAVAILABLE, f"network error: {error}", status, final_url)
        if status in (404, 410):
            return PageResult(PageOutcome.EXPIRED, f"HTTP {status}", status, final_url)
        if status == 429 or (status is not None and status >= 500):
            return PageResult(PageOutcome.TEMPORARILY_UNAVAILABLE, f"HTTP {status}", status, final_url)
        if status != 200:
            return PageResult(PageOutcome.VERIFICATION_FAILED, f"unexpected HTTP {status}", status, final_url)
        path = urlsplit(final_url).path
        m = _CAR_PATH.match(path)
        if redirects and not (m and m.group(1) == ref.source_listing_id):
            if path.rstrip("/") in ("", "/stock") or path.startswith("/stock"):
                return PageResult(
                    PageOutcome.EXPIRED, "redirected to the generic stock search (listing removed)", status, final_url
                )
            return PageResult(PageOutcome.VERIFICATION_FAILED, f"redirected to unrelated page {path}", status, final_url)
        soup = BeautifulSoup(text, "html.parser")
        car = self._jsonld_car(soup)
        if car is None:
            return PageResult(PageOutcome.EXPIRED, "no vehicle data on page (soft 404)", status, final_url)
        canon = soup.find("link", rel="canonical")
        cm = _CAR_PATH.match(urlsplit(canon["href"]).path) if canon and canon.get("href") else None
        if not cm or cm.group(1) != ref.source_listing_id:
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, "canonical URL does not identify the expected vehicle", status, final_url
            )
        listing = self.parse(soup, ref, car)
        avail = str((car.get("offers") or {}).get("availability", ""))
        if re.search(r"SoldOut|OutOfStock|Discontinued", avail):
            return PageResult(PageOutcome.SOLD, f"schema.org availability {avail.rsplit('/', 1)[-1]}", status, final_url, listing)
        if listing.sold_flag:
            return PageResult(PageOutcome.SOLD, "page marks the vehicle as sold", status, final_url, listing)
        if "UsedCondition" not in str(car.get("itemCondition", "")):
            return PageResult(PageOutcome.VERIFICATION_FAILED, "not a used vehicle listing", status, final_url, listing)
        missing = [k for k in ("year", "price_nzd", "odometer_km", "fuel", "location") if getattr(listing, k) in (None, "")]
        if missing:
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, f"missing vehicle details: {', '.join(missing)}", status, final_url, listing
            )
        return PageResult(PageOutcome.ACTIVE, "listing page live and consistent", status, final_url, listing)

    @staticmethod
    def _jsonld_car(soup: BeautifulSoup) -> dict | None:
        for s in soup.find_all("script", type="application/ld+json"):
            try:
                d = json.loads(s.string or "")
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(d, dict) and d.get("@type") == "Car":
                return d
        return None

    def parse(self, soup: BeautifulSoup, ref: ListingRef, car: dict) -> ParsedListing:
        text = soup.get_text("\n", strip=True)
        details: dict[str, str] = {}
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        for i, ln in enumerate(lines[:-1]):
            if ln.endswith(":") and len(ln) < 30:
                details.setdefault(ln[:-1].lower(), lines[i + 1])
        price_line = details.get("price", "")
        if re.search(r"drive\s*away", price_line, re.I):
            orc_included: bool | None = True
        elif re.search(r"\+\s*ORC|plus\s+on\s*road", price_line, re.I):
            orc_included = False
        else:
            orc_included = None
        comments = soup.select_one(".sdc-dealer-comments") or soup.select_one(".sd-description")
        description = comments.get_text("\n", strip=True)[:6000] if comments else ""
        addr = re.search(r"A:\s*\|?\s*([^|\n]+)", " | ".join(lines))  # the vehicle's yard address
        contact = re.search(rf"Contact ({re.escape(self.dealer_name)}[^|\n]*)", text)
        location = addr.group(1).strip() if addr else None
        brand = car.get("brand")
        odo = car.get("mileageFromOdometer") or {}
        return ParsedListing(
            source_listing_id=ref.source_listing_id,
            url=ref.url,
            title=re.sub(r"\s+", " ", car.get("name", "")).strip(),
            make=brand.get("name") if isinstance(brand, dict) else brand,
            model=car.get("model"),
            variant=car.get("vehicleConfiguration") or details.get("badge"),
            year=_int(car.get("vehicleModelDate")),
            odometer_km=_int(odo.get("value") if isinstance(odo, dict) else odo),
            fuel=_fuel((car.get("vehicleEngine") or {}).get("fuelType") or details.get("fuel type"))
            or _fuel_from_title(car.get("name"), car.get("vehicleConfiguration") or details.get("badge")),
            body=details.get("body type") or car.get("bodyType"),
            transmission=car.get("vehicleTransmission"),
            colour=car.get("color"),
            price_nzd=_int((car.get("offers") or {}).get("price")),
            orc_nzd=0 if orc_included else None,
            orc_included=orc_included,
            location=location,
            region=_region(location),
            dealer=contact.group(1).strip() if contact else self.dealer_name,
            vin=car.get("vehicleIdentificationNumber") or details.get("vin"),
            registration=details.get("reg plate"),
            stock_number=details.get("stock #") or ref.source_listing_id,
            features=[],
            description=description,
            sold_flag=bool(re.search(r"\bSOLD\b", soup.title.get_text() if soup.title else "")),
        )
