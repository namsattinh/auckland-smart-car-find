"""Dealer websites on the MotorCentral platform (AJ Motors, Infinity Cars, Pearce Brothers, NZ Cheap Cars, ...).

One parser for every dealer website built on MotorCentral's dealer template (owner suggestion 2026-12-06):
- list:  /vehicles?Page=N (server-rendered HTML, 20 cards per page) -> links /vehicle/{Year-Make-Model}/{id}
- page:  /vehicle/{Year-Make-Model}/{id} with a specification table (Engine "1998cc, Petrol", Body, Odometer,
  Ext Colour, Interior "Black, 7 Seats", Transmission), the price ("$12,980 plus $695 ORC"), "Stock# ...", a feature
  list, the dealer's description and the address of the yard that holds the car ("dealership-info").
- removed: HTTP 302 to /Vehicle-Not-Available/{id}.

Only the public HTML pages are read. robots.txt on these sites disallows /VehicleService (the site's internal search
API) and the admin paths: we never call them. Several dealers also have yards outside Auckland (AJ Motors, NZ Cheap
Cars, 0800 Best Deal): every car's own yard address decides the region, so cars elsewhere are rejected.

Permission basis (checked 2026-12-06, see PROVIDER_COVERAGE.md): robots.txt allows /vehicles and /vehicle/ (only
/VehicleService and admin paths are disallowed) and none of these websites publishes website terms of use (only
privacy, finance or promotion terms); no clause prohibiting automated access was found. <= 1 page / 3 s per site.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from acf.http import PoliteClient, UnsafeURLError
from acf.providers.andrewsimms import _fuel, _fuel_from_title, _int, _region
from acf.providers.base import ListingRef, PageOutcome, PageResult, ParsedListing, Provider

_CAR_PATH = re.compile(r"^/vehicle/((?:19|20)\d\d)-([A-Za-z0-9-]+)/(\d+)$")
_MAX_PAGES = 80
_PERMISSION = (
    "robots.txt allows /vehicles and /vehicle/ (only /VehicleService and admin paths disallowed, never called); "
    "no website terms of use published (checked 2026-12-06)"
)
# makes written without spaces in MotorCentral URLs
_MAKES = {"LandRover": "Land Rover", "AlfaRomeo": "Alfa Romeo", "AstonMartin": "Aston Martin", "MercedesBenz": "Mercedes-Benz"}


def _owners(v: str | None) -> int | None:
    """The "NZ Owners" detail: a plain number (0 for a recent import); "-" or anything else = not stated."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*", v or "")
    return int(m.group(1)) if m else None


@dataclass(frozen=True)
class Dealer:
    id: str
    name: str
    host: str
    note: str
    # fallback location for a dealer whose car pages do not say which yard holds the car; set only when every yard of
    # the dealer is in Auckland (the dealer's published yard addresses)
    yards: str = ""


