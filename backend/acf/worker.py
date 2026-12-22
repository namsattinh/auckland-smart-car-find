"""Background worker (systemd unit acf-worker): manual refresh jobs + the daily report state machine.

Daily report for Auckland date D (table daily_reports, one row per date => at most one email per date):
  pending -> collecting -> ready -> sending -> sent | skipped | failed ; or missed
Deterministic rules (docs/SCHEDULER.md):
- Delivery instant = configured HH:MM on D in Pacific/Auckland (DST: gap -> shifted forward, repeat -> first).
- Collection starts `lead` minutes earlier; lead = 1.5 x slowest recent run + 5 min, clamped [min, max].
- A report for D is created only if its delivery instant is later than the last settings change, or the
  settings were unchanged (server downtime). Changing the time to one that already passed today moves the
  next delivery to tomorrow; it does not trigger an immediate email.
- While pending/collecting/ready, the delivery instant follows the latest saved time.
- If collection finishes after the delivery instant, the email is sent as soon as results are verified
  (never earlier, never with unverified data); the delay is recorded.
- After a restart: a past-due report is caught up if within ACF_CATCHUP_HOURS, otherwise marked missed.
- Turning automatic updates OFF skips not-yet-sent reports; manual Refresh Now keeps working.
- Manual refresh never sends email.
- Only one collection can run at a time (DB unique index on running jobs; survives restarts).
"""

from __future__ import annotations

import json
import logging
import signal
import sqlite3
import time
import uuid
from datetime import datetime, timedelta

from acf import db, emailer, exclusions, mysearch, pipeline, timeutil
from acf.config import Settings, get_settings
from acf.providers.base import Provider
from acf.providers.registry import build_providers

log = logging.getLogger("acf.worker")
TERMINAL = ("sent", "skipped", "failed", "missed")


def schedule_changed_at(conn: sqlite3.Connection) -> datetime | None:
    """Last time the delivery time or the automatic switch was changed (set by the settings API)."""
    return db.parse_iso(db.kv_get(conn, "schedule_changed_at"))


class JobBusy(RuntimeError):
    pass


def enqueue_refresh(conn: sqlite3.Connection) -> tuple[str, bool]:
    """Queue a manual refresh. Returns (job_id, created). Re-uses a queued/running job (no overlap)."""
    with db.tx(conn):
        r = conn.execute(
            "SELECT id FROM scheduled_jobs WHERE status IN ('queued','running') ORDER BY requested_at LIMIT 1"
        ).fetchone()
        if r:
            return r[0], False
        jid = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO scheduled_jobs(id, kind, status, requested_at, progress) VALUES (?,?,?,?,?)",
            (jid, "manual_refresh", "queued", db.now_iso(), "Queued"),
        )
        return jid, True


def _claim(conn: sqlite3.Connection, jid: str) -> bool:
    try:
        with db.tx(conn):
            cur = conn.execute(
                "UPDATE scheduled_jobs SET status='running', started_at=?, progress='Starting' WHERE id=? AND status='queued'",
                (db.now_iso(), jid),
            )
            return cur.rowcount == 1
    except sqlite3.IntegrityError:  # another job is running
        return False


def recover_after_restart(conn: sqlite3.Connection) -> None:
    """A job marked running when the worker starts was interrupted: fail it (it can be re-requested)."""
    with db.tx(conn):
        conn.execute(
            "UPDATE scheduled_jobs SET status='failed', finished_at=?, error='interrupted by restart' WHERE status='running'",
            (db.now_iso(),),
        )
        conn.execute(
            "UPDATE collection_runs SET status='failed', finished_at=?, error='interrupted by restart' WHERE status='running'",
            (db.now_iso(),),
        )
        conn.execute(
            "UPDATE daily_reports SET status='pending', note='collection interrupted by restart; retrying' WHERE status='collecting'"
        )
        emailer.mark_interrupted(conn)


