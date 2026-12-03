"""Daily email: compact list, exactly six fields per vehicle, HTML + plain-text, one message per recipient.

Delivery states per recipient (email_deliveries):
- sending  : recorded BEFORE the SMTP transaction (crash-safe marker)
- accepted : the SMTP server accepted the message (this is NOT proof of inbox delivery)
- failed   : the server rejected it or the connection failed before acceptance (retried up to N times)
- unknown  : the process stopped mid-send; never re-sent automatically, to avoid duplicates
"""

from __future__ import annotations

import html
import smtplib
import sqlite3
import ssl
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate
from typing import Protocol

from acf import db
from acf.config import Settings

SUBJECT = "Auckland Smart Car Finder - Daily Vehicle List"


def _money(v: int | None) -> str:
    return "unknown" if v is None else f"NZD ${v:,}"


def _km(v: int | None) -> str:
    return "unknown" if v is None else f"{v:,} km"


def _price(c: dict) -> str:
    # Upgrade 2026-12-01: the advertised price is shown as advertised; on-road costs are only described
    if c.get("price_source") == "owner":
        return _money(c["price_nzd"]) + " (entered by you from the Trade Me page; on-road costs not stated)"
    if c.get("price_includes_orc"):
        return _money(c["price_nzd"]) + " (advertised; incl. on-road costs)"
    if c.get("orc_nzd"):
        return _money(c["price_nzd"]) + f" (advertised; on-road costs {_money(c['orc_nzd'])} extra)"
    return _money(c["price_nzd"]) + " (advertised; on-road costs not stated)"


def vehicle_lines(c: dict) -> list[tuple[str, str]]:
    """The six owner-specified fields, in order. Nothing else."""
    return [
        ("", c["name"]),
        ("Odometer", _km(c["odometer_km"])),
        ("Fuel", c["fuel"] or "unknown"),
        ("Year", str(c["year"])),
        ("Price", _price(c)),
        ("Link", c["url"]),
    ]


CONFIRMED_TITLE = "CONFIRMED MATCHES"
POTENTIAL_TITLE = "POTENTIAL MATCHES - NOT FULLY VERIFIED"
MYSEARCH_TITLE = "MY CAR SEARCH MATCHES"
MYSEARCH_NOTE = "Results of your own saved searches. They do not mean the car meets the automatic criteria."
POTENTIAL_NOTE = (
    "These listings were verified as currently advertised, but at least one mandatory item (equipment or "
    "on-road costs) is not yet confirmed. Please check with the seller."
)


@dataclass
class Report:
    kind: str  # list | none | failure
    cars: list[dict]  # confirmed
    partial_note: str | None = None
    failure_note: str | None = None
    potential: list[dict] = field(default_factory=list)
    mysearch: list[dict] = field(default_factory=list)


def _section(t: list[str], h: list[str], cars: list[dict]) -> None:
    for c in cars:
        lines = vehicle_lines(c)
        t.append(lines[0][1])
        t.extend(f"{k}: {v}" for k, v in lines[1:])
        ms = c.get("matched_searches") or []
        if ms:  # a car matching several saved searches keeps every matched rule
            t.append("Saved searches: " + ", ".join(ms))
        t.append("")
        url = html.escape(c["url"], quote=True)
        h.append(
            f"<p style='margin:0 0 16px 0'><b>{html.escape(lines[0][1])}</b><br>"
            + "<br>".join(f"{k}: {html.escape(v)}" for k, v in lines[1:5])
            + f'<br>Link: <a href="{url}">{url}</a>'
            + (f"<br><span style='color:#555'>Saved searches: {html.escape(', '.join(ms))}</span>" if ms else "")
            + "</p>"
        )


def render(report: Report) -> tuple[str, str]:
    """Return (plain_text, html)."""
    t: list[str] = []
    h: list[str] = ['<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#111">']
    if report.kind == "failure":
        msg = "Today's vehicle collection failed, so no verified list is available. This is not a 'no vehicles' result."
        t.append(msg)
        h.append(f"<p>{html.escape(msg)}</p>")
        if report.failure_note:
            t.append(f"Details: {report.failure_note}")
            h.append(f"<p style='color:#555'>Details: {html.escape(report.failure_note)}</p>")
    elif report.kind == "none" or not (report.cars or report.potential or report.mysearch):
        t.append("No matching vehicles found today.")
        h.append("<p>No matching vehicles found today.</p>")
    else:
        t += [CONFIRMED_TITLE, ""]
        h.append(f"<h3 style='margin:8px 0'>{CONFIRMED_TITLE}</h3>")
        if report.cars:
            _section(t, h, report.cars)
        else:
            t += ["No confirmed matches today.", ""]
            h.append("<p>No confirmed matches today.</p>")
        if report.mysearch:
            t += [MYSEARCH_TITLE, MYSEARCH_NOTE, ""]
            h.append(
                f"<h3 style='margin:16px 0 4px 0'>{MYSEARCH_TITLE}</h3><p style='color:#555'>{html.escape(MYSEARCH_NOTE)}</p>"
            )
            _section(t, h, report.mysearch)
        if report.potential:
            t += [POTENTIAL_TITLE, POTENTIAL_NOTE, ""]
            h.append(
                f"<h3 style='margin:16px 0 4px 0'>{POTENTIAL_TITLE}</h3><p style='color:#555'>{html.escape(POTENTIAL_NOTE)}</p>"
            )
            _section(t, h, report.potential)
    if report.partial_note and report.kind != "failure":
        t.append(f"Note: {report.partial_note}")
        h.append(f"<p style='color:#555'>Note: {html.escape(report.partial_note)}</p>")
    h.append("</div>")
    return "\n".join(t).strip() + "\n", "".join(h)


