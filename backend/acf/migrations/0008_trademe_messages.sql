-- additive: true
-- v3.3.0: durable record of every genuine Trade Me saved-search alert e-mail (idempotent retries, archive and
-- 30-day trash audit). No e-mail body, address or tracking link is stored, only identifiers and counts.
CREATE TABLE IF NOT EXISTS trademe_messages (
    message_id       TEXT PRIMARY KEY,
    gm_msgid         TEXT,
    sent_at          TEXT,
    subject_hash     TEXT,
    status           TEXT NOT NULL,
    listings_found   INTEGER NOT NULL DEFAULT 0,
    listing_ids_json TEXT NOT NULL DEFAULT '[]',
    first_seen_at    TEXT NOT NULL,
    processed_at     TEXT,
    archived_at      TEXT,
    trashed_at       TEXT,
    attempts         INTEGER NOT NULL DEFAULT 0,
    last_error       TEXT
);
CREATE INDEX IF NOT EXISTS idx_trademe_messages_status ON trademe_messages(status, processed_at);
