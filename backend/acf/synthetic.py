"""SYNTHETIC test data only. Generates HTML shaped like a dealer listing page so the real parser and
validation engine can be tested offline. Never used in production (fixture provider is gated by
ACF_ALLOW_FIXTURE_PROVIDER and every row it creates is marked is_synthetic=1)."""

from __future__ import annotations

import html
from dataclasses import dataclass, field

import httpx

SYN_HOST = "synthetic.acf.test"
SYN_BASE = f"https://{SYN_HOST}"


@dataclass
class SynCar:
    id: str
    year: int
    make: str
    model: str
    variant: str
    km: int
    fuel: str = "Hybrid"
    price: int = 25000
    body: str = "5 Doors, RV/SUV, 5 seats"
    place: str = "Greenlane, Auckland"
    colour: str = "WHITE"
    features: list[str] = field(default_factory=lambda: ["Cruise Control", "Parking Sensors"])
    description: str = ""
    orc_label: str = "+ORC*"
    state: str = "active"  # active | sold | removed | notfound | error | withdrawn | wrongid

    @property
    def slug(self) -> str:
        return f"{self.year}-{self.make}-{self.model}-{self.variant}-rv-suv".lower().replace(" ", "-")

    @property
    def path(self) -> str:
        return f"/car/{self.id}/{self.slug}"


def render_listing(c: SynCar, *, page_id: str | None = None) -> str:
    e = html.escape
    pid = page_id or c.id
    feats = "".join(
        f'<div class="d-flex"><img src="/img/check.png" alt="check" /><p class="flex-grow-1"> {e(f)} </p></div>'
        for f in c.features
    )
    sold = '<div class="vehicle-sold">SOLD</div><p>This vehicle has been sold.</p>' if c.state == "sold" else ""
    withdrawn = "<p>This vehicle is no longer available.</p>" if c.state == "withdrawn" else ""
    return f"""<!doctype html><html><head><title>{c.year} {e(c.make)} {e(c.model)} {e(c.variant)} RV/SUV - Synthetic Cars</title>
<link rel="canonical" href="{SYN_BASE}/car/{pid}/{c.slug}" /></head><body>
<ol class="breadcrumb"><li><a href="/">Home</a></li><li><a href="/used-cars/">Used Cars</a></li>
<li><a href="/used-cars/{e(c.make)}">{e(c.make)}</a></li><li><a href="/used-cars/{e(c.make)}/{e(c.model)}">{e(c.model)}</a></li></ol>
<h1 title="{c.year} {e(c.make)} {e(c.model)} {e(c.variant)}"> {c.year} {e(c.make)} {e(c.model)} {e(c.variant)} RV/SUV </h1>
<p class="vehicle-specs">{c.km:,} km, Automatic, {e(c.fuel)}, 1990 cc, RV/SUV</p>
<span class="location-pin__place">{e(c.place)}</span>{sold}{withdrawn}
<span class="price-sticker__amount">${c.price:,}</span><span class="price-sticker__orc">{e(c.orc_label)}</span>
<div class="vdetails"><div class="row"><div class="col-5">Stock Code</div><div class="col-7">{pid}</div></div>
<div class="row"><div class="col-5">Engine</div><div class="col-7">1990 cc, {e(c.fuel)}</div></div>
<div class="row"><div class="col-5">Body</div><div class="col-7">{e(c.body)}</div></div>
<div class="row"><div class="col-5">Odometer</div><div class="col-7">{c.km:,}&#xA0;km</div></div>
<div class="row"><div class="col-5">Ext Colour</div><div class="col-7">{e(c.colour)}</div></div>
<div class="row"><div class="col-5">Transmission</div><div class="col-7">Automatic</div></div></div>
<div class="vehicle-main-smallercontainer p-4 text-start vdetails">{e(c.description)}</div>
<div class="vehicle-main-smallercontainer p-4 text-center mb-3"><h4 class="mb-3">Features</h4>{feats}</div>
<div class="vehicle-main-smallercontainer"><h4>Energy Economy</h4></div></body></html>"""


