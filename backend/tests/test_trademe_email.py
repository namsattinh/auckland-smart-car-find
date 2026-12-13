"""Trade Me saved-search alert e-mails (synthetic messages only; trademe.co.nz is never contacted).

The card fixture (tests/fixtures/trademe_cards.html) has the layout of a real alert (ACF_TRADEME_PATCH) with
synthetic tracking links: 10 cards, 6 hybrid, 3 petrol, 1 electric, 4 without a published price.
"""

import logging
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from acf import db, mysearch, pipeline
from acf.providers.trademe_email import PROCESSED_LABEL, TradeMeEmail, classify_message, make_model, parse_alert

SENT = datetime(2026, 12, 2, 18, 54, 51, tzinfo=UTC)  # 07:54:51 NZDT, after the 07:13 daily run
CARDS = (Path(__file__).parent / "fixtures/trademe_cards.html").read_text()
SENDER = "Trade Me <motors-favourites@mail.trademe.co.nz>"
SUBJECT = "Latest listings in Hatchback, Station Wagon, RV/SUV"
AUTH = (
    "mx.google.com; dkim=pass header.i=@mail.trademe.co.nz header.s=s1 header.b=abc; "
    "spf=pass (google.com: domain of bounce@mail.trademe.co.nz designates 1.2.3.4 as permitted sender) "
    "smtp.mailfrom=bounce@mail.trademe.co.nz; dmarc=pass (p=REJECT sp=REJECT dis=NONE) header.from=mail.trademe.co.nz"
)
LEGACY_HTML = """<html><body><p>New listings for your search 'Hybrid SUV Auckland'</p>
<a href="https://www.trademe.co.nz/a/motors/cars/toyota/harrier/listing/5123456789?rsqid=abc">2018 Toyota Harrier Hybrid Premium</a>
<div>$27,990</div><div>68,000 km</div><div>Manukau City, Auckland</div>
</body></html>"""


def _msg(html=CARDS, sender=SENDER, subject=SUBJECT, auth=AUTH, sent=SENT, mid="<alert-1@mail.trademe.co.nz>"):
    m = EmailMessage()
    if auth is not None:
        m["Authentication-Results"] = auth
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, "alerts@example.com", subject, mid
    m["Date"] = sent.strftime("%a, %d %b %Y %H:%M:%S +0000")
    m.set_content("see html")
    m.add_alternative(html, subtype="html")
    return m.as_bytes()


