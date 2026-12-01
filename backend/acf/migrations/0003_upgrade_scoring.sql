-- additive: true
-- Upgrade 2026-12-01: evidence-only suitability score, evidence completeness, HEV/PHEV class and size check vs the
-- reference vehicle (Range Rover Evoque 2013 TD4). New nullable columns only; no data is removed or rewritten.
ALTER TABLE vehicle_matching_results ADD COLUMN completeness REAL;
ALTER TABLE vehicle_matching_results ADD COLUMN score_json TEXT;
ALTER TABLE vehicle_matching_results ADD COLUMN powertrain TEXT;
ALTER TABLE vehicle_matching_results ADD COLUMN size_check TEXT;
