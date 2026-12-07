# HANDOVER — Auckland Smart Car Finder

Read this first when you RESUME PROJECT. Update it when you HANDOVER PROJECT. Detailed history: `PROJECT_HANDOVER.md`,
`CHANGELOG.md`; full implementation description: `docs/ACF_cach_hoat_dong_latest.txt`.

## v3.4.5 (2026-12-07, Claude; server-only)
- Owner: the server (not Claude) must find missing model facts by itself. `acf/learning.py` + `learned_specs`
  (migration 0010): engine size / seats per make|model|year|powertrain learned from collected adverts (>= 2 sources,
  no contradiction) after each collection and at worker start after a release. Curated `specs` for C-HR / Fielder.
- Production after deploy: learned 324, conflict 93, insufficient 1281; potential 48 -> 32; "Engine size not verified"
  28 -> 10, "Seats not verified" 25 -> 6. Remaining open items are equipment (touchscreen 29, BSM 24, AEB 21, ACC 17)
  which is per car/grade and is deliberately not learned. Owner asked Claude NOT to do manual research (quota).

## v3.4.4 (2026-12-07, Claude; app change, APK built)
- Defaults RV/SUV + Station wagon, engine ≥ 1.5 L; Save button (server-side saved filter, re-applied at app start);
  km shown as "000 km". v3.4.3 (server-only): `gaps` diagnostic + full re-score at worker start when knowledge changes.
- Production gaps (2026-12-07): 48 potential; open items: touchscreen 44, BSM 40, AEB 36, ACC 31, engine size 28,
  seats 25, hybrid type 11, colour 7. Largest group: Toyota C-HR 2017 Hybrid (7 cars). Next: extend the knowledge DB.

## v3.4.2 (2026-12-07, Claude; app change, APK built)
- Refresh Now button: "Running…" while running, then "Refresh Now" + "Finished" below it; hint/coverage texts shortened.

## v3.4.1 (2026-12-07, Claude; server-only, no APK — app stays 3.4.0)
- Owner reported "Refresh Now thất bại: Máy chủ không phản hồi". Cause: the re-filter re-read all advert text and
  committed per listing, exceeding the app's 20 s timeout on the 1-OCPU VM. Fix: `reevaluate_all(fast=True)` re-uses
  stored `vehicle_specifications` evidence and commits per 500 rows (identical results, ~26x faster). Collections
  keep the full evaluation.

## v3.4.0 (2026-12-07, Claude; owner requested app changes, so an APK is built)
- Evoque size rule dropped (matching + app filter + guide); ORC wording; Confirmed/Potential totals; scrolling filter
  summary; instant Refresh Now (re-filter only) with a success/failure message; update banner when the app opens;
  reliable APK build (`scripts/ci_build_apk.sh`). Existing listings are re-classified by the next collection/refresh (`reevaluate_all`).

## v3.3.6 (2026-12-06, Claude; server-only, owner approved: "không cần build khi chỉ thay đổi phía máy chủ")
- New sources: easyauto123 (AutoPlay) and 10 MotorCentral dealer sites (`acf/providers/motorcentral.py`), all on by
  default. Release/auto-deploy build an APK only when the app version (pubspec + `appVersion`) equals the backend
  version; v3.3.6 is backend-only, app stays 3.3.5 and the in-app Update keeps offering 3.3.5.
- Rule for future sessions: bump only `backend/acf/__init__.py` for server-only changes; bump all three only when the
  owner approves an APK build.

## State 2026-12-06 (Claude, after ChatGPT sessions of 2026-12-04/05)
- Production: v3.3.5 released and auto-deployed 2026-12-04 18:24 UTC (Actions run 47396310819): pre-deploy backup +
  restore drill (28 tables) ok, health `{"version":"3.3.5","schema":9}`, NASDAQ `/healthz` 200 before/after,
  ACF MemoryPeak 153,845,760 of 230,686,720 bytes. CI on `058e626` all green (backend, flutter, vm-e2e, gitleaks, shell).
