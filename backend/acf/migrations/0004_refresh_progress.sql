-- additive: true
-- Refresh Now / scheduled collection progress (per-source status, measured speed, ETA) and run statistics for History.
ALTER TABLE scheduled_jobs ADD COLUMN progress_json TEXT;
ALTER TABLE collection_runs ADD COLUMN checked INTEGER;
ALTER TABLE collection_runs ADD COLUMN changed INTEGER;
ALTER TABLE collection_runs ADD COLUMN errors INTEGER;
ALTER TABLE collection_runs ADD COLUMN duration_s REAL;
ALTER TABLE collection_runs ADD COLUMN sources_json TEXT;
