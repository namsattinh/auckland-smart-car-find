"""MotorCentral dealer websites (AJ Motors, Auto Zone, ...) against SYNTHETIC pages shaped like the real templates."""

import httpx

from acf.config import Settings
from acf.pipeline import make_client
from acf.providers import motorcentral
from acf.providers.base import ListingRef, PageOutcome
from acf.providers.motorcentral import DEALERS, MotorCentralDealer
from acf.providers.registry import build_providers

AJ = next(d for d in DEALERS if d.id == "ajmotors")
AZ = next(d for d in DEALERS if d.id == "autozone")
NZ = next(d for d in DEALERS if d.id == "nzcheapcars")


def row(k, v):
    return f'<div class="small-5 columns title ellipsis">{k}</div>\n<div class="small-7 columns value">{v}</div>'


def classic(
    price='$18,980 <span class="on-road-costs">plus $695 ORC</span>',
    yard="100 Synthetic Road, Penrose, Auckland",
    h1="2019 Toyota C-HR G HYBRID",
    owners="2",
):
    rows = "".join(
        row(k, v)
        for k, v in (
            ("Engine", "1800cc, Petrol Hybrid"),
            ("Body", "5 Door, RV/SUV"),
            ("Odometer", "48,000 km"),
            ("Ext Colour", "White"),
            ("Interior", "Black, 5 Seats"),
            ("Transmission", "CVT"),
            ("NZ Owners", owners),
        )
    )
    return f"""<html><head><meta property="og:title" content="2019 Toyota C-HR G HYBRID | Synthetic Dealer" /></head><body>
<h1>{h1}</h1><div class="stock-no">Stock# SYN1001</div>{rows}
<div class="price"><span class="amount">{price}</span></div>
<ul><li class="check-heavy">Adaptive Cruise Control</li><li class="check-heavy">Blind Spot Monitor</li></ul>
<div class="describe">Synthetic description.<br />Nothing real.</div>
<div class="dealership-info">{yard}</div></body></html>"""


def newer(fuel="Hybrid", price="$21,470"):
    items = "".join(
        f'<li class="vehicle-detail"><div class="title">{k}</div>\n<div class="value">{v}</div></li>'
        for k, v in (
            ("Fuel Type", fuel),
            ("Body Style", "SUV"),
            ("Odometer", "61,000km"),
            ("Exterior", "Grey"),
            ("Seating", "5 seats"),
            ("Engine", "1990cc"),
        )
    )
    return f"""<html><head><meta property="og:title" content="2018 LandRover RANGE ROVER EVOQUE | Synthetic" />
<meta property="og:description" content="Synthetic car text without a yard sentence. " /></head><body><ul>{items}</ul>
<span class="amount">{price}</span>
<div class="branch-address flex-container"><i></i><a href="https://maps.example/x" target="_blank">1 Synthetic Road, Sandringham, Auckland</a></div>
</body></html>"""


class P(MotorCentralDealer):
    def __init__(self, dealer, pages, list_pages, min_year=2016):
        super().__init__(dealer, min_year)
        self.calls = []

        def h(req: httpx.Request):
            self.calls.append(str(req.url))
            path = req.url.path
            if path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /VehicleService\n")
            if path == "/vehicles":
                n = int(req.url.params.get("Page", "1"))
                links = list_pages[min(n, len(list_pages)) - 1]  # MotorCentral repeats the last page
                return httpx.Response(200, text="".join(f'<a href="{u}?s=1">x</a>' for u in links))
            if path.startswith("/Vehicle-Not-Available/"):
                return httpx.Response(200, text="<p>This vehicle is no longer available</p>")
            if path in pages:
                return httpx.Response(200, text=pages[path])
            cid = path.rsplit("/", 1)[-1]
            return httpx.Response(302, headers={"location": f"https://{dealer.host}/Vehicle-Not-Available/{cid}"})

        self._t = httpx.MockTransport(h)

    def transport(self):
        return self._t


S = Settings(http_min_interval_s=0)
CHR = "/vehicle/2019-Toyota-C-HR/1001"


def test_discovery_pages_until_nothing_new_and_skips_old_years():
    lists = [[CHR, "/vehicle/2012-Toyota-Aqua/1002"], ["/vehicle/2020-Toyota-RAV4/1003", CHR]]
    p = P(AJ, {}, lists)
    refs = p.discover(make_client(p, S))
    assert [r.source_listing_id for r in refs] == ["1001", "1003"]
    assert not any("VehicleService" in u for u in p.calls)
    assert sum("/vehicles" in u for u in p.calls) == 3  # page 3 repeats page 2 -> stop


