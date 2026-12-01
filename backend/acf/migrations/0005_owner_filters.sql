-- additive: true
-- Owner-adjustable automatic filter (body, seats, year, fuel, required options, kms), stored on the server so the
-- selection survives app restarts. NULL = defaults (acf/filters.py).
ALTER TABLE user_settings ADD COLUMN filters_json TEXT;
