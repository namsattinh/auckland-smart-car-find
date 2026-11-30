-- additive: true
-- V2: Vehicle Knowledge Database, variant identification, research backlog, three-level classification.

CREATE TABLE knowledge_sources (
    id           TEXT PRIMARY KEY,
    url          TEXT NOT NULL,
    title        TEXT NOT NULL,
    source_type  TEXT NOT NULL,      -- manufacturer | authorized_dealer | independent_technical | professional_review | owner_experience | unverified
    publisher    TEXT,
    retrieved    TEXT NOT NULL
);

CREATE TABLE vehicle_variants (
    id           TEXT PRIMARY KEY,
    make         TEXT NOT NULL,
    model        TEXT NOT NULL,
    generation   TEXT,
    market       TEXT NOT NULL,      -- JDM | NZ-new | AU | ...
    year_from    INTEGER NOT NULL,
    year_to      INTEGER NOT NULL,
    match_regex  TEXT,
    body         TEXT,
    notes        TEXT
);
CREATE INDEX ix_variants_mm ON vehicle_variants(make, model, market);

CREATE TABLE variant_equipment (
    variant_id   TEXT NOT NULL REFERENCES vehicle_variants(id) ON DELETE CASCADE,
    feature      TEXT NOT NULL,
    state        TEXT NOT NULL CHECK (state IN ('STANDARD','OPTIONAL','NOT_AVAILABLE','UNKNOWN')),
    source_id    TEXT REFERENCES knowledge_sources(id),
    evidence     TEXT NOT NULL,
    confidence   TEXT NOT NULL,
    PRIMARY KEY (variant_id, feature)
);

CREATE TABLE variant_characteristics (
    id           INTEGER PRIMARY KEY,
    variant_id   TEXT NOT NULL REFERENCES vehicle_variants(id) ON DELETE CASCADE,
    category     TEXT NOT NULL,      -- reliability | ownership | driving | practicality | safety_rating
    key          TEXT NOT NULL,
    value        TEXT NOT NULL,
    subjective   INTEGER NOT NULL DEFAULT 0,
    source_id    TEXT REFERENCES knowledge_sources(id),
    confidence   TEXT NOT NULL,
    UNIQUE (variant_id, category, key)
);

CREATE TABLE listing_variant_matches (
    listing_id   INTEGER PRIMARY KEY REFERENCES vehicle_listings(id) ON DELETE CASCADE,
    variant_ids  TEXT NOT NULL,      -- JSON list, most specific last
    confidence   TEXT NOT NULL,      -- high | medium | low | none
    method       TEXT NOT NULL,
    matched_at   TEXT NOT NULL
);

CREATE TABLE research_tasks (
    id           INTEGER PRIMARY KEY,
    task_key     TEXT NOT NULL UNIQUE,   -- make|model|year|grade|market|feature
    make         TEXT NOT NULL,
    model        TEXT NOT NULL,
    year         INTEGER,
    grade        TEXT,
    market       TEXT NOT NULL,
    feature      TEXT NOT NULL,
    reason       TEXT NOT NULL,          -- no_variant_knowledge | feature_unknown | optional_needs_listing_evidence | conflict
    priority     INTEGER NOT NULL DEFAULT 0,
    listings_affected INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'open',  -- open | in_progress | done | blocked
    notes        TEXT,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE INDEX ix_research_open ON research_tasks(status, priority DESC);

ALTER TABLE vehicle_matching_results ADD COLUMN uncertainties_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE vehicle_specifications ADD COLUMN state TEXT;
ALTER TABLE vehicle_specifications ADD COLUMN variant_id TEXT;
ALTER TABLE collection_runs ADD COLUMN potential_matches INTEGER NOT NULL DEFAULT 0;
ALTER TABLE vehicle_listings ADD COLUMN market TEXT;
ALTER TABLE vehicle_listings ADD COLUMN registration_year INTEGER;
ALTER TABLE vehicle_listings ADD COLUMN identification_confidence TEXT;

CREATE TABLE manual_imports (
    id           INTEGER PRIMARY KEY,
    url          TEXT NOT NULL UNIQUE,
    submitted_at TEXT NOT NULL,
    details_json TEXT NOT NULL,          -- owner-provided fields (unverified)
    listing_id   INTEGER REFERENCES vehicle_listings(id) ON DELETE SET NULL,
    status       TEXT NOT NULL           -- awaiting_verification | verified_via_provider | unverifiable_source
);