def test_classic_template_parses_price_orc_seats_and_yard():
    p = P(AJ, {CHR: classic()}, [[CHR]])
    c = make_client(p, S)
    r = p.fetch(c, p.discover(c)[0])
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.make, lst.model, lst.variant, lst.year) == ("Toyota", "C-HR", "G HYBRID", 2019)
    assert (lst.odometer_km, lst.fuel, lst.engine_cc) == (48000, "Hybrid", 1800)
    assert (lst.price_nzd, lst.orc_nzd, lst.orc_included) == (18980, 695, False)
    assert lst.body == "5 Door, RV/SUV, 5 seats" and lst.colour == "White"
    assert lst.nz_owners == 2
    assert lst.region == "Auckland" and lst.dealer == AJ.name and lst.stock_number == "SYN1001"
    assert "Adaptive Cruise Control" in lst.features and lst.url == f"https://{AJ.host}{CHR}"


def test_non_auckland_yard_poa_and_sold():
    out = MotorCentralDealer(AJ)
    ref = ListingRef("1001", f"https://{AJ.host}{CHR}")
    url = ref.url
    r = out.classify(ref, 200, url, classic(yard="5 Synthetic Street, Lower Hutt, Wellington"), [], None)
    assert r.outcome == PageOutcome.ACTIVE and r.listing.region == "Wellington"
    r = out.classify(ref, 200, url, classic(price="POA"), [], None)
    assert r.outcome == PageOutcome.VERIFICATION_FAILED and "price_nzd" in r.reason
    assert out.classify(ref, 200, url, classic(h1="SOLD 2019 Toyota C-HR"), [], None).outcome == PageOutcome.SOLD
    # newer template (owner report 2026-12-09): sold badge / SOLD instead of the price / "This vehicle sold at"
    badge = '<div class="vehicle-badges"><img class="sold" src="/motorcentral/image/sold-badge.png" ></div>'
    price_sold = '<div class="price-container-content">\n  <span class="retail no-price"><span class="amount">SOLD</span></span>'
    for marker in (badge, price_sold, "<h6>This vehicle sold at</h6>"):
        r = out.classify(ref, 200, url, classic(price="SOLD") + marker, [], None)
        assert r.outcome == PageOutcome.SOLD, marker
    # a SOLD label on another car in the "similar vehicles" strip does not mark this car
    similar = '<span class="price"><span class="retail no-price"><span class="amount">SOLD</span></span></span>'
    assert out.classify(ref, 200, url, classic() + similar, [], None).outcome == PageOutcome.ACTIVE
    r = out.classify(ref, 200, url, classic(price="$19,990 Drive Away"), [], None)
    assert (r.listing.orc_included, r.listing.orc_nzd) == (True, 0)


def test_removed_listing_and_errors():
    p = P(AJ, {}, [[]])
    c = make_client(p, S)
    r = p.fetch(c, ListingRef("1001", f"https://{AJ.host}{CHR}"))
    assert r.outcome == PageOutcome.EXPIRED
    out = MotorCentralDealer(AJ)
    ref = ListingRef("1001", f"https://{AJ.host}{CHR}")
    assert out.classify(ref, 404, ref.url, "", [], None).outcome == PageOutcome.EXPIRED
    assert out.classify(ref, 503, ref.url, "", [], None).outcome == PageOutcome.TEMPORARILY_UNAVAILABLE
    assert out.classify(ref, None, ref.url, "", [], "timeout").outcome == PageOutcome.TEMPORARILY_UNAVAILABLE
    assert out.classify(ref, 200, ref.url, "<html>nothing</html>", [], None).outcome == PageOutcome.EXPIRED


def test_newer_template_with_branch_address():
    path = "/vehicle/2018-LandRover-RANGEROVEREVOQUE/2001"
    out = MotorCentralDealer(AZ)
    ref = ListingRef("2001", f"https://{AZ.host}{path}")
    r = out.classify(ref, 200, ref.url, newer(), [], None)
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.make, lst.model) == ("Land Rover", "RANGE ROVER EVOQUE")
    assert (lst.fuel, lst.body, lst.colour, lst.odometer_km, lst.price_nzd, lst.engine_cc) == (
        "Hybrid",
        "SUV, 5 seats",
        "Grey",
        61000,
        21470,
        1990,
    )
    assert lst.location == "1 Synthetic Road, Sandringham, Auckland" and lst.region == "Auckland"
    r = out.classify(ref, 200, ref.url, newer(fuel="-"), [], None)
    assert r.outcome == PageOutcome.VERIFICATION_FAILED and "fuel" in r.reason  # "-" is unknown, never guessed