DEALERS: tuple[Dealer, ...] = (
    Dealer(
        "ajmotors",
        "AJ Motors (Henderson, West City, Penrose, East Tamaki)",
        "www.ajmotors.co.nz",
        "Japanese imports, about 1,000 cars; yards in Auckland and elsewhere (non-Auckland cars rejected).",
    ),
    Dealer("infinitycars", "Infinity Cars (Wairau Valley)", "www.infinitycars.co.nz", "Japanese imports, about 120 cars."),
    Dealer(
        "pearcebrothers",
        "Pearce Brothers (Penrose, Manukau, Papatoetoe)",
        "www.pearcebrothers.co.nz",
        "4x4, commercial and late-model cars, about 300 cars.",
    ),
    Dealer(
        "nzcheapcars",
        "NZ Cheap Cars (Botany, Mt Roskill, Mt Wellington, North Shore)",
        "www.nzcheapcars.co.nz",
        "Japanese imports, about 400 cars; yards in Auckland and elsewhere (non-Auckland cars rejected).",
    ),
    Dealer(
        "bestdeal0800",
        "0800 Best Deal Cars",
        "www.0800bestdeal.co.nz",
        "Used cars, about 270; Auckland and Christchurch yards (Christchurch cars rejected).",
    ),
    Dealer("autozone", "Auto Zone (Sandringham)", "www.autozone.co.nz", "Japanese imports and family cars, about 140."),
    Dealer("thegarage", "The Garage Motor Group", "www.thegarage.co.nz", "Used cars, about 200."),
    Dealer("carsconnect", "Cars Connect", "www.carsconnect.co.nz", "Performance and European cars, about 40."),
    Dealer(
        "alexandermotors",
        "Alexander Motors (Takanini)",
        "www.alexandermotors.co.nz",
        "Used cars (no stock listed on 2026-12-06).",
    ),
    Dealer("luxxio", "Luxxio Vehicles (Wairau Valley)", "www.luxxiovehicles.co.nz", "Mid-range and premium cars, about 170."),
    Dealer(
        "gvi",
        "GVI Genuine Vehicle Imports (Penrose)",
        "www.gvi.kiwi",
        "Japanese imports incl. many hybrids and EVs, about 230 cars from 2016 (owner request 2026-12-10).",
    ),
    # owner request 2026-12-11 ("find every Auckland dealer that can be a source"): same template, robots.txt allows
    # /vehicles and /vehicle/, no terms of use prohibiting automated access (Industry Motors' PDF terms read)
    Dealer(
        "industrymotors",
        "Industry Motor Group (Penrose, Takanini)",
        "www.industrymotors.co.nz",
        "Used cars, about 160 from 2016; also a Hamilton yard (non-Auckland cars rejected).",
    ),
    Dealer("shoreprestige", "Shore Prestige (Wairau Valley)", "www.shoreprestige.co.nz", "European and prestige cars, about 60."),
    Dealer("planetcars", "Planet Cars (Onehunga)", "www.planetcars.co.nz", "Used cars, about 50 from 2016."),
    Dealer("sharpcars", "Sharp Cars (Papatoetoe)", "www.sharpcars.co.nz", "Small yard, mostly older cars."),
    Dealer("acmecars", "Acme Cars (Newmarket)", "www.acmecars.co.nz", "Prestige cars, about 15 from 2016."),
    Dealer(
        "djauto",
        "DJ Auto (Penrose)",
        "www.djauto.co.nz",
        "Japanese imports incl. hybrids, about 110 from 2016; also a Christchurch yard (non-Auckland cars rejected).",
    ),
    Dealer("trustmotors", "Trust Motors (Manukau)", "www.trustmotors.co.nz", "Used cars, about 170 from 2016."),
    Dealer(
        "mrmotors",
        "Mr Motors (Mt Wellington, Milford)",
        "www.mrmotors.co.nz",
        "Japanese imports incl. many hybrids, about 95 from 2016.",
    ),
    Dealer("lincolnroadcars", "Lincoln Road Cars (Henderson)", "www.lincolnroadcars.co.nz", "Small family yard."),
    Dealer("acev", "ACEV (Takapuna)", "www.acev.co.nz", "Used cars, about 49 from 2016."),
    Dealer(
        "aucklandpetrolheads", "Auckland Petrolheads (Auckland)", "www.aucklandpetrolheads.co.nz", "Used cars, about 8 from 2016."
    ),
    Dealer("auracars", "Aura Cars (Manukau)", "www.auracars.co.nz", "Used cars, about 14 from 2016."),
    Dealer("auto4u", "Auto4U Direct Import (Auckland)", "www.auto4u.co.nz", "Used cars, about 41 from 2016."),
    Dealer("autocentral", "Auto Central Cars (Penrose)", "www.autocentral.co.nz", "Used cars, about 97 from 2016."),
    Dealer("autocorner", "Auto Corner (New Lynn)", "www.autocorner.co.nz", "Used cars, about 52 from 2016."),
    Dealer("autoglobe", "Auto Globe (St Johns)", "www.autoglobe.kiwi", "Used cars, about 41 from 2016."),
    Dealer(
        "autolegend",
        "Auto Legend (Wairau Valley, Albany)",
        "www.autolegend.co.nz",
        "Used cars, about 88 from 2016.",
        yards="141 Wairau Road, Wairau Valley, Auckland (or the Albany yard, Auckland)",
    ),
    Dealer("autosave", "Autosave (Papatoetoe)", "www.autosave.co.nz", "Used cars, about 20 from 2016."),
    Dealer("autostation", "Autostation (Wairau Valley)", "www.autostation.co.nz", "Used cars, about 52 from 2016."),
    Dealer("carplanet", "Car Planet (Papatoetoe)", "www.carplanet.co.nz", "Used cars, about 7 from 2016."),
    Dealer("carpoint", "Car Point (Mangere)", "www.carpoint.kiwi", "Used cars, about 340 from 2016."),
    Dealer("championmotors", "Champion Motors (Ōtāhuhu)", "www.championmotors.co.nz", "Used cars, about 20 from 2016."),
    Dealer("cmknz", "CMK (Auckland)", "www.cmknz.co.nz", "Used cars, about 31 from 2016."),
    Dealer(
        "countiescommercial",
        "Counties Commercial Centre (Pukekohe)",
        "www.countiescommercial.co.nz",
        "Used cars, about 22 from 2016.",
    ),
    Dealer("croydons", "Croydons Wholesalers (Henderson)", "www.croydons.co.nz", "Used cars, about 16 from 2016."),
    Dealer("devcars", "Devonport Car Company (Belmont)", "www.devcars.co.nz", "Used cars, about 41 from 2016."),
    Dealer("dreamlinemotors", "Dreamline Motor Company (Takanini)", "www.dreamlinemotors.nz", "Used cars, about 19 from 2016."),
    Dealer(
        "driveandsavecars", "Drive N Save Cars (Wairau Valley)", "www.driveandsavecars.co.nz", "Used cars, about 81 from 2016."
    ),
    Dealer("dtrmotors", "DTR Motors (New Lynn)", "www.dtrmotors.co.nz", "Used cars, about 103 from 2016."),
    Dealer("frontlinecars", "Frontline Cars (Penrose)", "www.frontlinecars.co.nz", "Used cars, about 17 from 2016."),
    Dealer("fusioncars", "Fusion Cars (Auckland)", "www.fusioncars.co.nz", "Used cars, about 7 from 2016."),
    Dealer("futuremotors", "Future Motors (Avondale)", "www.futuremotors.co.nz", "Used cars, about 18 from 2016."),
    Dealer("highbeamcars", "High Beam Cars (Otahuhu)", "www.highbeamcars.co.nz", "Used cars, about 26 from 2016."),
    Dealer("ichinenautos", "Ichinen Autos (Greenlane)", "www.ichinenautos.co.nz", "Used cars, about 77 from 2016."),
    Dealer("justqualitycars", "Just Quality Cars (Auckland)", "www.justqualitycars.co.nz", "Used cars, about 58 from 2016."),
    Dealer("mhm", "Macdonald Halligan Motors (Ellerslie)", "www.mhm.co.nz", "Used cars, about 30 from 2016."),
    Dealer("merlionmotors", "Merlion Motor Group (Penrose)", "www.merlionmotors.co.nz", "Used cars, about 32 from 2016."),
    Dealer("millcars", "Millar Car Centre (Henderson)", "www.millcars.co.nz", "Used cars, about 28 from 2016."),
    Dealer("number1motors", "Number 1 Motors (Manukau)", "www.number1motors.co.nz", "Used cars, about 8 from 2016."),
    Dealer("oceaniccars", "Oceanic Cars (Manukau)", "www.oceaniccars.co.nz", "Used cars, about 36 from 2016."),
    Dealer("oracleautos", "Oracle Autos (Penrose)", "www.oracleautos.co.nz", "Used cars, about 221 from 2016."),
    Dealer("paragonmotors", "Paragon Motors (Penrose)", "www.paragonmotors.co.nz", "Used cars, about 16 from 2016."),
    Dealer("philgoodmotors", "Phil Good Motors (Otahuhu)", "www.philgoodmotors.co.nz", "Used cars, about 10 from 2016."),
    Dealer("precisionautos", "Precision Autos (Henderson)", "www.precisionautos.co.nz", "Used cars, about 99 from 2016."),
    Dealer("sitharicars", "Sithari Cars (Henderson)", "www.sitharicars.co.nz", "Used cars, about 104 from 2016."),
    Dealer("supercheaprides", "Supercheap Rides (East Tamaki)", "www.supercheaprides.co.nz", "Used cars, about 8 from 2016."),
    Dealer("carwarehouse", "The Car Warehouse (Henderson)", "www.carwarehouse.co.nz", "Used cars, about 11 from 2016."),
    Dealer(
        "takapunamotorgroup", "Takapuna Motor Group (Takapuna)", "www.takapunamotorgroup.co.nz", "Used cars, about 42 from 2016."
    ),
    Dealer("uniquecarsltd", "Unique Cars (NZ) Ltd (Manurewa)", "www.uniquecarsltd.co.nz", "Used cars, about 40 from 2016."),
    Dealer("vdomotors", "V Do Motors (Onehunga)", "www.vdomotors.co.nz", "Used cars, about 45 from 2016."),
    Dealer("visionautos", "Vision Auto Sales (Penrose)", "www.visionautos.co.nz", "Used cars, about 160 from 2016."),
    Dealer("wilkinsontrading", "Wilkinson Trading (Panmure)", "www.wilkinsontrading.co.nz", "Used cars, about 54 from 2016."),
    Dealer(
        "janjapan",
        "Jan Japan / NJ Japan Motors (Wairau Valley, East Tamaki, Henderson)",
        "www.janjapan.co.nz",
        "Japanese imports incl. many hybrids, about 230 from 2016.",
    ),
    Dealer("grandemotors", "Grande Motors (East Tamaki)", "www.grandemotors.co.nz", "Used cars, about 200 from 2016."),
    Dealer("brocars", "Bro Cars (Papatoetoe)", "www.brocars.co.nz", "Used cars, about 50 from 2016."),
    Dealer("a2zcars", "A2Z Cars (Onehunga)", "www.a2zcars.co.nz", "Used cars, about 23 from 2016."),
    Dealer(
        "wheelsonline", "Wheels Online (Henderson)", "www.wheelsonline.co.nz", "Japanese imports, about 60 from 2016 (some POA)."
    ),
)
DEALER_IDS = frozenset(d.id for d in DEALERS)
_FUEL_WORD = re.compile(r"(?i)petrol|diesel|hybrid|petrol hybrid|plug-in hybrid|electric")


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