class Worker:
    def __init__(
        self,
        conn: sqlite3.Connection,
        settings: Settings,
        providers: list[Provider],
        sender: emailer.Sender | None = None,
        now_fn=db.utcnow,
    ):
        self.conn, self.s, self.providers, self.now = conn, settings, providers, now_fn
        self.sender = sender
        self.include_synthetic = any(p.synthetic for p in providers)

    def find_sources(self) -> list:
        """Owner 2026-12-11: once a day, after the daily search and e-mail, add new Auckland dealer sources by itself."""
        from acf import sourcefinder

        if self.include_synthetic or not self.s.source_finder_enabled:
            return []
        day = timeutil.local_date(self.now()).isoformat()
        if sourcefinder.ran_today(self.conn, day):
            return []
        sourcefinder.mark_ran(self.conn, day, self.now())
        added = sourcefinder.Finder(self.conn, self.s, self.providers, self.now).run(
            budget_s=self.s.source_finder_budget_s, max_checks=self.s.source_finder_max_checks
        )
        if added:
            self.providers.extend(added)
            with db.tx(self.conn):
                pipeline.sync_sources(self.conn, added)
        return added

    # ---- jobs ---------------------------------------------------------------------------------
    def run_job(self, jid: str, kind: str, report_date: str | None = None) -> int | None:
        if not _claim(self.conn, jid):
            raise JobBusy("another collection is running")
        from acf.jobs import JobProgress

        names = {p.id: p.name for p in self.providers}
        prog = JobProgress(self.s.db_path, jid, "refresh" if kind == "manual" else "collection", names)
        try:
            # Snapshot saved searches on the owning thread; provider workers only read the snapshot.
            extra_tracked = mysearch.make_tracker(self.conn)
            if kind == "mail":
                # late-arrival Trade Me alerts: ingest only the mailbox (no dealer sites, no email report)
                mail = [p for p in self.providers if hasattr(p, "record_and_cleanup")]
                run_id = pipeline.run_collection(
                    self.conn, self.s, mail, kind="mail", now_fn=self.now, job_progress=prog, extra_tracked=extra_tracked
                )
            elif kind == "manual":
                # Refresh Now: re-check the tracked listings only (no discovery, no full scan, no email)
                run_id = pipeline.recheck_tracked(
                    self.conn, self.s, self.providers, now_fn=self.now, job_progress=prog, extra_tracked=extra_tracked
                )
            else:
                started = self.now()
                from acf import sourcehealth

                run_id = pipeline.run_collection(
                    self.conn,
                    self.s,
                    # retired sources are left out (re-tried weekly); a manual CLI run still uses every source
                    sourcehealth.active(self.conn, self.providers, started) if kind == "scheduled" else self.providers,
                    kind=kind,
                    report_date=report_date,
                    now_fn=self.now,
                    job_progress=prog,
                    extra_tracked=extra_tracked,
                )
                # Shortlist (owner 2026-12-07): checked only with the daily search, inside the same job (one heavy
                # job at a time); cars the search already checked are not fetched twice
                try:
                    from acf import shortlist

                    shortlist.check(self.conn, self.s, self.providers, started, self.now)
                except Exception:
                    log.exception("shortlist re-check failed")
            st = self.conn.execute("SELECT status, error FROM collection_runs WHERE id=?", (run_id,)).fetchone()
            with db.tx(self.conn):
                self.conn.execute(
                    "UPDATE scheduled_jobs SET status=?, finished_at=?, run_id=?, progress='Finished', progress_json=?, error=? WHERE id=?",
                    (st[0], db.now_iso(), run_id, json.dumps(prog.snapshot()), st[1], jid),
                )
            return run_id
        except Exception as e:
            log.exception("job %s failed", jid)
            with db.tx(self.conn):
                self.conn.execute(
                    "UPDATE scheduled_jobs SET status='failed', finished_at=?, error=? WHERE id=?",
                    (db.now_iso(), f"{type(e).__name__}: {e}"[:500], jid),
                )
            return None

    def process_manual(self) -> bool:
        r = self.conn.execute(
            "SELECT id FROM scheduled_jobs WHERE status='queued' AND kind='manual_refresh' ORDER BY requested_at LIMIT 1"
        ).fetchone()
        if not r:
            return False
        try:
            self.run_job(r[0], "manual")
        except JobBusy:
            return False
        return True

    # ---- daily report -------------------------------------------------------------------------
    def _durations(self) -> list[float]:
        rows = self.conn.execute(
            "SELECT started_at, finished_at FROM collection_runs WHERE finished_at IS NOT NULL AND status!='failed' AND kind NOT IN ('quick','refresh','mail','catchup') ORDER BY id DESC LIMIT 7"
        ).fetchall()
        return [(db.parse_iso(f) - db.parse_iso(s)).total_seconds() for s, f in rows][::-1]

    def lead(self) -> timedelta:
        return timedelta(minutes=timeutil.lead_minutes(self._durations(), self.s.min_lead_minutes, self.s.max_lead_minutes))

    def next_scheduled(self) -> dict:
        us = pipeline.user_settings(self.conn)
        now = self.now()
        if not us["auto_enabled"]:
            return {"enabled": False, "next_delivery_utc": None, "next_delivery_local": None}
        d = timeutil.local_date(now)
        row = self.conn.execute("SELECT status FROM daily_reports WHERE report_date=?", (d.isoformat(),)).fetchone()
        today_done = bool(row and row[0] in TERMINAL) or (
            row is None
            and (sc := schedule_changed_at(self.conn)) is not None
            and timeutil.delivery_instant(d, us["delivery_time"]) <= sc
        )
        if row and row[0] not in TERMINAL:
            nxt = timeutil.delivery_instant(d, us["delivery_time"])
            nxt = max(nxt, now) if row[0] in ("collecting", "ready", "sending") else nxt
        else:
            nxt = timeutil.next_delivery(now, us["delivery_time"], today_done=today_done)
        return {
            "enabled": True,
            "next_delivery_utc": db.iso(nxt),
            "next_delivery_local": timeutil.fmt_local(nxt),
            "collection_starts_utc": db.iso(nxt - self.lead()),
        }

    def tick_daily(self) -> str | None:
        now = self.now()
        us = pipeline.user_settings(self.conn)
        d = timeutil.local_date(now)
        ds = d.isoformat()
        delivery = timeutil.delivery_instant(d, us["delivery_time"])
        row = self.conn.execute("SELECT * FROM daily_reports WHERE report_date=?", (ds,)).fetchone()
        if not us["auto_enabled"]:
            if row and row["status"] in ("pending", "ready"):
                self._set(ds, "skipped", note="automatic updates turned off")
            return None
        if row is None:
            changed_at = schedule_changed_at(self.conn)
            if changed_at and delivery <= changed_at:
                return None  # time set after today's slot: next delivery is tomorrow
            if now < delivery - self.lead():
                return None
            if now > delivery + timedelta(hours=self.s.catchup_hours):
                with db.tx(self.conn):
                    self.conn.execute(
                        "INSERT OR IGNORE INTO daily_reports(report_date, delivery_at_utc, status, note, updated_at) VALUES (?,?,?,?,?)",
                        (ds, db.iso(delivery), "missed", "server was unavailable at the scheduled time", db.now_iso()),
                    )
                return "missed"
            with db.tx(self.conn):
                self.conn.execute(
                    "INSERT OR IGNORE INTO daily_reports(report_date, delivery_at_utc, status, updated_at) VALUES (?,?,?,?)",
                    (ds, db.iso(delivery), "pending", db.now_iso()),
                )
            row = self.conn.execute("SELECT * FROM daily_reports WHERE report_date=?", (ds,)).fetchone()
        status = row["status"]
        if status in TERMINAL:
            return status
        if row["delivery_at_utc"] != db.iso(delivery):  # time changed while not yet sent
            with db.tx(self.conn):
                self.conn.execute(
                    "UPDATE daily_reports SET delivery_at_utc=?, updated_at=? WHERE report_date=?",
                    (db.iso(delivery), db.now_iso(), ds),
                )
        if status == "pending" and now >= delivery - self.lead():
            jid = str(uuid.uuid4())
            try:
                with db.tx(self.conn):
                    self.conn.execute(
                        "INSERT INTO scheduled_jobs(id, kind, status, requested_at, progress) VALUES (?,?,?,?,?)",
                        (jid, "scheduled_collection", "queued", db.now_iso(), "Queued"),
                    )
                self._set(ds, "collecting")
                run_id = self.run_job(jid, "scheduled", report_date=ds)
            except JobBusy:
                with db.tx(self.conn):
                    self.conn.execute("DELETE FROM scheduled_jobs WHERE id=? AND status='queued'", (jid,))
                self._set(ds, "pending", note="waiting for a running manual refresh")
                return "pending"
            if run_id is None:
                self._set(ds, "pending", note="collection crashed; will retry")
                return "pending"
            self._set(ds, "ready", run_id=run_id)
            status = "ready"
        if status == "ready" and self.now() >= delivery:
            return self.send_report(ds)
        if status == "sending":
            return self.send_report(ds)
        return status

    def _set(
        self, ds: str, status: str, *, note: str | None = None, run_id: int | None = None, summary: str | None = None
    ) -> None:
        with db.tx(self.conn):
            self.conn.execute(
                "UPDATE daily_reports SET status=?, note=COALESCE(?, note), run_id=COALESCE(?, run_id), "
                "email_summary=COALESCE(?, email_summary), updated_at=? WHERE report_date=?",
                (status, note, run_id, summary, db.now_iso(), ds),
            )

    def send_report(self, ds: str) -> str:
        row = self.conn.execute("SELECT * FROM daily_reports WHERE report_date=?", (ds,)).fetchone()
        run = self.conn.execute("SELECT * FROM collection_runs WHERE id=?", (row["run_id"],)).fetchone()
        if row["status"] == "ready":
            self._set(ds, "sending")
            if run["status"] != "failed":
                self._presend_revalidation()
        sel = pipeline.email_selection(
            self.conn,
            self.s,
            self.now(),
            include_synthetic=self.include_synthetic,
            max_age_minutes=self.s.pre_send_verify_max_age_minutes,
        )
        cars = [pipeline.car_public(c) | {"matched_searches": c.get("matched_searches", [])} for c in sel["confirmed"]]
        mine = [pipeline.car_public(c) | {"matched_searches": c["matched_searches"]} for c in sel["mysearch"]]
        potential = [pipeline.car_public(c) for c in sel["potential"]]
        summary = {"vehicles": len(cars), "mysearch": len(mine), "potential": len(potential)}
        if self.s.email_only_when_confirmed and (run["status"] == "failed" or not (cars or mine)):
            why = "collection failed" if run["status"] == "failed" else "no confirmed or My Car Search match"
            self._set(
                ds,
                "skipped",
                note=f"{why}; no email sent (email only with a verified Confirmed or My Car Search match)",
                summary=json.dumps(summary),
            )
            return "skipped"
        if run["status"] == "failed":
            report = emailer.Report("failure", [], failure_note=run["error"])
        elif cars or mine or potential:
            report = emailer.Report("list", cars, potential=potential, mysearch=mine)
        else:
            report = emailer.Report("none", [])
        if run["status"] == "partial":
            report.partial_note = "Some listing sources could not be checked today; coverage is partial."
        rcpts = emailer.recipients(self.conn)
        delay_min = max(0, int((self.now() - db.parse_iso(row["delivery_at_utc"])).total_seconds() // 60))
        note = f"delivered {delay_min} min after the scheduled time" if delay_min > 5 else None
        if not rcpts:
            self._set(
                ds,
                "skipped",
                note="no email recipients configured",
                summary=json.dumps(summary),
            )
            return "skipped"
        sender = self.sender
        if sender is None:
            if not self.s.email_configured:
                self._set(ds, "failed", note="email sender not configured on the server")
                return "failed"
            sender = emailer.SmtpSender(self.s)
        summ = emailer.deliver(self.conn, ds, report, self.s.smtp_from or "acf@localhost", sender, self.s.email_max_attempts)
        if emailer.pending_retries(self.conn, ds, self.s.email_max_attempts):
            self._set(ds, "sending", note="some deliveries failed; retrying", summary=json.dumps(summ))
            return "sending"
        final = "sent" if (summ["accepted"] + summ["skipped_already"]) > 0 or summ["unknown"] else "failed"
        summ.update(summary)
        summ["kind"] = report.kind
        self._set(ds, final, note=note, summary=json.dumps(summ))
        return final

    def _presend_revalidation(self) -> None:
        """Re-check every listing that will be emailed (within 60 min before sending); if one is gone, the listing
        moving up is checked too (a few rounds). Listings not re-verified in time are left out of the email."""
        checked: set[int] = set()
        for _round in range(4):
            sel = pipeline.email_selection(self.conn, self.s, self.now(), include_synthetic=self.include_synthetic)
            todo = [r["id"] for grp in sel.values() for r in grp if r["id"] not in checked]
            if not todo:
                return
            pipeline.revalidate_listings(self.conn, self.s, self.providers, todo, self.now)
            checked.update(todo)

    # ---- Trade Me late-arrival poll -------------------------------------------------------------------
    def poll_mail(self) -> str | None:
        """Every ACF_TRADEME_POLL_MIN minutes: header-only check of the alert mailbox; when a genuine, unprocessed
        Trade Me alert is waiting (e.g. it arrived after the daily run), ingest it at once. Failed alerts are retried
        at most MAX_ATTEMPTS times. Never sends an email report."""
        mail = [p for p in self.providers if hasattr(p, "pending_count")]
        if not mail:
            return None
        now = self.now()
        last = db.parse_iso(db.kv_get(self.conn, "trademe_last_poll"))
        if last is not None and (now - last).total_seconds() < self.s.trademe_poll_minutes * 60:
            return None
        if self.conn.execute("SELECT 1 FROM scheduled_jobs WHERE status IN ('queued','running')").fetchone():
            return None
        try:
            pending = sum(p.pending_count(self.conn) for p in mail)
            result = {"at": db.iso(now), "pending": pending}
        except Exception as e:  # noqa: BLE001 - mailbox down: try again next poll
            pending, result = 0, {"at": db.iso(now), "error": type(e).__name__}
        with db.tx(self.conn):
            db.kv_set(self.conn, "trademe_last_poll", db.iso(now))
            db.kv_set(self.conn, "trademe_last_poll_result", result)
        if not pending:
            return None
        jid = str(uuid.uuid4())
        with db.tx(self.conn):
            self.conn.execute(
                "INSERT INTO scheduled_jobs(id, kind, status, requested_at, progress) VALUES (?,?,?,?,?)",
                (jid, "mail_poll", "queued", db.now_iso(), "Queued"),
            )
        try:
            self.run_job(jid, "mail")
        except JobBusy:
            return None
        return jid

    # ---- idle-time catch-up re-check (owner 2026-12-22) -----------------------------------------------
    def catch_up(self) -> int | None:
        """Every ACF_CATCHUP_MIN minutes, when no job is queued or running and the daily search is not due within the
        next hour: re-check a small batch of tracked cars whose last check is getting old (oldest first, a few per
        source, same polite client and rate limits). Cars that newly match after a filter change are re-checked
        within minutes instead of waiting for the next daily search. Never sends e-mail; hidden from History."""
        if self.s.catchup_minutes <= 0:
            return None
        now = self.now()
        last = db.parse_iso(db.kv_get(self.conn, "catchup_last"))
        if last is not None and (now - last).total_seconds() < self.s.catchup_minutes * 60:
            return None
        if self.conn.execute("SELECT 1 FROM scheduled_jobs WHERE status IN ('queued','running')").fetchone():
            return None
        nxt = db.parse_iso((self.next_scheduled() or {}).get("collection_starts_utc"))
        if nxt is not None and timedelta(0) <= nxt - now < timedelta(hours=1):
            return None  # the daily search is about to start: leave the sources to it
        with db.tx(self.conn):
            db.kv_set(self.conn, "catchup_last", db.iso(now))
        extra = mysearch.make_tracker(self.conn)
        due = pipeline.stale_tracked(self.conn, self.s, self.providers, extra, now)
        if not due:
            return None
        return pipeline.recheck_tracked(
            self.conn, self.s, self.providers, now_fn=self.now, extra_tracked=extra, only=due, kind="catchup"
        )

    def tick(self) -> None:
        self.process_manual()
        status = None
        try:
            status = self.tick_daily()
        except Exception:
            log.exception("daily tick failed")
        try:
            if status in TERMINAL:
                self.find_sources()
        except Exception:
            log.exception("source finder failed")
        try:
            self.poll_mail()
        except Exception:
            log.exception("mail poll failed")
        try:
            self.catch_up()
        except Exception:
            log.exception("catch-up re-check failed")


def main() -> None:  # pragma: no cover - exercised on the VM
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = get_settings()
    conn = db.connect(s.db_path)
    db.migrate(conn)
    recover_after_restart(conn)
    w = Worker(conn, s, build_providers(s, conn))
    if pipeline.apply_new_knowledge(conn, s, w.providers, db.utcnow()):
        log.info("knowledge or rules changed: all listings re-scored with the full evaluation")
    stop = {"flag": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))
    log.info("worker started")
    last_retry = datetime.min
    while not stop["flag"]:
        w.tick()
        if db.utcnow().replace(tzinfo=None) - last_retry > timedelta(hours=24):
            pipeline_retention(conn, s)
            last_retry = db.utcnow().replace(tzinfo=None)
        time.sleep(s.worker_poll_s)


def pipeline_retention(conn: sqlite3.Connection, s: Settings) -> None:
    cutoff = db.iso(db.utcnow() - timedelta(days=s.retention_days))
    with db.tx(conn):
        conn.execute("DELETE FROM listing_verifications WHERE checked_at < ?", (cutoff,))
        conn.execute(
            "DELETE FROM vehicle_listings WHERE status IN ('sold','expired','withdrawn') AND last_checked_at < ?", (cutoff,)
        )
        conn.execute("DELETE FROM application_events WHERE at < ?", (cutoff,))
        conn.execute("DELETE FROM enrollment_codes WHERE expires_at < ?", (cutoff,))
    exclusions.purge_expired(conn)  # listing limit (owner 2026-12-11): delete cars older than the limit


if __name__ == "__main__":  # pragma: no cover
    main()
