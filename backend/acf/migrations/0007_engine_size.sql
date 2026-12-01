-- additive: true
-- Owner filter 2026-12-01: engine size (cc) stated by the listing itself. Nullable, no data rewritten.
ALTER TABLE vehicle_listings ADD COLUMN engine_cc INTEGER;