class MotorCentralDealer(Provider):
    market = "unknown"  # mostly Japanese imports, but not stated consistently
    integration = "public pages (server-rendered /vehicles list + /vehicle/ pages, MotorCentral template), robots.txt-permitted"
    permission_basis = _PERMISSION

    def __init__(self, dealer: Dealer, min_year: int = 2016):
        self.dealer = dealer
        self.id = dealer.id
        self.name = dealer.name
        self.host = dealer.host
        self.base_url = f"https://{dealer.host}"
        self.allowed_hosts = frozenset({dealer.host})
        self.coverage_note = f"{dealer.name}: {dealer.note}"
        self.min_year = min_year

    def discover(self, client: PoliteClient) -> list[ListingRef]:
        refs: dict[str, ListingRef] = {}
        for page in range(1, _MAX_PAGES + 1):
            url = f"{self.base_url}/vehicles" + (f"?Page={page}" if page > 1 else "")
            r = client.get(url)
            if r.network_error or r.status != 200:
                if page == 1:
                    raise RuntimeError(f"vehicle list unavailable (status={r.status}, error={r.error})")
                break
            new = 0
            for href in re.findall(r'href="(/vehicle/[^"?#]+)', r.text):
                m = _CAR_PATH.match(href)
                if not m or m.group(3) in refs:
                    continue
                new += 1
                if int(m.group(1)) < self.min_year:
                    refs[m.group(3)] = None  # type: ignore[assignment]  # seen, too old (year re-checked on the page otherwise)
                    continue
                refs[m.group(3)] = ListingRef(m.group(3), f"{self.base_url}{href}", hint_title=href, hint_year=int(m.group(1)))
            if new == 0:
                break  # past the last page (MotorCentral repeats the last page)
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
        path = urlsplit(final_url).path
        if "vehicle-not-available" in path.lower():
            return PageResult(PageOutcome.EXPIRED, "redirected to 'Vehicle not available' (listing removed)", status, final_url)
        m = _CAR_PATH.match(path)
        if not m or m.group(3) != ref.source_listing_id:
            if redirects:
                return PageResult(PageOutcome.EXPIRED, f"redirected away from the listing ({path})", status, final_url)
            return PageResult(PageOutcome.VERIFICATION_FAILED, "URL does not identify the expected vehicle", status, final_url)
        if "stock-no" not in text and "columns title ellipsis" not in text and "vehicle-detail" not in text:
            return PageResult(PageOutcome.EXPIRED, "no vehicle data on page (soft 404)", status, final_url)
        listing = self.parse(text, ref, m)
        if listing.sold_flag:
            return PageResult(PageOutcome.SOLD, "page marks the vehicle as sold", status, final_url, listing)
        missing = [k for k in ("year", "price_nzd", "odometer_km", "fuel", "location") if getattr(listing, k) in (None, "")]
        if missing:
            return PageResult(
                PageOutcome.VERIFICATION_FAILED, f"missing vehicle details: {', '.join(missing)}", status, final_url, listing
            )
        return PageResult(PageOutcome.ACTIVE, "listing page live and consistent", status, final_url, listing)

    def parse(self, text: str, ref: ListingRef, m: re.Match) -> ParsedListing:
        rows: dict[str, str] = {}
        for k, v in re.findall(
            r'columns title ellipsis">([^<]+)</div>\s*<div class="small-[78] columns[^"]*"[^>]*>(.*?)</div>', text, re.S
        ):
            rows.setdefault(_text(k).lower(), _text(v))
        # newer MotorCentral template (e.g. Auto Zone): <li class="vehicle-detail"><div class="title">..</div><div class="value">..
        for k, v in re.findall(r'<div class="title">([^<]+)</div>\s*<div class="value">(.*?)</div>', text, re.S):
            rows.setdefault(_text(k).lower(), _text(v))
        for alias, key in (("body style", "body"), ("exterior", "ext colour"), ("seating", "interior")):
            if alias in rows and key not in rows:
                rows[key] = rows[alias]
        rows = {k: ("" if v == "-" else v) for k, v in rows.items()}
        og = re.search(r'<meta property="og:title" content="([^"]+)"', text)
        title = html.unescape(og.group(1)).split(" | ")[0].strip() if og else ref.hint_title
        slug = m.group(2).split("-")
        make = _MAKES.get(slug[0], slug[0]) if slug else None
        model = " ".join(slug[1:]) or None
        variant = None
        make_re = r"[\s-]*".join(re.escape(w) for w in re.split(r"[\s-]+", make or ""))  # "Land Rover" or "LandRover"
        tm = re.match(rf"^\s*\d{{4}}\s+{make_re}\s+(.*)$", title or "", re.I)
        if tm and model:
            # the URL writes the model without spaces ("RANGEROVERSPORT"): take the title words that spell it
            words, acc = tm.group(1).split(), ""
            for i, w in enumerate(words):
                acc += w
                if acc.replace("-", "").lower() == model.replace(" ", "").replace("-", "").lower():
                    model, variant = " ".join(words[: i + 1]), " ".join(words[i + 1 :]) or None
                    break
        engine = rows.get("engine", "")
        cc = re.search(r"(\d{3,5})\s*cc", engine, re.I)
        fuel_txt = rows.get("fuel type") or (engine.split(",", 1)[1] if "," in engine else engine)
        amount_rx = r'class="amount">\s*([^<]*)(?:</span>)?(?:<span class="on-road-costs">([^<]*))?'
        price_m = re.search(amount_rx, text)
        # a sale shows "was $X" (class retail) then, right after it, "now $Y" (class special): Y is the advertised price
        if price_m and re.match(r'\s*</span>\s*<span class="special">', text[price_m.end() : price_m.end() + 80]):
            price_m = re.compile(amount_rx).search(text, price_m.end()) or price_m
        price = _int(price_m.group(1)) if price_m and re.search(r"\d", price_m.group(1)) else None
        orc_txt = (price_m.group(2) or "") if price_m else ""
        if re.search(r"drive\s*away|incl", orc_txt + (price_m.group(1) if price_m else ""), re.I):
            orc_included, orc = True, 0
        elif re.search(r"ORC|on\s*road", orc_txt, re.I):
            orc_included, orc = False, _int(orc_txt)
        else:
            orc_included, orc = None, None
        seats = re.search(r"\b(\d{1,2})\s*seats?\b", rows.get("interior", ""), re.I)
        body = rows.get("body") or None
        if body and seats:
            body = f"{body}, {seats.group(1)} seats"
        yard = re.search(r'class="dealership-info">\s*(.*?)<', text, re.S)
        location = _text(yard.group(1)) if yard and "," in yard.group(1) else None
        if location is None:  # newer template: "Come and see our ... at our yard located at 825 Sandringham Road, Auckland."
            ym = re.search(r'<meta property="og:description" content="[^"]*?yard located at ([^"]+?)\.\s', text)
            location = html.unescape(ym.group(1)).strip() if ym else None
        if location is None:  # branch block of the yard holding this car: <div class="branch-address ..."><a>addr</a>
            bm = re.search(r'class="branch-address[^"]*">.*?<a [^>]*>([^<]+)</a>', text, re.S)
            location = _text(bm.group(1)) if bm and "," in bm.group(1) else None
        if location is None:  # older template: the dealer's description ends "Address: 487 Great South Road Penrose, Auckland"
            am = re.search(r"Address:\s*(\d[^<\n]{5,80}?,\s*[A-Z][A-Za-z ]{2,30}?)\s*(?:<|\n)", text)
            location = html.unescape(am.group(1)).strip() if am else None
        location = location or self.dealer.yards or None
        features = [_text(x) for x in re.findall(r'<li class="check-heavy[^"]*">(.*?)</li>', text, re.S)]
        desc = re.search(r'<div class="describe">(.*?)</div>', text, re.S)
        stock = re.search(r"Stock#\s*([^<\s]+)", text)
        vin = rows.get("vin") or None
        plate = rows.get("plate no.") or rows.get("plate") or None
        # the energy label ("Motive Power: Petrol"); feature lists say "Electric Mirrors", so only a bare fuel word counts
        motive = re.search(r"Motive Power:\s*((?:Plug-?in )?[A-Za-z]+(?: hybrid)?)\b", _text(text), re.I)
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", text, re.S)
        return ParsedListing(
            source_listing_id=ref.source_listing_id,
            url=f"{self.base_url}{urlsplit(ref.url).path}",
            title=title,
            make=make,
            model=model,
            variant=variant,
            year=int(m.group(1)),
            odometer_km=_int(rows.get("odometer")),
            fuel=_fuel(fuel_txt)
            or _fuel(motive.group(1) if motive else None)
            or _fuel_from_title(title)
            or _fuel(" ".join(f for f in features if _FUEL_WORD.fullmatch(f.strip()))),
            body=body,
            transmission=rows.get("transmission") or None,
            colour=rows.get("ext colour") or None,
            engine_cc=int(cc.group(1)) if cc else None,
            nz_owners=_owners(rows.get("nz owners")),
            price_nzd=price,
            orc_nzd=orc,
            orc_included=orc_included,
            location=location,
            region=_region(location),
            dealer=self.dealer.name,
            vin=vin,
            registration=plate,
            stock_number=stock.group(1) if stock else rows.get("stock no") or ref.source_listing_id,
            features=features,
            description=_text(desc.group(1).replace("<br />", "\n"))[:6000] if desc else "",
            sold_flag=bool(re.search(r"\bSOLD\b", _text(h1.group(1)) if h1 else "")) or _sold_marked(text),
        )


# Owner report 2026-12-09: The Garage (newer template) shows a sold car with a "sold" badge, "SOLD" in place of the
# price and "This vehicle sold at" — the title is unchanged. Only the main vehicle's markers count: the "similar
# vehicles" strip at the bottom also says SOLD for other cars (plain <span class="price">, not price-container-content).
_SOLD_MARKERS = (
    re.compile(r'class="vehicle-badges">\s*<img[^>]*class="sold"', re.I),
    re.compile(r'price-container-content">\s*<span class="retail no-price">\s*<span class="amount">\s*SOLD\s*<', re.I),
    re.compile(r">\s*This vehicle sold at\s*<", re.I),
)


def _sold_marked(text: str) -> bool:
    return any(p.search(text) for p in _SOLD_MARKERS)


def build(wanted: set[str], min_year: int) -> list[MotorCentralDealer]:
    return [MotorCentralDealer(d, min_year=min_year) for d in DEALERS if d.id in wanted]
