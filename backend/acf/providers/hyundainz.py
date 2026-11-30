"""Hyundai New Zealand used-car stock (www.hyundai.co.nz/used-hyundai) — Auckland Hyundai dealers.

Permission basis (checked 2026-11-30, see PROVIDER_COVERAGE.md):
- robots.txt `User-agent: *` disallows only admin/install paths; /used-hyundai and /used-cars/ are allowed.
- Website Terms 5.2: "You may access, view, reproduce and print the material on the website for your private,
  informational and non-commercial purposes only." 4.1(b) forbids unreasonable load -> we send <= 1 request / 3 s,
  only for the four Auckland dealers and SUV body styles, once a day.
Observed behaviour used by validation:
- live listing: HTTP 200, <h1>{year} Hyundai {model}</h1>, parameter list, <title>Used Hyundai at {dealer} | Hyundai NZ</title>
- removed / invalid listing: HTTP 301 to the generic list /used-hyundai
Limitations: no trim name (only an engine/transmission code), no equipment list, no NZ-new/import flag, on-road
costs not stated -> such listings can be "potential" at best until better evidence exists.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode, urlsplit

from bs4 import BeautifulSoup

from acf.http import PoliteClient, UnsafeURLError
from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing, Provider

HOST = "www.hyundai.co.nz"
BASE = f"https://{HOST}"
LIST_PATH = "/used-hyundai"
# Auckland-region Hyundai dealers in the site's location filter (value -> name), checked 2026-11-30.
AUCKLAND_DEALERS = {
    "114": "North Harbour Hyundai",
    "92": "Winger Motors Hyundai Greenlane",
    "117": "Winger Motors Hyundai West Auckland",
    "118": "Winger Motors Pukekohe",
}
SUV_BODIES = ("RV/SUV", "SUV")
_CAR_PATH = re.compile(r"^/used-cars/((?:19|20)\d\d)-hyundai-([a-z0-9-]+)-(\d+)$", re.I)
_MAX_PAGES = 10


def _int(text: str | None) -> int | None:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def _fuel(v: str | None) -> str | None:
    t = (v or "").lower()
    if "plug" in t or "phev" in t:
        return "PHEV"
    for k, out in (("hybrid", "Hybrid"), ("diesel", "Diesel"), ("electric", "Electric"), ("petrol", "Petrol")):
        if k in t:
            return out
    return None


class HyundaiNZ(Provider):
    id = "hyundainz"
    name = "Hyundai NZ used cars (Auckland dealers)"
    base_url = BASE
    host = HOST
    allowed_hosts = frozenset({HOST})
    market = "unknown"  # dealer stock may be NZ-new or imported; the site does not say
    integration = "public pages (used-car search filtered to Auckland dealers + SUV), robots.txt-permitted"
    permission_basis = (
        "robots.txt allows /used-hyundai and /used-cars/; Website Terms 5.2 permit access for private, "
        "informational, non-commercial purposes; low-rate requests (checked 2026-11-30)"
    )
    coverage_note = (
        "Hyundai-franchise used stock of North Harbour Hyundai, Winger Greenlane, Winger West Auckland and Winger "
        "Pukekohe (all makes they list on hyundai.co.nz, mostly Hyundai). No trim, equipment, NZ-new flag or on-road costs."
    )

    def __init__(self, min_year: int = 2016):
        self.min_year = min_year

    def discover(self, client: PoliteClient) -> list[ListingRef]:
        refs: dict[str, ListingRef] = {}
        any_ok = False
        for loc in AUCKLAND_DEALERS:
            for body in SUV_BODIES:
                for page in range(1, _MAX_PAGES + 1):
                    q = {"body": body, "yearFrom": self.min_year, "location": loc}
                    if page > 1:
                        q["page"] = page
                    r = client.get(f"{self.base_url}{LIST_PATH}?{urlencode(q)}")
                    if r.network_error or r.status != 200:
                        raise RuntimeError(f"used-car list unavailable (status={r.status}, error={r.error})")
                    any_ok = True
                    new = 0
                    for href in re.findall(r'href="(/used-cars/[^"?#]+)', r.text):
                        m = _CAR_PATH.match(href)
                        if m and m.group(3) not in refs:
                            refs[m.group(3)] = ListingRef(
                                m.group(3), f"{self.base_url}{href}", hint_title=href, hint_year=int(m.group(1))
                            )
                            new += 1
                    if new == 0 or f"page={page + 1}" not in r.text:
                        break
        if not any_ok:
            raise RuntimeError("no list pages could be read")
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
        if redirects and not (m and m.group(3) == ref.source_listing_id):
            if path.rstrip("/") in ("", LIST_PATH) or path.startswith("/used"):
                return PageResult(
                    PageOutcome.EXPIRED, "redirected to the generic used-car list (listing removed)", status, final_url
                )
            return PageResult(PageOutcome.VERIFICATION_FAILED, f"redirected to unrelated page {path}", status, final_url)
        if not m or m.group(3) != ref.source_listing_id:
            return PageResult(PageOutcome.VERIFICATION_FAILED, "URL does not identify the expected vehicle", status, final_url)
        soup = BeautifulSoup(text, "html.parser")
        h1 = soup.find("h1")
        heading = re.sub(r"\s+", " ", h1.get_text(" ", strip=True)) if h1 else ""
        if not heading:
            return PageResult(PageOutcome.EXPIRED, "no vehicle heading (soft 404)", status, final_url)
        listing = self.parse(soup, ref, heading)
        slug_year, slug_model = int(m.group(1)), m.group(2).replace("-", " ").lower()
        if listing.year != slug_year or not (listing.model or "").lower().replace("-", " ").startswith(slug_model.split()[0]):
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, "page shows a different vehicle than the URL", status, final_url, listing
            )
        if re.search(r"\b(sold|no longer available)\b", heading, re.I):
            return PageResult(PageOutcome.SOLD, "page marks the vehicle as sold", status, final_url, listing)
        missing = [k for k in ("year", "price_nzd", "odometer_km", "fuel", "location") if getattr(listing, k) in (None, "")]
        if missing:
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, f"missing vehicle details: {', '.join(missing)}", status, final_url, listing
            )
        return PageResult(PageOutcome.ACTIVE, "listing page live and consistent", status, final_url, listing)

    def parse(self, soup: BeautifulSoup, ref: ListingRef, heading: str) -> ParsedListing:
        params: dict[str, str] = {}
        ul = soup.select_one("ul._parameters")
        for li in ul.find_all("li") if ul else []:
            sp = li.find("span")
            if sp:
                key = sp.get_text(" ", strip=True).lower()
                sp.extract()
                params[key] = li.get_text(" ", strip=True)
        price_tag = soup.select_one("div._price")
        price = None
        if price_tag is not None:
            for old_price in price_tag.select("._discountPrice, del, s, strike"):
                old_price.extract()  # previous (struck-out) price; the remaining amount is the current price
            amounts = [int(a.replace(",", "")) for a in re.findall(r"\$\s?([\d,]+)", price_tag.get_text(" "))]
            price = min(amounts) if amounts else None
        title_tag = soup.title.get_text(" ", strip=True) if soup.title else ""
        dm = re.search(r"\bat\s+(.+?)\s*\|", title_tag)
        dealer = re.sub(r"\s+", " ", dm.group(1)).strip() if dm else None
        auckland = dealer in AUCKLAND_DEALERS.values() if dealer else False
        ym = re.match(r"^((?:19|20)\d\d)\b", heading)
        return ParsedListing(
            source_listing_id=ref.source_listing_id,
            url=ref.url,
            title=heading,
            make=params.get("manufacturer") or "Hyundai",
            model=params.get("model"),
            variant=params.get("variant"),
            year=int(params["year"]) if params.get("year", "").isdigit() else (int(ym.group(1)) if ym else None),
            odometer_km=_int(params.get("odometer")),
            fuel=_fuel(params.get("fuel type")),
            body=params.get("body style"),
            transmission=params.get("transmission"),
            colour=params.get("color") or params.get("colour"),
            price_nzd=price,
            orc_nzd=None,
            orc_included=None,  # not stated on the site
            location=f"{dealer}, Auckland" if auckland else dealer,
            region="Auckland" if auckland else None,
            dealer=dealer,
            stock_number=ref.source_listing_id,
            features=[],
            description="",
        )
