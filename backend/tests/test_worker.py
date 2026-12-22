"""Scheduler / daily report state machine with a simulated clock (Auckland = UTC+13 in December)."""

import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from acf import db, worker
from tests.test_email import FakeSender


@pytest.fixture(autouse=True)
def eight_oclock(conn):
    """These scenarios were written for an 08:00 delivery (default 05:00 since 2026-12-11)."""
    conn.execute("UPDATE user_settings SET delivery_time='08:00' WHERE id=1")


def mk(conn, settings, provider, clock, sender=None):
    return worker.Worker(conn, settings, [provider], sender=sender or FakeSender(), now_fn=clock)


def rcpt(conn, *emails):
    for e in emails:
        conn.execute("INSERT INTO email_recipients(email, created_at) VALUES (?, 'x')", (e,))


def report(conn, d="2026-12-02"):
    return conn.execute("SELECT * FROM daily_reports WHERE report_date=?", (d,)).fetchone()


def test_full_day_collect_then_send_once(conn, settings, provider, clock):
    rcpt(conn, "a@example.com", "b@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    w.tick()  # 06:00 NZDT: too early (default lead 45 min before 08:00)
    assert report(conn) is None
    clock.t = datetime(2026, 12, 1, 18, 20, tzinfo=UTC)  # 07:20
    w.tick()
    assert report(conn)["status"] == "ready" and s.sent == []  # collected, not sent before 08:00
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)  # 08:00
    w.tick()
    assert report(conn)["status"] == "sent" and len(s.sent) == 2
    for _ in range(3):
        clock.advance(minutes=10)
        w.tick()
    assert len(s.sent) == 2  # never a second email for the same date
    body = s.sent[0].get_body(("plain",)).get_content()
    assert "Toyota RAV4" in body and "Link: https://synthetic.acf.test/car/20001/" in body


def test_new_delivery_time_is_used(conn, settings, provider, clock):
    conn.execute("UPDATE user_settings SET delivery_time='07:30'")
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 18, 29, tzinfo=UTC)  # 07:29
    w.tick()
    assert s.sent == []
    clock.t = datetime(2026, 12, 1, 18, 30, tzinfo=UTC)  # 07:30
    w.tick()
    assert len(s.sent) == 1
    assert w.next_scheduled()["next_delivery_local"].startswith("2026-12-03 07:30")


def test_schedule_changed_to_past_time_moves_to_tomorrow(conn, settings, provider, clock):
    clock.t = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)  # 10:00 NZDT
    conn.execute("UPDATE user_settings SET delivery_time='09:00'")
    db.kv_set(conn, "schedule_changed_at", db.iso(clock.t))
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    w.tick()
    assert report(conn) is None and s.sent == []
    assert w.next_scheduled()["next_delivery_local"].startswith("2026-12-03 09:00")


def test_time_change_while_collecting_follows_new_time(conn, settings, provider, clock):
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 18, 20, tzinfo=UTC)  # 07:20 -> ready for 08:00
    w.tick()
    conn.execute("UPDATE user_settings SET delivery_time='08:30'")
    clock.t = datetime(2026, 12, 1, 19, 5, tzinfo=UTC)  # 08:05
    w.tick()
    assert s.sent == [] and report(conn)["delivery_at_utc"] == "2026-12-01T19:30:00Z"
    clock.t = datetime(2026, 12, 1, 19, 30, tzinfo=UTC)
    w.tick()
    assert len(s.sent) == 1


def test_auto_off_skips_and_manual_still_works(conn, settings, provider, clock):
    conn.execute("UPDATE user_settings SET auto_enabled=0")
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    assert report(conn) is None and s.sent == []
    assert w.next_scheduled()["enabled"] is False
    jid, created = worker.enqueue_refresh(conn)
    w.tick()
    j = conn.execute("SELECT status FROM scheduled_jobs WHERE id=?", (jid,)).fetchone()
    assert created and j[0] == "succeeded" and s.sent == []  # manual refresh never emails