class FakeGmail:
    """IMAP server with Gmail labels: folders are label views; UID SEARCH honours the FROM criteria."""

    def __init__(self, msgs, gmail=True, move=True, sticky_inbox=False):
        self.gmail, self.move = gmail, move
        self.sticky_inbox = sticky_inbox  # production quirk seen 2026-12-03: "-X-GM-LABELS (\\Inbox)" says OK, does nothing
        self.msgs = {}  # uid -> dict(raw, labels, gm)
        for i, raw in enumerate(msgs, start=1):
            self.msgs[str(i).encode()] = {"raw": raw, "labels": {"INBOX"}, "gm": str(9000 + i)}
        self.folder, self.readonly, self.stores, self.searches, self.fail_store = None, None, [], [], False

    def login(self, u, p):
        assert u and p

    def capability(self):
        caps = b"IMAP4rev1 IDLE" + (b" X-GM-EXT-1" if self.gmail else b"") + (b" MOVE" if self.move else b"")
        return "OK", [caps]

    def list(self):
        return "OK", [
            b'(\\HasNoChildren) "/" "INBOX"',
            b'(\\HasChildren \\Noselect) "/" "[Gmail]"',
            b'(\\All \\HasNoChildren) "/" "[Gmail]/All Mail"',
            b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Trash"',
            b'(\\HasNoChildren) "/" "CarFinder/Processed"',
        ]

    def noop(self):
        return "OK", [b""]

    def create(self, name):
        return "OK", [b""]

    def select(self, folder, readonly=False):
        self.folder, self.readonly = folder.strip('"'), readonly
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        if cmd == "SEARCH":
            crit = args[1]
            self.searches.append(crit)
            gm = re.search(r"X-GM-MSGID (\d+)", crit)
            out = []
            for uid, m in self.msgs.items():
                if self.folder not in m["labels"]:
                    continue
                if gm:
                    if m["gm"] == gm.group(1):
                        out.append(uid)
                    continue
                frm = re.search(rb"^From: (.*)$", m["raw"], re.M).group(1).decode()
                if any(s in frm for s in re.findall(r'FROM "([^"]+)"', crit)):
                    out.append(uid)
            return "OK", [b" ".join(out)]
        if cmd == "FETCH":
            uid, what = args
            assert "PEEK" in what  # never marks mail as read
            m = self.msgs[uid]
            return "OK", [(f"1 (UID {uid.decode()} X-GM-MSGID {m['gm']} BODY[] {{1}}".encode(), m["raw"])]
        if cmd == "MOVE":
            assert self.readonly is False
            uid, dest = args
            assert dest == '"[Gmail]/All Mail"'  # archive = Gmail's All Mail, never Trash
            self.stores.append((uid, "MOVE", dest))
            self.msgs[uid]["labels"].discard("INBOX")
            return "OK", [b""]
        if cmd == "STORE":
            assert self.readonly is False  # label/archive/trash only on a read-write selection
            uid, op, val = args
            if self.fail_store:
                return "NO", [b"failed"]
            self.stores.append((uid, op, val))
            m = self.msgs[uid]
            label = val.strip("()").strip('"')
            if op == "+X-GM-LABELS" and label == "\\Trash":
                m["labels"] = {"Trash"}
            elif op == "+X-GM-LABELS":
                m["labels"].add(label)
            elif op == "-X-GM-LABELS" and label == "\\Inbox" and not self.sticky_inbox:
                m["labels"].discard("INBOX")
            return "OK", [b""]
        raise AssertionError(cmd)

    def logout(self):
        pass


def _provider(*msgs, gmail=True, move=True, sticky_inbox=False, **kw):
    box = FakeGmail(list(msgs), gmail=gmail, move=move, sticky_inbox=sticky_inbox)
    return TradeMeEmail("imap.example", "u", "p", imap_factory=lambda h: box, **kw), box


def _now():
    return SENT + timedelta(hours=1)


# ---- parsing ------------------------------------------------------------------------------------------------------
def test_real_alert_card_layout_is_parsed_without_guessing():
    items = parse_alert(CARDS, SENT)
    assert len(items) == 10
    fuels = [x.fuel for x in items]
    assert fuels.count("Hybrid") == 6 and fuels.count("Petrol") == 3 and fuels.count("Electric") == 1
    assert sum(x.price_nzd is None for x in items) == 4  # missing price stays unknown
    assert next(x for x in items if x.title.startswith("2018 Suzuki Swift")).price_nzd == 15984  # struck-out price ignored
    v = next(x for x in items if x.title.startswith("2017 Honda Vezel"))
    assert (v.year, v.odometer_km, v.body, v.fuel, v.price_nzd) == (2017, 67276, "RV/SUV", "Hybrid", 18900)
    assert (v.make, v.model) == ("Honda", "Vezel") and v.region == "Auckland" and "Closes" not in v.location
    assert all(x.url.startswith("https://link.mail.trademe.co.nz/") for x in items)  # user-click only, never fetched
    assert len({x.source_listing_id for x in items}) == 10


def test_identity_ignores_tracking_token_closing_time_and_price():
    a = [x.source_listing_id for x in parse_alert(CARDS, SENT)]
    changed = re.sub(r"Closes: [^<]*", "Closes: Mon 30 Dec, 11:00 am", CARDS.replace("synthetic-", "other-token-"))
    changed = changed.replace("$18,900", "$17,500")
    assert [x.source_listing_id for x in parse_alert(changed, SENT)] == a


