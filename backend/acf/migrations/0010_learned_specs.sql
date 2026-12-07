-- additive: true
-- Model facts the server learns by itself from adverts it has already collected (owner 2026-12-07): when a car's
-- advert does not state its engine size or seat count, the same make/model/year/powertrain stated consistently by
-- other adverts from at least two different sources is stored here and re-used (no new search needed).
CREATE TABLE IF NOT EXISTS learned_specs (
    model_key   TEXT NOT NULL,          -- make|model|year|powertrain (lower case)
    fact        TEXT NOT NULL,          -- engine_cc | seats
    value       INTEGER,                -- learned value (NULL while not agreed)
    status      TEXT NOT NULL,          -- learned | conflict | insufficient
    listings    INTEGER NOT NULL,       -- adverts that state the fact
    sources     INTEGER NOT NULL,       -- distinct sources among them
    evidence    TEXT NOT NULL,          -- short summary: values seen per source
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (model_key, fact)
);
