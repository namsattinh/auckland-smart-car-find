-- additive: true
-- My Car Search (docs/REQUIREMENTS.md §6-7): the owner's saved searches, stored on the server and run daily.
CREATE TABLE saved_searches (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    enabled     INTEGER NOT NULL DEFAULT 1,
    condition   TEXT NOT NULL DEFAULT 'any',   -- any | used | new
    make        TEXT,                          -- NULL = Any
    model       TEXT,                          -- NULL = Any (only with a make)
    year_min    INTEGER,
    year_max    INTEGER,
    price_min   INTEGER,
    price_max   INTEGER,
    km_min      INTEGER,
    km_max      INTEGER,
    body        TEXT NOT NULL DEFAULT '[]',    -- JSON list of body styles, empty list = Any
    fuel        TEXT NOT NULL DEFAULT '[]',    -- JSON list of fuel types, empty list = Any
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
