# Test report

## v3.3.0 (2026-12-03, development sandbox) — EXECUTED
- Backend: 243 pytest tests pass (synthetic data only), ruff check + format clean. New tests cover:
  - parsing the owner's alert fixture (10 cards: 6 hybrid, 3 petrol, 1 electric, 4 without a price);
  - a missing price never guessed; tracking links kept and never fetched;
  - the sender/subject/authentication filter and server-side IMAP search;
  - identity and dedupe, ignoring closing time and price; idempotent refresh;
  - Refresh Now ingest; the late poll with bounded retries and no report;
  - archive only after storing; failed/unparseable alerts left in the Inbox; non-Gmail mailboxes untouched;
  - the 30-day Trash in dry-run and on modes; unrelated mail never touched;
  - filter defaults and the legacy filter migration, the size rule, diagnostics, and the CLI not printing secrets.
- App: 30 Flutter widget tests pass, `flutter analyze` clean. New tests cover the size filter, History
  start–finish times, the diagnostics section (no links), and the Guide Trade Me rules.

## Dual AI transfer kit (2026-12-02) — EXECUTED
| Suite | Result |
|---|---|
| Kit tests `tools/transfer/tests/Test-Transfer.ps1` | **73 passed** on PowerShell 7.4.6 (Linux, sandbox + GitHub Actions) and Windows PowerShell 5.1 (GitHub Actions windows-2022): export exclusions (.env, keys, secret content, node_modules, databases), unfinished work included, managed docs, valid import on its own branch, owner's untracked files untouched, rollback, conflict detection, failing tests -> rollback, protected paths, secrets, .env, path traversal, invalid JSON, dry run, full-tree packages, Save-Progress (wip branch, secret refusal), installer |
| Real project export | 167-170 files, ~426 KB, backend 228 + app 26 tests recorded; CI artifact `PROJECT_TRANSFER` built automatically after CI (inspected: no secrets, all managed documents) |
| Real import (clone of this repo) | simulated ChatGPT update (doc change, new test, TASKS.md) imported on `chatgpt/import-*`, 229 backend tests passed; second run with lint enabled: ruff format error -> import rejected and rolled back, untracked files kept |
| Browser path (GitHub) | package uploaded to `transfer/inbox/` -> workflow consumed it, imported it into `chatgpt/import-20261202-000153`, pushed; CI on that branch failed on `ruff format` (formatting of the simulated file) -> never reached main; test branch deleted afterwards |


## v3.0.0 (2026-12-01, development sandbox) — EXECUTED
| Suite | Tests | Result |
|---|---|---|
| backend (synthetic) | **225** | **225 passed**; ruff check + format clean. New: HEV/PHEV powertrain rules (incl. cited GWM Haval H6 HEV), size vs Evoque, seats, km hard filter, colour rule (black/blue variants, two-tone, unknown), advertised-price rule, score rubric + completeness + tie-break, owner filter API (validate/save/re-filter/re-check), My Car Search (CRUD, validation, dedup, email section), Refresh Now = all tracked listings with per-source progress/ETA, incremental daily search, Trade Me alert parsing (IMAP read-only, sender check, tracking parameters), `/about` live data, Andrew Simms fuel fallback from the dealer title |
| Flutter | **23** | **23 passed**; `flutter analyze` clean. New: filter check-box lists + Update (PUT body, empty-list refusal), live progress/ETA/per-source lines and total time, reconnect to a running job, three lists with score/evidence and ORC wording, My Car Search create (make → model) / toggle / delete, Guide tab from live data (Vietnamese), author marquee animation, history kind + duration, UTF-8 decoding |
| Real data (no mocks) | Refresh Now on 86 tracked listings | **139.8 s**, peak RSS 70 MB, 76 active, 1 expired, 9 verification failures → 8 fixed by the fuel fallback (PROVIDER_COVERAGE.md) |
| CI | vm-e2e (real sshd, deploy, pre-deploy backup + restore drill, rollback, resource report) | see GitHub checks for the release commit |


