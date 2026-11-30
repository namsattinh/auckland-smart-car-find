# Project handover — Auckland Smart Car Finder

_Last updated: 2026-11-30 22:30 NZDT. Owner times Pacific/Auckland; technical times UTC._

## Status
| Area | State |
|---|---|
| Repository | **github.com/namsattinh/auckland-smart-car-find** (branch `main`); created by owner 2026-11-30 |
| Backend (FastAPI, SQLite, providers, validation, matching, dedup, scheduler, email, auth, backup) | Complete; 136 tests pass locally and in CI |
| Android app (Flutter; Cars/Settings/History) | Complete; 11 tests + analyze pass locally and in CI; local APK is **debug-signed** |
| Live data | 2 Cheap Cars works (real run: 89 active, 52 Auckland). **0 confirmed today.** After the sourced KB, the C-HR G and CX-5 PROACTIVE miss only touchscreen evidence |
| Equipment KB | 6 entries from official Toyota (C-HR 2016 release, TSS 2014 release) and Mazda (CX-5 KF 2016 equipment table) documents |
| CI | First run: backend, flutter, gitleaks, shell **green**. vm-e2e: install, forced-command deploy, duplicate refusal and rollback **green on a real systemd runner**; only the final check had a test bug (secrets dir correctly unreadable by the runner), fixed in 7e5113b |
| Production | **Not deployed.** Needs the owner's Cloud Shell run (signing setup + `acf_cloudshell_setup.sh`) |
| NASDAQ Scanner | Not touched |

## Progress checklist
- [x] Phase 0: investigate sources, terms and robots; environment; NASDAQ docs (read-only)
- [x] Phase 1: repo, schema, settings, auth, config
- [x] Phase 2: live provider (2 Cheap Cars) + coverage registry; live run
- [x] Phase 3: validation, dedup, matching, equipment evidence + sourced KB
- [x] Phase 4: scheduler (DST), email (idempotent, six fields)
- [x] Phase 5: Flutter app + APK (debug-signed)
- [x] Phase 6: tests (136 backend + 11 Flutter), security checks, memory benchmark, local installer/deploy run
- [x] Phase 7: CI / Release / Deploy workflows, GitHub repo, CI green except one vm-e2e test bug (fixed, rerunning)
- [ ] Phase 7: release-signed APK (needs owner: `acf_android_signing_setup.sh`)
- [ ] Phase 8: production deploy, real email, HTTPS route, NASDAQ before/after (needs owner Cloud Shell run)
- [ ] Phase 8: real-device test (owner's phone)
- [ ] Owner decision: "needs checking" list / source permissions / email alerts (see Owner actions)
- [x] Phase 9: docs, ZIP package (rebuilt after each phase)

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
  - `GET /history`, `GET /emails`, `GET /providers`.

## Providers, validation, matching, scheduler, email
- Providers: PROVIDER_COVERAGE.md.
- Validation, matching and dedup: docs/MATCHING.md.
- Scheduler: docs/SCHEDULER.md.
- Email:
  - Gmail SMTP over SSL 465 with an App Password (`acf-admin set-email`);
  - one message per recipient;
  - states `accepted` / `failed` / `unknown`; "accepted" is NOT inbox delivery.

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
1. **Coverage.** Only one legitimate live source (2 Cheap Cars, JDM imports). Trade Me, AutoTrader, Turners, Driven and Toyota/Lexus NZ forbid automated use or require approval.
2. **Few or no confirmed matches.**
   - Dealer feature lists rarely state BSM or a touchscreen, so the strict rules give "unverified".
   - The equipment knowledge base is empty on purpose. Entries need cited JDM grade specifications, and research is pending.
   - Even with the KB, touchscreen for JDM imports usually stays unknown, because head units are dealer- or aftermarket-fitted.
3. **HTTPS route.** It depends on one block in NASDAQ's Caddyfile. A NASDAQ host re-setup would remove it; NASDAQ is unaffected and the route can be re-applied.
4. **Build sandbox.** Maven Central blocks the build sandbox's IP. The local APK build used Google's Maven Central mirror through a local Gradle init script that is not in the repo; CI uses Maven Central directly.
5. **No real-device test yet** (install, start, upgrade, link opening).

## Known bugs
None open. Fixed during development:
- ORC not loaded on pre-send revalidation;
- fuel parsed only from the engine field;
- FastAPI dependencies broken by `from __future__ import annotations`;
- `sudo` dropping `SSH_ORIGINAL_COMMAND` in the forced command;
- KB "not standard" wrongly treated as absent for retrofittable features.

## Remaining tasks (in order)
1. ~~Owner creates the GitHub repo → push~~ done; CI green except a vm-e2e test bug fixed in 7e5113b (rerun in progress).
2. Owner runs `acf_android_signing_setup.sh`, then Release v1.0.0 (signed APK).
3. Owner runs `acf_cloudshell_setup.sh` (DEPLOY ACF, Gmail sender, ROUTE ACF), then verify:
   - the scheduler;
   - a real email;
   - the app on the phone;
   - NASDAQ health before/after.
4. Extend the sourced equipment KB (done: C-HR, CX-5 KF). Next: RAV4, X-Trail, Outlander, Vezel, CX-3. Touchscreen evidence for JDM imports remains the main gap.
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
5. Product decision (asked 2026-11-30): add a separate "needs checking" list (all rules met except exactly one unevidenced item, e.g. touchscreen), and/or have Claude draft permission requests to Trade Me and Auckland dealer groups.
