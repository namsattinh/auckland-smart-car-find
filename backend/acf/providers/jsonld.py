"""Dealer websites that publish each car as schema.org ``Car`` JSON-LD (owner request 2026-12-11: more Auckland dealers).

One parser, configured per site:
- list:  the site's public stock list, page by page (``?page=N``), until a page adds no new car links;
- page:  the car page; vehicle facts come from its ``<script type="application/ld+json">`` ``Car`` object (name, brand,
  model, year, odometer, fuel, body, seats, colour, engine size, VIN, price, availability). The yard address, the
  ORC note and the dealer's own feature text are read from the visible page with per-site markers;
- removed: HTTP 404/410, a redirect away from the car, or a page without the ``Car`` object.

Permission basis is recorded per site (robots.txt read; terms of use read where published, none prohibits automated
access). <= 1 page / 3 s per site through PoliteClient, which also enforces robots.txt.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from acf.http import PoliteClient, UnsafeURLError
from acf.providers.andrewsimms import _fuel, _fuel_from_title, _int, _region
from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing, Provider

_MAX_PAGES = 60
_MAKES = {"bmw": "BMW", "mg": "MG", "byd": "BYD", "gwm": "GWM", "ldv": "LDV", "mini": "MINI", "ds": "DS"}
_SOLD = ("soldout", "outofstock", "discontinued")


@dataclass(frozen=True)
class Site:
    id: str
    name: str
    host: str
    list_path: str  # stock list, page 1; page N adds ?page=N
    car_path: str  # regex on the URL path with named groups "id" and (optional) "year"
    permission: str
    note: str
    location: str | None = None  # fixed yard address (single-yard dealer)
    location_rx: str | None = None  # else: regex on the page text, group 1 = the yard address
    text_from: tuple[str, ...] = ()  # page-text markers where the dealer's own description/features start ...
    text_to: tuple[str, ...] = ()  # ... and end (first match after the start)


SITES: tuple[Site, ...] = (
    Site(
        "motorcom",
        "MotorCom (Takanini; Auckland & Wellington)",
        "motorcom.co.nz",
        "/vehicles",
        r"^/vehicles/(?P<id>\d+)-(?P<year>(?:19|20)\d\d)-[a-z0-9-]+$",
        "robots.txt allows /vehicles (only account, trade, compare and alert paths disallowed); the terms and "
        "conditions (read 2026-12-11) contain no clause on automated access",
        "Japanese imports and NZ-new cars, about 450; yards in Auckland and Wellington (Wellington cars rejected).",
        location_rx=r"(\d+[A-Za-z]?(?: [A-Z][A-Za-z]*){1,4}, [A-Z][A-Za-z ]{1,30}, [A-Z][A-Za-z ]{1,30}?(?: \d{4})?) Get directions",
        text_from=("About this vehicle",),
        text_to=("Why buy from MotorCom",),
    ),
    Site(
        "motortraders",
        "Motor Traders (Wiri)",
        "motortraders.co.nz",
        "/used-cars",
        r"^/used-cars/[a-z0-9-]+/[a-z0-9-]+/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-(?P<id>\d+)$",
        "robots.txt allows everything except /api/ (never called); no website terms of use published (checked 2026-12-11)",
        "Japanese imports incl. hybrids, about 50 cars, one yard in Wiri.",
        location="35 Noel Burnside Road, Wiri, Auckland 2025",  # the dealer's own description is in the JSON-LD
    ),
    Site(
        "kaitiakicars",
        "Kaitiaki Cars (Henderson)",
        "kaitiakicars.com",
        "/stock",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+$",
        "robots.txt allows everything except /wp-admin/; no website terms of use published (checked 2026-12-11)",
        "Japanese imports and NZ-new cars incl. hybrids, one yard in Henderson.",
        location="146 Railside Avenue, Henderson, Auckland 0612",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact Kaitiaki", "View More", "Finance Information"),
    ),
    Site(
        "southaucklandmotors",
        "South Auckland Motors (Manukau, Botany, Takanini, Pukekohe, Airport)",
        "southaucklandmotors.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
        "robots.txt disallows only /wp-admin/; no website terms of use published (only a privacy policy, read 2026-12-11)",
        "Ford/Mazda franchise used stock (all makes), several South Auckland yards.",
        location_rx=r"A: (\d[^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact South Auckland", "View More", "Finance Information"),
    ),
    Site(
        "andrewsimmsnissan",
        "Auckland Central Nissan (Andrew Simms, Manukau)",
        "andrewsimmsnissan.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
        "robots.txt disallows only /wp-admin/; no website terms of use published (same group and platform as the "
        "integrated andrewsimms.co.nz; checked 2026-12-11)",
        "Nissan franchise used stock (all makes).",
        location_rx=r"A: (\d[^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact Auckland Central", "Contact Andrew Simms", "View More", "Finance Information"),
    ),
    Site(
        "tristramauckland",
        "Tristram Auckland (Mt Wellington)",
        "www.tristramauckland.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
        "robots.txt disallows only /wp-admin/; no website terms of use published; privacy policy has no automation "
        "clause (checked 2026-12-11)",
        "Franchise dealer, used stock of all makes.",
        location_rx=r"A: ([A-Z0-9][^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact Tristram", "View More", "Finance Information"),
    ),
    Site(
        "aucklandminigarage",
        "Auckland MINI Garage",
        "aucklandminigarage.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
        "robots.txt disallows only /wp-admin/; no website terms of use published (privacy policy only); checked 2026-12-11",
        "MINI franchise, used stock of all makes.",
        location_rx=r"A: ([A-Z0-9][^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact ", "View More", "Finance Information"),
    ),
    Site(
        "manukauautos",
        "Manukau Autos",
        "manukauautos.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
        "robots.txt disallows only /wp-admin/; no website terms of use published (privacy policy only); checked 2026-12-11",
        "Franchise dealer, used stock of all makes.",
        location_rx=r"A: ([A-Z0-9][^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact ", "View More", "Finance Information"),
    ),
    Site(
        "rogergillmotors",
        "Roger Gill Motors",
        "www.rogergillmotors.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
        "robots.txt disallows only /wp-admin/; no website terms of use published (privacy policy only); checked 2026-12-11",
        "Mazda franchise, used stock of all makes.",
        location_rx=r"A: ([A-Z0-9][^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact ", "View More", "Finance Information"),
    ),
    Site(
        "forthingauckland",
        "Forthing Auckland",
        "www.forthingauckland.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
        "robots.txt disallows only /wp-admin/; no website terms of use published (privacy policy only); checked 2026-12-11",
        "Franchise dealer, used stock of all makes.",
        location_rx=r"A: ([A-Z0-9][^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact ", "View More", "Finance Information"),
    ),
    Site(
        "fasstauto",
        "Fasst Auto",
        "fasstauto.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>\d+)/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",
        "robots.txt disallows only /wp-admin/; no website terms of use published (privacy policy only); checked 2026-12-11",
        "Used cars of all makes.",
        location_rx=r"A: ([A-Z0-9][^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact ", "View More", "Finance Information"),
    ),
    Site(
        "motorbrothers",
        "Motor Brothers (Manukau)",
        "www.motorbrothers.co.nz",
        "/stock?condition=Used",
        r"^/stock/details/(?P<id>[0-9a-f-]{36})/(?P<year>(?:19|20)\d\d)-[a-z0-9-]+-used$",  # this site uses UUID ids
        "robots.txt disallows only /wp-admin/; no website terms of use published; checked 2026-12-11",
        "Used cars of all makes, about 90 from 2016.",
        location_rx=r"A: ([A-Z0-9][^:]{5,80}?) Get Directions",
        text_from=("Dealer Comments", "Features"),
        text_to=("Contact ", "View More", "Finance Information"),
    ),
)
SITE_IDS = frozenset(s.id for s in SITES)


def _visible(fragment: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def _car_objects(text: str) -> list[dict]:
    out: list[dict] = []
    for raw in re.findall(r"(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>", text):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for it in items:
            if not isinstance(it, dict):
                continue
            t = it.get("@type")
            if t == "Car" or (isinstance(t, list) and "Car" in t):
                out.append(it)
    return out


def _qv(v) -> int | None:
    """schema.org QuantitativeValue or a plain number -> int."""
    if isinstance(v, dict):
        v = v.get("value")
    return _int(v) if v not in (None, "") else None


def _name(v) -> str | None:
    if isinstance(v, dict):
        v = v.get("name")
    v = str(v or "").strip()
    return v or None


def _make(v) -> str | None:
    m = _name(v)
    if not m:
        return None
    return _MAKES.get(m.lower(), m if not m.islower() else m.title())


def _section(page: str, starts: tuple[str, ...], ends: tuple[str, ...]) -> str:
    parts = []
    for s in starts:
        i = page.find(s)
        if i < 0:
            continue
        j = min([k for e in ends if (k := page.find(e, i + len(s))) > 0] or [i + 3000])
        parts.append(page[i + len(s) : j].strip(" :#"))
    return " ".join(parts)


class JsonLdDealer(Provider):
    market = "unknown"
    integration = "public pages (stock list + car pages with schema.org Car JSON-LD), robots.txt-permitted"

    def __init__(self, site: Site, min_year: int = 2016):
        self.site = site
        self.id = site.id
        self.name = site.name
        self.host = site.host
        self.base_url = f"https://{site.host}"
        self.allowed_hosts = frozenset({site.host, f"www.{site.host}"})
        self.permission_basis = site.permission
        self.coverage_note = f"{site.name}: {site.note}"
        self.min_year = min_year
        self._path = re.compile(site.car_path)

    def discover(self, client: PoliteClient) -> list[ListingRef]:
        refs: dict[str, ListingRef | None] = {}
        for page in range(1, _MAX_PAGES + 1):
            sep = "&" if "?" in self.site.list_path else "?"
            url = f"{self.base_url}{self.site.list_path}" + (f"{sep}page={page}" if page > 1 else "")
            r = client.get(url)
            if r.network_error or r.status != 200:
                if page == 1:
                    raise RuntimeError(f"vehicle list unavailable (status={r.status}, error={r.error})")
                break
            new = 0
            for href in re.findall(r'href="([^"?#]+)"', r.text):
                path = urlsplit(href).path if href.startswith("http") else href
                if href.startswith("http") and (urlsplit(href).hostname or "") not in self.allowed_hosts:
                    continue
                m = self._path.match(path)
                if not m or m.group("id") in refs:
                    continue
                new += 1
                year = int(m.group("year")) if "year" in m.groupdict() and m.group("year") else None
                if year is not None and year < self.min_year:
                    refs[m.group("id")] = None  # seen, too old
                    continue
                refs[m.group("id")] = ListingRef(m.group("id"), f"{self.base_url}{path}", hint_title=path, hint_year=year)
            if new == 0:
                if page == 1:  # a cut-off or changed page must not look like "the dealer sold everything"
                    raise RuntimeError("vehicle list page 1 has no car links")
                break  # past the last page (or a site without pagination)
        return [r for r in refs.values() if r is not None]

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
        m = self._path.match(urlsplit(final_url).path)
        if not m or m.group("id") != ref.source_listing_id:
            if redirects:
                return PageResult(PageOutcome.EXPIRED, "redirected away from the listing", status, final_url)
            return PageResult(PageOutcome.VERIFICATION_FAILED, "URL does not identify the expected vehicle", status, final_url)
        cars = _car_objects(text)
        if not cars:
            return PageResult(PageOutcome.EXPIRED, "no vehicle data on page (soft 404)", status, final_url)
        listing = self.parse(text, ref, cars[0])
        if listing.sold_flag:
            return PageResult(PageOutcome.SOLD, "page marks the vehicle as sold", status, final_url, listing)
        missing = [k for k in ("year", "price_nzd", "odometer_km", "fuel", "location") if getattr(listing, k) in (None, "")]
        if missing:
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, f"missing vehicle details: {', '.join(missing)}", status, final_url, listing
            )
        return PageResult(PageOutcome.ACTIVE, "listing page live and consistent", status, final_url, listing)

    def parse(self, text: str, ref: ListingRef, car: dict) -> ParsedListing:
        page = _visible(text)
        make, model = _make(car.get("brand")), _name(car.get("model"))
        year = _int(car.get("vehicleModelDate") or car.get("productionDate")) or ref.hint_year
        name = re.sub(r"\s+", " ", _name(car.get("name")) or "")
        title = name if re.match(r"(19|20)\d\d\b", name) else " ".join(str(x) for x in (year, make, model) if x)
        variant = name
        for w in (str(year or ""), make or "", model or ""):
            variant = re.sub(rf"(?i)^\s*{re.escape(w)}\b", "", variant).strip() if w else variant
        variant = re.sub(rf"\s*\b{year}\b\s*$", "", variant).strip() if year else variant  # "Toyota C-HR 2017"
        engine = car.get("vehicleEngine") if isinstance(car.get("vehicleEngine"), dict) else {}
        fuel_raw = car.get("fuelType") or engine.get("fuelType")
        fuel_raw = "Petrol" if str(fuel_raw or "").lower() == "gasoline" else fuel_raw
        fuel = _fuel_from_title(title, variant) if not _fuel(fuel_raw) or _fuel(fuel_raw) == "Petrol" else _fuel(fuel_raw)
        fuel = fuel or _fuel(fuel_raw)
        disp = engine.get("engineDisplacement")
        engine_cc = _qv(disp) if isinstance(disp, dict) and str(disp.get("unitCode", "CMQ")).upper() == "CMQ" else None
        seats = _int(car.get("seatingCapacity") or car.get("vehicleSeatingCapacity"))
        body = ", ".join(x for x in (_name(car.get("bodyType")), f"{seats} seats" if seats else None) if x) or None
        offers = car.get("offers") if isinstance(car.get("offers"), dict) else {}
        price = _int(offers.get("price")) if offers.get("price") not in (None, "", 0, "0") else None
        availability = str(offers.get("availability") or "").lower().replace(" ", "")
        orc = re.search(r"\+\s?\$\s?([\d,]+)\s?ORC", page)
        orc_plus = orc is not None or re.search(r"\+\s?ORC\b", page) is not None
        drive_away = price is not None and re.search(rf"\${price:,}\s?Drive ?Away", page, re.I) is not None
        location = self.site.location
        if location is None and self.site.location_rx:
            lm = re.search(self.site.location_rx, page)
            location = lm.group(1).strip() if lm else None
        description = " ".join(
            x for x in (str(car.get("description") or "").strip(), _section(page, self.site.text_from, self.site.text_to)) if x
        )
        return ParsedListing(
            source_listing_id=ref.source_listing_id,
            url=ref.url,
            title=title,
            make=make,
            model=model,
            variant=variant or None,
            year=year,
            odometer_km=_qv(car.get("mileageFromOdometer")),
            fuel=fuel,
            body=body,
            transmission=_name(car.get("vehicleTransmission")),
            colour=_name(car.get("color")),
            engine_cc=engine_cc,
            price_nzd=price,
            orc_nzd=_int(orc.group(1)) if orc else (0 if drive_away and not orc_plus else None),
            orc_included=False if orc_plus else (True if drive_away else None),
            location=location,
            region=_region(location),
            dealer=self.site.name,
            vin=_name(car.get("vehicleIdentificationNumber")),
            stock_number=_name(car.get("sku")) or ref.source_listing_id,
            description=description[:6000],
            sold_flag=any(s in availability for s in _SOLD),
        )


def build(wanted: set[str], min_year: int) -> list[JsonLdDealer]:
    return [JsonLdDealer(s, min_year=min_year) for s in SITES if s.id in wanted]
