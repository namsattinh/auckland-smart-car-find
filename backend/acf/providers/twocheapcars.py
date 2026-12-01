"""2 Cheap Cars (www.2cheapcars.co.nz) — public pages, robots.txt-permitted.

Permission basis (checked 2026-11-30, see PROVIDER_COVERAGE.md):
- robots.txt `User-agent: *` allows /car/ detail pages and publishes `Sitemap: /sitemap-inventory.xml`.
- The site publishes no website terms of use (only a privacy policy and finance T&Cs); no clause
  prohibiting automated access was found. We crawl at <= 1 request / 3 s, identify ourselves, and only
  read the inventory sitemap + individual listing pages + the vehicle FAQ (for the published ORC amount).
Observed behaviour used by validation:
- live listing: HTTP 200, <link rel=canonical> = /car/{id}/..., "Stock Code" row = {id}
- removed/sold listing: HTTP 301 to a generic search page /used-cars/{make}/{model}
- invalid id: HTTP 200 soft-404 page titled "Sorry - Not Found"
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from acf import filters
from acf.http import PoliteClient, UnsafeURLError
from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing, Provider

HOST = "www.2cheapcars.co.nz"
BASE = f"https://{HOST}"
_CAR_PATH = re.compile(r"^/car/(\d+)/([a-z0-9\-._%']+)$", re.I)
_SLUG_YEAR = re.compile(r"^(\d{4})-")
FAQ_PATH = "/sell-your-car/vehicle-faq-s"
# Only Auckland branches qualify; location text is read from each listing page.
_SOLD_RX = re.compile(r"\b(this (vehicle|car) (has been|is) sold|sold out|now sold)\b", re.I)
_WITHDRAWN_RX = re.compile(r"\b(no longer available|has been withdrawn|withdrawn from sale)\b", re.I)


def _int(text: str | None) -> int | None:
    if not text:
        return None
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


class TwoCheapCars(Provider):
    id = "twocheapcars"
    name = "2 Cheap Cars"
    base_url = BASE
    host = HOST
    allowed_hosts = frozenset({HOST})
    market = "JDM"  # 2 Cheap Cars: "Our cars are imported from Japan" (vehicle FAQ)
    integration = "public pages (inventory sitemap + listing pages), robots.txt-permitted"
    permission_basis = (
        "robots.txt allows /car/ pages and advertises sitemap-inventory.xml; no website terms of use "
        "prohibiting automated access published (checked 2026-11-30)"
    )
    coverage_note = (
        "Covers 2 Cheap Cars stock only (Japanese-import used cars; Auckland branches: Greenlane, Henderson, "
        "Manukau, Sylvia Park, Wairau x2). Equipment lists are dealer-entered and often incomplete."
    )

    def __init__(self, min_year: int = 2016):
        self.min_year = min_year
        self.orc_nzd: int | None = None
        self.orc_evidence: str | None = None
        self._orc_loaded = False

    # ---- discovery -------------------------------------------------------------------------------
    def discover(self, client: PoliteClient) -> list[ListingRef]:
        self._load_orc(client)
        r = client.get(f"{self.base_url}/sitemap-inventory.xml")
        if r.network_error or r.status != 200 or "<urlset" not in r.text:
            raise RuntimeError(f"inventory sitemap unavailable (status={r.status}, error={r.error})")
        refs: list[ListingRef] = []
        seen: set[str] = set()
        for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text):
            parts = urlsplit(loc.replace("http://", "https://", 1))
            if parts.hostname != self.host:
                continue
            m = _CAR_PATH.match(parts.path)
            if not m or m.group(1) in seen:
                continue
            slug = m.group(2).lower()
            ym = _SLUG_YEAR.match(slug)
            year = int(ym.group(1)) if ym else None
            if year is not None and year < self.min_year:
                continue  # cheap pre-filter; year is re-verified on the page
            if not any(k in slug for k in ("suv", "people-mover", "4wd", "station-wagon", "crossover")):
                continue  # body pre-filter from the dealer's own URL; SUV status re-checked on the page
            seen.add(m.group(1))
            refs.append(ListingRef(m.group(1), f"{self.base_url}{parts.path}", hint_title=slug, hint_year=year))
        return refs

    def _load_orc(self, client: PoliteClient) -> None:
        """Read the published on-road-cost amount; if it can't be read, ORC stays unknown (no confirmed matches)."""
        self.orc_nzd, self.orc_evidence = None, None
        self._orc_loaded = True
        faq = self.base_url + FAQ_PATH
        r = client.get(faq)
        if r.status == 200:
            text = BeautifulSoup(r.text, "html.parser").get_text(" ", strip=True)
            m = re.search(r"ORC\s+cost\s+\$\s?([\d,]+(?:\.\d\d)?)", text, re.I) or re.search(
                r"The\s+\$\s?([\d,]+)\s+includes", text, re.I
            )
            if m:
                self.orc_nzd = int(float(m.group(1).replace(",", "")))
                self.orc_evidence = f"{faq}: '{m.group(0)}'"

    # ---- one page ------------------------------------------------------------------------------
    def fetch(self, client: PoliteClient, ref: ListingRef) -> PageResult:
        if not self._orc_loaded:  # revalidation without discovery still needs the published ORC
            self._load_orc(client)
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
            if path.rstrip("/") in ("", "/home"):
                return PageResult(PageOutcome.EXPIRED, "redirected to dealer homepage", status, final_url)
            if path.lower().startswith("/used-cars"):
                return PageResult(PageOutcome.EXPIRED, "redirected to a generic search page (listing removed)", status, final_url)
            return PageResult(PageOutcome.VERIFICATION_FAILED, f"redirected to unrelated page {path}", status, final_url)
        soup = BeautifulSoup(text, "html.parser")
        title_tag = soup.title.get_text(strip=True) if soup.title else ""
        if "not found" in title_tag.lower():
            return PageResult(PageOutcome.EXPIRED, "soft 404 (page says 'Not Found')", status, final_url)
        if not m or m.group(1) != ref.source_listing_id:
            return PageResult(PageOutcome.VERIFICATION_FAILED, "URL does not identify the expected vehicle", status, final_url)
        canon = soup.find("link", rel="canonical")
        if canon and canon.get("href"):
            cm = _CAR_PATH.match(urlsplit(canon["href"]).path)
            if not cm or cm.group(1) != ref.source_listing_id:
                return PageResult(PageOutcome.VERIFICATION_FAILED, "canonical URL points at another vehicle", status, final_url)
        listing = self.parse(soup, ref)
        if listing.stock_number != ref.source_listing_id:
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, "stock code on page differs from listing id", status, final_url, listing
            )
        page_text = soup.get_text(" ", strip=True)
        if listing.sold_flag or _SOLD_RX.search(page_text):
            return PageResult(PageOutcome.SOLD, "page marks the vehicle as sold", status, final_url, listing)
        if _WITHDRAWN_RX.search(page_text):
            return PageResult(PageOutcome.WITHDRAWN, "page says the vehicle is no longer available", status, final_url, listing)
        missing = [k for k in ("year", "price_nzd", "odometer_km", "fuel", "location") if getattr(listing, k) in (None, "")]
        if missing:
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, f"missing vehicle details: {', '.join(missing)}", status, final_url, listing
            )
        return PageResult(PageOutcome.ACTIVE, "listing page live and consistent", status, final_url, listing)

    @staticmethod
    def _feature_texts(soup: BeautifulSoup) -> list[str]:
        for h4 in soup.find_all("h4"):
            if h4.get_text(strip=True).lower() == "features":
                return [p.get_text(" ", strip=True) for p in h4.parent.find_all("p")]
        return []

    def parse(self, soup: BeautifulSoup, ref: ListingRef) -> ParsedListing:
        h1 = soup.find("h1")
        title = (h1.get("title") or h1.get_text(" ", strip=True)) if h1 else ref.hint_title
        title = re.sub(r"\s+", " ", title).strip()
        details: dict[str, str] = {}
        for row in soup.select("div.vdetails div.row"):
            cols = row.find_all("div", recursive=False)
            if len(cols) >= 2:
                details[cols[0].get_text(" ", strip=True).lower()] = cols[1].get_text(" ", strip=True)
        crumbs = [a.get_text(strip=True) for a in soup.select("ol.breadcrumb li a")]
        make = crumbs[2] if len(crumbs) > 2 else None
        model = crumbs[3] if len(crumbs) > 3 else None
        year = None
        ym = re.match(r"^((?:19|20)\d\d)\b", title)
        if ym:
            year = int(ym.group(1))
        variant = None
        if make and model:
            vm = re.search(re.escape(model) + r"\s+(.*)$", title, re.I)
            variant = vm.group(1).strip() if vm else None
        engine = details.get("engine", "")
        fuel = None
        for f in ("Plug-in Hybrid", "PHEV", "Hybrid", "Diesel", "Electric", "Petrol"):
            if re.search(rf"\b{re.escape(f)}\b", engine, re.I):
                fuel = "PHEV" if f in ("Plug-in Hybrid", "PHEV") else f
                break
        specs = soup.select_one("p.vehicle-specs")
        spec_text = specs.get_text(" ", strip=True) if specs else ""
        if fuel is None:
            for f in ("Hybrid", "Diesel", "Electric", "Petrol"):
                if re.search(rf"\b{f}\b", spec_text):
                    fuel = f
                    break
        if fuel is None:
            feats_lower = {x.strip().lower() for x in self._feature_texts(soup)}
            for f in ("Plug-in Hybrid", "Hybrid", "Diesel", "Electric", "Petrol"):
                if f.lower() in feats_lower:
                    fuel = "PHEV" if f == "Plug-in Hybrid" else f
                    break
        price_tag = soup.select_one("span.price-sticker__amount")
        orc_tag = soup.select_one("span.price-sticker__orc")
        orc_text = orc_tag.get_text(strip=True) if orc_tag else ""
        orc_included: bool | None
        if re.search(r"\+\s*ORC", orc_text, re.I):
            orc_included = False
        elif re.search(r"(incl|includes)\.?\s*ORC|drive\s*away", orc_text, re.I):
            orc_included = True
        else:
            orc_included = None
        place = soup.select_one("span.location-pin__place")
        location = place.get_text(" ", strip=True) if place else None
        region = None
        if location:
            region = location.rsplit(",", 1)[-1].strip()
        features = self._feature_texts(soup)
        desc_box = None
        for div in soup.select("div.vehicle-main-smallercontainer.text-start"):
            if div.find("h4") is None:
                desc_box = div
                break
        description = desc_box.get_text("\n", strip=True)[:6000] if desc_box else ""
        sold_flag = bool(soup.select_one(".sold, .badge-sold, .vehicle-sold"))
        return ParsedListing(
            source_listing_id=ref.source_listing_id,
            url=ref.url,
            title=title,
            make=make,
            model=model,
            variant=variant,
            year=year,
            odometer_km=_int(details.get("odometer")),
            fuel=fuel,
            body=details.get("body"),
            transmission=details.get("transmission"),
            colour=details.get("ext colour"),
            engine_cc=filters.engine_cc(engine),
            price_nzd=_int(price_tag.get_text() if price_tag else None),
            orc_nzd=self.orc_nzd if orc_included is False else (0 if orc_included else None),
            orc_included=orc_included,
            location=location,
            region=region,
            dealer=f"{self.name} {location.split(',')[0]}" if location else self.name,
            stock_number=details.get("stock code"),
            features=[f for f in features if f],
            description=description + ("\nInterior: " + details["interior"] if details.get("interior") else ""),
            sold_flag=sold_flag,
        )