def test_identical_looking_cards_in_one_alert_are_not_merged():
    items = parse_alert(CARDS + CARDS, SENT)  # every card twice in one message
    assert len(items) == 20 and len({x.source_listing_id for x in items}) == 20


def test_legacy_layout_with_direct_listing_links_still_works():
    (h,) = parse_alert(LEGACY_HTML, SENT)
    assert h.source_listing_id == "5123456789" and h.price_nzd == 27990 and h.odometer_km == 68000
    assert h.url == "https://www.trademe.co.nz/a/motors/cars/toyota/harrier/listing/5123456789"


def test_make_model_from_title():
    assert make_model("2017 Honda Vezel Hybrid X-Sensing") == ("Honda", "Vezel")
    assert make_model("2019 Land Rover Discovery Sport HSE")[0] == "Land Rover"
    assert make_model("2020 Unknownbrand Thing") == (None, None)


# ---- message identification ------------------------------------------------------------------------------------
def test_only_genuine_saved_search_alerts_are_accepted():
    import email
    import email.policy

    def cls(raw):
        return classify_message(email.message_from_bytes(raw, policy=email.policy.default))[0]

    assert cls(_msg()) is True
    assert cls(_msg(sender="Trade Me <noreply@trademe.co.nz>", subject="Your verification code")) is False
    assert cls(_msg(subject="New sign in to your Trade Me account")) is False
    assert cls(_msg(sender="Fake <motors-favourites@mail.trademe.co.nz.example.com>")) is False
    assert cls(_msg(auth=None)) is False  # no Gmail authentication evidence
    assert cls(_msg(auth="evil.example; dkim=pass header.i=@mail.trademe.co.nz")) is False  # not Gmail's header
    assert (
        cls(_msg(auth="mx.google.com; dkim=pass header.i=@evil.example.com; dmarc=fail header.from=mail.trademe.co.nz")) is False
    )


def test_discovery_uses_server_side_search_and_read_only_selection():
    unrelated = _msg(sender="Bank <alerts@bank.example.com>", subject="Statement", mid="<b@bank>")
    login = _msg(subject="Verify your sign in", mid="<v@tm>")
    p, box = _provider(_msg(), unrelated, login)
    refs = p.discover(None)
    assert len(refs) == 10 and box.readonly is True
    assert all('FROM "motors-favourites@mail.trademe.co.nz"' in s for s in box.searches)
    assert p.stats["fetched"] == 2 and p.stats["ignored"] == 1  # the bank mail was never downloaded
    assert p.allowed_hosts == frozenset() and p.verifiable is False


# ---- pipeline: storage, potential only, archive after persistence --------------------------------------------------
def _rows(conn):
    return {
        r["title"]: r
        for r in conn.execute(
            "SELECT l.*, m.classification, m.uncertainties_json FROM vehicle_listings l JOIN vehicle_matching_results m ON m.listing_id=l.id"
        )
    }


def test_ingest_stores_listings_at_most_potential_and_archives_after_storage(conn, settings, caplog):
    caplog.set_level(logging.DEBUG)
    p, box = _provider(_msg())
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    rows = _rows(conn)
    assert len(rows) == 10
    assert all(r["classification"] != "confirmed" for r in rows.values())
    assert all(r["verified_at"] == "2026-12-02T18:54:51Z" for r in rows.values())  # evidence = e-mail time
    assert sum(r["price_nzd"] is None for r in rows.values()) == 4  # stored as unknown
    assert all(r["classification"] in ("unverified", "rejected") for r in rows.values() if r["price_nzd"] is None)
    msg = conn.execute("SELECT * FROM trademe_messages").fetchone()
    assert msg["status"] == "processed" and msg["listings_found"] == 10 and msg["archived_at"] is not None
    m = box.msgs[b"1"]
    assert PROCESSED_LABEL in m["labels"] and "INBOX" not in m["labels"]  # labelled + archived
    assert "upn=" not in caplog.text  # tracking tokens are never logged
    audit = db.kv_get(conn, "trademe_email_last_audit")
    assert audit["archived"] == 1 and audit["trash_mode"] == "dry-run" and "upn" not in str(audit)
    mysearch.save(conn, {"name": "Any"})
    assert mysearch.matches(conn, settings, _now()) == []  # never a My Car Search Match


