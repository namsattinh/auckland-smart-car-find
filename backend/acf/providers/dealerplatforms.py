"""Two small dealer-website platforms used by several Auckland yards (owner request 2026-12-11: more sources).

- ``autostock``  ("Developed by Autostock Digital"): list ``/vehicles.xhtml?page=N``, car pages
  ``/vehicle/{Year}-{Make}-{Model}-{id}`` with a details table (Engine "1197 cc, Petrol", Body, Odometer, Ext Colour,
  Transmission), the price in the title block, "Feature Highlights", "Comments" and the yard in the map link
  ("View this vehicle at").
- ``vdetail``  (PHP template): list ``/vehicles.php?&pageNum=N`` (0 = first page), car pages
  ``/vehicle-detail.php?VehicleID={id}`` (two page templates) with a facts list (Make, Model, Year, Body, Fuel, Engine, Transmission, Color,
  Mileage, Seats, Status, Stock No), the price ("$ 26,995 +ORC") and an Overview text. Single-yard dealers: the yard
  address is configured per site (from the dealer's contact page).

Both platforms answer a removed car with an empty page (HTTP 200, no title): read as expired. Permission basis is
recorded per site (robots.txt read, including any Crawl-delay, which PoliteClient honours; no website terms of use
published). <= 1 page / 3 s per site.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from acf.http import PoliteClient, UnsafeURLError
from acf.providers.andrewsimms import _fuel, _fuel_from_title, _int, _region
from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing, Provider

_MAX_PAGES = 60
_TWO_WORD_MAKES = ("Land Rover", "Mercedes Benz", "Alfa Romeo", "Aston Martin", "Great Wall", "Rolls Royce")
_UPPER_MAKES = {"bmw": "BMW", "mg": "MG", "byd": "BYD", "gwm": "GWM", "ldv": "LDV", "mini": "MINI"}


@dataclass(frozen=True)
class Site:
    id: str
    name: str
    host: str
    platform: str  # "autostock" | "vdetail"
    permission: str
    note: str
    location: str | None = None  # fixed yard address (vdetail: the page names no yard)


_PERM_AS = "robots.txt allows everything ('Disallow:' empty); no website terms of use published; checked 2026-12-11"
_PERM_VD20 = "robots.txt: 'User-agent: *' with Crawl-delay 20 only (honoured); no website terms of use; checked 2026-12-11"
_PERM_VD0 = "no robots.txt restrictions; checked 2026-12-11"
SITES: tuple[Site, ...] = (
    Site("gmcars", "GM Car Wholesalers (Otahuhu)", "gmcars.co.nz", "autostock", _PERM_AS, "Used cars."),
    Site("bestcars4u", "Best Cars 4 U (New Lynn)", "bestcars4u.co.nz", "autostock", _PERM_AS, "Used cars."),
    Site("motormates", "Motor Mates (Takanini)", "www.motormates.co.nz", "autostock", _PERM_AS, "Used cars."),
    Site("esteemcars", "Esteem Cars (New Lynn, Takanini)", "esteemcars.co.nz", "autostock", _PERM_AS, "Used cars, two yards."),
    Site("13autos", "13 Autos (New Lynn)", "13autos.co.nz", "autostock", _PERM_AS, "Used cars; Hamilton yard cars rejected."),
    Site("utedirect", "Ute Direct (Papatoetoe)", "www.utedirect.co.nz", "autostock", _PERM_AS, "Utes and SUVs."),
    # vdetail: single-yard dealers, address from the dealer's own contact page
    Site(
        "osakacarz",
        "Osaka Carz (Takanini)",
        "osakacarz.co.nz",
        "vdetail",
        _PERM_VD20,
        "Japanese imports.",
        "3 Manuroa Road, Takanini, Auckland 2112",
    ),
    Site(
        "gcmotors",
        "G Class Motors (Otahuhu)",
        "www.gcmotors.co.nz",
        "vdetail",
        _PERM_VD20,
        "Used cars.",
        "70 Great South Road, Otahuhu, Auckland 1062",
    ),
    Site(
        "automaxcars",
        "Automax Cars (Takanini)",
        "automaxcars.co.nz",
        "vdetail",
        _PERM_VD20,
        "Used cars.",
        "10 Great South Road, Takanini, Auckland 2112",
    ),
    Site(
        "nzautohub",
        "NZ Auto Hub (Manurewa)",
        "nzautohub.co.nz",
        "vdetail",
        _PERM_VD0 + "; terms page read, nothing on automated access",
        "Used cars.",
        "292 Great South Road, Manurewa, Auckland 2102",
    ),
    Site(
        "silverfernautos",
        "Silver Fern Autos (Manurewa)",
        "www.silverfernautos.co.nz",
        "vdetail",
        _PERM_VD0,
        "Used cars.",
        "321 Great South Road, Manurewa, Auckland 2102",
    ),
)
SITE_IDS = frozenset(s.id for s in SITES)

_AS_PATH = re.compile(r"^/?vehicle/((?:19|20)\d\d)-([A-Za-z0-9-]+?)-(\d+)$")


def _text(fragment: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def _make_model(words: list[str]) -> tuple[str | None, str | None]:
    """["Toyota", "C-hr", ...] or ["Land", "Rover", "Discovery"] -> (make, model)."""
    if not words:
        return None, None
    two = " ".join(words[:2])
    for m in _TWO_WORD_MAKES:
        if two.lower() == m.lower():
            make = "Mercedes-Benz" if m == "Mercedes Benz" else m
            return make, (words[2] if len(words) > 2 else None)
    make = _UPPER_MAKES.get(words[0].lower(), words[0] if not words[0].islower() else words[0].title())
    return make, (words[1] if len(words) > 1 else None)


class PlatformDealer(Provider):
    market = "unknown"

    def __init__(self, site: Site, min_year: int = 2016):
        self.site = site
        self.id = site.id
        self.name = site.name
        self.host = site.host
        self.base_url = f"https://{site.host}"
        bare = site.host.removeprefix("www.")
        self.allowed_hosts = frozenset({bare, f"www.{bare}"})
        self.permission_basis = site.permission
        self.coverage_note = f"{site.name}: {site.note}"
        self.integration = f"public pages ({site.platform} dealer website: stock list + car pages), robots.txt-permitted"
        self.min_year = min_year

    # ---- discovery -------------------------------------------------------------------------------------------
    def _list_url(self, page: int) -> str:
        if self.site.platform == "autostock":
            return f"{self.base_url}/vehicles.xhtml" + (f"?page={page}" if page > 1 else "")
        return f"{self.base_url}/vehicles.php" + (f"?&pageNum={page - 1}" if page > 1 else "")

    def _refs_on(self, text: str) -> list[tuple[str, str, int | None]]:
        out = []
        if self.site.platform == "autostock":
            for href in re.findall(r'href="([^"#]+)"', text):
                path = urlsplit(href).path if href.startswith("http") else href.split("?")[0]
                if href.startswith("http") and (urlsplit(href).hostname or "") not in self.allowed_hosts:
                    continue
                m = _AS_PATH.match(path)
                if m:
                    out.append((m.group(3), f"{self.base_url}/vehicle/{m.group(1)}-{m.group(2)}-{m.group(3)}", int(m.group(1))))
        else:
            for vid in re.findall(r'href="(?:[^"]*/)?vehicle-detail\.php\?VehicleID=(\d+)"', text):
                out.append((vid, f"{self.base_url}/vehicle-detail.php?VehicleID={vid}", None))
        return out

    def discover(self, client: PoliteClient) -> list[ListingRef]:
        refs: dict[str, ListingRef | None] = {}
        for page in range(1, _MAX_PAGES + 1):
            r = client.get(self._list_url(page))
            if r.network_error or r.status != 200:
                if page == 1:
                    raise RuntimeError(f"vehicle list unavailable (status={r.status}, error={r.error})")
                break
            new = 0
            for cid, url, year in self._refs_on(r.text):
                if cid in refs:
                    continue
                new += 1
                refs[cid] = None if (year is not None and year < self.min_year) else ListingRef(cid, url, hint_year=year)
            if new == 0:
                if page == 1:  # a cut-off or changed page must not look like "the dealer sold everything"
                    raise RuntimeError("vehicle list page 1 has no car links")
                break
        return [r for r in refs.values() if r is not None]

    # ---- one car ---------------------------------------------------------------------------------------------
    def fetch(self, client: PoliteClient, ref: ListingRef) -> PageResult:
        try:
            r = client.get(ref.url)
        except UnsafeURLError as e:
            return PageResult(PageOutcome.VERIFICATION_FAILED, f"redirected off-site: {e}", None, ref.url)
        return self.classify(ref, r.status, r.final_url, r.text, r.redirects, r.error)

    def _same_car(self, final_url: str, ref: ListingRef) -> bool:
        u = urlsplit(final_url)
        if self.site.platform == "autostock":
            m = _AS_PATH.match(u.path)
            return bool(m and m.group(3) == ref.source_listing_id)
        return u.path.endswith("vehicle-detail.php") and parse_qs(u.query).get("VehicleID") == [ref.source_listing_id]

    def classify(self, ref, status, final_url, text, redirects, error) -> PageResult:
        if error:
            return PageResult(PageOutcome.TEMPORARILY_UNAVAILABLE, f"network error: {error}", status, final_url)
        if status in (404, 410):
            return PageResult(PageOutcome.EXPIRED, f"HTTP {status}", status, final_url)
        if status == 429 or (status is not None and status >= 500):
            return PageResult(PageOutcome.TEMPORARILY_UNAVAILABLE, f"HTTP {status}", status, final_url)
        if status != 200:
            return PageResult(PageOutcome.VERIFICATION_FAILED, f"unexpected HTTP {status}", status, final_url)
        if not self._same_car(final_url, ref):
            if redirects:
                return PageResult(PageOutcome.EXPIRED, "redirected away from the listing", status, final_url)
            return PageResult(PageOutcome.VERIFICATION_FAILED, "URL does not identify the expected vehicle", status, final_url)
        listing = self.parse_autostock(text, ref) if self.site.platform == "autostock" else self.parse_vdetail(text, ref)
        if listing is None:
            return PageResult(PageOutcome.EXPIRED, "empty vehicle page (removed listing)", status, final_url)
        if listing.sold_flag:
            return PageResult(PageOutcome.SOLD, "page marks the vehicle as sold", status, final_url, listing)
        missing = [k for k in ("year", "price_nzd", "odometer_km", "fuel", "location") if getattr(listing, k) in (None, "")]
        if missing:
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, f"missing vehicle details: {', '.join(missing)}", status, final_url, listing
            )
        return PageResult(PageOutcome.ACTIVE, "listing page live and consistent", status, final_url, listing)

    def _listing(self, ref: ListingRef, title: str, year: int | None, **kw) -> ParsedListing:
        words = re.sub(r"^\s*(?:19|20)\d\d\s+", "", title).split()
        make, model = kw.pop("make", None), kw.pop("model", None)
        if not make:
            make, model = _make_model(words)
        variant = title
        for w in (str(year or ""), make or "", model or ""):
            variant = re.sub(rf"(?i)^\s*{re.escape(w)}\b", "", variant).strip() if w else variant
        location = kw.pop("location", None) or self.site.location
        return ParsedListing(
            source_listing_id=ref.source_listing_id,
            url=ref.url,
            title=title,
            make=make,
            model=model,
            variant=variant or None,
            year=year,
            location=location,
            region=_region(location),
            dealer=self.site.name,
            **kw,
        )

    def parse_autostock(self, text: str, ref: ListingRef) -> ParsedListing | None:
        tm = re.search(r'<h2 class="title_prodetail">([^<]*)</h2>', text)
        title = _text(tm.group(1)) if tm else ""
        ym = re.match(r"((?:19|20)\d\d)\b", title)
        if not ym:
            return None
        rows: dict[str, str] = {}
        for k, v in re.findall(r"<tr>\s*<td>([^<]{2,30})</td>\s*<td>(.*?)</td>\s*</tr>", text, re.S):
            rows.setdefault(_text(k).lower(), _text(v))
        engine = rows.get("engine", "")
        cc = re.search(r"(\d{3,5})\s*cc", engine, re.I)
        fuel_txt = engine.split(",", 1)[1] if "," in engine else ""
        pm = re.search(r'class="proddetails_ppri[^"]*">(.*?)</div>\s*</div>', text, re.S)
        price_txt = _text(pm.group(1)) if pm else ""
        prices = re.findall(r"\$\s?([\d,]{3,})", price_txt)
        price = _int(prices[-1]) if prices else None  # a sale shows the old price first and the current price last
        features = [_text(x) for x in re.findall(r'<i class="fa fa-check"></i><span[^>]*>([^<]+)</span>', text)]
        cm = re.search(r'<h4 class="title_prodetail">Comments</h4>\s*<div class="repeat_ddi">(.*?)</div>', text, re.S)
        lm = re.search(r'maps\.google\.com/maps\?q=([^&"]+)', text)
        sold = (
            re.search(r"\bSOLD\b", title) is not None
            or re.search(r'class="[^"]*sold[^"]*"', text[: text.find("Feature Highlights")]) is not None
        )
        orc_plus = re.search(r"\+\s?ORC\b", price_txt, re.I) is not None
        return self._listing(
            ref,
            title,
            int(ym.group(1)),
            odometer_km=_int(rows.get("odometer")),
            fuel=_fuel(fuel_txt) or _fuel_from_title(title),
            body=rows.get("body") or None,
            transmission=rows.get("transmission") or None,
            colour=rows.get("ext colour") or None,
            engine_cc=int(cc.group(1)) if cc else None,
            price_nzd=price,
            orc_nzd=None,
            orc_included=False if orc_plus else None,
            location=html.unescape(lm.group(1)).strip() if lm else None,
            features=features,
            description=(_text(cm.group(1)) if cm else "")[:6000],
            stock_number=(re.search(r"Stock #\s*(\w+)", _text(text)) or [None, None])[1],
            sold_flag=sold,
        )

    def parse_vdetail(self, text: str, ref: ListingRef) -> ParsedListing | None:
        tm = (
            re.search(r'<h3 class="product-name color1-f">([^<]*)</h3>', text)
            or re.search(r'<div class="section-title"[^>]*>\s*<h2>([^<]*)</h2>', text)
            or re.search(r'<h2><i class="fa fa-car"></i>([^<]*)</h2>', text)
            or re.search(r'id="VehicleDetail" value="([^"]*)"', text)  # the enquiry form names the car
        )  # the template variants differ only in where the full title sits
        title = _text(tm.group(1)) if tm else ""
        facts = {_text(k).lower(): _text(v) for k, v in re.findall(r"<li>\s*<span>([^<]{2,20})</span>(.*?)</li>", text, re.S)}
        year = _int(facts.get("year")) or (_int(m.group(1)) if (m := re.match(r"((?:19|20)\d\d)\b", title)) else None)
        if not title or not year:
            return None
        pm = re.search(
            r'<span class="new-price">((?:<strong>)?[^<]*)(?:</strong>)?</span>\s*(?:<i[^>]*>([^<]*)</i>|<span>([^<]*)</span>)?',
            text,
        ) or re.search(r'<span class="current-price">([^<]*)</span>\s*(?:<br>\s*<span[^>]*>([^<]*))?', text)
        price = _int(pm.group(1)) if pm and re.search(r"\d", pm.group(1)) else None
        orc_txt = " ".join(g for g in pm.groups()[1:] if g) if pm else ""
        orc_amt = re.search(r"plus \$\s?([\d,]+) ORC", orc_txt, re.I)  # "plus $450 ORC" / "plus ORC"
        cc = re.search(r"(\d{3,5})\s*cc", facts.get("engine", ""), re.I)
        seats = re.search(r"(\d{1,2})", facts.get("seats", ""))
        body = ", ".join(x for x in (facts.get("body"), f"{seats.group(1)} seats" if seats else None) if x) or None
        om = re.search(r'<i class="fa fa-bullseye"></i>Overview</h3>.*?<p class="color1-9">(.*?)</div>', text, re.S)
        status = facts.get("status", "").lower()
        return self._listing(
            ref,
            title,
            year,
            make=facts.get("make") or None,
            model=facts.get("model") or None,
            odometer_km=_int(facts.get("mileage")),
            fuel=_fuel(facts.get("fuel")) or _fuel_from_title(title),
            body=body,
            transmission=facts.get("transmission") or None,
            colour=facts.get("color") or None,
            engine_cc=int(cc.group(1)) if cc else None,
            price_nzd=price,
            orc_nzd=_int(orc_amt.group(1)) if orc_amt else None,
            orc_included=False
            if re.search(r"\+\s?ORC|plus (?:\$\s?[\d,]+ )?ORC|excludes on road costs", orc_txt, re.I)
            else None,
            description=(_text(om.group(1)) if om else "")[:6000],
            stock_number=facts.get("stock no") or ref.source_listing_id,
            sold_flag="sold" in status,
        )


def build(wanted: set[str], min_year: int) -> list[PlatformDealer]:
    return [PlatformDealer(s, min_year=min_year) for s in SITES if s.id in wanted]
