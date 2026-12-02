"""Trade Me saved-search alert e-mails (synthetic messages only; trademe.co.nz is never contacted)."""

from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from acf import mysearch, pipeline
from acf.providers.trademe_email import TradeMeEmail, parse_alert

SENT = datetime(2026, 12, 1, 7, 0, tzinfo=UTC)
ALERT_HTML = """<html><body><p>New listings for your search 'Hybrid SUV Auckland'</p>
<a href="https://www.trademe.co.nz/a/motors/cars/toyota/harrier/listing/5123456789?rsqid=abc">2018 Toyota Harrier Hybrid Premium</a>
<div>$27,990</div><div>68,000 km</div><div>Manukau City, Auckland</div>
<a href="https://www.trademe.co.nz/a/motors/cars/mitsubishi/outlander/listing/5987654321">2017 Mitsubishi Outlander PHEV</a>
<div>$19,500</div><div>91,200 km</div><div>North Shore City, Auckland</div>
</body></html>"""


def _msg(sender="Trade Me <favourites@trademe.co.nz>", html=ALERT_HTML, sent=SENT):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "alerts@example.com", "New listings"
    m["Date"] = sent.strftime("%a, %d %b %Y %H:%M:%S +0000")
    m.set_content("see html")
    m.add_alternative(html, subtype="html")
    return m.as_bytes()


class FakeIMAP:
    def __init__(self, msgs):
        self.msgs, self.readonly = msgs, None

    def login(self, u, p):
        assert u and p

    def select(self, folder, readonly=False):
        self.readonly = readonly
        return "OK", [b"1"]

    def search(self, charset, crit):
        return "OK", [" ".join(str(i + 1) for i in range(len(self.msgs))).encode()]

    def fetch(self, num, what):
        assert "PEEK" in what  # never marks mail as read
        return "OK", [(b"x", self.msgs[int(num) - 1])]

    def logout(self):
        pass


def _provider(*msgs):
    box = FakeIMAP(list(msgs))
    return TradeMeEmail("imap.example", "u", "p", imap_factory=lambda h: box), box


def test_parse_alert_extracts_link_title_price_km_location():
    items = {x.source_listing_id: x for x in parse_alert(ALERT_HTML, SENT)}
    h = items["5123456789"]
    assert h.url == "https://www.trademe.co.nz/a/motors/cars/toyota/harrier/listing/5123456789"
    assert h.title == "2018 Toyota Harrier Hybrid Premium" and h.year == 2018
    assert h.price_nzd == 27990 and h.odometer_km == 68000 and h.region == "Auckland" and h.observed_at == SENT


def test_only_trade_me_senders_are_read_and_mailbox_is_read_only():
    p, box = _provider(_msg(), _msg(sender="Someone <spam@example.com>"))
    refs = p.discover(None)
    assert {r.source_listing_id for r in refs} == {"5123456789", "5987654321"} and box.readonly is True
    assert p.allowed_hosts == frozenset() and p.verifiable is False  # never fetches trademe.co.nz


def test_trade_me_listings_are_at_most_potential_never_my_search_and_age_out(conn, settings):
    p, _ = _provider(_msg())
    now = SENT + timedelta(hours=2)
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=lambda: now)
    rows = {
        r["source_listing_id"]: r
        for r in conn.execute(
            "SELECT l.*, m.classification, m.uncertainties_json FROM vehicle_listings l JOIN vehicle_matching_results m ON m.listing_id=l.id"
        )
    }
    assert rows["5123456789"]["verified_at"] == "2026-12-01T07:00:00Z"  # availability evidence = e-mail time
    assert all(r["classification"] != "confirmed" for r in rows.values())
    assert all(
        "Trade Me: availability not re-checked" in r["uncertainties_json"]
        for r in rows.values()
        if r["classification"] == "potential"
    )
    mysearch.save(conn, {"name": "Any"})
    assert mysearch.matches(conn, settings, now) == []  # never a My Car Search Match
    later = SENT + timedelta(hours=27)
    assert pipeline.current_lists(conn, settings, later)["potential"] == []  # outside the 26 h window


def test_refresh_now_never_rechecks_trade_me(conn, settings):
    p, _ = _provider(_msg())
    now = SENT + timedelta(hours=1)
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=lambda: now)
    called = []
    p.fetch = lambda *a, **k: called.append(1)
    run = pipeline.recheck_tracked(conn, settings, [p], now_fn=lambda: now)
    assert called == [] and conn.execute("SELECT checked FROM collection_runs WHERE id=?", (run,)).fetchone()[0] == 0


def test_cli_trademe_check_is_read_only_and_reports_parsed_listings(settings, monkeypatch, capsys):
    """`acf-admin trademe-check` (run from CI through the forced command): IMAP read-only, no DB writes, no secrets."""
    import json as _json
    from dataclasses import replace

    from acf import cli
    from acf.providers import trademe_email

    box = FakeIMAP([_msg(), _msg(sender="Someone <x@example.com>")])
    monkeypatch.setattr(trademe_email.imaplib, "IMAP4_SSL", lambda h, port, timeout: box)
    s = replace(settings, trademe_imap_user="alerts@example.com", trademe_imap_password="secret-app-pw")
    monkeypatch.setattr(cli, "get_settings", lambda: s)
    assert cli.main(["trademe-check", "--days", "3"]) == 0
    out = capsys.readouterr().out
    j = _json.loads(out)
    assert j["ok"] and j["messages"] == 2 and j["trademe_messages"] == 1 and j["listings"] == 2
    assert j["with_price"] == 2 and j["auckland"] == 2 and box.readonly is True
    assert "secret-app-pw" not in out and "alerts@example.com" not in out
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["trademe-check"]) == 2  # not configured