def test_repeated_runs_are_idempotent_and_archived_alerts_keep_listings_fresh(conn, settings):
    p, box = _provider(_msg())
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    pipeline.recheck_tracked(conn, settings, [p], now_fn=_now)
    assert conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 10
    assert conn.execute("SELECT count(*) FROM trademe_messages").fetchone()[0] == 1
    active = conn.execute("SELECT count(*) FROM vehicle_listings WHERE status='active'").fetchone()[0]
    assert active == 10  # the archived alert is still read from the label, so its cars stay listed
    assert sum(1 for s in box.stores if s[1] == "+X-GM-LABELS" and PROCESSED_LABEL in s[2]) == 1  # archived once


def test_unparseable_alert_is_not_archived_and_retried(conn, settings):
    p, box = _provider(_msg(html="<html><body>nothing useful</body></html>", mid="<empty@tm>"))
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    row = conn.execute("SELECT status, archived_at, attempts FROM trademe_messages").fetchone()
    assert row["status"] == "failed" and row["archived_at"] is None and "INBOX" in box.msgs[b"1"]["labels"]
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    assert conn.execute("SELECT attempts FROM trademe_messages").fetchone()[0] == 2


def test_archive_failure_keeps_the_message_in_the_inbox(conn, settings):
    p, box = _provider(_msg())
    box.fail_store = True
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    row = conn.execute("SELECT status, archived_at FROM trademe_messages").fetchone()
    assert row["status"] == "processed" and row["archived_at"] is None and "INBOX" in box.msgs[b"1"]["labels"]
    assert conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 10  # listings kept


TITLES = [
    "2023 Subaru Crosstrek Hybrid Touring 4WD E-Boxer",
    "2023 BYD Dolphin Grade 4.5 Range UP2 400KM 24M War",
    "2016 Suzuki Baleno XG / Push Start / Heated Se",
    "2017 Suzuki Swift Hybrid RS",
    "2022 Nissan Note E-Power Better Hybrid New Shape",
    "2018 Nissan Cube 15X Distinctive Design / Fina",
    "2021 Mazda CX-30 20S PROACTIVE",
    "2018 Suzuki Swift Hybrid RS",
    "2021 Nissan Kicks Hybrid E-Power X",
]  # the Honda Vezel card is left unchanged: it is in both saved searches


def _second_search():
    html = CARDS
    for x in TITLES:
        assert x in html
        html = html.replace(x, x.replace(" ", " B ", 1))  # other cars
    return _msg(html=html, subject="Latest listings in Honda, Toyota", mid="<alert-2@mail.trademe.co.nz>")


def test_several_saved_searches_are_all_read_and_overlaps_are_merged(conn, settings):
    third = _msg(subject="3 new listings in Toyota RAV4", mid="<alert-3@mail.trademe.co.nz>", sent=SENT + timedelta(hours=2))
    p, box = _provider(_msg(), _second_search(), third)  # the third repeats the first search's cars, two hours later
    refs = p.discover(None)
    st = p.stats
    assert st["alerts"] == 3 and st["saved_searches"] == 3 and st["parse_failures"] == 0
    assert st["cards"] == 30 and st["listings"] == len(refs) == 19 and st["duplicates"] == 11  # no 10-per-day limit
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=lambda: SENT + timedelta(hours=3))
    assert conn.execute("SELECT count(*) FROM vehicle_listings WHERE source_id='trademe_email'").fetchone()[0] == 19
    assert conn.execute("SELECT count(*) FROM trademe_messages WHERE status='processed'").fetchone()[0] == 3
    # the newest alert wins for a car seen twice (its time is the availability evidence)
    vezel = conn.execute("SELECT verified_at FROM vehicle_listings WHERE title LIKE '2017 Honda Vezel%'").fetchone()[0]
    assert vezel == "2026-12-02T20:54:51Z"
    assert all(PROCESSED_LABEL in m["labels"] and "INBOX" not in m["labels"] for m in box.msgs.values())