def test_turning_auto_off_after_collection_skips_email(conn, settings, provider, clock):
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 18, 20, tzinfo=UTC)
    w.tick()
    conn.execute("UPDATE user_settings SET auto_enabled=0")
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    assert report(conn)["status"] == "skipped" and s.sent == []


def test_no_recipients_still_updates_list(conn, settings, provider, clock):
    w = mk(conn, settings, provider, clock)
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    r = report(conn)
    assert r["status"] == "skipped" and "no email recipients" in r["note"]
    assert conn.execute("SELECT COUNT(*) FROM collection_runs WHERE status='succeeded'").fetchone()[0] == 1


def test_collection_failure_sends_no_email_by_default(conn, settings, site, provider, clock):
    site.sitemap_ok = False
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    assert s.sent == []
    r = report(conn)
    assert r["status"] == "skipped" and "collection failed; no email sent" in r["note"]


def test_collection_failure_notice_when_owner_rule_disabled(conn, settings, site, provider, clock):
    site.sitemap_ok = False
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, replace(settings, email_only_when_confirmed=False), provider, clock, s)
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    body = s.sent[0].get_body(("plain",)).get_content()
    assert "collection failed" in body and "No matching vehicles found today" not in body
    assert json.loads(report(conn)["email_summary"])["kind"] == "failure"


def test_no_matches_sends_no_email(conn, settings, site, provider, clock):
    site.cars["20001"].place = "Riccarton, Christchurch"  # outside Auckland -> rejected
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    assert s.sent == []
    assert report(conn)["status"] == "skipped" and "no confirmed or My Car Search match" in report(conn)["note"]


def test_no_matches_message_when_owner_rule_disabled(conn, settings, site, provider, clock):
    site.cars["20001"].place = "Riccarton, Christchurch"
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, replace(settings, email_only_when_confirmed=False), provider, clock, s)
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    assert s.sent[0].get_body(("plain",)).get_content().strip() == "No matching vehicles found today."


def test_listing_sold_between_collection_and_send_is_excluded(conn, settings, site, provider, clock):
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 18, 20, tzinfo=UTC)
    w.tick()
    site.cars["20001"].state = "sold"
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    assert s.sent == []  # the only confirmed car sold before sending -> nothing confirmed -> no email
    assert report(conn)["status"] == "skipped"


def test_downtime_catch_up_and_missed(conn, settings, provider, clock):
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 22, 0, tzinfo=UTC)  # 11:00, server was down at 08:00
    w.tick()
    assert report(conn)["status"] == "sent" and len(s.sent) == 1
    clock.t = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)  # 23:00 on 3 Dec: 15 h late (> 12 h catch-up)
    w.tick()
    assert report(conn, "2026-12-03")["status"] == "missed" and len(s.sent) == 1


def test_restart_recovery_and_overlap_prevention(conn, settings, provider, clock):
    conn.execute("INSERT INTO scheduled_jobs(id, kind, status, requested_at) VALUES ('j1','manual_refresh','running','x')")
    import sqlite3

    import pytest

    with pytest.raises(sqlite3.IntegrityError):  # DB-level: two running jobs impossible
        conn.execute("INSERT INTO scheduled_jobs(id, kind, status, requested_at) VALUES ('j2','manual_refresh','running','x')")
    jid, created = worker.enqueue_refresh(conn)
    assert (jid, created) == ("j1", False)  # Refresh Now while running re-uses the running job
    worker.recover_after_restart(conn)
    assert conn.execute("SELECT status FROM scheduled_jobs WHERE id='j1'").fetchone()[0] == "failed"
    jid2, created2 = worker.enqueue_refresh(conn)
    assert created2 and jid2 != "j1"