## V2.4.0 (2026-12-01, development sandbox) — EXECUTED
| Suite | Tests | Result |
|---|---|---|
| backend (synthetic) | **197** | **197 passed**; ruff clean. New: Refresh Now fetches only the shown cars' pages (no sitemap), follows the car moving up when a shown car is sold, falls back to a full search after 26 h, quick checks excluded from the daily lead time |
| Flutter | **15** | **15 passed**; analyze clean. New: "Last check" / "Last full search", button explanation, About tab paragraph |


## V2.3.0 (2026-12-01, development sandbox) — EXECUTED
| Suite | Tests | Result |
|---|---|---|
| backend (synthetic) | **193** | **193 passed**; ruff clean. New: no email without a confirmed match or after a failed collection (and the old behaviour when the rule is switched off), only the 2 closest potential matches in `/cars`, `/about` criteria and sources, `/about` requires auth |
| Flutter | **14** | **14 passed**; `flutter analyze` clean. New: About tab in Vietnamese (sources, unavailable Trade Me, price, email rule), "The 2 closest of N" subtitle |


## V2.2.0 (2026-11-30, development sandbox) — EXECUTED
| Suite | Tests | Result |
|---|---|---|
| backend total (synthetic) | **187** | **187 passed**; ruff check + format clean |
| — `test_knowledge.py` | 19 | +2: Korean trim patterns (Seltos LX vs LX+, Sportage 2WD vs AWD LX Plus, Stonic GT Line vs GT Line+, LX-T), market/year windows (unknown market and JDM never use NZ-new brochures; Niro 'HEV Light' without 'Plus' gets no inference) |
| Live re-evaluation (same real listings as v2.1.0) | — | **2 confirmed** (2021 Kia Seltos, 2020 Kia Seltos LTD), 113 potential, 400 rejected, 12 hidden |


## V2.1.0 (2026-11-30, development sandbox) — EXECUTED
| Suite | Tests | Result |
|---|---|---|
| backend total (synthetic) | **185** | **185 passed**; ruff check + format clean |
| — `test_hyundainz.py` (new) | 6 | pass: Auckland dealer filter, sale price (struck-out price ignored), 301 → expired, URL/page mismatch → verification failed |
| — `test_andrewsimms.py` (new) | 5 | pass: JSON-LD parsing, "Drive Away" = ORC included, canonical check, 301 to /stock → expired |
| — `test_matching.py` | 23 | pass incl. no brand/country bias without evidence, reliability only from cited variant evidence, Korean SUV models, brand-neutral SUV detection (unknown "Station Wagon" ≠ rejected), short model codes (Haval H6), saloon |
| Live (real Andrew Simms + Hyundai NZ, run 4, 2026-11-30 15:05–15:28 UTC) | — | 437 listings checked, 0 provider failures; with 2 Cheap Cars: **1 confirmed, 115 potential, 399 rejected**, 12 hidden (unknown basics). Every rejection reviewed by body/model: utes, hatchbacks, people movers, sedans only |
| Flutter, CI, APK | — | see below and PROJECT_HANDOVER.md (CI run on the v2.1.0 commit) |


## V2.0.0 (2026-11-30, development sandbox) — EXECUTED
| Suite | Tests | Result |
|---|---|---|
| backend total (unit + mock integration, synthetic) | **167** | **167 passed** |
| — new `test_knowledge.py` | 17 | pass: standard-spec inference, grade override, OPTIONAL needs per-car evidence, retrofittable vs non-retrofittable NOT_AVAILABLE, conflicts → UNKNOWN, JDM ≠ NZ-new, year range, missing ad ≠ absence, negation beats spec, validation rejects uncited/malformed knowledge, shipped knowledge valid, DB sync idempotent, research tasks upsert and never reopen done |
| — `test_matching.py` (V2) | 18 | pass: potential vs confirmed vs rejected, unknown ORC → potential (not rejected) unless the advertised price is over budget, indirect evidence → potential, confirmed absence rejects, stale / temporarily unavailable / verification-failed → availability_unknown (hidden), unknown basics → unverified (hidden) |
| — `test_email.py` (V2) | 9 | pass: CONFIRMED / POTENTIAL sections, six fields in both, "+ on-road costs (unknown)", "No confirmed matches today." |
| — `test_api.py` (V2) | 39 | pass: potential list + uncertainties, research backlog, knowledge summary, history potential count, manual import (Trade Me URL not fetched, not listed; permitted-provider URL verified), auth on all new endpoints |
| — `test_worker.py` (V2) | 16 | pass incl. potential-only daily email |
| Flutter | **12** | **12 passed**; `flutter analyze` clean. New: Potential section, uncertainty note, unknown-ORC price |
| Static | — | ruff clean; ShellCheck clean; pip-audit: no known vulnerabilities |
| GitHub Actions CI (run 46436285793, v2.0.0) | — | **all green**: backend, flutter (analyze, test, APK build), gitleaks, shell, vm-e2e (real installer, deploy, rollback on systemd) |
| Memory | — | worker 42 MB, API 59 MB peak (budgets 120 / 90) |
| Live (real 2 Cheap Cars, 2026-11-30 13:59–14:03 UTC) | — | 91 checked, 91 active, 0 failures; 0 confirmed, 37 potential, 54 rejected (details in VEHICLE_KNOWLEDGE_REPORT.md) |
| Trade Me live tests | — | **not executed**: no authorised access (TRADEME_INTEGRATION_REPORT.md) |
| Device, deployment, real email | — | **not executed**: owner actions pending |

