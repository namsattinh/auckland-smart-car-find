-- additive: true
-- Owner 2026-12-11: sources that fail several daily searches in a row are retired (dropped from the daily search and
-- the Guide, re-tried weekly), and the server adds new Auckland dealer sources by itself after the daily search.
ALTER TABLE listing_sources ADD COLUMN consecutive_failures INTEGER NOT NULL DEFAULT 0;
ALTER TABLE listing_sources ADD COLUMN retired_at TEXT;
ALTER TABLE listing_sources ADD COLUMN retired_reason TEXT;
ALTER TABLE listing_sources ADD COLUMN last_retry_at TEXT;

CREATE TABLE auto_sources (
    id          TEXT PRIMARY KEY,           -- "auto_<host slug>"
    host        TEXT NOT NULL UNIQUE,
    platform    TEXT NOT NULL,              -- motorcentral | autostock | vdetail | stock
    name        TEXT NOT NULL,
    suburb      TEXT,                       -- yard suburb (Guide grouping), NULL when not known
    permission  TEXT NOT NULL,              -- what was checked (robots.txt, terms) and when
    added_at    TEXT NOT NULL
);

CREATE TABLE source_candidates (
    host        TEXT PRIMARY KEY,
    name        TEXT,
    status      TEXT NOT NULL DEFAULT 'new', -- new | added | rejected | known
    reason      TEXT,
    checked_at  TEXT
);