def test_registry_defaults_and_disable():
    ids = [x.id for x in build_providers(Settings())]
    assert motorcentral.DEALER_IDS <= set(ids)
    legacy = [x.id for x in build_providers(Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms"))]
    assert motorcentral.DEALER_IDS <= set(legacy)
    assert "gvi" in legacy and "gvi" in ids  # added 2026-12-10, enabled on the VM without an env change
    off = [x.id for x in build_providers(Settings(providers_enabled="twocheapcars,hyundainz,andrewsimms,-ajmotors"))]
    assert "ajmotors" not in off and "nzcheapcars" in off
    assert [x.id for x in build_providers(Settings(providers_enabled="nzcheapcars"))] == [NZ.id]


def older(price_html, description_tail="Address: 9 Synthetic Road Penrose, Auckland", features=("Electric Mirrors",)):
    rows = "".join(
        f'<div class="small-4 columns title ellipsis">{k}</div>\n<div class="small-8 columns">\n  {v}\n</div>'
        for k, v in (("Engine", "1500cc"), ("Body", "5 Door, Hatchback"), ("Odometer", "61,220km"))
    )
    feats = "".join(f'<li class="check-heavy">{f}</li>' for f in features)
    return f"""<html><head><meta property="og:title" content="2021 Honda Fit e:HEV | Synthetic" /></head><body>
<h1>2021 Honda Fit</h1>{rows}<span class="price">{price_html}</span><ul>{feats}</ul>
<div class="describe">Synthetic text.<br />{description_tail}
</div></body></html>"""


def test_older_template_sale_price_address_and_fuel_words():
    out = MotorCentralDealer(AJ)
    ref = ListingRef("43501", f"https://{AJ.host}/vehicle/2021-Honda-Fit/43501")
    sale = (
        '<span class="retail"><span class="pre">was </span><span class="amount">$18,995</span></span>'
        '<span class="special"><span class="pre">now </span><span class="amount">$16,995</span>'
        '<span class="on-road-costs"> plus $300 ORC</span></span>'
    )
    r = out.classify(ref, 200, ref.url, older(sale), [], None)
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    lst = r.listing
    assert (lst.price_nzd, lst.orc_nzd, lst.orc_included) == (16995, 300, False)  # the "now" price, not "was"
    assert (lst.odometer_km, lst.engine_cc) == (61220, 1500)
    assert lst.location == "9 Synthetic Road Penrose, Auckland" and lst.region == "Auckland"
    assert lst.fuel == "Hybrid"  # from the title "e:HEV"
    # "Electric Mirrors" never makes a car electric; the energy label or a bare fuel word does
    plain = older('<span class="amount">$9,990</span>')
    r = out.classify(ref, 200, ref.url, plain.replace("2021 Honda Fit e:HEV", "2021 Honda Fit"), [], None)
    assert r.listing.price_nzd == 9990 and r.listing.fuel is None and r.outcome == PageOutcome.VERIFICATION_FAILED
    labelled = plain.replace("2021 Honda Fit e:HEV", "2021 Honda Fit").replace("Synthetic text.", "<p>Motive Power: Petrol</p>")
    assert out.classify(ref, 200, ref.url, labelled, [], None).listing.fuel == "Petrol"
    bare = older('<span class="amount">$9,990</span>', features=("Electric Mirrors", "Petrol"))
    assert out.classify(ref, 200, ref.url, bare.replace(" e:HEV", ""), [], None).listing.fuel == "Petrol"


def test_dealer_yards_fallback_when_page_names_no_yard():
    legend = next(d for d in DEALERS if d.id == "autolegend")
    out = MotorCentralDealer(legend)
    ref = ListingRef("2748", f"https://{legend.host}/vehicle/2021-Honda-Fit/2748")
    r = out.classify(ref, 200, ref.url, older('<span class="amount">$5,790</span>', description_tail=""), [], None)
    assert r.outcome == PageOutcome.ACTIVE, r.reason
    assert r.listing.location == legend.yards and r.listing.region == "Auckland"
    assert not next(d for d in DEALERS if d.id == "ajmotors").yards  # multi-city dealers never get a fallback


def test_nz_owners_number_or_not_stated():
    for shown, want in (("0", 0), ("5", 5), ("-", None), ("", None), ("Unknown", None)):
        p = P(AJ, {CHR: classic(owners=shown)}, [[CHR]])
        c = make_client(p, S)
        assert p.fetch(c, p.discover(c)[0]).listing.nz_owners == want, shown