def test_a_message_in_inbox_and_label_is_counted_once(conn, settings):
    p, box = _provider(_msg())
    box.msgs[b"1"]["labels"].add(PROCESSED_LABEL)  # Gmail lists one message in each of its labels
    p.discover(None)
    assert p.stats["alerts"] == 1 and p.stats["cards"] == 10 and p.stats["duplicates"] == 0
    assert p.messages[0].folder == "INBOX"  # the Inbox copy is kept: it is the one to archive


def test_diagnostics_report_counts_unique_duplicates_and_partial_coverage(settings):
    from fastapi.testclient import TestClient

    from acf import api, auth

    c = db.connect(settings.db_path)
    db.migrate(c)
    p, _ = _provider(_msg(), _second_search())
    pipeline.run_collection(c, settings, [p], kind="scheduled", now_fn=_now)
    code = auth.new_enrollment_code(c, 15)
    c.close()
    client = TestClient(api.create_app(settings))
    token = client.post("/api/v1/auth/enroll", json={"code": code, "device_name": "Pixel"}).json()["token"]
    j = client.get("/api/v1/diagnostics", headers={"Authorization": f"Bearer {token}"}).json()["trademe_mail"]
    assert j["messages_total"] == 2 and j["listings_in_alerts"] == 20 and j["unique_listings"] == 19
    assert j["duplicates"] == 1 and j["parse_failures"] == 0 and j["saved_searches"] == 2 and j["coverage"] == "partial"
    about = client.get("/api/v1/about", headers={"Authorization": f"Bearer {token}"}).json()["trademe"]
    assert about["coverage"] == "partial" and about["max_listings_per_email"] == 10


def test_archive_moves_to_all_mail_and_is_verified(conn, settings):
    # production 2026-12-03: removing the \\Inbox label answered OK but the alert stayed in the Inbox
    p, box = _provider(_msg(), sticky_inbox=True)
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    assert (b"1", "MOVE", '"[Gmail]/All Mail"') in box.stores  # Gmail's archive, never Trash
    assert box.msgs[b"1"]["labels"] == {PROCESSED_LABEL}  # labelled, out of the Inbox, nothing deleted
    assert conn.execute("SELECT archived_at FROM trademe_messages").fetchone()[0] is not None


def test_unconfirmed_archive_stays_in_inbox_and_is_retried_a_bounded_number_of_times(conn, settings):
    from acf.worker import Worker

    p, box = _provider(_msg(), move=False, sticky_inbox=True)  # no MOVE and the label removal has no effect
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    row = conn.execute("SELECT status, archived_at, attempts, last_error FROM trademe_messages").fetchone()
    assert row["status"] == "processed" and row["archived_at"] is None  # not recorded as archived
    assert row["attempts"] == 2 and row["last_error"] == "archive not confirmed"
    assert "INBOX" in box.msgs[b"1"]["labels"] and conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 10
    clock = {"t": _now() + timedelta(hours=1)}
    w = Worker(conn, replace(settings, trademe_poll_minutes=20), [p], now_fn=lambda: clock["t"])
    assert w.poll_mail() is not None  # still in the Inbox: the late poll retries the archive
    assert conn.execute("SELECT attempts FROM trademe_messages").fetchone()[0] == 3
    clock["t"] += timedelta(minutes=21)
    assert w.poll_mail() is None  # MAX_ATTEMPTS reached: no endless retries; it stays visible in Diagnostics
    assert conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 10


def test_alert_recorded_as_archived_but_still_in_the_inbox_is_archived_again(conn, settings):
    p, box = _provider(_msg(), sticky_inbox=True, move=False)
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    conn.execute("UPDATE trademe_messages SET archived_at='2026-12-02T22:06:03Z', attempts=1, last_error=NULL")  # v3.3.0 state
    box.move, box.sticky_inbox = True, True
    pipeline.recheck_tracked(conn, settings, [p], now_fn=_now)
    assert "INBOX" not in box.msgs[b"1"]["labels"] and PROCESSED_LABEL in box.msgs[b"1"]["labels"]


