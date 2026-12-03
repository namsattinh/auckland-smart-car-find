-- additive: true
-- v3.3.2: prices the owner typed in after opening a Trade Me alert link themselves (the alert e-mail had no price).
-- The server never opens Trade Me pages or tracking links; a price later present in an alert replaces this one.
CREATE TABLE IF NOT EXISTS owner_prices (
    listing_id  INTEGER PRIMARY KEY REFERENCES vehicle_listings(id) ON DELETE CASCADE,
    price_nzd   INTEGER NOT NULL CHECK (price_nzd BETWEEN 1000 AND 1000000),
    entered_at  TEXT NOT NULL,
    device_id   INTEGER
);
ALTER TABLE vehicle_listings ADD COLUMN price_source TEXT;
UPDATE vehicle_listings SET price_source='source' WHERE price_nzd IS NOT NULL;
