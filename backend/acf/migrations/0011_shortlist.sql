-- additive: true
-- Shortlist (owner 2026-12-07): cars a viewer ticked in the results; shared by the web and the app, re-checked regularly.
CREATE TABLE shortlist (
    listing_id INTEGER PRIMARY KEY REFERENCES vehicle_listings(id) ON DELETE CASCADE,
    added_at   TEXT NOT NULL
);
