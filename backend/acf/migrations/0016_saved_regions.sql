-- additive: true
-- Owner 2026-12-29: the saved Cars-tab filter shows Auckland, Hamilton and Waikato (the server assesses every region;
-- the choice only decides what the app and e-mail show). Runs once; the owner can untick any region afterwards.
UPDATE user_settings
   SET filters_json = json_set(filters_json, '$.regions', json('["auckland","hamilton","waikato"]'))
 WHERE id = 1 AND filters_json IS NOT NULL;