def test_non_gmail_mailbox_is_never_modified(conn, settings):
    p, box = _provider(_msg(), gmail=False)
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    assert box.stores == [] and "INBOX" in box.msgs[b"1"]["labels"]


def test_refresh_now_ingests_an_alert_that_arrived_after_the_daily_run(conn, settings):
    p, box = _provider()  # nothing at the daily run
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    assert conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 0
    box.msgs[b"1"] = {"raw": _msg(), "labels": {"INBOX"}, "gm": "9001"}  # the 07:54 alert arrives
    run = pipeline.recheck_tracked(conn, settings, [p], now_fn=_now)
    assert conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 10
    assert conn.execute("SELECT kind FROM collection_runs WHERE id=?", (run,)).fetchone()[0] == "refresh"
    assert conn.execute("SELECT count(*) FROM daily_reports").fetchone()[0] == 0  # no outgoing report


def test_late_arrival_poll_ingests_once_with_bounded_retries(conn, settings):
    from acf.worker import Worker

    p, box = _provider()
    clock = {"t": _now()}
    w = Worker(conn, replace(settings, trademe_poll_minutes=20), [p], now_fn=lambda: clock["t"])
    assert w.poll_mail() is None  # nothing waiting
    box.msgs[b"1"] = {"raw": _msg(), "labels": {"INBOX"}, "gm": "9001"}
    assert w.poll_mail() is None  # within the poll interval: no mailbox access
    clock["t"] += timedelta(minutes=21)
    assert w.poll_mail() is not None
    assert conn.execute("SELECT count(*) FROM vehicle_listings").fetchone()[0] == 10
    assert conn.execute("SELECT kind FROM collection_runs ORDER BY id DESC").fetchone()[0] == "mail"
    clock["t"] += timedelta(minutes=21)
    assert w.poll_mail() is None  # processed + archived: nothing pending
    assert conn.execute("SELECT count(*) FROM daily_reports").fetchone()[0] == 0
    # a broken alert is retried at most MAX_ATTEMPTS (3) times
    box.msgs[b"2"] = {"raw": _msg(html="<p>broken</p>", mid="<broken@tm>"), "labels": {"INBOX"}, "gm": "9002"}
    runs = 0
    for _ in range(6):
        clock["t"] += timedelta(minutes=21)
        runs += w.poll_mail() is not None
    assert runs == 3


def test_thirty_day_trash_dry_run_then_on_only_for_verified_processed_alerts(conn, settings):
    p, box = _provider(_msg(), _msg(sender="Bank <a@bank.example.com>", subject="x", mid="<bank@x>"))
    pipeline.run_collection(conn, settings, [p], kind="scheduled", now_fn=_now)
    later = _now() + timedelta(days=31)
    audit = p.record_and_cleanup(conn, later)
    assert audit["trash_due"] == 1 and audit["trashed"] == 0  # dry-run: counted only
    assert "Trash" not in box.msgs[b"1"]["labels"]
    p.trash_mode = "on"
    audit = p.record_and_cleanup(conn, later)
    assert audit["trashed"] == 1 and box.msgs[b"1"]["labels"] == {"Trash"}  # moved to Trash, not deleted
    assert box.msgs[b"2"]["labels"] == {"INBOX"}  # unrelated mail untouched
    assert conn.execute("SELECT trashed_at FROM trademe_messages").fetchone()[0] is not None
    assert p.record_and_cleanup(conn, later)["trashed"] == 0  # idempotent


