import re

from acf import emailer

CAR = {
    "name": "Toyota RAV4 Hybrid G",
    "odometer_km": 68000,
    "fuel": "Hybrid",
    "year": 2019,
    "price_nzd": 26990,
    "url": "https://synthetic.acf.test/car/1/x",
    "score": 99.9,
}


class FakeSender:
    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], set(fail_for)

    def send(self, msg):
        if msg["To"] in self.fail_for:
            raise OSError("synthetic SMTP failure")
        self.sent.append(msg)


def add_rcpts(conn, *emails):
    for e in emails:
        conn.execute("INSERT INTO email_recipients(email, created_at) VALUES (?, 'x')", (e,))


def test_exactly_six_fields_no_score_no_images():
    text, html = emailer.render(emailer.Report("list", [CAR]))
    block = text.strip().split("\n")
    assert block == [
        "Toyota RAV4 Hybrid G",
        "Odometer: 68,000 km",
        "Fuel: Hybrid",
        "Year: 2019",
        "Price: NZD $26,990 (incl. on-road costs)",
        "Link: https://synthetic.acf.test/car/1/x",
    ]
    assert "99.9" not in text + html and "<img" not in html and "score" not in (text + html).lower()
    assert 'href="https://synthetic.acf.test/car/1/x"' in html


def test_no_matches_and_failure_and_partial_messages():
    assert emailer.render(emailer.Report("none", []))[0].strip() == "No matching vehicles found today."
    fail = emailer.render(emailer.Report("failure", [], failure_note="x"))[0]
    assert "failed" in fail and "No matching vehicles" not in fail
    part = emailer.render(emailer.Report("list", [CAR], partial_note="coverage is partial"))[0]
    assert "partial" in part


def test_html_escapes_untrusted_listing_text():
    bad = dict(CAR, name="<script>alert(1)</script>")
    assert "<script>" not in emailer.render(emailer.Report("list", [bad]))[1]


def test_one_message_per_recipient_and_idempotent(conn):
    add_rcpts(conn, "a@example.com", "b@example.com")
    s = FakeSender()
    out = emailer.deliver(conn, "2026-12-02", emailer.Report("list", [CAR]), "from@example.com", s, 3)
    assert out["accepted"] == 2 and len(s.sent) == 2
    assert all(m["To"] in ("a@example.com", "b@example.com") and "," not in m["To"] and m["Bcc"] is None for m in s.sent)
    assert s.sent[0].get_content_type() == "multipart/alternative"
    again = emailer.deliver(conn, "2026-12-02", emailer.Report("list", [CAR]), "from@example.com", s, 3)
    assert again["skipped_already"] == 2 and len(s.sent) == 2  # no duplicates on retry/restart


def test_failed_recipient_is_retried_up_to_limit(conn):
    add_rcpts(conn, "ok@example.com", "bad@example.com")
    s = FakeSender(fail_for={"bad@example.com"})
    for _ in range(5):
        emailer.deliver(conn, "d", emailer.Report("none", []), "f@example.com", s, 3)
    r = conn.execute("SELECT status, attempts FROM email_deliveries WHERE recipient='bad@example.com'").fetchone()
    assert tuple(r) == ("failed", 3) and len([m for m in s.sent if m["To"] == "ok@example.com"]) == 1


def test_interrupted_send_becomes_unknown_and_is_not_resent(conn):
    add_rcpts(conn, "a@example.com")
    conn.execute(
        "INSERT INTO email_deliveries(report_date, recipient, status, attempts, message_id, updated_at) VALUES ('d','a@example.com','sending',1,'<m>','x')"
    )
    assert emailer.mark_interrupted(conn) == 1
    s = FakeSender()
    emailer.deliver(conn, "d", emailer.Report("none", []), "f@example.com", s, 3)
    assert s.sent == [] and conn.execute("SELECT status FROM email_deliveries").fetchone()[0] == "unknown"


def test_message_id_and_subject():
    m = emailer.build_message(emailer.Report("none", []), "f@example.com", "t@example.com", "<id@x>")
    assert m["Subject"] == "Auckland Smart Car Finder - Daily Vehicle List" and re.match(r"<.+@.+>", m["Message-ID"])
