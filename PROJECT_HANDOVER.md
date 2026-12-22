# Project handover — Auckland Smart Car Finder

_Last updated: 2026-12-01 NZDT (v3.0.0). Owner times Pacific/Auckland; technical times UTC._

## Status (v3.0.0 — owner's complete requirements, docs/REQUIREMENTS.md, + 2026-12-01 amendment)
| Area | State |
|---|---|
| Repository | github.com/namsattinh/auckland-smart-car-find (`main`) |
| Backend | v3.0.0: HEV/PHEV + size-vs-Evoque + seats + km + colour + advertised-price rules; owner filter (`acf/filters.py`, `/api/v1/filters`); score rubric with completeness; My Car Search (`acf/mysearch.py`); Refresh Now = all tracked listings with progress/ETA (`acf/jobs.py`); incremental daily search; Trade Me e-mail-alert provider; 225 tests |
| Android | v3.0.0: tabs Cars (filters + Update, progress/ETA, three lists) · My Search · Settings · History · Guide (Vietnamese, live data); author marquee; 23 tests |
| Live data | Under the new default rules few cars qualify (hybrid SUV ≥ Evoque ≤ NZD 30,000 is rare on the 3 working sources); see PROVIDER_COVERAGE.md. Trade Me (largest market) awaits the owner's Gmail setup |
| Trade Me | Provider ready (owner's own saved-search alert e-mails via IMAP); **blocked on owner**: dedicated Gmail + app password + saved searches + `acf-admin set-trademe-mail` |
| Deploy | Automatic on version bump when CI is green (owner approval 2026-12-01). **v3.0.0 live** (2026-12-01; schema 6; NASDAQ 200 before/after; slice ≈ 104 MB). The VM's root tool `/usr/local/sbin/acf-deploy` is still the old version, so the pre-deploy backup/restore drill and resource report do not yet run in production — owner must reinstall acf-deploy/acf-admin from `current/deployment/vm/` once (docs/ACF_cach_hoat_dong_latest.txt §18). CI deliberately cannot update root-run tools. |
| Measurements | Real data (sandbox): Refresh Now 86 listings in 139.8 s (70 MB); daily search 210.5 s (74 MB), 440 unchanged irrelevant listings skipped; 100-listing independent check: link/year/km/fuel/region 100 %, price 98 % (2 untracked listings repriced) |
| NASDAQ Scanner | Not touched (read-only health checks only) |

## Owner rules (current)
See CLAUDE.md "Owner rules" and docs/REQUIREMENTS.md; superseded: "2 closest potential", "quick check", "About" tab name, odometer as preference, drive-away price.

## Progress checklist (V2 phases)
- [x] Phase 0 audit and baseline (V1 preserved; additive migration)
- [x] Phase 1 Knowledge DB, migrations, variant identification, evidence, backlog
- [x] Phase 2 fresh 2 Cheap Cars run, reprocess, before/after
- [x] Phase 3 classification, equipment, ranking, validation, regression
- [x] Phase 4 Trade Me: all legitimate methods investigated; request drafted; manual import implemented
- [x] Phase 5 provider expansion: Hyundai NZ (4 Auckland dealers) and Andrew Simms (Auckland Central Kia) added; Giltrap, Ingham, Ebbett, Kia NZ, Genesis NZ recorded as unavailable
- [x] Korean addition: equal treatment (tests), Korean terms, Tucson NX4 knowledge, evidence-based comparison
- [x] Korean per-trim research round 2: Seltos, Sportage, Niro, Niro Plus, Stonic, Tucson Series II, Kona (NZ-new, cited)
- [ ] Still open: Santa Fe DM, Sorento 2017, Korando, Kona 2021+, Seltos facelift ACC/BSM, Niro SG2 by grade, Genesis; recalls, reliability, NZ costs, comfort
- [x] Phase 6 automated enrichment: backlog, reuse, re-classification (research itself is manual/dev-session)
- [x] Phase 7 Android sections + email sections
- [x] Phase 8 scheduler, email, refresh with V2 lists (tests)
- [ ] Phase 9 signed APK, deployment, NASDAQ before/after (owner actions)
- [x] Phase 10 docs, reports, ZIP v2.0.0

## Environment (fully automated, owner directive 2026-12-01)
- `bash scripts/setup_dev_env.sh` installs and repairs the whole project toolchain idempotently:
  - Python 3.12 venv with hash-pinned deps;
  - Flutter 3.47.9;
  - Android SDK;
  - a Gradle mirror, only when Maven Central is blocked.

  It was verified on a fresh clone (backend and Flutter tests pass).
- The cloud environment `auckland-smart-car-finder` (personal) has:
  - this script as its setup script, run on fresh containers (first real run pending a new session);
  - unrestricted network, so there are no per-domain approvals.
- `.claude/settings.json`: allow rules for routine commands (read in single-repo sessions). The owner can also pick **Auto** mode in the app.
- The owner is only asked for logins, secrets, payments, the phone, written third-party permission, or risky production steps.

## Layout
```
backend/acf/            application package (see ARCHITECTURE.md table)
backend/acf/migrations/ 0001_init.sql (additive)
backend/acf/data/       equipment_kb.json (empty until sourced entries are added)
backend/tests/          135 synthetic tests
android/app/            Flutter app (lib/api.dart, lib/screens.dart, lib/main.dart, lib/storage.dart, test/)
deployment/systemd/     acf.slice, acf-api, acf-worker, acf-backup(.timer)
deployment/vm/          acf_setup_host.sh, acf-deploy (forced command), acf-admin, acf_inspect.sh, acf_caddy_route.sh
deployment/oci/         acf_cloudshell_setup.sh, acf_android_signing_setup.sh (owner runs in OCI Cloud Shell)
scripts/                build_release.sh, build_apk.sh, package_zip.sh, membench.py, dev.sh, windows/dev.ps1
.github/workflows/      ci.yml, release.yml, deploy.yml
docs/                   MATCHING.md, SCHEDULER.md, SECURITY.md, openapi.json
```

## Database schema
See ARCHITECTURE.md → Data model and `backend/acf/migrations/0001_init.sql`.

## API (`/api/v1`, OpenAPI in docs/openapi.json)
- Public: `GET /health`, `POST /auth/enroll`.
- Bearer token required:
  - `GET /me`;
  - `GET /cars`, `GET /cars/{id}` (incl. equipment evidence);
  - `GET|PUT /settings` (price, time, auto, recipients);
  - `POST /refresh`, `GET /refresh/{job_id}`;
  - `GET /history`, `GET /emails`, `GET /providers`;
  - V2: `GET /cars` also returns `potential[]` (with `uncertainties`, `price_includes_orc`); `GET /research/backlog`;
    `GET /knowledge/summary`; `GET|POST /imports`, `DELETE /imports/{id}` (owner-submitted listings, kept separate).

## Providers, validation, matching, scheduler, email
- Providers: PROVIDER_COVERAGE.md.
- Validation, matching and dedup: docs/MATCHING.md.
- Scheduler: docs/SCHEDULER.md.
- Email:
  - Gmail SMTP over SSL 465 with an App Password (`acf-admin set-email`);
  - one message per recipient;
  - states `accepted` / `failed` / `unknown`; "accepted" is NOT inbox delivery.

## Web version (v3.5.0)
- `https://nst-nasdaq-scanner.duckdns.org/acf/` (trailing slash; http redirects to https via NASDAQ's Caddy) serves the
  same Flutter app built for the browser from the release's `web/` folder (`ACF_WEB_DIR` overrides). Same API, same data.
- **No login** (owner decision 2026-12-07): public visitors can view and filter; admin functions stay token-only
  (docs/SECURITY.md). `ACF_PUBLIC_WEB=false` closes it. Trade Me tracking links are hidden from the web.
- Bare `/acf` redirects (308) to `/acf/` since v3.5.1 (owner-approved; `acf_caddy_route.sh redirect`, deploy action
  `caddy-redirect`). If NASDAQ's Caddyfile is ever rewritten, re-run `apply` (it now includes the redirect).
- Each release is about 13 MB compressed (web ≈ 30 MB unpacked); old releases on the VM are not pruned automatically.

## Shortlist (v3.6.0)
- Tick box on every car card moves the car into the Shortlist tab (it leaves Cars/My Search; v3.6.1); there,
  selection boxes + Select all + Delete move cars back. Ticked cars live in the Shortlist tab (`acf/shortlist.py`, table `shortlist`, shared by
  web and app). Re-checked only inside the daily search job (v3.6.2); sold cars stay listed as
  "No longer available" until unticked. App tabs: Cars, My Search, Shortlist, Settings, History, Guide.
- New cars (first seen in the latest daily search) have a light-blue title only (`is_new`, v3.6.4; the background/badge was unreadable in dark mode). Web CanvasKit loads from Google's CDN (v3.6.4). New cars are listed first; all tab text is selectable/copyable (v3.6.5). The web page reloads itself when a newer version is deployed (version.json check, v3.6.6). v3.7.0: price From/To in the Cars filter, lists sorted new → make A–Z → newest year → lowest price, search box on Cars/My Search. v3.7.1: Settings has no price; filter price defaults From 0 / To 35,000. v3.7.2: km default 0–120,000; Defaults applies the system defaults at once. v3.7.4: Trade Me cars without a price sorted/coloured/tickable like Cars. v3.7.5: Shortlist sorted + searchable, no status line, gone cars leave it; one-line tab labels. v3.8.0: My Search "Exclude" list hides car names from all lists and the e-mail (`acf/exclusions.py`). v3.9.0: MotorCentral newer-template SOLD markers; compact car cards with "+"; listing limit (default 30 days) hides cars first seen longer ago. v3.10.0 (server+web+APK): colour filter Include/Exclude with 7 basic colours. v3.10.1: tapping a car name opens the listing. v3.10.2: Shortlist tick asks Yes/No first. v3.11.0: GVI (gvi.kiwi) source. v3.12.0: "Add car" in the Shortlist tab (imports UI, Android only). v3.13.0: 10 more Auckland dealers (7 MotorCentral + `providers/jsonld.py`: MotorCom, Motor Traders, Kaitiaki Cars). v3.13.1: + Mr Motors, Lincoln Road Cars, South Auckland Motors, Auckland Central Nissan. v3.14.0: + 43 MotorCentral dealers from the Yardstock directory and Tristram Auckland; MotorCentral fuel/sale-price/older-template fixes. v3.15.0 (APK): short Guide with copyable text; listing limit deletes old cars from the server (`expired_listings` keeps their keys); cross-source duplicates by same price within 1,000 km or same basic colour within 100 km; only the newest APK kept. v3.15.1: + 10 dealers (Jan Japan incl. Wairau Road, Grande, Bro Cars, A2Z, Wheels Online, Auckland MINI Garage, Manukau Autos, Roger Gill, Forthing Auckland, Fasst Auto). v3.16.0: price vs market on car cards (`acf/market.py`, median of ≥ 3 similar held cars; APK 3.16.0 owner-approved); daily time default 05:00 (migration 0013 moved the current setting); `providers/dealerplatforms.py` (Autostock + PHP vehicle-detail dealer platforms): GM Car Wholesalers, Best Cars 4 U, Motor Mates, Esteem Cars, 13 Autos, Ute Direct, Osaka Carz, G Class Motors, Automax Cars, NZ Auto Hub, Silver Fern Autos. v3.16.1: Guide sources grouped by yard suburb, nearest to Forrest Hill first (`acf/areas.py`; APK 3.16.1 owner-approved); + Motor Brothers (JSON-LD /stock, UUID ids); v3.16.2: market note computed only for shown cars (lists were slow); sources failing 3 daily searches in a row are retired and re-tried weekly (`acf/sourcehealth.py`); automatic source finder after the daily e-mail adds permitted Auckland dealers from `acf/data/dealer_candidates.json` (`acf/sourcefinder.py`, tables `auto_sources`/`source_candidates`, migration 0014) - add candidate hosts to that file each session. v3.16.3–3.16.5: list order new → cheapest vs market → name → year → price (APK 3.16.4); re-filter in a background thread (Refresh Now timeouts). v3.16.6: "NZ owners: N" on car cards when MotorCentral states it (`nz_owners`, migration 0015; web now, Android from the next APK). v3.16.7 (APK, owner-approved): label shortened to "Owner: N". v3.16.8: AutoTrader alert preview in `trademe-check` (owner subscribed 2026-12-13, same Gmail); v3.17.0: `providers/autotrader_email.py` (AutoTraderEmail subclasses TradeMeEmail: same mailbox, `trademe_messages` table, archive/trash; never requests autotrader.co.nz; at most potential; links hidden on the public web). v3.17.1: daily-search re-check queue ordered new → tracked (oldest check first) → rest, so live matches off a list page are not starved by the batch bound. v3.18.0: idle-time catch-up re-check (`Worker.catch_up`, every 15 min when free, ≤ 40 cars / ≤ 6 per source, last check > 18 h).

## Android
- Application id `nz.aucklandsmartcarfinder.auckland_smart_car_finder` (independent of the NASDAQ app). versionCode = X·10000 + Y·100 + Z.
- First start: enter the server address (default `https://nst-nasdaq-scanner.duckdns.org/acf`) and the one-time code from `sudo acf-admin enroll`.
- The token is stored in encrypted storage. A 401 returns the app to the enrollment screen.
- Upgrades keep data only when the APK is signed with the same release key. The debug-signed 1.0.0 preview must be uninstalled once before installing the first release-signed APK.

## Deployment
See DEPLOYMENT.md. Measured memory: worker 41 MB, API 62 MB, against the 1 GB VM.

## Test results
See TEST_REPORT.md.

## Known limitations
1. **Coverage.** Three legitimate live sources (2 Cheap Cars, Hyundai NZ Auckland dealers, Andrew Simms). Trade Me, AutoTrader, Turners, Driven, Giltrap, Ingham, Ebbett and Toyota/Lexus NZ forbid automated use or require approval.
2. **Few or no confirmed matches.**
   - Dealer feature lists rarely state BSM or a touchscreen, so the strict rules give "unverified".
   - The equipment knowledge base is empty on purpose. Entries need cited JDM grade specifications, and research is pending.
   - Even with the KB, touchscreen for JDM imports usually stays unknown, because head units are dealer- or aftermarket-fitted.
3. **HTTPS route.** It depends on one block in NASDAQ's Caddyfile. A NASDAQ host re-setup would remove it; NASDAQ is unaffected and the route can be re-applied.
4. **Build sandbox.** Maven Central blocks the build sandbox's IP. `scripts/setup_dev_env.sh` then installs a user-level Gradle init script (Google's Maven Central mirror); CI uses Maven Central directly.
5. **No real-device test yet** (install, start, upgrade, link opening).

## Known bugs
None open. Fixed during development:
- ORC not loaded on pre-send revalidation;
- fuel parsed only from the engine field;
- FastAPI dependencies broken by `from __future__ import annotations`;
- `sudo` dropping `SSH_ORIGINAL_COMMAND` in the forced command;
- KB "not standard" wrongly treated as absent for retrofittable features;
- Hyundai NZ sale price concatenated with the old price;
- real SUVs listed as "Station Wagon" (Haval, Range Rover, Defender, Model Y, BYD) rejected as not SUVs.

## Remaining tasks (in order)
1. ~~Owner creates the GitHub repo → push → CI green~~ done (run 46390933634).
2. Owner runs `acf_android_signing_setup.sh`, then Release v1.0.0 (signed APK).
3. Owner runs `acf_cloudshell_setup.sh` (DEPLOY ACF, Gmail sender, ROUTE ACF), then verify:
   - the scheduler;
   - a real email;
   - the app on the phone;
   - NASDAQ health before/after.
4. Extend the sourced equipment KB (done: C-HR, CX-5 KF, RAV4, X-Trail, Tucson NX4 and Series II, Seltos, Sportage, Niro, Stonic, Kona 2019). Next, equally: Santa Fe, Sorento, Korando, Outlander, Eclipse Cross, Vezel, CX-3. Many dealer listings do not state NZ-new, so brochure facts cannot apply to them. Touchscreen evidence remains the main gap.
5. If the owner obtains permission from another source (dealer group, Turners e-mail alerts), add a provider.

## Recovery
- VM lost: provision a replacement only by owner decision, run `acf_cloudshell_setup.sh`, then restore the latest backup (DEPLOYMENT.md).
- Cloud Shell home lost: re-create admin access via OCI Bastion (NASDAQ RUNBOOK §5), then rerun the setup scripts; they are idempotent.
- Android signing key lost: reinstall is required (uninstall + install). Never generate a second key while the copy in `~/.auckland-smart-car-finder/android-signing/` exists.

## Upgrade
Bump `backend/acf/__init__.py` and `android/app/pubspec.yaml`, add a CHANGELOG entry, merge with green CI, then run Actions → Release → Deploy backend. Install the new APK over the old one.

## Owner actions (batched)
1. ~~Create the GitHub repository~~ — done 2026-11-30 (`namsattinh/auckland-smart-car-find`).
2. In OCI Cloud Shell, run the signing setup and the Cloud Shell setup (DEPLOYMENT.md). They need: typed approvals, a Gmail **App Password** for the sender account (hidden input), and `ROUTE ACF` to approve the HTTPS route.
3. Install the APK on the phone and enter the enrollment code.
4. Optional legal decision: whether Turners e-mail alerts may be processed. Their Website Terms 4.2 restrict storing content.
5. ~~Product decision on a "needs checking" list~~: superseded by V2 (Potential section implemented).
6. Send the Trade Me / dealer permission requests (docs/PERMISSION_REQUESTS.md) if wanted; confirm the two Trade Me help pages in a browser.
