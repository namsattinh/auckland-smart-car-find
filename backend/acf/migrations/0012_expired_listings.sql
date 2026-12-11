-- additive: true
-- Listing limit clean-up (owner 2026-12-11): cars first seen longer ago than the listing limit are deleted from the
-- server (except Shortlist and owner-added cars). Only their source key is kept so a car that is still advertised is
-- not downloaded and shown again as "new" by the next daily search.
CREATE TABLE IF NOT EXISTS expired_listings (
    source_id         TEXT NOT NULL,
    source_listing_id TEXT NOT NULL,
    first_seen_at     TEXT NOT NULL,
    removed_at        TEXT NOT NULL,
    PRIMARY KEY (source_id, source_listing_id)
);
