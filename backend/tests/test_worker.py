"""Scheduler / daily report state machine with a simulated clock (Auckland = UTC+13 in December)."""

import json
from dataclasses import replace
from datetime import UTC, datetime

from acf import db, worker
from tests.test_email import FakeSender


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
    assert report(conn)["status"] == "skipped" and "no confirmed matches" in report(conn)["note"]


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


# ---- Refresh Now = quick check of the shown cars (owner choice A, 2026-12-01) ---------------------
def _quick_site():
    from acf.providers.fixture import FixtureProvider
    from acf.synthetic import SyntheticSite
    from tests.conftest import good_car

    cars = [good_car("1")] + [
        good_car(
            str(i),
            make="Mitsubishi",
            model="Outlander",
            fuel="PHEV",
            km=40000 + i * 7000,
            features=["Cruise Control"],
            description="",
        )
        for i in range(2, 6)
    ]  # 1 confirmed + 4 potential (distinct odometers -> distinct vehicles)
    site = SyntheticSite(cars)
    return site, FixtureProvider(site)


def _refresh(conn, w):
    jid, _ = worker.enqueue_refresh(conn)
    w.tick()
    return conn.execute("SELECT status, run_id FROM scheduled_jobs WHERE id=?", (jid,)).fetchone()


def test_refresh_now_rechecks_only_the_shown_cars(conn, settings, clock):
    from acf import pipeline

    settings = replace(settings, potential_shown=2)
    site, provider = _quick_site()
    w = mk(conn, settings, provider, clock)
    first = _refresh(conn, w)  # no full search yet -> full search
    assert conn.execute("SELECT kind FROM collection_runs WHERE id=?", (first[1],)).fetchone()[0] == "manual"
    site.requests.clear()
    clock.advance(minutes=30)
    j = _refresh(conn, w)
    run = conn.execute("SELECT * FROM collection_runs WHERE id=?", (j[1],)).fetchone()
    assert j[0] == "succeeded" and run["kind"] == "quick"
    car_pages = [r for r in site.requests if r.startswith("/car/")]
    assert "/sitemap-inventory.xml" not in site.requests  # no full discovery
    assert len(car_pages) == 1 + settings.potential_shown  # the confirmed car + the 2 closest potential
    assert run["confirmed_matches"] == 1
    assert pipeline.last_full_search(conn) is not None


def test_refresh_now_checks_the_next_car_when_a_shown_one_is_gone(conn, settings, clock):
    from acf import pipeline

    settings = replace(settings, potential_shown=2)
    site, provider = _quick_site()
    w = mk(conn, settings, provider, clock)
    _refresh(conn, w)
    shown = pipeline.current_lists(conn, settings, clock(), include_synthetic=True)
    gone = shown["potential"][0]["source_listing_id"]
    site.cars[gone].state = "sold"
    site.requests.clear()
    clock.advance(minutes=30)
    j = _refresh(conn, w)
    assert j[0] == "succeeded"
    after = pipeline.current_lists(conn, settings, clock(), include_synthetic=True)
    assert gone not in {c["source_listing_id"] for c in after["potential"]}
    assert len([r for r in site.requests if r.startswith("/car/")]) == 4  # 3 shown + the car that moved up
    assert conn.execute("SELECT removed_listings FROM collection_runs WHERE id=?", (j[1],)).fetchone()[0] == 1


def test_refresh_now_runs_a_full_search_when_the_last_one_is_too_old(conn, settings, clock):
    site, provider = _quick_site()
    w = mk(conn, settings, provider, clock)
    _refresh(conn, w)
    clock.advance(hours=settings.verify_max_age_hours + 1)
    site.requests.clear()
    j = _refresh(conn, w)
    assert conn.execute("SELECT kind FROM collection_runs WHERE id=?", (j[1],)).fetchone()[0] == "manual"
    assert "/sitemap-inventory.xml" in site.requests


def test_quick_checks_do_not_shorten_the_daily_lead_time(conn, settings, clock):
    site, provider = _quick_site()
    w = mk(conn, settings, provider, clock)
    _refresh(conn, w)
    for _ in range(8):
        clock.advance(minutes=5)
        _refresh(conn, w)
    assert len(w._durations()) == 1  # only the full search counts
