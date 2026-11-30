# Architecture

```
 Android app (Flutter)                       Oracle VM (shared, 1 GB RAM)                         Sources
 ┌─────────────────────┐  HTTPS   ┌──────────────────────────────────────────────┐   HTTPS   ┌─────────────────┐
 │ Cars | Settings |   │ ───────► │ nsv2-caddy :443 (NASDAQ's, existing)          │           │ 2cheapcars.co.nz│
 │ History             │  /acf/*  │   └─ handle_path /acf/* (owner-approved)      │           │ (robots-allowed │
 │ token in Keystore-  │          │        ▼                                       │           │  public pages)  │
 │ encrypted storage   │          │ acf-api (uvicorn, 127.0.0.1:874x)  ──┐        │           └────────▲────────┘
 └─────────────────────┘          │ acf-worker (scheduler + collection) ─┼─ SQLite │ ◄──polite──────────┘
                                  │ acf-backup.timer (daily + drill)    ─┘  WAL    │   ≤1 req/3 s, robots.txt
                                  │ all in acf.slice (MemoryMax 220M)              │
                                  │ NASDAQ Scanner (nsv2-*, :8731) untouched       │ ──SMTP (Gmail)──► recipients
                                  └──────────────────────────────────────────────┘
```

## Components (backend/acf)
| Module | Responsibility |
|---|---|
| `config.py` | Env settings (`ACF_*`); no secret defaults |
| `db.py`, `migrations/` | SQLite (WAL, FK, busy timeout, 4 MB cache), ordered migrations, seed of default settings |
| `http.py` | Polite, SSRF-safe client: https only, host allowlist per provider (checked on every redirect), no IP literals, robots.txt (wildcards), min interval, body cap |
| `providers/` | `Provider` contract (`discover`, `fetch` → `PageResult`); `twocheapcars.py` adapter; `registry.py` (enabled providers + investigated-but-unavailable list); `fixture.py` (synthetic, tests only) |
| `knowledge.py`, `data/vehicle_knowledge.json` | Vehicle Knowledge Database: cited variants + standard/optional equipment, variant matching (make/model/market/year/grade), DB sync, research tasks |
| `equipment.py` | Per-car equipment states from listing text + exact-variant knowledge; strict non-equivalences |
| `imports.py` | Owner-submitted listings (manual import); permitted provider URLs verified, others never fetched |
| `matching.py` | Mandatory gates → confirmed / potential / rejected (+ unverified basics, availability_unknown); 0–100 internal score |
| `dedup.py` | VIN / plate exact; conservative cross-source fuzzy; representative selection |
| `pipeline.py` | Collection run, persistence of every outcome, re-evaluation, pre-send revalidation, current list |
| `worker.py` | Daily report state machine (Pacific/Auckland), manual jobs, overlap prevention, restart recovery, retention |
| `emailer.py` | Six-field HTML + text email, per-recipient idempotent delivery, retry, `unknown` on crash |
| `auth.py` | One-time enrollment codes → device tokens (stored as SHA-256), revoke |
| `api.py` | FastAPI `/api/v1`, OpenAPI at `/api/v1/openapi.json`, rate limits, no-store headers |
| `backup.py`, `cli.py` | Online backup + gzip + SHA-256 + restore drill; admin CLI (`acf-admin`) |

## Data model (migration 0001)
`user_settings` (single row: max price, delivery time, auto switch) · `email_recipients` · `listing_sources`
(working + unavailable, last success/error, counts) · `vehicle_listings` (one row per source listing; status,
verified_at, ORC, drive-away price, synthetic flag) · `vehicles` (dedup groups) · `listing_verifications`
(every check: HTTP status, final URL, outcome, price seen, changes) · `vehicle_specifications` (per-feature
evidence, source, confidence, date) · `vehicle_matching_results` · `collection_runs` · `provider_runs` ·
`daily_reports` (one per Auckland date) · migration 0002: `knowledge_sources`, `vehicle_variants`, `variant_equipment`,
`variant_characteristics`, `listing_variant_matches`, `research_tasks`, `manual_imports`, plus potential/uncertainty columns · · `email_deliveries` (unique per date+recipient) · `scheduled_jobs`
(unique partial index: one running job) · `devices` · `enrollment_codes` · `application_events` · `kv`.

## Key decisions
- **Separate processes, one DB file.** The API and worker each open their own SQLite connection. Writers use `BEGIN IMMEDIATE`. Job overlap is prevented by a DB constraint, so it survives restarts.
- **The backend is the source of truth** for settings. The app keeps only the server URL and the device token.
- **HTTPS via the existing Caddy** (`/acf/` path) rather than a new domain, port or certificate. This is the only shared-infrastructure change, and it is optional, owner-approved and automatically rolled back if anything fails.
- **No paid or AI services.** Matching is rule-based and evidence-driven.
- **Install location** is `/opt|/var/lib|/etc/auckland-smart-car-finder` instead of `/home/ubuntu/...`. The system paths keep service files away from the interactive user's home and mirror the isolation pattern already proven on this VM.
