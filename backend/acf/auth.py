"""Device enrollment and bearer-token auth. No shared secret is embedded in the APK.

1. On the server the owner runs `acf-admin enroll` -> prints a one-time code (10 chars, 15 min TTL).
2. The app sends the code once (POST /api/v1/auth/enroll) and receives a random device token.
3. The app stores the token in Android encrypted storage; the server stores only its SHA-256.
Tokens can be listed/revoked with `acf-admin devices` / `acf-admin revoke <id>`.
"""

from __future__ import annotations

import hashlib
import hmac
import re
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
    r = conn.execute(
        "SELECT id, token_sha256, revoked_at, last_seen_at, expires_at FROM devices WHERE token_sha256=?", (h,)
    ).fetchone()
    if not r or r["revoked_at"] or not hmac.compare_digest(r["token_sha256"], h):
        return None
    if r["expires_at"] and db.parse_iso(r["expires_at"]) < db.utcnow():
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


# ---- accounts (web login, owner 2026-12-07) ------------------------------------------------------------------------
USERNAME_RX = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
MIN_PASSWORD = 8
SESSION_HOURS = 12  # login without "remember me"
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}  # ~16 MB, ~50 ms: fine on the 1 GB VM for a handful of logins


class AccountError(ValueError):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _alg, n, r, p, salt, want = stored.split("$")
        dk = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk.hex(), want)


def create_account(conn: sqlite3.Connection, username: str, password: str, created_by: str | None) -> dict:
    username = (username or "").strip()
    if not USERNAME_RX.match(username):
        raise AccountError("username: 3-32 letters, digits, dot, dash or underscore")
    if len(password or "") < MIN_PASSWORD or len(password) > 200:
        raise AccountError(f"password: at least {MIN_PASSWORD} characters")
    if conn.execute("SELECT 1 FROM accounts WHERE username=?", (username,)).fetchone():
        raise AccountError("this username already exists")
    pw = hash_password(password)
    with db.tx(conn):
        cur = conn.execute(
            "INSERT INTO accounts(username, pw_hash, created_at, created_by) VALUES (?,?,?,?)",
            (username, pw, db.now_iso(), (created_by or "")[:60] or None),
        )
        db.event(conn, "auth", f"account created: {username}")
    return {"id": cur.lastrowid, "username": username}


def list_accounts(conn: sqlite3.Connection) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT id, username, created_at, created_by, last_login_at FROM accounts WHERE disabled_at IS NULL ORDER BY id"
        )
    ]


def login(conn: sqlite3.Connection, username: str, password: str, remember: bool, device_name: str) -> dict | None:
    r = conn.execute(
        "SELECT id, username, pw_hash FROM accounts WHERE username=? AND disabled_at IS NULL", ((username or "").strip(),)
    ).fetchone()
    if not r:
        verify_password(password or "", hash_password("timing-equaliser"))  # same work for unknown users
        return None
    if not verify_password(password or "", r["pw_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    now = db.utcnow()
    expires = None if remember else db.iso(now + timedelta(hours=SESSION_HOURS))
    name = f"{(device_name or 'Web browser')[:40]} ({r['username']})"
    with db.tx(conn):
        conn.execute(
            "INSERT INTO devices(name, token_sha256, created_at, expires_at, account_id) VALUES (?,?,?,?,?)",
            (name, sha256(token), db.iso(now), expires, r["id"]),
        )
        conn.execute("UPDATE accounts SET last_login_at=? WHERE id=?", (db.iso(now), r["id"]))
        db.event(conn, "auth", f"login: {r['username']}{' (remembered)' if remember else ''}")
    return {"token": token, "username": r["username"], "expires_at": expires}


def logout(conn: sqlite3.Connection, device_id: int) -> None:
    revoke(conn, device_id)