def test_scheduled_waits_for_running_manual_job(conn, settings, provider, clock):
    conn.execute("INSERT INTO scheduled_jobs(id, kind, status, requested_at) VALUES ('busy','manual_refresh','running','x')")
    rcpt(conn, "a@example.com")
    w = mk(conn, settings, provider, clock)
    clock.t = datetime(2026, 12, 1, 18, 20, tzinfo=UTC)
    w.tick()
    assert report(conn)["status"] == "pending"
    conn.execute("UPDATE scheduled_jobs SET status='succeeded' WHERE id='busy'")
    w.tick()
    assert report(conn)["status"] == "ready"


def test_settings_persist_across_restart(conn, settings):
    conn.execute("UPDATE user_settings SET max_price_nzd=35000, delivery_time='07:30', auto_enabled=0")
    conn.close()
    c2 = db.connect(settings.db_path)
    db.migrate(c2)  # re-running migrations must not reset settings
    r = c2.execute("SELECT max_price_nzd, delivery_time, auto_enabled FROM user_settings").fetchone()
    assert tuple(r) == (35000, "07:30", 0)
    c2.close()


def test_dst_start_day_schedule(conn, settings, provider):
    from tests.conftest import Clock

    conn.execute("UPDATE user_settings SET delivery_time='02:30'")  # nonexistent on 2026-09-27
    rcpt(conn, "a@example.com")
    s = FakeSender()
    clk = Clock(datetime(2026, 9, 26, 13, 0, tzinfo=UTC))  # 01:00 NZST 27 Sep
    w = mk(conn, settings, provider, clk, s)
    w.tick()
    assert s.sent == []
    clk.t = datetime(2026, 9, 26, 14, 30, tzinfo=UTC)  # = 03:30 NZDT (shifted forward)
    w.tick()
    assert len(s.sent) == 1 and report(conn, "2026-09-27")["delivery_at_utc"] == "2026-09-26T14:30:00Z"


def test_potential_only_sends_no_email_by_default(conn, settings, site, provider, clock):
    site.cars["20001"].features = ["Cruise Control"]  # equipment not evidenced -> potential
    site.cars["20001"].description = ""
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    assert s.sent == []
    assert json.loads(report(conn)["email_summary"])["potential"] == 1


def test_potential_only_email_has_sections_when_owner_rule_disabled(conn, settings, site, provider, clock):
    site.cars["20001"].features = ["Cruise Control"]
    site.cars["20001"].description = ""
    rcpt(conn, "a@example.com")
    s = FakeSender()
    w = mk(conn, replace(settings, email_only_when_confirmed=False), provider, clock, s)
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w.tick()
    body = s.sent[0].get_body(("plain",)).get_content()
    assert "No confirmed matches today." in body and "POTENTIAL MATCHES - NOT FULLY VERIFIED" in body
    assert "Toyota RAV4" in body
    assert json.loads(report(conn)["email_summary"])["potential"] == 1


# ---- Refresh Now = re-check of every tracked listing, no discovery (docs/REQUIREMENTS.md §9) -----------
def _site():
    from acf.providers.fixture import FixtureProvider
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    cars = [good_car("1")] + [
        good_car(
            str(i),
            make="Mitsubishi",
            model="Outlander",
            fuel="PHEV",
            km=40000 + i * 3000,
            features=["Cruise Control"],
            description="",
        )
        for i in range(2, 15)
    ]  # 1 confirmed + 13 potential (more than the 10 shown)
    cars.append(good_car("90", model="Hilux", body="Double Cab, Ute", fuel="Diesel"))  # permanently out -> untracked
    site = SyntheticSite(cars)
    return site, FixtureProvider(site)


def _refresh(conn, w):
    jid, _ = worker.enqueue_refresh(conn)
    w.tick()
    return conn.execute("SELECT * FROM scheduled_jobs WHERE id=?", (jid,)).fetchone()


def _search(conn, settings, provider, clock):
    from acf import pipeline

    return pipeline.run_collection(conn, settings, [provider], kind="scheduled", now_fn=clock)


