-- additive: true
-- Web + app accounts (owner 2026-12-07): the web version at /acf/ opens with a login page (username + password,
-- "remember me"); accounts are listed and created in Settings. A login issues the same kind of revocable device token
-- the Android app gets from enrollment; only scrypt password hashes and token SHA-256 values are stored.
CREATE TABLE IF NOT EXISTS accounts (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    pw_hash       TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    created_by    TEXT,
    last_login_at TEXT,
    disabled_at   TEXT
);
ALTER TABLE devices ADD COLUMN expires_at TEXT;   -- NULL = until revoked ("remember me" / enrolled phones)
ALTER TABLE devices ADD COLUMN account_id INTEGER;
