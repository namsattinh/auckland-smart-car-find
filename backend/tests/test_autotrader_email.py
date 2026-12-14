"""AutoTrader saved-search alert e-mails (owner request 2026-12-13). Synthetic alerts in the shape of the first real
one (2026-12-14): cards of title / 'km - cc - transmission - fuel' / location / price ('*' = excludes on-road costs)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from fastapi.testclient import TestClient

from acf import db, pipeline
from acf.api import create_app
from acf.providers.autotrader_email import AutoTraderEmail, classify_message, parse_alert
from acf.providers.registry import build_providers
from tests.test_trademe_email import FakeGmail

SENDER = "Auto Trader <mailer@autotrader.co.nz>"
SUBJECT = "Auto Trader - Saved Search Results - All Vehicles"
AUTH = "mx.google.com; dkim=pass header.i=@autotrader.co.nz header.s=pm; dmarc=pass header.from=autotrader.co.nz"


def _card(make: str, model: str, lid: int, title: str, details: str, place: str, price: str) -> str:
    url = f"https://autotrader.co.nz/used-cars-for-sale/{make}/{model}/{lid}"
    return (
        f'<table class="card"><tr><td><a href="{url}?utm_source=email"><img src="https://img.example.com/{lid}.jpg"></a></td>'
        f'<td><a href="{url}"><p>{title} </p></a><p>{details}</p><p>{place}</p><p>{price}</p></td></tr></table>'
    )


CARDS = [
    (
        "toyota",
        "rav4",
        1427001,
        "2021 Toyota RAV4 GX Hybrid 2.5",
        "45,200km - 2487cc - Automatic - Hybrid",
        "South Auckland, Auckland",
        "$29,995* SALE",
    ),
    (
        "toyota",
        "corolla",
        1427002,
        "2020 Toyota Corolla GX Hybrid",
        "61,000km - 1798cc - Automatic - Hybrid",
        "North Shore, Auckland",
        "$22,990",
    ),
    (
        "mitsubishi",
        "outlander",
        1427003,
        "2022 Mitsubishi Outlander PHEV VRX",
        "38,500km - 2360cc - Automatic - Plug-in Hybrid",
        "Hamilton, Waikato",
        "$31,990*",
    ),
]


def _html(cards=CARDS) -> str:
    head = (
        "<html><body><p>Saved Search Results</p><p>Hi Owner</p><p>Here are the latest results for your saved search:</p>"
        "<p>Filters</p><p>Models: RAV4, Corolla; Year: 2019 and later; Odometer: 160,000km and below</p>"
    )
    tail = (
        "<p>Prices marked with an asterisk (*) exclude any applicable on-road costs.</p>"
        '<p>To unsubscribe from these emails, <a href="https://autotrader.co.nz/unsubscribe/x/">click here</a></p>'
        '<img src="https://ea.pstmrk.it/open?x=1"></body></html>'
    )
    return head + "".join(_card(*c) for c in cards) + tail


def _msg(html=None, sender=SENDER, subject=SUBJECT, auth=AUTH, sent=None, mid="<at-1@autotrader.co.nz>") -> bytes:
    m = EmailMessage()
    if auth is not None:
        m["Authentication-Results"] = auth
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, "alerts@example.com", subject, mid
    m["Date"] = (sent or datetime.now(UTC)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    m.set_content("Saved Search Results (plain text)")
    m.add_alternative(html if html is not None else _html(), subtype="html")
    return m.as_bytes()


SENT = datetime(2026, 12, 14, 6, 20, 22, tzinfo=UTC)


def test_alert_cards_are_parsed_with_their_own_links_and_orc_status():
    items = parse_alert(_html(), SENT)
    assert [i.source_listing_id for i in items] == ["1427001", "1427002", "1427003"]
    rav4 = items[0]
    assert rav4.url == "https://autotrader.co.nz/used-cars-for-sale/toyota/rav4/1427001"  # no tracking query string
    assert (rav4.year, rav4.make, rav4.odometer_km, rav4.engine_cc) == (2021, "Toyota", 45200, 2487)
    assert (rav4.transmission, rav4.fuel, rav4.price_nzd, rav4.orc_included) == ("Automatic", "Hybrid", 29995, False)
    assert rav4.region == "Auckland" and rav4.location == "South Auckland, Auckland" and rav4.observed_at == SENT
    assert items[1].price_nzd == 22990 and items[1].orc_included is None  # no asterisk: ORC not stated
    assert items[2].fuel == "Plug-in Hybrid" and items[2].region == "Waikato"  # rejected: not Auckland


def test_cards_and_links_that_do_not_pair_up_are_never_guessed():
    assert parse_alert(_html(CARDS[:2]).replace("1427002", "1427001"), SENT) == []  # 2 cards, 1 distinct link
    swapped = _html([("honda", "jazz", 1427009, *CARDS[0][3:])])  # a Honda link on a Toyota card
    assert parse_alert(swapped, SENT) == []
    assert parse_alert("<html><p>no cars today</p></html>", SENT) == []


def test_missing_price_stays_unknown():
    items = parse_alert(_html([(*CARDS[0][:6], "Price on application")]), SENT)
    assert len(items) == 1 and items[0].price_nzd is None


def test_only_genuine_autotrader_alerts_are_read():
    import email
    import email.policy

    def m(**kw):
        return email.message_from_bytes(_msg(**kw), policy=email.policy.default)

    assert classify_message(m())[0]
    assert not classify_message(m(sender="Auto Trader <mailer@autotrader.co.nz.evil.example.com>"))[0]
    assert not classify_message(m(subject="Reset your password"))[0]
    assert not classify_message(m(auth="mx.google.com; dkim=fail header.i=@autotrader.co.nz"))[0]
    assert not classify_message(m(auth=None))[0]


def test_alerts_become_unverified_potential_cars_with_owner_only_links(settings):
    box = FakeGmail([_msg()])
    p = AutoTraderEmail("imap.example", "u", "p", imap_factory=lambda h: box)
    c = db.connect(settings.db_path)
    db.migrate(c)
    pipeline.run_collection(c, settings, [p], kind="scheduled", now_fn=lambda: datetime.now(UTC) + timedelta(minutes=5))
    rows = c.execute(
        "SELECT l.source_listing_id, l.status, m.classification FROM vehicle_listings l "
        "LEFT JOIN vehicle_matching_results m ON m.listing_id=l.id WHERE l.source_id='autotrader_email'"
    ).fetchall()
    assert len(rows) == 3 and all(r["classification"] != "confirmed" for r in rows)
    assert c.execute("SELECT count(*) FROM trademe_messages WHERE status='processed'").fetchone()[0] == 1
    assert any(op == "+X-GM-LABELS" for _u, op, _v in box.stores)  # archived like the Trade Me alerts
    c.close()
    client = TestClient(create_app(settings))
    j = client.get("/api/v1/cars").json()
    public = [x for x in j["cars"] + j["potential"] if x["source"] == "autotrader_email"]
    assert public and all(x["url"] is None for x in public)  # the AutoTrader link is hidden from public web visitors


def test_registry_adds_the_autotrader_alerts_with_the_trade_me_mailbox(settings):
    from dataclasses import replace

    ids = {p.id for p in build_providers(replace(settings, trademe_imap_user="a@example.com", trademe_imap_password="x"))}
    assert {"trademe_email", "autotrader_email"} <= ids
    assert "autotrader_email" not in {p.id for p in build_providers(settings)}
