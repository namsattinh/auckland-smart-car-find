-- additive: true
-- Auckland Smart Car Finder initial schema. Independent database (never shared with NASDAQ Scanner).

CREATE TABLE user_settings (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    max_price_nzd   INTEGER NOT NULL DEFAULT 30000 CHECK (max_price_nzd BETWEEN 1000 AND 1000000),
    delivery_time   TEXT    NOT NULL DEFAULT '08:00' CHECK (delivery_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    auto_enabled    INTEGER NOT NULL DEFAULT 1 CHECK (auto_enabled IN (0, 1)),
    updated_at      TEXT    NOT NULL
);

CREATE TABLE email_recipients (
    id          INTEGER PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at  TEXT NOT NULL
);

CREATE TABLE listing_sources (
    id                 TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    base_url           TEXT NOT NULL,
    integration        TEXT NOT NULL,            -- e.g. 'public-pages (robots.txt-permitted)', 'none'
    availability       TEXT NOT NULL,            -- working | unavailable | requires_authorization | requires_payment
    permission_basis   TEXT NOT NULL,
    coverage_note      TEXT NOT NULL DEFAULT '',
    last_success_at    TEXT,
    last_error         TEXT,
    last_error_at      TEXT,
    last_listing_count INTEGER
);

CREATE TABLE vehicles (
    id            INTEGER PRIMARY KEY,
    vin           TEXT,
    registration  TEXT,
    fingerprint   TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE INDEX ix_vehicles_vin ON vehicles(vin) WHERE vin IS NOT NULL;
CREATE INDEX ix_vehicles_fp ON vehicles(fingerprint);

CREATE TABLE vehicle_listings (
    id                 INTEGER PRIMARY KEY,
    source_id          TEXT NOT NULL REFERENCES listing_sources(id),
    source_listing_id  TEXT NOT NULL,
    url                TEXT NOT NULL,
    title              TEXT NOT NULL,
    make               TEXT,
    model              TEXT,
    variant            TEXT,
    year               INTEGER,
    odometer_km        INTEGER,
    fuel               TEXT,
    body               TEXT,
    transmission       TEXT,
    colour             TEXT,
    price_nzd          INTEGER,
    orc_nzd            INTEGER,                  -- NULL = unknown
    orc_included       INTEGER,                  -- 1 included, 0 excluded, NULL unknown
    total_price_nzd    INTEGER,                  -- NULL when ORC unknown
    location           TEXT,
    region             TEXT,
    dealer             TEXT,
    vin                TEXT,
    registration       TEXT,
    stock_number       TEXT,
    features_json      TEXT NOT NULL DEFAULT '[]',
    description        TEXT NOT NULL DEFAULT '',
    is_synthetic       INTEGER NOT NULL DEFAULT 0,
    vehicle_id         INTEGER REFERENCES vehicles(id),
    status             TEXT NOT NULL DEFAULT 'unknown',
    status_reason      TEXT,
    verified_at        TEXT,                     -- last time status was CONFIRMED (active or otherwise)
    last_checked_at    TEXT,
    first_seen_at      TEXT NOT NULL,
    last_seen_at       TEXT NOT NULL,
    UNIQUE (source_id, source_listing_id)
);
CREATE INDEX ix_listings_status ON vehicle_listings(status);
CREATE INDEX ix_listings_vehicle ON vehicle_listings(vehicle_id);

CREATE TABLE listing_verifications (
    id            INTEGER PRIMARY KEY,
    listing_id    INTEGER NOT NULL REFERENCES vehicle_listings(id) ON DELETE CASCADE,
    checked_at    TEXT NOT NULL,
    http_status   INTEGER,
    final_url     TEXT,
    outcome       TEXT NOT NULL,
    reason        TEXT,
    price_seen    INTEGER,
    changes_json  TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX ix_verif_listing ON listing_verifications(listing_id, checked_at);

CREATE TABLE vehicle_specifications (
    id            INTEGER PRIMARY KEY,
    listing_id    INTEGER NOT NULL REFERENCES vehicle_listings(id) ON DELETE CASCADE,
    feature       TEXT NOT NULL,              -- touchscreen | adaptive_cruise | blind_spot | aeb | carplay ...
    status        TEXT NOT NULL,              -- confirmed | absent | unknown
    source        TEXT NOT NULL,              -- listing_features | listing_description | knowledge_base
    evidence      TEXT NOT NULL,
    confidence    TEXT NOT NULL,              -- high | medium | low
    verified_at   TEXT NOT NULL,
    UNIQUE (listing_id, feature)
);

CREATE TABLE vehicle_matching_results (
    listing_id    INTEGER PRIMARY KEY REFERENCES vehicle_listings(id) ON DELETE CASCADE,
    run_id        INTEGER,
    classification TEXT NOT NULL,             -- confirmed | unverified | rejected
    reasons_json  TEXT NOT NULL,
    score         REAL,
    evaluated_at  TEXT NOT NULL
);

CREATE TABLE collection_runs (
    id                   INTEGER PRIMARY KEY,
    kind                 TEXT NOT NULL,       -- scheduled | manual
    report_date          TEXT,                -- Auckland date for scheduled runs
    status               TEXT NOT NULL,       -- running | succeeded | partial | failed
    started_at           TEXT NOT NULL,
    finished_at          TEXT,
    listings_collected   INTEGER NOT NULL DEFAULT 0,
    confirmed_matches    INTEGER NOT NULL DEFAULT 0,
    removed_listings     INTEGER NOT NULL DEFAULT 0,
    providers_ok         INTEGER NOT NULL DEFAULT 0,
    providers_failed     INTEGER NOT NULL DEFAULT 0,
    error                TEXT,
    settings_json        TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE provider_runs (
    id           INTEGER PRIMARY KEY,
    run_id       INTEGER NOT NULL REFERENCES collection_runs(id) ON DELETE CASCADE,
    source_id    TEXT NOT NULL,
    status       TEXT NOT NULL,              -- succeeded | failed | skipped
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    listings     INTEGER NOT NULL DEFAULT 0,
    error        TEXT
);

CREATE TABLE daily_reports (
    report_date      TEXT PRIMARY KEY,       -- YYYY-MM-DD in Pacific/Auckland
    delivery_at_utc  TEXT NOT NULL,
    status           TEXT NOT NULL,          -- pending | collecting | ready | sending | sent | skipped | failed | missed
    run_id           INTEGER REFERENCES collection_runs(id),
    email_summary    TEXT,
    note             TEXT,
    updated_at       TEXT NOT NULL
);

CREATE TABLE email_deliveries (
    id            INTEGER PRIMARY KEY,
    report_date   TEXT NOT NULL,
    recipient     TEXT NOT NULL COLLATE NOCASE,
    status        TEXT NOT NULL,             -- sending | accepted | failed | unknown
    attempts      INTEGER NOT NULL DEFAULT 0,
    message_id    TEXT NOT NULL,
    last_error    TEXT,
    updated_at    TEXT NOT NULL,
    UNIQUE (report_date, recipient)
);

CREATE TABLE scheduled_jobs (
    id            TEXT PRIMARY KEY,          -- uuid
    kind          TEXT NOT NULL,             -- manual_refresh | scheduled_collection
    status        TEXT NOT NULL,             -- queued | running | succeeded | partial | failed
    requested_at  TEXT NOT NULL,
    started_at    TEXT,
    finished_at   TEXT,
    run_id        INTEGER REFERENCES collection_runs(id),
    progress      TEXT,
    error         TEXT
);
-- At most one running job at any time (overlap prevention survives restarts).
CREATE UNIQUE INDEX ux_jobs_one_running ON scheduled_jobs(status) WHERE status = 'running';

CREATE TABLE devices (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    token_sha256  TEXT NOT NULL UNIQUE,
    created_at    TEXT NOT NULL,
    last_seen_at  TEXT,
    revoked_at    TEXT
);

CREATE TABLE enrollment_codes (
    code_sha256   TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL,
    expires_at    TEXT NOT NULL,
    used_at       TEXT,
    failed_attempts INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE application_events (
    id       INTEGER PRIMARY KEY,
    at       TEXT NOT NULL,
    level    TEXT NOT NULL,
    kind     TEXT NOT NULL,
    message  TEXT NOT NULL
);
CREATE INDEX ix_events_at ON application_events(at);

CREATE TABLE kv (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
