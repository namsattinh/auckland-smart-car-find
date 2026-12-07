"""Device enrollment and bearer-token auth. No shared secret is embedded in the APK.

1. On the server the owner runs `acf-admin enroll` -> prints a one-time code (10 chars, 15 min TTL).
2. The app sends the code once (POST /api/v1/auth/enroll) and receives a random device token.
3. The app stores the token in Android encrypted storage; the server stores only its SHA-256.
Tokens can be listed/revoked with `acf-admin devices` / `acf-admin revoke <id>`.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import timedelta

from acf import db

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L
MAX_CODE_FAILURES = 5


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def normalise_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch in ALPHABET)


def new_enrollment_code(conn: sqlite3.Connection, ttl_minutes: int) -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(10))
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO enrollment_codes(code_sha256, created_at, expires_at) VALUES (?,?,?)",
            (sha256(raw), db.iso(now), db.iso(now + timedelta(minutes=ttl_minutes))),
        )
    return f"{raw[:5]}-{raw[5:]}"


def enroll(conn: sqlite3.Connection, code: str, device_name: str) -> str | None:
    norm = normalise_code(code)
    if len(norm) != 10:
        return None
    h = sha256(norm)
    now = db.utcnow()
    with db.tx(conn):
        r = conn.execute("SELECT expires_at, used_at, failed_attempts FROM enrollment_codes WHERE code_sha256=?", (h,)).fetchone()
        if not r or r["used_at"] or db.parse_iso(r["expires_at"]) < now or r["failed_attempts"] >= MAX_CODE_FAILURES:
            return None
        token = secrets.token_urlsafe(32)
        conn.execute("UPDATE enrollment_codes SET used_at=? WHERE code_sha256=?", (db.iso(now), h))
        conn.execute(
            "INSERT INTO devices(name, token_sha256, created_at) VALUES (?,?,?)",
            ((device_name or "Android device")[:60], sha256(token), db.iso(now)),
        )
        db.event(conn, "auth", f"device enrolled: {(device_name or 'Android device')[:60]}")
    return token


def check_token(conn: sqlite3.Connection, token: str | None) -> int | None:
    if not token or len(token) > 200:
        return None
    h = sha256(token)
    r = conn.execute("SELECT id, token_sha256, revoked_at, last_seen_at FROM devices WHERE token_sha256=?", (h,)).fetchone()
    if not r or r["revoked_at"] or not hmac.compare_digest(r["token_sha256"], h):
        return None
    last = db.parse_iso(r["last_seen_at"])
    if last is None or (db.utcnow() - last) > timedelta(minutes=10):
        with db.tx(conn):
            conn.execute("UPDATE devices SET last_seen_at=? WHERE id=?", (db.now_iso(), r["id"]))
    return int(r["id"])


def revoke(conn: sqlite3.Connection, device_id: int) -> bool:
    with db.tx(conn):
        return (
            conn.execute("UPDATE devices SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (db.now_iso(), device_id)).rowcount
            == 1
        )