def build_message(report: Report, sender: str, recipient: str, message_id: str) -> EmailMessage:
    text, body = render(report)
    m = EmailMessage()
    m["Subject"] = SUBJECT
    m["From"] = sender
    m["To"] = recipient  # one recipient per message: addresses never exposed to each other
    m["Date"] = formatdate(localtime=False)
    m["Message-ID"] = message_id
    m.set_content(text)
    m.add_alternative(body, subtype="html")
    return m


class Sender(Protocol):
    def send(self, msg: EmailMessage) -> None: ...


class SmtpSender:
    def __init__(self, s: Settings):
        if not s.email_configured:
            raise RuntimeError("email sender is not configured")
        self.s = s

    def send(self, msg: EmailMessage) -> None:
        ctx = ssl.create_default_context()
        if self.s.smtp_port == 465:
            with smtplib.SMTP_SSL(self.s.smtp_host, self.s.smtp_port, context=ctx, timeout=30) as c:
                c.login(self.s.smtp_user, self.s.smtp_password)  # type: ignore[arg-type]
                c.send_message(msg)
        else:
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=30) as c:
                c.starttls(context=ctx)
                c.login(self.s.smtp_user, self.s.smtp_password)  # type: ignore[arg-type]
                c.send_message(msg)


def recipients(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT email FROM email_recipients ORDER BY id")]


def mark_interrupted(conn: sqlite3.Connection) -> int:
    """At worker start: any 'sending' row means the process died mid-send -> 'unknown' (not re-sent)."""
    cur = conn.execute(
        "UPDATE email_deliveries SET status='unknown', last_error='process stopped during send; not re-sent to avoid duplicates', updated_at=? WHERE status='sending'",
        (db.now_iso(),),
    )
    return cur.rowcount


def deliver(
    conn: sqlite3.Connection, report_date: str, report: Report, sender_addr: str, sender: Sender, max_attempts: int
) -> dict:
    """Idempotent per (report_date, recipient). Safe to call repeatedly; only retries definite failures."""
    summary = {"accepted": 0, "failed": 0, "unknown": 0, "skipped_already": 0}
    for rcpt in recipients(conn):
        with db.tx(conn):
            row = conn.execute(
                "SELECT status, attempts, message_id FROM email_deliveries WHERE report_date=? AND recipient=?",
                (report_date, rcpt),
            ).fetchone()
            if row and (row["status"] in ("accepted", "unknown", "sending") or row["attempts"] >= max_attempts):
                key = {"accepted": "skipped_already", "unknown": "unknown", "sending": "unknown"}.get(row["status"], "failed")
                summary[key] += 1
                continue
            mid = row["message_id"] if row else f"<acf-{report_date}-{uuid.uuid4().hex}@auckland-smart-car-finder>"
            conn.execute(
                """INSERT INTO email_deliveries(report_date, recipient, status, attempts, message_id, updated_at)
                   VALUES (?,?,?,?,?,?) ON CONFLICT(report_date, recipient) DO UPDATE SET status='sending',
                   attempts=attempts+1, updated_at=excluded.updated_at""",
                (report_date, rcpt, "sending", 1, mid, db.now_iso()),
            )
        try:
            sender.send(build_message(report, sender_addr, rcpt, mid))
            status, err = "accepted", None
        except Exception as e:  # SMTP rejection / connection error: definite non-acceptance
            status, err = "failed", f"{type(e).__name__}: {str(e)[:200]}"
        with db.tx(conn):
            conn.execute(
                "UPDATE email_deliveries SET status=?, last_error=?, updated_at=? WHERE report_date=? AND recipient=?",
                (status, err, db.now_iso(), report_date, rcpt),
            )
        summary[status] += 1
    return summary


def pending_retries(conn: sqlite3.Connection, report_date: str, max_attempts: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM email_deliveries WHERE report_date=? AND status='failed' AND attempts < ?",
        (report_date, max_attempts),
    ).fetchone()[0]
