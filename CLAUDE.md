# CLAUDE.md — instructions for any AI coding agent on Auckland Smart Car Finder

Read first: `REQUIREMENTS.md` (owner's authoritative requirements: master prompt V1 + **Master Prompt Update V2.0**, which wins on conflicts), `PROJECT_HANDOVER.md` (current state),
`ARCHITECTURE.md`, `PROVIDER_COVERAGE.md`, `DEPLOYMENT.md`, `docs/MATCHING.md`, `docs/SCHEDULER.md`, `docs/SECURITY.md`.

## What this is
An independent application (own repo, DB, services, scheduler, credentials, APK) that finds **real, currently active,
verified** used cars in Auckland matching the owner's requirements (default: hybrid SUV ≥ Evoque size), shows them in
a Flutter Android app (tabs: Cars, My Search, Settings, History, Guide) and emails the list daily at a configurable
Pacific/Auckland time (default 08:00).
It shares only the Oracle VM (and, if the owner approves, the existing HTTPS endpoint) with NASDAQ Scanner.

## Non-negotiable rules
- **Accuracy over quantity.** Never fabricate listings, specifications, test results, deployments or email delivery.
  Unknown ≠ no. Missing mandatory evidence ⇒ at most "potential", never "confirmed".
- Authoritative requirements: `docs/REQUIREMENTS.md` (owner's complete document + the 2026-12-01 amendment).
  Mandatory (docs/MATCHING.md): Auckland; body from the Cars-tab filter (default SUV ≥ Range Rover Evoque 2013 TD4 by
  length AND wheelbase); seats (default 5/7); year (default ≥ 2016); odometer (default 0–100,000 km, hard filter);
  fuel (default full hybrid HEV + PHEV); country of origin = brand home region (default EU+UK, Japan,
  Korea); engine size ≥ a single choice (default 2.0 L); options (default touchscreen, ACC, BSM, AEB) each **evidenced**;
  **advertised price** ≤ max (default NZD 30,000; ORC never added or subtracted, shown separately); exterior colour
  not black/blue (any variant; unknown colour ⇒ never confirmed). Filter = `acf/filters.py`, stored server-side.
  Cruise control ≠ ACC; parking sensors ≠ BSM; collision warning ≠ AEB; navigation/CarPlay ≠ touchscreen.
- Three levels (docs/MATCHING.md): **confirmed** (all mandatory evidenced), **potential** (basics met, verified active,
  advertised price within budget, no confirmed failure, but some mandatory item not evidenced — shown in a separate
  section with the open items), **rejected** (confirmed failure). Unverified availability is never shown. Missing ad text ≠ absence.
- Two databases: listings (`vehicle_listings`…) and the **Vehicle Knowledge Database** (`acf/data/vehicle_knowledge.json`
  → `vehicle_variants`/`variant_equipment`; STANDARD/OPTIONAL/NOT_AVAILABLE/UNKNOWN; JDM ≠ NZ-new). Exact-variant
  official standard equipment may confirm a feature (INFERRED_FROM_STANDARD_SPECIFICATION); OPTIONAL needs per-car
  evidence. Every fact cites a source actually read; never invent. Research tasks are generated automatically
  (`research_tasks`); resolving them = adding cited JSON entries (see VEHICLE_KNOWLEDGE_REPORT.md).
- **Trade Me is a critical priority but has no authorised integration** (TRADEME_INTEGRATION_REPORT.md). Never scrape
  it or bypass its bot protection; manual imports (`/api/v1/imports`) never fetch unauthorised pages.
- Listings must be revalidated shortly before each email. HTTP 200 alone is not proof; temporary failures are not
  proof of sale.
- Only legitimate data access: official APIs/feeds, or public pages where robots.txt and terms permit. Never bypass
  CAPTCHA, auth, rate limits or bot protection. Record unavailable sources in `providers/registry.py` + PROVIDER_COVERAGE.md.
- Email: sections Confirmed / My Car Search / Potential (not fully verified); exactly six fields per vehicle (name,
  odometer, fuel, year, advertised price with the ORC status, link); no photos/ads/scores; no car twice; one message
  per recipient; at most one daily email per Auckland date; "accepted" ≠ delivered.
- **Owner rules (2026-12-01):** lists = Confirmed (best 5 by score, `ACF_CONFIRMED_SHOWN`), **My Car Search
  Matches** (owner's saved searches, unlimited, `acf/mysearch.py`), Closest Potential (10, `ACF_POTENTIAL_SHOWN`).
  Email at most once per recipient per Auckland date and **only if ≥ 1 verified Confirmed or My Car Search match**
  (none on collection failure; `ACF_EMAIL_ONLY_CONFIRMED`); emailed links re-checked within 60 min before sending.
  **Refresh Now** (`pipeline.recheck_tracked`, kind `refresh`) re-checks every listing tracked in the DB at job start,
  never discovers, never emails; live per-source progress + ETA from measured pace (`acf/jobs.py`); 1–5 min target.
  The daily search (`run_collection`) discovers incrementally with bounded parallelism. Cars-tab **Update** saves the
  filter, re-filters stored data at once and queues a re-check (no discovery). App tabs: Cars, My Search, Settings,
  History, **Guide** (built from live `/about` data — keep it in sync), author marquee "Johnny_Vu". App language
  English (default) or Vietnamese (`lib/l10n.dart`, every UI text as `L.t('English', 'Tiếng Việt')`).
- **Trade Me:** only via the owner's own saved-search alert e-mails read over IMAP from a dedicated Gmail
  (`providers/trademe_email.py`, `acf-admin set-trademe-mail`); never request trademe.co.nz; such listings are at
  most potential.
- Security: no secrets in git; `.env.example` only; device tokens stored hashed; HTTPS only; synthetic test data only.
- **NASDAQ Scanner protection:** never modify its repo, files (`/opt|/var/lib|/etc/nasdaq-scanner-v2`, `nsv2*` units,
  `/etc/nsv2-caddy`), DB, ports (8731) or credentials — except the single owner-approved, auto-rolled-back Caddy route
  (`deployment/vm/acf_caddy_route.sh`). Verify NASDAQ health before/after any VM change. $0 cost; no new VM.
- Communicate with the owner in Vietnamese; code/docs/email in English; the app UI is bilingual (English default, Vietnamese option). Owner times Pacific/Auckland.

## Autonomous operation and environment management (owner directive, 2026-12-01)
The owner is the product owner, not the technical operator. Claude is developer, sysadmin, DevOps, QA and release engineer.
- Inspect, install, update, repair and maintain every **project-specific** environment yourself:
  - Python venv and dependencies, Flutter/Dart, Android SDK, Gradle/Java, git, GitHub Actions;
  - DB migrations, build and test environments, Oracle application environment;
  - non-secret env vars and config.
- Never hand the owner commands you can run yourself.
- On any environment error: find the root cause, fix it (try alternatives if the first fails), verify with tests, continue.
- **Bootstrap:** `bash scripts/setup_dev_env.sh`. It is idempotent: ~1.5 s when ready, a few minutes on a fresh machine, and installs:
  - uv + Python 3.12 `.venv` (hash-pinned deps);
  - Flutter 3.47.9 (SHA-256 verified) in `/opt/flutter`;
  - Android SDK in `/opt/android-sdk`;
  - a Gradle Maven-Central mirror, only when Maven Central is blocked.
- The cloud environment "auckland-smart-car-finder" runs this script at container build; its network is unrestricted (set 2026-12-01), so don't ask for per-domain approvals. Data-access legality is enforced in code: robots.txt, terms review, rate limits.
- Persistent permissions for routine work: `.claude/settings.json` (read only when this is the only repo in a session). In the Claude app the owner can pick **Auto** mode in the mode dropdown. Never bypass platform controls.
- Interrupt the owner only for:
  - account login or authorisation, secret entry, payments;
  - physical device access, third-party written permission;
  - destructive or risky production operations, including a first production deploy and shared-infrastructure changes.

  Batch such requests: say why, what was tried, and the single minimal action.
- Everything here applies only to Auckland Smart Car Finder. Never modify, restart or disrupt NASDAQ Scanner. Check impact before touching shared system dependencies; prefer isolated environments.

## Conventions
- Python 3.12, FastAPI, SQLite (WAL). Schema change = new `backend/acf/migrations/NNNN_*.sql` (first line
  `-- additive: true|false`). Dependencies: edit `requirements*.in`, then
  `uv pip compile -p 3.12 --exclude-newer <date ≥ 2 weeks ago> --generate-hashes`.
- Matching thresholds are env-configurable (`ACF_*`, `backend/acf/config.py`); document every rule in docs/MATCHING.md.
- New provider = new module in `backend/acf/providers/` implementing `Provider` (discover + fetch/classify) + tests
  with synthetic HTML in the same shape + registry entry + PROVIDER_COVERAGE.md row with the permission basis.
- Vehicle Knowledge Database (`backend/acf/data/vehicle_knowledge.json`): only entries citing a source actually read.
- Keep `PROJECT_HANDOVER.md`, `TEST_REPORT.md`, `CHANGELOG.md` in sync with reality at the end of each session.

## Commands
```bash
bash scripts/setup_dev_env.sh                      # everything below assumes this has run (idempotent)
. .venv/bin/activate
(cd backend && python -m pytest -q && ruff check acf tests && ruff format --check acf tests)
python scripts/membench.py --listings 400        # memory budget for the 1 GB VM
(cd android/app && flutter analyze && flutter test)
bash scripts/build_release.sh v2.0.0              # backend tarball in dist/
bash scripts/build_apk.sh                         # APK in dist/
bash scripts/package_zip.sh v2.0.0                # reconstructable ZIP
bash scripts/dev.sh setup|start|enroll|collect    # local run (synthetic provider by default)
```

## Current implementation status
See `PROJECT_HANDOVER.md` §Status (kept current). Do not document planned work as done.