def test_refresh_now_rechecks_all_tracked_listings_but_never_discovers(conn, settings, clock):
    from tests.conftest import good_car

    site, provider = _site()
    _search(conn, settings, provider, clock)
    site.cars["99"] = good_car("99")  # a NEW listing appears on the website
    site.requests.clear()
    clock.advance(minutes=30)
    s = FakeSender()
    w = mk(conn, settings, provider, clock, s)
    rcpt(conn, "a@example.com")
    job = _refresh(conn, w)
    run = conn.execute("SELECT * FROM collection_runs WHERE id=?", (job["run_id"],)).fetchone()
    assert job["status"] == "succeeded" and run["kind"] == "refresh"
    assert "/sitemap-inventory.xml" not in site.requests  # no list/search page, no discovery
    assert conn.execute("SELECT count(*) FROM vehicle_listings WHERE source_listing_id='99'").fetchone()[0] == 0
    pages = {r.split("/")[2] for r in site.requests if r.startswith("/car/")}
    assert pages == {str(i) for i in range(1, 15)}  # every tracked listing (not only the 11 shown), not the hatchback
    assert run["checked"] == 14 and s.sent == []  # Refresh Now never emails


def test_refresh_now_updates_price_expires_sold_and_keeps_temporary_errors_unverified(conn, settings, clock):
    site, provider = _site()
    _search(conn, settings, provider, clock)
    site.cars["2"].price = 20000  # price change
    site.cars["3"].state = "sold"
    site.cars["4"].state = "error"  # temporary failure on the website
    clock.advance(minutes=30)
    job = _refresh(conn, mk(conn, settings, provider, clock))
    run = conn.execute("SELECT * FROM collection_runs WHERE id=?", (job["run_id"],)).fetchone()
    q = lambda sid: conn.execute("SELECT status, price_nzd FROM vehicle_listings WHERE source_listing_id=?", (sid,)).fetchone()  # noqa: E731
    assert q("2")["price_nzd"] == 20000 and q("3")["status"] == "sold" and q("4")["status"] != "sold"
    assert run["removed_listings"] == 1 and run["changed"] >= 1 and run["errors"] >= 1
    detail = json.loads(job["progress_json"])
    src = detail["sources"]["fixture"]
    assert src["expired"] == 1 and src["errors"] >= 1 and src["changed"] >= 1 and detail["phase"] == "finished"


def test_refresh_now_on_a_failing_source_reports_failure_not_success(conn, settings, clock):
    site, provider = _site()
    _search(conn, settings, provider, clock)

    def boom(*_a, **_k):
        raise RuntimeError("source down")

    provider.fetch = boom
    clock.advance(minutes=30)
    job = _refresh(conn, mk(conn, settings, provider, clock))
    run = conn.execute("SELECT * FROM collection_runs WHERE id=?", (job["run_id"],)).fetchone()
    assert run["errors"] == 14 and conn.execute("SELECT count(*) FROM vehicle_listings WHERE status='sold'").fetchone()[0] == 0


def test_duplicate_refresh_requests_follow_the_same_job(conn, settings, clock):
    a, created_a = worker.enqueue_refresh(conn)
    b, created_b = worker.enqueue_refresh(conn)
    assert a == b and created_a and not created_b


def test_scheduled_search_discovers_new_listings_and_skips_unchanged_untracked(conn, settings, clock):
    from tests.conftest import good_car

    site, provider = _site()
    _search(conn, settings, provider, clock)
    site.cars["99"] = good_car("99")
    site.requests.clear()
    clock.advance(hours=24)
    _search(conn, settings, provider, clock)
    assert conn.execute("SELECT count(*) FROM vehicle_listings WHERE source_listing_id='99'").fetchone()[0] == 1
    assert "/car/90/" not in " ".join(site.requests)  # permanently out (hatchback) -> not re-fetched while still listed


def test_quick_or_refresh_runs_do_not_shorten_the_daily_lead_time(conn, settings, clock):
    site, provider = _site()
    _search(conn, settings, provider, clock)
    w = mk(conn, settings, provider, clock)
    for _ in range(5):
        clock.advance(minutes=5)
        _refresh(conn, w)
    assert len(w._durations()) == 1  # only the automatic search counts


