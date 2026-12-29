"""Source health (retire / weekly re-try) and the automatic source finder. All sites here are SYNTHETIC."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pytest

from acf import db, pipeline, sourcefinder, sourcehealth
from acf.http import FetchResult
from acf.providers.base import ListingRef, PageOutcome

T0 = datetime(2026, 12, 11, 17, 0, tzinfo=UTC)


@dataclass
class P:
    id: str
    name: str = "Synthetic Motors"
    base_url: str = "https://synthetic-motors.example"
    integration: str = "public_html"
    permission_basis: str = "synthetic"
    coverage_note: str = ""


def _sources(conn, *ids):
    ps = [P(i, base_url=f"https://{i}.example") for i in ids]
    with db.tx(conn):
        pipeline.sync_sources(conn, ps)
    return ps


def test_retired_after_three_failed_daily_searches_and_back_after_success(conn):
    a, b = _sources(conn, "srca", "srcb")
    for d in range(3):
        sourcehealth.record(conn, [(a, "failed", "HTTP 503", None), (b, "succeeded", None, None)], T0 + timedelta(days=d))
    assert sourcehealth.retired_ids(conn) == {"srca"}
    assert [p.id for p in sourcehealth.active(conn, [a, b], T0 + timedelta(days=3))] == ["srcb"]
    # weekly re-try: due 7 days after retirement, then not again for another week
    later = T0 + timedelta(days=2 + sourcehealth.RETRY_DAYS)
    assert [p.id for p in sourcehealth.active(conn, [a, b], later)] == ["srca", "srcb"]
    assert [p.id for p in sourcehealth.active(conn, [a, b], later + timedelta(days=1))] == ["srcb"]
    sourcehealth.record(conn, [(a, "succeeded", None, None)], later)
    assert sourcehealth.retired_ids(conn) == set()
    row = conn.execute("SELECT consecutive_failures, retired_reason FROM listing_sources WHERE id='srca'").fetchone()
    assert tuple(row) == (0, None)


def test_a_success_in_between_resets_the_count(conn):
    (a,) = _sources(conn, "srca")
    for st in ("failed", "failed", "succeeded", "failed", "failed"):
        sourcehealth.record(conn, [(a, st, "x", None)], T0)
    assert sourcehealth.retired_ids(conn) == set()


# ---- finder ------------------------------------------------------------------------------------------------------

HOME = '<html><head><title>Kiwi Synth Cars | Used cars for sale</title></head><body><a href="/terms">Terms</a></body></html>'


@dataclass
class FakeClient:
    pages: dict[str, tuple[int, str]]
    seen: list[str] = field(default_factory=list)

    def get(self, url: str) -> FetchResult:
        self.seen.append(url)
        status, text = self.pages.get(url, (404, "not found"))
        return FetchResult(url, url, status, text)

    def close(self) -> None:
        pass


@dataclass
class FakeListing:
    region: str = "Auckland"
    location: str = "12 Synthetic Rd, Takapuna, Auckland"


@dataclass
class FakeResult:
    outcome: PageOutcome = PageOutcome.ACTIVE
    listing: FakeListing = field(default_factory=FakeListing)


class FakeProvider:
    location = "12 Synthetic Rd, Takapuna, Auckland"

    def __init__(self, row, cars=5, region="Auckland"):
        self.id, self.name, self.cars, self.region = row["id"], row["name"], cars, region
        self.base_url = f"https://{row['host']}"

    def discover(self, client):
        return [ListingRef(str(i), f"{self.base_url}/stock/details/{i}/2019-x-used") for i in range(self.cars)]

    def fetch(self, client, ref):
        return FakeResult(listing=FakeListing(region=self.region, location=self.location))


def _site(host="www.kiwisynth.example", home=HOME, terms="Prices include GST.", robots="User-agent: *\nAllow: /\n"):
    return {
        f"https://{host}/": (200, home),
        f"https://{host}/robots.txt": (200, robots),
        f"https://{host}/terms": (200, f"<p>{terms}</p>"),
        f"https://{host}/stock?condition=Used": (200, '<a href="/stock/details/1/2019-x-used">car</a>'),
    }


@pytest.fixture
def finder(conn, settings, monkeypatch, tmp_path):
    def make(pages, cars=5, region="Auckland", hosts=("www.kiwisynth.example",)):
        f = tmp_path / "c.json"
        f.write_text("[" + ",".join(f'{{"host": "{h}"}}' for h in hosts) + "]")
        monkeypatch.setattr(sourcefinder, "CANDIDATES_FILE", f)
        real = sourcefinder.build_auto
        monkeypatch.setattr(
            sourcefinder, "build_auto", lambda row, y: FakeProvider(row, cars, region) if "permission" in row else real(row, y)
        )
        client = FakeClient(pages)
        return sourcefinder.Finder(conn, settings, [], lambda: T0, lambda hosts: client), client

    return make


def _status(conn, host="www.kiwisynth.example"):
    return tuple(conn.execute("SELECT status, reason FROM source_candidates WHERE host=?", (host,)).fetchone())


def test_finder_adds_a_permitted_auckland_dealer(conn, finder):
    f, _ = finder(_site())
    added = f.run()
    assert [p.id for p in added] == ["auto_kiwisynth"]
    row = conn.execute("SELECT name, platform, suburb FROM auto_sources").fetchone()
    assert tuple(row) == ("Kiwi Synth Cars", "stock", "Takapuna")
    assert _status(conn)[0] == "added"
    # a second run checks nothing (candidate already added)
    f2, client = finder(_site())
    assert f2.run() == [] and client.seen == []


@pytest.mark.parametrize(
    "kw,reason",
    [
        ({"robots": "User-agent: ClaudeBot\nDisallow: /\n"}, "AI crawlers"),
        ({"terms": "You must not use any robot or scraper on this site."}, "terms of use mention"),
        ({"terms": "Content may not be copied without consent."}, "terms of use mention"),
        ({"home": "<title>Just a moment...</title>"}, "bot challenge"),
    ],
)
def test_finder_rejects_sites_that_do_not_permit_automated_use(conn, finder, kw, reason):
    f, _ = finder(_site(**kw))
    assert f.run() == []
    st, why = _status(conn)
    assert st == "rejected" and reason in why
    assert conn.execute("SELECT COUNT(*) FROM auto_sources").fetchone()[0] == 0


def test_finder_rejects_too_few_cars_non_auckland_and_unknown_platform(conn, finder):
    f, _ = finder(_site(), cars=2)
    f.run()
    assert "only 2 cars" in _status(conn)[1]
    conn.execute("UPDATE source_candidates SET status='new'")
    f, _ = finder(_site(), region="Christchurch")
    f.run()
    assert "no complete advert with a region" in _status(conn)[1] or "suburb not recognised" in _status(conn)[1]
    conn.execute("UPDATE source_candidates SET status='new'")
    pages = _site()
    del pages["https://www.kiwisynth.example/stock?condition=Used"]
    f, _ = finder(pages)
    f.run()
    assert "platform" in _status(conn)[1]
    conn.execute("UPDATE source_candidates SET status='new'")
    f, _ = finder(_site())
    FakeProvider.location = "1 Nowhere Lane, Auckland"
    try:
        f.run()
    finally:
        FakeProvider.location = "12 Synthetic Rd, Takapuna, Auckland"
    assert "suburb not recognised" in _status(conn)[1]


def test_rejected_candidates_are_rechecked_after_30_days_and_known_hosts_skipped(conn, finder, settings):
    f, client = finder({})
    f.run()
    assert _status(conn)[0] == "rejected"
    f, client = finder({})
    f.run()
    assert client.seen == []  # not due yet
    f, client = finder(_site())
    f.now = lambda: T0 + timedelta(days=sourcefinder.RECHECK_DAYS + 1)
    assert len(f.run()) == 1
    f, client = finder(_site("www.other.example"), hosts=("www.other.example",))
    f.providers = [P("x", base_url="https://other.example")]
    assert f.run() == [] and client.seen == []
    assert _status(conn, "www.other.example")[0] == "known"


def test_auto_sources_are_real_providers_with_suburb_in_the_name(conn):
    with db.tx(conn):
        conn.execute(
            "INSERT INTO auto_sources(id, host, platform, name, suburb, permission, added_at) VALUES (?,?,?,?,?,?,?)",
            ("auto_kiwisynth", "www.kiwisynth.example", "stock", "Kiwi Synth Cars", "Takapuna", "synthetic", db.iso(T0)),
        )
    (p,) = sourcefinder.auto_providers(conn, 2016)
    assert p.id == "auto_kiwisynth" and p.name == "Kiwi Synth Cars (Takapuna)" and p.base_url == "https://www.kiwisynth.example"
    assert p.permission_basis == "synthetic"


def test_ran_today(conn):
    assert not sourcefinder.ran_today(conn, "2026-12-12")
    sourcefinder.mark_ran(conn, "2026-12-12", T0)
    assert sourcefinder.ran_today(conn, "2026-12-12")