NOT_FOUND = "<html><head><title>Sorry - Not Found - Synthetic Cars</title></head><body>Sorry we are unable to find this page.</body></html>"
FAQ = "<html><body>What is ORC? Why does your ORC cost $755.00? The $755 includes plates, rego and WOF.</body></html>"


class SyntheticSite:
    """In-memory website served through httpx.MockTransport."""

    def __init__(self, cars: list[SynCar], robots: str = "User-agent: *\nDisallow: /admin/\n"):
        self.cars = {c.id: c for c in cars}
        self.robots = robots
        self.faq = FAQ
        self.requests: list[str] = []
        self.sitemap_ok = True

    def sitemap(self) -> str:
        locs = "".join(
            f"<url><loc>{SYN_BASE}{c.path}</loc></url>" for c in self.cars.values() if c.state not in ("removed", "notfound")
        )
        return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>'

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append(path)
        if path == "/robots.txt":
            return httpx.Response(200, text=self.robots)
        if path == "/sitemap-inventory.xml":
            return httpx.Response(200 if self.sitemap_ok else 503, text=self.sitemap() if self.sitemap_ok else "down")
        if path == "/sell-your-car/vehicle-faq-s":
            return httpx.Response(200, text=self.faq)
        if path.startswith("/car/"):
            cid = path.split("/")[2]
            c = self.cars.get(cid)
            if c is None or c.state == "notfound":
                return httpx.Response(200, text=NOT_FOUND)
            if c.state == "removed":
                return httpx.Response(301, headers={"location": f"/used-cars/{c.make}/{c.model}"})
            if c.state == "error":
                return httpx.Response(503, text="Service Unavailable")
            if c.state == "gone":
                return httpx.Response(410, text="Gone")
            if c.state == "home":
                return httpx.Response(302, headers={"location": "/"})
            if c.state == "offsite":
                return httpx.Response(302, headers={"location": "https://evil.example/phish"})
            if c.state == "timeout":
                raise httpx.ConnectTimeout("synthetic timeout", request=request)
            return httpx.Response(200, text=render_listing(c, page_id="99999999" if c.state == "wrongid" else None))
        if path.startswith("/used-cars"):
            return httpx.Response(200, text="<html><head><title>Used cars</title></head><body>search</body></html>")
        if path == "/":
            return httpx.Response(200, text="<html><head><title>Home</title></head><body>home</body></html>")
        return httpx.Response(404, text="nope")

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


def demo_cars() -> list[SynCar]:
    return [
        SynCar(
            "10001",
            2019,
            "Toyota",
            "RAV4",
            "Hybrid X",
            61000,
            "Hybrid",
            27990,
            features=["Adaptive Cruise Control", "Blind Spot Monitor", "Touchscreen", "Apple CarPlay"],
            description="Pre-collision braking (autonomous emergency braking).",
        ),
        SynCar(
            "10002",
            2018,
            "Mitsubishi",
            "Outlander",
            "PHEV G Premium",
            72000,
            "PHEV",
            24990,
            features=["Adaptive Cruise Control", "Blind Spot Warning", "Touch Screen", "Leather Seats"],
            description="Forward Collision Mitigation autonomous emergency braking. Electric seats with memory.",
        ),
        SynCar(
            "10003",
            2017,
            "Nissan",
            "X-Trail",
            "20Xt Emergency Brake Package",
            88000,
            "Petrol",
            19990,
            features=["Cruise Control", "Parking Sensors"],
        ),
        SynCar(
            "10004",
            2015,
            "Toyota",
            "Harrier",
            "Premium",
            50000,
            "Hybrid",
            22990,
            features=["Adaptive Cruise Control", "Blind Spot Monitor", "Touchscreen", "AEB"],
        ),
    ]