def test_cli_trademe_check_is_read_only_and_never_prints_links_or_secrets(settings, monkeypatch, capsys):
    import json as _json

    from acf import cli
    from acf.providers import trademe_email

    box = FakeGmail([_msg(), _msg(sender="Someone <x@example.com>", mid="<o@x>")])
    monkeypatch.setattr(trademe_email.imaplib, "IMAP4_SSL", lambda h, port, timeout: box)
    s = replace(settings, trademe_imap_user="alerts@example.com", trademe_imap_password="secret-app-pw")
    monkeypatch.setattr(cli, "get_settings", lambda: s)
    assert cli.main(["trademe-check", "--days", "3"]) == 0
    out = capsys.readouterr().out
    j = _json.loads(out)
    assert j["ok"] and j["alerts"] == 1 and j["listings"] == 10 and j["without_price"] == 4 and box.stores == []
    assert "secret-app-pw" not in out and "alerts@example.com" not in out and "upn=" not in out and "synthetic-" not in out
    assert j["stored_messages"] == [] and j["stored_listings"] == 0  # read-only: the check itself stores nothing
    assert "@tm" not in out  # message ids are not printed
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["trademe-check"]) == 2  # not configured


def test_cli_refresh_runs_refresh_now_and_reads_new_alerts(settings, monkeypatch, capsys):
    import json as _json

    from acf import cli

    p, box = _provider(_msg())
    monkeypatch.setattr(cli, "build_providers", lambda s: [p])
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["refresh"]) == 0
    run = _json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert run["kind"] == "refresh" and run["status"] in ("succeeded", "partial")
    c = db.connect(settings.db_path)
    assert c.execute("SELECT count(*) FROM vehicle_listings WHERE source_id='trademe_email'").fetchone()[0] == 10
    assert c.execute("SELECT count(*) FROM daily_reports").fetchone()[0] == 0  # Refresh Now never sends a report
    c.close()


def test_trash_after_30_days_is_on_by_default_and_only_for_processed_alerts(monkeypatch):
    from acf.config import Settings

    monkeypatch.delenv("ACF_TRADEME_TRASH_MODE", raising=False)
    assert Settings().trademe_trash_mode == "on"


def test_cli_trademe_check_previews_autotrader_alerts_read_only_without_personal_data(settings, monkeypatch, capsys):
    import json as _json

    from acf import cli
    from acf.providers import trademe_email

    at_auth = "mx.google.com; dkim=pass header.i=@autotrader.co.nz; dmarc=pass header.from=autotrader.co.nz"
    html = (
        "<p>Hi owner@example.com, 2 new cars match your search</p>"
        '<a href="https://autotrader.co.nz/used-cars-for-sale/toyota/aqua/1234567?utm=tok&u=99">2019 Toyota Aqua</a>'
        "<p>$18,990 | 45,000 km | Auckland</p>"
    )
    at = _msg(html=html, sender="AutoTrader <alerts@autotrader.co.nz>", subject="New cars for you", auth=at_auth, mid="<a@at>")
    other = _msg(html="<p>x</p>", sender="Spoof <x@autotrader.co.nz.evil.example.com>", subject="s", auth=at_auth, mid="<s@x>")
    box = FakeGmail([_msg(), at, other])
    monkeypatch.setattr(trademe_email.imaplib, "IMAP4_SSL", lambda h, port, timeout: box)
    s = replace(settings, trademe_imap_user="alerts@example.com", trademe_imap_password="secret-app-pw")
    monkeypatch.setattr(cli, "get_settings", lambda: s)
    assert cli.main(["trademe-check", "--days", "3"]) == 0
    out = capsys.readouterr().out
    j = _json.loads(out)["autotrader"]
    assert j["messages"] == 1 and box.stores == []  # read-only; the look-alike domain is ignored
    m = j["samples"][0]
    assert m["sender"] == "alerts@autotrader.co.nz" and m["gmail_auth_pass"] and m["subject"] == "New cars for you"
    assert "autotrader.co.nz/used-cars-for-sale/toyota/aqua/1234567" in m["links"]
    assert "2019 Toyota Aqua" in m["text"] and "$18,990" in m["text"]
    assert "owner@example.com" not in out and "utm=tok" not in out and "secret-app-pw" not in out
