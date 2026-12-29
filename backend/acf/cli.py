"""Admin CLI: `python -m acf.cli <command>` (installed on the VM as `acf-admin`)."""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from acf import __version__, auth, backup, db, pipeline
from acf.config import get_settings
from acf.providers.registry import build_providers


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="acf-admin")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("enroll", help="print a one-time device enrollment code")
    sub.add_parser("devices")
    rv = sub.add_parser("revoke")
    rv.add_argument("device_id", type=int)
    sub.add_parser("collect", help="run one manual collection now (no email)")
    sub.add_parser("refresh", help="the app's Refresh Now: re-check tracked listings + read new Trade Me alerts (no email)")
    tc = sub.add_parser("trademe-check", help="read the Trade Me alert mailbox (read-only) and report what is parsed")
    tc.add_argument("--days", type=int, default=7)
    sub.add_parser("status")
    sub.add_parser("gaps", help="aggregate open items of potential matches (make/model/year/feature; no links or prices)")
    sub.add_parser("backup")
    rc = sub.add_parser("restore-check")
    rc.add_argument("file")
    rs = sub.add_parser("restore")
    rs.add_argument("file")
    rs.add_argument("target")
    sub.add_parser("version")
    a = ap.parse_args(argv)
    s = get_settings()
    if a.cmd == "version":
        print(__version__)
        return 0
    conn = db.connect(s.db_path)
    db.migrate(conn)
    if a.cmd == "migrate":
        print(f"schema version {db.schema_version(conn)}")
    elif a.cmd == "enroll":
        code = auth.new_enrollment_code(conn, s.enroll_code_ttl_minutes)
        print(f"Enrollment code (single use, valid {s.enroll_code_ttl_minutes} min): {code}")
    elif a.cmd == "devices":
        for r in conn.execute("SELECT id, name, created_at, last_seen_at, revoked_at FROM devices ORDER BY id"):
            print(dict(r))
    elif a.cmd == "revoke":
        print("revoked" if auth.revoke(conn, a.device_id) else "not found / already revoked")
    elif a.cmd == "trademe-check":
        return _trademe_check(s, a.days, conn)
    elif a.cmd in ("collect", "refresh"):
        busy = conn.execute("SELECT id FROM scheduled_jobs WHERE status='running'").fetchone()
        if busy:
            print(f"a job is running ({busy[0]}); try again when it has finished")
            return 3
        if a.cmd == "refresh":
            rid = pipeline.recheck_tracked(conn, s, build_providers(s))
        else:
            rid = pipeline.run_collection(conn, s, build_providers(s), kind="manual", progress=lambda m: print(m, flush=True))
        print(json.dumps(dict(conn.execute("SELECT * FROM collection_runs WHERE id=?", (rid,)).fetchone())))
    elif a.cmd == "gaps":
        print(json.dumps(potential_gaps(conn, s), indent=2))
    elif a.cmd == "status":
        last = conn.execute(
            "SELECT id, kind, status, started_at, finished_at, listings_collected, confirmed_matches, error FROM collection_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        rep = conn.execute("SELECT * FROM daily_reports ORDER BY report_date DESC LIMIT 1").fetchone()
        print(
            json.dumps(
                {
                    "version": __version__,
                    "schema": db.schema_version(conn),
                    "last_run": dict(last) if last else None,
                    "last_report": dict(rep) if rep else None,
                    "settings": pipeline.user_settings(conn),
                    "recipients": conn.execute("SELECT COUNT(*) FROM email_recipients").fetchone()[0],
                    "email_sender_configured": s.email_configured,
                },
                indent=2,
            )
        )
    elif a.cmd == "backup":
        gz = backup.backup(s.db_path, s.backup_dir)
        counts = backup.restore_drill(gz, s.backup_dir)
        print(f"backup {gz} ok; restore drill tables={len(counts)}")
    elif a.cmd == "restore-check":
        print(json.dumps(backup.restore_drill(Path(a.file), s.backup_dir)))
    elif a.cmd == "restore":
        print(json.dumps(backup.restore(Path(a.file), Path(a.target))))
    return 0


def _trademe_check(s, days: int, conn=None) -> int:
    """Read-only check of the Trade Me alert mailbox (EXAMINE, BODY.PEEK, no DB writes, no label/archive changes).
    Prints counts and the parsed public facts; never the mailbox address, the password or the tracking links."""
    from acf.providers.trademe_email import TradeMeEmail

    if not (s.trademe_imap_user and s.trademe_imap_password):
        print(json.dumps({"configured": False, "hint": "sudo acf-admin set-trademe-mail"}))
        return 2
    p = TradeMeEmail(s.trademe_imap_host, s.trademe_imap_user, s.trademe_imap_password, days=days)
    try:
        refs = p.discover()
    except Exception as e:  # noqa: BLE001 - report the failure class only (messages can echo the account)
        print(json.dumps({"configured": True, "ok": False, "error": type(e).__name__}))
        return 1
    rows = []
    for r in refs:
        lst = p._cache[r.source_listing_id]
        rows.append(
            {
                "title": lst.title,
                "year": lst.year,
                "price_nzd": lst.price_nzd,
                "odometer_km": lst.odometer_km,
                "body": lst.body,
                "fuel": lst.fuel,
                "location": lst.location,
                "make_model": " ".join(x for x in (lst.make, lst.model) if x) or None,
                "alert_sent_utc": lst.observed_at.isoformat() if lst.observed_at else None,
                "link_host": (lst.url.split("/")[2] if lst.url.count("/") >= 2 else None),
            }
        )
    rows.sort(key=lambda x: x["alert_sent_utc"] or "", reverse=True)
    msgs = [
        {"sent_utc": m.sent_at.isoformat(), "folder": m.folder, "status": m.status, "listings": len(m.listing_ids)}
        for m in p.messages
    ]
    out = {"configured": True, "ok": True, "days": days, **p.stats, "messages": msgs, "sample": rows[:30]}
    out["auckland"] = sum(1 for x in rows if (x["location"] or "").lower().endswith("auckland"))
    if conn is not None:  # stored state (read-only): processing / archive / trash audit, no message ids or links
        out["stored_messages"] = [
            dict(r)
            for r in conn.execute(
                "SELECT sent_at, status, listings_found, attempts, processed_at, archived_at, trashed_at, last_error"
                " FROM trademe_messages ORDER BY sent_at DESC LIMIT 20"
            )
        ]
        out["stored_listings"] = conn.execute("SELECT count(*) FROM vehicle_listings WHERE source_id='trademe_email'").fetchone()[
            0
        ]
        out["last_cleanup"] = db.kv_get(conn, "trademe_email_last_audit")
        out["last_poll"] = db.kv_get(conn, "trademe_last_poll_result")
    with contextlib.suppress(Exception):  # read-only preview of AutoTrader alerts (owner 2026-12-13): format discovery
        out["autotrader"] = autotrader_preview(p, days)
    print(json.dumps(out, indent=2))
    return 0


_EMAIL_RX = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL_RX = re.compile(r"https?://([^/\s\"'<>?#]+)([^\s\"'<>?#]*)[^\s\"'<>]*", re.I)


def autotrader_preview(p, days: int, limit: int = 3) -> dict:
    """Read-only (EXAMINE + BODY.PEEK) look at AutoTrader saved-search alert e-mails in the same mailbox, so their
    format can be learned before a parser is written. autotrader.co.nz is never requested. Printed text has e-mail
    addresses redacted and links cut to host + path (no query strings, which can carry personal tokens)."""
    import email as _email
    import email.policy
    from email.utils import parseaddr, parsedate_to_datetime

    from acf.providers import trademe_email as tm

    since = (datetime.now(UTC) - timedelta(days=days)).strftime("%d-%b-%Y")
    imap = p._connect()
    found: dict[str, dict] = {}
    try:
        folders = ["INBOX"] + [f for f in [tm.TradeMeEmail._all_mail(imap)] if f]
        for folder in folders:
            typ, _ = imap.select(f'"{folder}"' if " " in folder or "/" in folder else folder, readonly=True)
            if typ != "OK":
                continue
            typ, data = imap.uid("SEARCH", None, f'(SINCE "{since}" FROM "autotrader.co.nz")')
            if typ != "OK":
                continue
            for uid in (data[0] or b"").split():
                typ, msg_data = imap.uid("FETCH", uid, "(BODY.PEEK[])")
                if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                msg = _email.message_from_bytes(msg_data[0][1], policy=email.policy.default)
                sender = parseaddr(str(msg.get("From", "")))[1].lower()
                if not sender.endswith(("@autotrader.co.nz", ".autotrader.co.nz")):
                    continue
                key = str(msg.get("Message-ID") or uid)
                if key in found:
                    continue
                try:
                    sent = parsedate_to_datetime(str(msg.get("Date"))).astimezone(UTC).isoformat()
                except (TypeError, ValueError):
                    sent = None
                top = str((msg.get_all("Authentication-Results") or [""])[0])
                raw = tm._text(msg)
                text = _URL_RX.sub(lambda m: f"<{m.group(1)}{m.group(2)}>", tm._strip_html(raw))
                text = _EMAIL_RX.sub("<email>", re.sub(r"[ \t\u00a0]+", " ", text))
                text = re.sub(r"\n\s*\n+", "\n", text).strip()
                links = sorted({f"{m.group(1)}{m.group(2)}" for m in _URL_RX.finditer(raw)})
                found[key] = {
                    "sent_utc": sent,
                    "sender": sender,
                    "subject": str(msg.get("Subject", "")),
                    "gmail_auth_pass": bool(
                        top.lower().startswith("mx.google.com")
                        and re.search(r"(dkim|dmarc)=pass\b[^;]*autotrader\.co\.nz", top, re.I)
                    ),
                    "html": "<html" in raw.lower(),
                    "links": links[:60],
                    "text": text[:6000],
                }
    finally:
        with contextlib.suppress(Exception):
            imap.logout()
    msgs = sorted(found.values(), key=lambda m: m["sent_utc"] or "", reverse=True)
    return {"messages": len(msgs), "samples": msgs[:limit]}


def saved_filter_summary(conn) -> dict:
    """The owner's saved Cars-tab filter as the server applies it (only the rule fields; no identifiers)."""
    from acf import filters, pipeline

    us = pipeline.user_settings(conn)
    f = filters.load(us.get("filters_json"), 2016)
    keys = (
        "bodies",
        "min_size",
        "seats",
        "fuels",
        "origins",
        "regions",
        "year_from",
        "year_to",
        "price_from",
        "price_to",
        "km_from",
        "km_to",
        "engine_min_l",
        "colour_mode",
        "colours",
        "options",
    )
    out = {k: f.get(k) for k in keys if k in f}
    out["effective_price_to"] = pipeline.effective_max_price(us, 2016)
    return out


def potential_gaps(conn, s=None) -> dict:
    """Why potential matches are not confirmed: counts per open item and per make/model/year/variant (aggregate only)."""
    from collections import Counter

    items: Counter = Counter()
    groups: dict = {}
    rows = conn.execute(
        "SELECT l.make, l.model, l.year, l.variant, l.fuel, m.uncertainties_json FROM vehicle_matching_results m "
        "JOIN vehicle_listings l ON l.id=m.listing_id WHERE m.classification='potential'"
    ).fetchall()
    for r in rows:
        unc = json.loads(r["uncertainties_json"] or "[]")
        items.update(unc)
        k = " | ".join(str(r[c] or "?") for c in ("make", "model", "year", "variant", "fuel"))
        g = groups.setdefault(k, {"cars": 0, "open": Counter()})
        g["cars"] += 1
        g["open"].update(unc)
    top = sorted(groups.items(), key=lambda kv: -kv[1]["cars"])
    learned = {r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM learned_specs GROUP BY status")}
    # "chưa rõ còn bán" (owner 2026-12-29): counts only, per region; never confirmed, potential or e-mailed
    unknown_by_region = Counter(
        (r[0] or "?")
        for r in conn.execute(
            "SELECT l.region FROM vehicle_matching_results m JOIN vehicle_listings l ON l.id=m.listing_id "
            "WHERE m.classification='availability_unknown' AND l.status='active' AND l.is_synthetic=0"
        )
    )
    # what the Cars tab would list, by yard region (counts only): stored vs after the saved region choice
    from collections import Counter as _C

    from acf import pipeline as _p

    stored = _C(
        (r[0] or "?")
        for r in conn.execute(
            "SELECT l.region FROM vehicle_matching_results m JOIN vehicle_listings l ON l.id=m.listing_id "
            "WHERE m.classification IN ('confirmed','potential') AND l.is_synthetic=0 AND l.status='active'"
        )
    )
    shown: dict = {}
    if s is not None:
        lists = _p.current_lists(conn, s, _p.db.utcnow())
        shown = dict(_C((r.get("region") or "?") for part in ("confirmed", "potential") for r in lists[part]))
    return {
        "region_choice": sorted(_p.selected_regions(conn)),
        "stored_confirmed_or_potential_by_region": dict(stored),
        "shown_confirmed_or_potential_by_region": shown,
        "learned_specs": learned,
        "potential": len(rows),
        "availability_unknown": {"total": sum(unknown_by_region.values()), "by_region": dict(unknown_by_region)},
        "open_items": items.most_common(),
        "groups": [{"vehicle": k, "cars": g["cars"], "open": dict(g["open"])} for k, g in top],
        "hyundai": make_summary(conn, "hyundai"),
        "saved_filter": saved_filter_summary(conn),
    }


# Rule words that can appear in a rejection reason; only these counts are reported (never the reason text, prices or links).
_REASON_KEYS = ("fuel", "body", "seat", "year", "odometer", "price", "colour", "origin", "engine", "auckland", "option", "sold")


def make_summary(conn, make: str) -> dict:
    """Counts per model and year for one make (e.g. Hyundai): classification and rejection rule words only."""
    from collections import Counter

    rows = conn.execute(
        "SELECT l.model, l.year, l.status, m.classification, m.reasons_json FROM vehicle_listings l "
        "LEFT JOIN vehicle_matching_results m ON m.listing_id=l.id "
        "WHERE lower(l.make) LIKE ? AND l.is_synthetic=0 ORDER BY l.model, l.year",
        (f"%{make.lower()}%",),
    ).fetchall()
    by: dict = {}
    for r in rows:
        key = f"{r['model'] or '?'} {r['year'] or '?'}"
        g = by.setdefault(key, {"listings": 0, "active": 0, "classification": Counter(), "rejected_rules": Counter()})
        g["listings"] += 1
        g["active"] += r["status"] == "active"
        cls = r["classification"] or "not_evaluated"
        g["classification"][cls] += 1
        if cls == "rejected":
            text = (r["reasons_json"] or "").lower()
            g["rejected_rules"].update(k for k in _REASON_KEYS if k in text)
    return {
        "make": make,
        "listings": len(rows),
        "by_model_year": [
            {
                "vehicle": k,
                "listings": g["listings"],
                "active": g["active"],
                "classification": dict(g["classification"]),
                "rejected_rules": dict(g["rejected_rules"]),
            }
            for k, g in sorted(by.items())
        ],
    }


if __name__ == "__main__":
    sys.exit(main())
