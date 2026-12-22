# CLAUDE.md — instructions for any AI coding agent on Auckland Smart Car Finder

Read first: `REQUIREMENTS.md` (owner's authoritative requirements: master prompt V1 + **Master Prompt Update V2.0**, which wins on conflicts), `PROJECT_HANDOVER.md` (current state),
`ARCHITECTURE.md`, `PROVIDER_COVERAGE.md`, `DEPLOYMENT.md`, `docs/MATCHING.md`, `docs/SCHEDULER.md`, `docs/SECURITY.md`.

## What this is
An independent application (own repo, DB, services, scheduler, credentials, APK) that finds **real, currently active,
verified** used cars in Auckland matching the owner's requirements (default: hybrid SUV/station wagon/hatchback), shows them in
a Flutter Android app (tabs: Cars, My Search, Settings, History, Guide) and emails the list daily at a configurable
Pacific/Auckland time (default 05:00 since 2026-12-11; was 08:00).
It shares only the Oracle VM (and, if the owner approves, the existing HTTPS endpoint) with NASDAQ Scanner.

## Non-negotiable rules
- **Accuracy over quantity.** Never fabricate listings, specifications, test results, deployments or email delivery.
  Unknown ≠ no. Missing mandatory evidence ⇒ at most "potential", never "confirmed".
- Authoritative requirements: `docs/REQUIREMENTS.md` (owner's complete document + the 2026-12-01 amendment).
  Mandatory (docs/MATCHING.md): Auckland; body from the Cars-tab filter (no size rule since
  2026-12-07); seats (default 5/7); year (default ≥ 2016); odometer (default 0–120,000 km since 2026-12-08, hard filter);
  fuel (default full hybrid HEV + PHEV); country of origin = brand home region (default EU+UK, Japan,
  Korea); engine size ≥ a single choice (default 1.5 L since 2026-12-07); options (default touchscreen, ACC, BSM, AEB) each **evidenced**;
  **advertised price** ≤ max (default NZD 30,000; ORC never added or subtracted, shown separately); exterior colour
  = filter choice since v3.10.0 (Include/Exclude 7 basic colours, Include has Any; default Exclude black + blue; every
  shade naming a colour counts; no "colour not verified" item). Filter = `acf/filters.py`, stored server-side.
  Cruise control ≠ ACC; parking sensors ≠ BSM; collision warning ≠ AEB; navigation/CarPlay ≠ touchscreen.
- Three levels (docs/MATCHING.md): **confirmed** (all mandatory evidenced), **potential** (basics met, verified active,
  advertised price within budget, no confirmed failure, but some mandatory item not evidenced — shown in a separate
  section with the open items), **rejected** (confirmed failure). Unverified availability is never shown as confirmed/potential and never emailed; since v3.3.5 a car that was a
  match and whose latest check was inconclusive appears only in the labelled app section "Still tracking"
  (`pipeline.unverified_listings`: stable rejections and never-evaluated rows excluded, `ACF_UNVERIFIED_KEEP_DAYS`). Missing ad text ≠ absence.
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
- **Owner rules (2026-12-01):** lists = Confirmed, **My Car Search
  Matches** (owner's saved searches, `acf/mysearch.py`), Potential. Since v3.3.3 the app lists are uncapped and
  accumulate (lowest advertised price first); `ACF_CONFIRMED_SHOWN`/`ACF_POTENTIAL_SHOWN` cap the email only.
  Email at most once per recipient per Auckland date and **only if ≥ 1 verified Confirmed or My Car Search match**
  (none on collection failure; `ACF_EMAIL_ONLY_CONFIRMED`); emailed links re-checked within 60 min before sending.
  **Refresh Now** (owner 2026-12-07): re-applies the filter to the stored data at once (`reevaluate_all`, job kind
  `refilter`, seconds), opens no website, never discovers, never emails; the admin `refresh` still runs `recheck_tracked`.
  The daily search (`run_collection`) discovers incrementally with bounded parallelism. Cars-tab **Update** saves the
  filter and re-filters stored data at once (no discovery, no re-check job). **Idle catch-up** (owner 2026-12-22,
  v3.18.0): every 15 min when the worker is free, a small batch of tracked cars whose last check is > 18 h old is
  re-checked (oldest first, ≤ 6 per source; `pipeline.stale_tracked`, `Worker.catch_up`, runs kind `catchup`, hidden
  from History), so newly matching cars appear within minutes. App tabs: Cars, My Search, Shortlist, Settings,
  History, **Guide** (built from live `/about` data — keep it in sync; since v3.15.0 short; since v3.16.1 sources grouped by yard suburb, nearest to Forrest Hill first (`acf/areas.py`; every new source needs a known suburb), a one-line Trade Me note, no unusable sources, no current filter, no fixed rules), author marquee "Johnny_Vu". App language
  English (default) or Vietnamese (`lib/l10n.dart`, every UI text as `L.t('English', 'Tiếng Việt')`).
- **Web version** (owner 2026-12-07, v3.5.0): the same Flutter app at `https://<nsv2 domain>/acf/`, **no login**; public
  visitors may view/filter/save/refresh; admin functions (recipients, time, app update, diagnostics, prices, imports)
  stay device-token only; Trade Me tracking links are hidden from the web (`ACF_PUBLIC_WEB`, docs/SECURITY.md).
- **Shortlist** (owner 2026-12-07, v3.6.0; VI "Xe đã chọn"): tick box on each car card **moves** the car into its own tab after a Yes/No confirmation (v3.10.2)
  (it leaves Cars/My Search); there, select + **Delete** moves cars back. Kept server-side (`acf/shortlist.py`),
  re-checked only with the daily search (v3.6.2); since v3.7.5 cars no longer advertised leave it (no status line), and it
  is sorted/searchable like Cars. Matching and e-mail are unaffected.
- **New cars** (owner 2026-12-07, v3.6.4–3.6.5): cars first seen in the latest daily search have a light-blue title only (no background/badge) and are listed first in each list (price order kept within groups), `is_new`.
- **Order, search, price range** (owner 2026-12-08, v3.7.0): app lists sorted new → name A–Z → newest year → lowest price (since v3.16.3: new → cheapest vs market → name A–Z → newest year → lowest price; since v3.18.1 a Sort box offers cheapest vs market / newest year / newest listed / lowest price / lowest km); a search box narrows the shown list; the Cars filter has price From/To (defaults 0 / 35,000; Settings has no price since v3.7.1; advertised price, ORC ignored).
- **Exclude** (owner 2026-12-09, v3.8.0; VI "Loại trừ"): names typed in the My Search tab hide every car whose name
  contains them (case/space/punctuation-insensitive) from all app lists and the e-mail (`acf/exclusions.py`, applied
  when lists are read; nothing deleted; Remove shows them again).
- **Listing limit** (owner 2026-12-09, v3.9.0; VI "Thời hạn tin: [30] ngày", Cars tab between the filter and the search
  box): cars first seen more than N days ago (default 30) are hidden from every list and the e-mail even if still
  advertised; Shortlisted cars stay (`exclusions.keep`, kv `listing_max_age_days`).
  Since v3.15.0 (owner 2026-12-11) such cars are also **deleted** from the server at each daily search
  (`exclusions.purge_expired`; Shortlist and owner-added cars stay); their source key is kept in `expired_listings`
  so a still-advertised car is never downloaded again as "new".
- **Compact cards** (owner 2026-12-09, v3.9.0): car cards show name, year, km, fuel, price, source; "+" shows the rest; tapping the name opens the listing (v3.10.1).
- **Add car** (owner 2026-12-10, v3.12.0; VI "Thêm xe"): Shortlist tab, Android only — owner-typed cars (e.g. Facebook
  Marketplace) via `/api/v1/imports`, listed under "Added by you"; Facebook/Trade Me links are never fetched.
- **Source health + finder** (owner 2026-12-11, v3.16.1): a source failing 3 daily searches in a row is retired (left
  out, re-tried weekly, nothing deleted; `acf/sourcehealth.py`); after the daily e-mail the server adds permitted
  Auckland dealers by itself from `acf/data/dealer_candidates.json` (`acf/sourcefinder.py`; same permission checks as
  hand-added sources; no need to ask the owner). **Add candidate hosts to that file every session.**
- **Price vs market** (owner 2026-12-11, v3.16.0): car cards show % below/above the median advertised price of
  similar cars held on the server (same make/model/fuel, year ±1, km ±30,000, ≥ 3 distinct cars, else nothing;
  `acf/market.py`, docs/MATCHING.md). Informational only: matching and e-mail are unaffected.
- **NZ owners** (owner 2026-12-12, v3.16.6): car cards show "Owner: N" (v3.16.7) only when the listing states it (MotorCentral
  "NZ Owners" row; `nz_owners`, NULL = not stated). Informational only: matching and e-mail are unaffected.
- **Copyable text** (owner 2026-12-07, v3.6.5): the tabs are wrapped in `SelectionArea` (long-press on Android, drag on the web).
- **Trade Me:** only via the owner's own saved-search alert e-mails read over IMAP from a dedicated Gmail
  (`providers/trademe_email.py`, `acf-admin set-trademe-mail`); never request trademe.co.nz; such listings are at
  most potential.
- **AutoTrader** (owner 2026-12-13, v3.17.0): same rules, via the owner's AutoTrader saved-search alert e-mails in the
  same Gmail (`providers/autotrader_email.py`, sender `mailer@autotrader.co.nz`); never request autotrader.co.nz
  (its terms allow browser viewing for personal use only); links hidden from public web visitors.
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
- **Standing approval (owner, 2026-12-08):** Claude may deploy server-only releases to production without asking
  (still only from `main` with all required CI checks green; NASDAQ health verified before/after).
  **Since 2026-12-11 (owner): ask the owner before every APK release** (any version bump that makes the app version
  equal the backend version, which builds and publishes an APK). Server-only releases keep the app version lower.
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

## Dual AI transfer (Claude Code ⇄ ChatGPT) — owner request 2026-12-02
- Kit: `tools/transfer/` (README there). Shared state lives in `HANDOVER.md`, `TASKS.md`, `PROJECT_STATUS.md`,
  `PROJECT_REQUIREMENTS.md` (generated from `docs/REQUIREMENTS.md`), `CHATGPT.md`; protocol in the AUTO block below.
- **After every meaningful milestone** (and before ending a session) update `TASKS.md` + `HANDOVER.md`, then run
  `pwsh tools/transfer/Save-Progress.ps1 -Message "<milestone>"` (add `-Unfinished` for half-done work: it goes to a
  `wip/` branch, never to `main`). pwsh is installed by `scripts/setup_dev_env.sh`.
- **RESUME PROJECT:** `git fetch`; look for `chatgpt/import-*` branches (ChatGPT work, already validated by the
  importer + CI); integrate them via PR when CI is green; then follow HANDOVER.md → TASKS.md.
- **HANDOVER PROJECT:** update TASKS/HANDOVER, Save-Progress, then `pwsh tools/transfer/Export-Project.ps1 -RunTests`
  and send the owner `transfer-out/PROJECT_TRANSFER.zip` (the Transfer workflow also publishes it as an artifact).

## Current implementation status
See `PROJECT_HANDOVER.md` §Status (kept current). Do not document planned work as done.

<!-- AUTO:BEGIN transfer-protocol -->
## Dual AI transfer protocol (Claude Code ⇄ ChatGPT) — maintained by tools/transfer

**Source of truth:** the GitHub repository `namsattinh/auckland-smart-car-find` (branch `main`). ZIP files are only the
transport between the two assistants. No OpenAI API and no Codex are used; ChatGPT is the normal chat product, with
the owner uploading/downloading files. Neither assistant has to review the other's work (no mandatory cross-review);
the automated validation (tests, secret scan, conflict check) is the gate.

**Shared files** (keep them current; the parts between `AUTO` markers are regenerated by the kit):
| File | Purpose | Who edits |
|---|---|---|
| `PROJECT_REQUIREMENTS.md` | All requirements, generated from the authoritative sources in `transfer.config.json` | nobody (edit the sources) |
| `PROJECT_STATUS.md` | Version, branch, commit, tests, recent commits (auto) + notes | kit + both AIs (notes) |
| `HANDOVER.md` | Current focus, next steps, blockers, owner actions, notes for the next AI | both AIs |
| `TASKS.md` | The single task list (`- [ ]` open, `- [x]` done) | both AIs |
| `CLAUDE.md` / `CHATGPT.md` | Instructions for each assistant | owner / both AIs |

**RESUME PROJECT** (the owner says this to either assistant):
1. Claude: `git pull`; check for `chatgpt/import-*` branches (ChatGPT work imported by the kit) and integrate them
   after their validation passed. ChatGPT: open the uploaded `PROJECT_TRANSFER.zip`.
2. Read in this order: `HANDOVER.md` → `TASKS.md` → `PROJECT_STATUS.md` → `PROJECT_REQUIREMENTS.md` → own
   instruction file (`CLAUDE.md` / `CHATGPT.md`).
3. Continue with the first open task in `TASKS.md` unless the owner says otherwise. Do not redo finished work.

**HANDOVER PROJECT** (the owner says this to either assistant):
1. Update `TASKS.md` (tick finished tasks, add new ones, keep unfinished work as open tasks with enough detail) and
   `HANDOVER.md` (what was done, what is half-done and where, next steps, blockers, owner actions).
2. Claude: run `pwsh tools/transfer/Save-Progress.ps1 -Message "<what>"` (commits and pushes; unfinished work goes
   to a `wip/` branch, never straight to `main`), then `Export-Project.ps1` (or let the GitHub
   workflow build the package) and give the owner `PROJECT_TRANSFER.zip`.
   ChatGPT: produce `CHATGPT_UPDATE.zip` exactly as described in `CHATGPT.md` and tell the owner to import it.

**Safety rules (both assistants):** never include credentials, API keys, SSH keys, `.env` files, databases or real
personal data; never weaken tests to make them pass; never change deployment or CI files without the owner's
explicit request (they are protected paths and the importer refuses them by default); production deploys happen only
from `main` after all CI checks pass — an import never deploys.

**Owner commands (one line each; Windows PowerShell 5.1 or PowerShell 7; Git for Windows signed in to GitHub):**
- Export (clones the project the first time, then `git pull`; writes `PROJECT_TRANSFER.zip` to Downloads):
  `$p="$HOME\auckland-smart-car-finder"; if(!(Test-Path $p)){git clone -q https://github.com/namsattinh/auckland-smart-car-find $p}; powershell -NoProfile -ExecutionPolicy Bypass -File "$p\tools\transfer\Export-Project.ps1" -Root $p -Pull -NoDocUpdate`
- Import (takes `CHATGPT_UPDATE.zip` from Downloads, validates it, commits it on a `chatgpt/import-*` branch and pushes it):
  `$p="$HOME\auckland-smart-car-finder"; git -C $p pull -q; powershell -NoProfile -ExecutionPolicy Bypass -File "$p\tools\transfer\Import-Project.ps1" -Root $p -Package "$HOME\Downloads\CHATGPT_UPDATE.zip" -Push`
- Browser only (no PC tools): download the `PROJECT_TRANSFER` artifact from the latest *Transfer* workflow run on
  GitHub (Actions tab); upload `CHATGPT_UPDATE.zip` into `transfer/inbox/` (Add file → Upload files) — the workflow
  imports it into a `chatgpt/import-*` branch and starts CI for it.
<!-- AUTO:END transfer-protocol -->

<!-- AUTO:BEGIN project-facts -->
Project: Auckland Smart Car Finder | Version: 3.2.2 | Branch: `main` | Open tasks: 11 | Updated: 2026-12-02 21:25 UTC
<!-- AUTO:END project-facts -->