- ChatGPT work merged into `main` (PRs #1, #2, #4, #6; all CI-green):
  - v3.3.3: sourced knowledge entries (dimensions, NZ-new Haval H6 HEV equipment); price-first ranking; uncapped,
    accumulating app lists (caps apply to email only); source name on every car; Settings "Version and Updates".
  - v3.3.4: Android refresh polling survives screen-off/background and transient network errors.
  - v3.3.5: listings with inconclusive checks stay in a labelled "Still tracking" app section instead of vanishing.
- Claude review 2026-12-06: v3.3.5 bug - `unverified_listings` did not select `reasons_json`, so every rejected or
  never-evaluated listing of a failed source would be listed (e.g. ~330 Andrew Simms cars on an outage). Fixed on
  branch `fix/unverified-section-filter` (PR), with tests; no version bump (owner approves APK builds).
- HANDOVER/TASKS had not been updated by the v3.3.4/v3.3.5 sessions; this block brings them up to date.

## In-app update (committed, not released; ships with the next version bump)
- Owner request: future versions must be installable from an Update button in the app (Settings).
- The v3.3.2 app has no button, so the owner installs the next APK by hand once; after that, Settings → Update.
- Do not bump the version just for this: the owner asks to approve APK builds (quota).

## v3.3.2 (2026-12-03, owner approved incl. APK)
- Owner-entered prices for Trade Me alert cars without a price (Cars tab → "Trade Me cars without a price").
  The owner opens the link and types the price; the server never opens Trade Me. Migration 0009 (additive).

## Branch and commit / production (2026-12-03 NZDT, Claude)
- `main` = v3.3.2, release tag `v3.3.2`, release-signed APK and backend tarball published and deployed 2026-12-03 03:21 UTC (Actions run 47026308769); schema 9. Production log: pre-deploy backup + restore drill (27 tables) passed; NASDAQ `/healthz` 200 before/after; ACF MemoryPeak 153,845,760 bytes of 230,686,720 bytes.
- Production checks on real Gmail (Deploy workflow):
  - `trademe-check`: 1 genuine alert, 10 cards (4 without price). After `refresh` it left the Inbox and is only under
    `CarFinder/Processed`; `archived_at` 23:17:15Z; clean-up mode `on`; nothing due for Trash yet (30 days).
  - `refresh` (Refresh Now): 5 sources ok, 43 checked, reads Trade Me alerts, no e-mail.
  - `collect` (manual): 5 sources ok in 120 s. Discovered: 2 Cheap Cars 91, Andrew Simms 333, Hyundai NZ 116,
    Southern Autos 23 (all new), Trade Me alerts 10. 0 confirmed, 4 potential. Settings: max price 35000, 08:00, auto on.
- Open: 0 e-mail recipients configured (owner adds them in Settings); Trade Me coverage partial (10 cars per alert;
  API unavailable); prices missing on Trade Me cards stay unknown.

## Completed features
- v3.3.0 (live):
  - Trade Me card parser and genuine-alert filter (sender, subject, DKIM/DMARC), server-side IMAP search.
  - Stable identity that ignores price, tracking token and closing time; missing prices never guessed.
  - `trademe_messages` table: label + archive after storing, ≤ 3 retries, 30-day Trash in dry-run.
  - Refresh Now reads alerts; 20-min late poll that sends no report.
  - Defaults: NZD 35,000, Hatchback/Station wagon/RV-SUV + separate size rule ≥ Evoque, seats 5/6/7. Stored settings
    are preserved; the legacy `suv_evoque` filter is migrated.
  - `/api/v1/diagnostics` and a History section; start–finish times in Pacific/Auckland.
  - `acf-admin ci` allow-list (`trademe-check`, `collect`, `app-status`, `tools-version`); `acf-deploy` updates itself.
  - Maven mirror in CI.
- v3.3.1 (merged into `main`, included in v3.3.2 production):
  - Archive via `UID MOVE` to Gmail All Mail (found by the `\All` flag), recorded only after verifying the alert left
    the Inbox; bounded retries.
  - `trademe-check` prints the stored state.
  - All alerts of all saved searches are read and merged, with no 10-car limit.
  - Counters: e-mails, saved searches, cards, unique, duplicates, parse failures. `/about` reports coverage
    "partial".
  - App: partial-coverage note in the Cars tab, Trade Me source line per car, Guide text, diagnostics counters.
  - Official API re-check documented in TRADEME_INTEGRATION_REPORT.md.
  - Commit `2ac80f5`: strict cross-provider dedupe. Hard ids decide; same source never merges; a fuzzy match needs
    make/model/year, odometer within 100 km, and the exact same price or the same colour; a colour/plate/VIN conflict
    vetoes; complete linkage, so no chaining through a third listing.

## Outstanding requirements (reviewed 2026-12-04)
1. v3.3.1 was merged into `main`; v3.3.2 passed CI, signed APK release, deploy, backup/restore drill and production health checks on 2026-12-03.
2. Production Gmail archive, Refresh Now and collection checks were verified on real mail by the previous handover; the `refresh` admin action is now implemented.
3. 30-day Gmail clean-up: enabled by default in v3.3.1; first processed messages become eligible around 2027-01-02. Re-check `trademe-check` then before relying on the cleanup audit.
   - The owner asked for automatic clean-up of processed alerts only.
   - Nothing is due before about 2027-01-02.
4. Missing Trade Me prices (4 of 10): no authorised source found yet. Never invent a price.
   - Option: a strict cross-provider match to a permitted dealer listing, whose own price shows as that listing.
5. Source investigation: AutoTrader NZ, Driven, Turners, Toyota NZ, Lexus NZ, Honda NZ, Kia NZ, Hyundai NZ,
   Mitsubishi NZ, other Auckland dealers.
   - Most were checked on 2026-11-30/12-01; see the PROVIDER_COVERAGE.md table.
   - Per source, record: status, inventory, method, completeness, update frequency, restrictions, feasibility.
   - Re-verify the dates, implement the feasible ones, and never bypass restrictions.
6. Dedupe (`2ac80f5`): update docs/MATCHING.md "Duplicates" and CHANGELOG for the new rule.
7. Final consolidated report: version, deployment, tests, inventory counts per source, blockers.

## Known bugs and limitations
- The production Inbox-archive bug above (v3.3.0).
- Trade Me coverage is partial: at most 10 cars per alert e-mail; Trade Me cars are at most "potential" and their
  availability is not re-checked.
- Official Trade Me API unavailable: in-trade sellers only since 10 Apr 2026, and no combining with other sites.
- Only 3 working dealer sources (2 Cheap Cars, Hyundai NZ Auckland dealers, Andrew Simms).
- Two potential cars lack cited dimensions (Corolla Fielder, Jeep Renegade).
- 0 e-mail recipients configured, so no daily e-mail is delivered.
- CI Gradle downloads occasionally fail with 429 or plugin resolution errors; re-running the failed job fixes it.

## Latest test results (2026-12-03, development sandbox)
- Backend: **251 passed** (pytest, synthetic data only); ruff check + format clean (last recorded handover result).
- App: **31 Flutter tests passed**; `flutter analyze` clean. v3.3.2 release-signed APK build succeeded.
- CI on main commit `76761748eea57cad2719e44f5ed9d2eaaafc95a0` (2026-12-03): all 11 check-runs completed; backend, shell, gitleaks, Flutter and VM end-to-end succeeded. Release/deploy were correctly skipped on this later docs-only commit because v3.3.2 already exists.

## Notes for the next AI
- Communicate with the owner in Vietnamese; code/docs in English; the app UI is bilingual (`lib/l10n.dart`).
- Never touch NASDAQ Scanner files/services/ports on the shared VM; $0 cost; no new VM.
- Deploys are automatic only from `main` after all CI checks pass and the version in `backend/acf/__init__.py` is new.
- Trade Me must never be scraped; only the owner's alert e-mails (IMAP).

## Snapshot (automatic)
<!-- AUTO:BEGIN snapshot -->
| Item | Value |
|---|---|
| Project | Auckland Smart Car Finder |
| Version | 3.3.2 |
| Branch / commit | `main` / `76761748eea57cad2719e44f5ed9d2eaaafc95a0` |
| Working tree | clean on `main`; ChatGPT knowledge-evidence work is isolated on `chatgpt/vehicle-knowledge-20261204` |
| Open tasks | 11 (done: 5) |
| Updated | 2026-12-04 - production verified v3.3.2; sourced vehicle knowledge updated on development branch |

**Open tasks (from TASKS.md):**
- [ ] v3.3.0: integrate ACF_TRADEME_PATCH.zip and the v3.3.0 requirements agreed with ChatGPT — waiting for the owner to upload both (the ACF_SOURCE.zip received on 2026-12-03 was identical to main v3.2.1 and contained no patch).
- [ ] Production Trade Me test with the owner's existing alert mailbox: Deploy workflow action `trademe-check` (v3.2.2) after acf-deploy has the `admin` action on the VM.
- [ ] Import, validate in CI, release and verify the daily collection SQLite fix on production (next scheduled run or controlled full collection). Local backend tests: 229 passed; production not yet verified.
- [ ] Owner: Trade Me — dedicated Gmail + App Password + Trade Me saved searches + `sudo acf-admin set-trademe-mail` on the VM; then validate the parser on the first real alert e-mail (format not yet verified).
- [ ] Owner: add an email recipient in Settings; then verify a real email delivery.
- [ ] Owner: confirm on the phone that the km Min/Max dialog and the Body label work (v3.2.0).
- [x] Knowledge: cited dimensions for Toyota Corolla Fielder E160, Jeep Renegade 4xe, GWM Haval H6; grade-specific NZ-new H6 HEV ADAS evidence (2026-12-04).
- [ ] Knowledge: cited reliability / running-cost / NVH data so the score is not mostly neutral.
- [ ] Sources: look for more permitted Auckland dealer sites with hybrid SUVs; record real reasons for unusable ones.
- [ ] Testing: independent equipment check (4 mandatory features) on a sample of real listings; false-positive rate of Confirmed once confirmed cars exist.
- [ ] NASDAQ Scanner: install the transfer kit there from a NASDAQ session (`tools/transfer/Install-Transfer.ps1`); not done from this project because its rules forbid modifying the NASDAQ repo.

**Tests:**
Recorded 12/01/2026 23:42:55 (local run (Unix)):
- **backend (pytest)**: passed - ........................................................................ [ 94%] | ............                                                             [100%] | 228 passed in 6.55s
- **app (flutter test)**: passed - 00:09 +24: offline shows an error and retry, never fake data | 00:09 +25: revoked token returns to enrollment | 00:09 +26: All tests passed!
<!-- AUTO:END snapshot -->
