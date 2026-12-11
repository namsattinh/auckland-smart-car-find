-- additive: true
-- Owner 2026-12-11: the daily search/e-mail time defaults to 05:00 Pacific/Auckland (was 08:00); the current setting
-- is moved to 05:00 once (it can still be changed in Settings).
UPDATE user_settings SET delivery_time = '05:00' WHERE id = 1;