---

# V1 test report (kept for history)

_Run 2026-11-30 (NZDT) in the development sandbox (Linux x86-64, Python 3.12, Flutter 3.47.9). Only tests that were
actually executed are reported as passed._

## 1. Unit + mock integration tests (synthetic data only) — EXECUTED
| Suite | Tests | Result | Covers |
|---|---|---|---|
| backend `tests/test_api.py` | 31 | pass | auth required on every private endpoint (401), enrollment single-use/expiry/rate-limit, revoked token, hashed token storage, default settings (30000 / 08:00 / ON / Pacific/Auckland), save + remove recipients, invalid price/time/email/duplicates/too many (422), refresh queue + no overlap + rate limit, budget change applied, provider coverage honesty, health without secrets, OpenAPI |
| backend `tests/test_worker.py` | 15 | pass | full day collect-then-send-once, 07:30 schedule, change to past time → tomorrow, change during collection, auto OFF + manual refresh (no email), OFF after collection → skipped, no recipients, collection failure notice (not "no vehicles"), "No matching vehicles found today.", sold between collection and send excluded, downtime catch-up + missed, restart recovery + DB-level overlap prevention, scheduled waits for manual job, settings persist across restart/migrations, DST-start nonexistent time |
| backend `tests/test_validation.py` | 16 | pass | active, sold, withdrawn, redirect to search (removed), soft 404 (HTTP 200), 410, redirect to homepage, 503/timeout = temporarily unavailable (not sold), wrong vehicle id, off-site redirect refused, HTTP 200 alone insufficient, detail parsing, missing details, unknown ORC label, ORC unknown when FAQ unreadable |
| backend `tests/test_http.py` | 15 | pass | SSRF (http, other host, IP literals v4/v6, credentials, ports, file://), robots.txt wildcards/precedence/agent groups, 5xx robots = disallow, throttling, network errors |
| backend `tests/test_matching.py` | 13 | pass | default budget incl. ORC + fee allowance, changed budget, unknown ORC → unverified, ORC-included price, < 2016 rejected, location, SUV body rules, missing vs absent equipment, optional features never reject, > 100k km allowed but ranked lower, hybrid/PHEV preferred and petrol accepted, inactive/stale |
| backend `tests/test_equipment.py` | 12 | pass | cruise ≠ ACC, parking sensors ≠ BSM, collision warning ≠ AEB, navigation/CarPlay ≠ touchscreen, package names = indirect only, negation, case-sensitive abbreviations, knowledge-base lookup (grade + market), retrofittable vs absent, KB entries cite sources |
| backend `tests/test_pipeline.py` | 10 | pass | collect/confirm/public fields (no score), removed listing counted, temporary failure not sold, price change detected, stale hidden, budget re-evaluation, partial + complete provider failure, cross-source duplicate shown once (cheapest), synthetic hidden in production, pre-send revalidation |
| backend `tests/test_email.py` | 7 | pass | exactly six fields, no score/images, clickable link, no-matches/failure/partial texts, HTML escaping of listing text, one message per recipient + idempotent re-run, retry limit, interrupted send → unknown and not re-sent |
| backend `tests/test_dedup.py` | 5 | pass | VIN exact, different VINs never merged, cross-source fuzzy only, conservative thresholds, representative choice |
| backend `tests/test_timeutil.py` | 7 | pass | HH:MM validation, NZDT/NZST offsets, DST gap/repeat, next delivery, lead time |
| backend `tests/test_backup_security.py` | 5 | pass | backup/restore round-trip, never overwrite, corruption detected, retention, no secrets/real emails/DBs/keys tracked in git |
| **backend total** | **136** | **136 passed** (≈2 s) | |
| Flutter `test/app_test.dart` | 11 | **11 passed** | price/email/duplicate validation, formatting, https-only links + server URL; enrollment flow (wrong code, token stored); Cars tab six fields, last/next update, View Listing opens browser; Refresh Now polling + button disabled while running; Settings defaults, change price/time (24 h picker)/recipients + save payload; remove recipient, duplicate/invalid email blocked, auto OFF; History tab; offline error + retry; revoked token → enrollment |

Static checks executed: `ruff check` + `ruff format --check` clean; `flutter analyze` no issues; ShellCheck 0.11.0 (warning level) clean on all scripts; `pip-audit` → no known vulnerabilities.

Performance/memory (`scripts/membench.py --listings 400`, synthetic): worker peak RSS **41 MB**, API **62 MB** (budgets 120 / 90 MB; systemd limits 160 / 110 MB, slice 220 MB).

## 2. Live integration tests (real permitted source) — EXECUTED
- 2 Cheap Cars full collection, 2026-11-30 04:57–05:02 UTC, from the sandbox: sitemap 654 URLs; 90 pages checked; 89 active, 1 verification failure (since fixed); 52 in Auckland; **0 confirmed** (equipment not evidenced in listings). Details: PROVIDER_COVERAGE.md.
- Real-site behaviours confirmed: soft-404 for invalid ids (HTTP 200 "Sorry - Not Found"), 301 to search page for removed listings, ORC NZD 755 published in FAQ.

## 3. Build — EXECUTED
- Android release APK built locally: `app-release.apk`, 52.0 MB, package `nz.aucklandsmartcarfinder.auckland_smart_car_finder`, versionName 1.0.0 / versionCode 10000, targetSdk 36, permission INTERNET only. **Signed with the debug key** (release key needs the owner's one-time signing setup). `apksigner verify` passed.
- Backend release tarball (`scripts/build_release.sh v1.0.0`) builds reproducibly.

## 4. Installer / deploy — EXECUTED
- Local (sandbox without systemd, using a test shim that runs the units' ExecStart lines):
  - real `acf_setup_host.sh` worked: users, private Python 3.12, hash-pinned deps, port 8741, health;
  - forced-command deploy of v1.0.1, duplicate deploy refused, `install-local` over SSH refused, shell-injection attempt refused, `acfdeploy` has no other sudo rights.
  - **Bug found and fixed:** a deploy could report success while the old process was still serving. Health must now report the exact new version, otherwise it rolls back automatically.
- GitHub Actions CI run 46390087770 (2026-11-30), on a real systemd runner:
  - backend ✅, flutter (analyze, test, APK build) ✅, gitleaks ✅, shell ✅;
  - vm-e2e: install ✅, forced-command deploy v1.0.1 ✅, duplicate refused ✅, rollback to v1.0.0 ✅, NASDAQ stand-in `/healthz` 200 before/after ✅.
  - vm-e2e's last step failed on a **test bug**: the runner user could not `stat` the secrets file, which proves it is protected. Fixed in 7e5113b.
- GitHub Actions CI run 46390933634 (commit 7e5113b): **all jobs green**: backend, flutter, gitleaks, shell, vm-e2e (incl. secrets file 0640 and unreadable by unprivileged users, enrollment code, backup + restore drill under systemd).

## 5. NOT executed yet (blocked — see PROJECT_HANDOVER.md)
| Test | Why not yet |
|---|---|
| Production deploy, scheduler on the VM, real email send, HTTPS route, NASDAQ before/after health | needs repository + owner's Cloud Shell run (`DEPLOY ACF`, Gmail App Password) |
| APK install / start / upgrade / link opening on a real phone | requires the owner's Android device |
| Live collection from the VM's IP | needs deployment |