def test_daily_collection_rechecks_existing_custom_search_listing(conn, settings, clock):
    from acf import mysearch, pipeline
    from acf.providers.fixture import FixtureProvider
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    car = good_car(make="Mazda", model="CX-5", variant="25S", fuel="Petrol", colour="RED")
    site = SyntheticSite([car])
    provider = FixtureProvider(site)
    pipeline.run_collection(conn, settings, [provider], kind="scheduled", now_fn=clock)
    row = conn.execute("SELECT classification FROM vehicle_matching_results").fetchone()
    assert row[0] == "rejected"
    mysearch.save(conn, {"name": "Custom Mazda", "make": "Mazda"})
    car.price = 24000
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    w = mk(conn, settings, provider, clock)
    w.tick()
    run = conn.execute("SELECT status, error FROM collection_runs ORDER BY id DESC LIMIT 1").fetchone()
    assert run[0] == "succeeded", run[1]
    assert conn.execute("SELECT price_nzd FROM vehicle_listings").fetchone()[0] == 24000


def test_source_finder_runs_once_after_the_daily_email(conn, settings, provider, clock, monkeypatch):
    from acf import sourcefinder

    calls = []

    class F:
        def __init__(self, *a, **k):
            pass

        def run(self, **k):
            calls.append(k)
            return []

    monkeypatch.setattr(sourcefinder, "Finder", F)
    rcpt(conn, "a@example.com")
    w = mk(conn, settings, provider, clock)
    w.include_synthetic = False  # the fixture provider is synthetic; production sources are not
    clock.t = datetime(2026, 12, 1, 18, 20, tzinfo=UTC)  # 07:20: collected, e-mail not yet due
    w.tick()
    assert calls == []
    clock.t = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)  # 08:00: sent -> finder runs
    w.tick()
    clock.advance(minutes=10)
    w.tick()
    assert len(calls) == 1 and calls[0]["max_checks"] == settings.source_finder_max_checks


def test_idle_catch_up_rechecks_ageing_tracked_cars_only_when_free(conn, settings, provider, clock):
    """Owner 2026-12-22: use the idle time between daily searches to re-check tracked cars whose last check is getting
    old, so cars that newly match after a filter change appear within minutes. Hidden from History, never e-mails."""
    from acf import pipeline

    pipeline.run_collection(conn, settings, [provider], kind="manual", now_fn=clock)
    w = mk(conn, settings, provider, clock)
    db.kv_set(conn, "catchup_last", db.iso(clock()))
    assert w.catch_up() is None  # too soon since the last catch-up
    clock.advance(minutes=20)
    assert w.catch_up() is None  # nothing is old enough yet
    clock.advance(hours=20)
    old = dict(conn.execute("SELECT source_listing_id, verified_at FROM vehicle_listings").fetchall())
    conn.execute(
        "INSERT INTO scheduled_jobs(id, kind, status, requested_at) VALUES ('j1','manual','running',?)", (db.iso(clock()),)
    )
    assert w.catch_up() is None  # the worker is busy
    conn.execute("DELETE FROM scheduled_jobs")
    run = w.catch_up()
    assert run is not None
    assert conn.execute("SELECT kind FROM collection_runs WHERE id=?", (run,)).fetchone()[0] == "catchup"
    new = dict(conn.execute("SELECT source_listing_id, verified_at FROM vehicle_listings").fetchall())
    rechecked = [k for k in old if new[k] != old[k]]
    assert rechecked and len(rechecked) <= settings.catchup_per_source
    assert conn.execute("SELECT count(*) FROM daily_reports").fetchone()[0] == 0  # no e-mail
    from fastapi.testclient import TestClient

    from acf.api import create_app

    runs = TestClient(create_app(settings)).get("/api/v1/history").json()["runs"]
    assert runs and all(r["kind"] != "catchup" for r in runs)  # hidden from History
    assert w.catch_up() is None  # next one only after ACF_CATCHUP_MIN minutes
