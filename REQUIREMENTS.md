# Requirements (summary of the owner's MASTER PROJECT REQUIREMENTS v1.0) and acceptance status

The owner's full requirements document (35 sections) is authoritative. In short:
- An independent Android app plus backend on the shared Oracle VM.
- It finds real, active, verified, de-duplicated SUVs in Auckland that meet the mandatory rules (docs/MATCHING.md), and emails them daily at the configured Auckland time.
- Settings are edited in the app: maximum price (default 30,000 incl. on-road costs), daily time (default 08:00), recipients, and an automatic ON/OFF switch.
- Constraints: $0 cost, no fake data, NASDAQ Scanner protected.

Status legend: ✅ implemented and tested here · 🟡 implemented, verification pending (deployment/device) · ⛔ blocked.

| AC | Criterion | Status | Evidence / blocker |
|---|---|---|---|
| 01 | Install the APK | 🟡 | APK built (debug-signed); install needs the owner's phone |
| 02 | Open the app | 🟡 | Widget tests pass; a real-device start is pending |
| 03 | Real confirmed listings from ≥ 1 live source when available | 🟡 | Live source works (89 active listings). **0 currently confirmed**, because listings do not evidence BSM/touchscreen/ACC. Reported honestly, not faked. |
| 04 | Click opens the direct listing | ✅/🟡 | Widget test (url_launcher, https only); real device pending |
| 05 | Expired/sold/invalid excluded | ✅ | test_validation, test_pipeline; real soft-404/301 behaviour observed |
| 06 | Duplicates removed | ✅ | test_dedup, test_pipeline |
| 07 | Default max price 30,000 | ✅ | test_api, test_matching |
| 08 | Change price in a text box | ✅ | Flutter settings test |
| 09 | New price applied | ✅ | test_api `budget_change_applies_immediately` |
| 10 | Default 08:00 Auckland | ✅ | test_api, test_timeutil |
| 11 | Time picker | ✅ | Flutter test (24 h picker) |
| 12 | Scheduler uses the new time | ✅ | test_worker |
| 13 | Add multiple recipients | ✅ | Flutter + API tests |
| 14 | Remove recipients | ✅ | Flutter + API tests |
| 15 | Save without reinstalling | ✅ | API PUT /settings |
| 16 | Settings persist across app/server restarts | ✅/🟡 | Backend is authoritative; test_worker restart; VM reboot pending |
| 17 | Daily automatic update | ✅/🟡 | test_worker; on the VM after deploy |
| 18 | Daily email | 🟡 | Logic tested with a fake SMTP; real Gmail send needs the App Password |
| 19 | Exactly six fields | ✅ | test_email |
| 20 | URLs verified shortly before sending | ✅ | pre-send revalidation, ≤ 60 min (test_worker) |
| 21 | Refresh Now | ✅ | API + Flutter tests |
| 22 | Works with the phone off | 🟡 | Server-side worker; on the VM after deploy |
| 23 | NZ daylight saving | ✅ | test_timeutil, test_worker |
| 24 | Optional equipment never rejects | ✅ | test_matching |
| 25 | Mandatory equipment verified, not assumed | ✅ | test_equipment, live run |
| 26 | NASDAQ Scanner unaffected | 🟡 | Isolation by design + before/after checks in the scripts; needs the deploy run |
| 27 | Automated tests + deploy scripts | ✅ | 135 + 11 tests; scripts in `deployment/` |
| 28 | Reconstructable ZIP | ✅ | `scripts/package_zip.sh` |
| 29 | No fake listings in production | ✅ | Fixture provider gated + `is_synthetic` hidden (test_pipeline) |
| 30 | No secrets in git | ✅ | test_backup_security; gitleaks in CI |
| 31 | Honest provider coverage | ✅ | PROVIDER_COVERAGE.md, `/api/v1/providers` |
| 32 | Failure ≠ "zero matches" | ✅ | test_worker failure notice |
| 33 | No photos/ads/scores in email | ✅ | test_email |
| 34 | Maintainable by another agent | ✅ | CLAUDE.md, PROJECT_HANDOVER.md, docs |
| 35 | Own Git repository | ✅ | github.com/namsattinh/auckland-smart-car-find (created by owner 2026-11-30) |
| 36 | Own database | ✅ | `/var/lib/auckland-smart-car-finder/acf.db` |
| 37 | Own backend service | ✅/🟡 | `acf-api`, `acf-worker` units; deploy pending |
| 38 | Own scheduler | ✅ | `acf-worker` |
| 39 | Own API credentials | ✅ | device tokens, own deploy key, own signing key |
| 40 | Both apps run without contention | 🟡 | Measured 41/62 MB, slice cap 220 MB; VM check pending |
| 41 | APK doesn't replace the NASDAQ app | ✅ | unique applicationId |
| 42 | Independent upgrade/rollback | ✅/🟡 | `acf-deploy` rollback (CI vm-e2e pending first CI run) |

---

# Master Prompt Update V2.0 (2026-11-30) — summary and acceptance status

V2 consolidates V1 and wins on conflicts. It adds:
- a separate **Vehicle Knowledge Database**: independent, cited specifications; standard vs optional equipment; JDM ≠ NZ-new;
- **three-level classification** (confirmed / potential / rejected);
- **Trade Me as a critical priority**, investigated through every legitimate method;
- an automatic research backlog;
- separate Confirmed/Potential sections in the app and email;
- reports TRADEME_INTEGRATION_REPORT.md and VEHICLE_KNOWLEDGE_REPORT.md.

Legend: ✅ implemented and tested · 🟡 implemented, verification pending (deploy/device/authorisation) · ⛔ blocked · ❌ not done.

| AC | Criterion | Status | Evidence / blocker |
|---|---|---|---|
| 01 | Preserve working functionality | ✅ | All V1 tests kept (updated only where V2 changed the rules) |
| 02 | No unnecessary rebuild | ✅ | Additive migration 0002; same stack |
| 03 | NASDAQ unaffected | 🟡 | Nothing touched; VM before/after check runs with the owner's deploy |
| 04 | Independent Car Finder | ✅ | Own repo, DB, services, port, users, APK id |
| 05 | Real listings collected | ✅ | Fresh run: 91 active (2 Cheap Cars) |
| 06 | Additional permitted providers investigated/implemented | ✅/⛔ | 12 sources investigated; only 2 Cheap Cars permits automation (PROVIDER_COVERAGE.md) |
| 07 | Trade Me high priority | ✅ | TRADEME_INTEGRATION_REPORT.md |
| 08 | All reasonable legitimate Trade Me methods investigated | ✅ | 8 methods |
| 09 | Accurate Trade Me status | ✅ | "No authorised integration, 0 % coverage" |
| 10 | Authorisation request prepared | ✅ | docs/PERMISSION_REQUESTS.md §1 (not sent; the owner sends it) |
| 11 | No unauthorised Trade Me access | ✅ | No scraping; imports never fetch Trade Me pages (test) |
| 12 | Listing DB operational | ✅ | |
| 13 | Knowledge DB operational | ✅ | Migration 0002, knowledge.py, sync, tests |
| 14 | Independent technical research | ✅ | 6 official manufacturer sources read |
| 15 | Persistent reusable knowledge | ✅ | Versioned JSON synced to DB; reused on every run |
| 16 | Accurate variant identification | ✅ | Make/model/market/year/grade, confidence recorded (21 high / 13 medium / 57 none) |
| 17 | Distinguish markets | ✅ | test_markets_are_never_equated |
| 18 | Distinguish standard/optional | ✅ | OPTIONAL needs per-car evidence (tests) |
| 19 | Missing ad info is not automatic rejection | ✅ | 37 potential instead of hidden |
| 20 | Mandatory equipment verified with evidence | ✅ | |
| 21 | Unknown not confirmed | ✅ | |
| 22 | Confirmed absence rejected | ✅ | tests |
| 23–25 | Correct confirmed / potential / rejected | ✅ | test_matching (V2 cases) |
| 26 | Unverified availability not active | ✅ | `availability_unknown` never shown |
| 27 | Reprocess real 2 Cheap Cars data | ✅ | Fresh run 2026-11-30 13:59 UTC |
| 28 | Before/after results | ✅ | VEHICLE_KNOWLEDGE_REPORT.md |
| 29–31 | Android Confirmed / Potential sections; no rejected | ✅ | Flutter tests |
| 32–40 | Settings, time, DST, recipients, persistence, refresh (no email) | ✅ | V1 tests retained |
| 41 | Separate email sections | ✅ | test_email |
| 42 | Six fields | ✅ | |
| 43 | Revalidate before email | ✅ | Confirmed **and** potential re-checked |
| 44–46 | Dedup, remove sold/expired, failure ≠ zero results | ✅ | |
| 47–48 | Actual coverage, no pretend searches | ✅ | |
| 49 | Daily operation independent of Claude | ✅/🟡 | Worker on the VM; deploy pending |
| 50 | Accurate enrichment capability | ✅ | Report: backlog automated, research manual/dev-session |
| 51 | Works with phone/computer off | 🟡 | After deploy |
| 52 | Installable APK | 🟡 | Built (debug-signed); release key needs the owner's setup |
| 53 | APK does not interfere with NASDAQ | ✅ | Unique applicationId |
| 54–55 | Tests implemented, executed and documented | ✅ | TEST_REPORT.md |
| 56–58 | No fake listings/specs, no secrets in git | ✅ | |
| 59 | Backup/restore | ✅ | Unit tests and CI vm-e2e |
| 60 | Independent upgrade/rollback | ✅ | CI vm-e2e |
| 61 | Reconstructable ZIP | ✅ | auckland-smart-car-finder-v2.0.0.zip |
| 62 | Another agent can continue | ✅ | CLAUDE.md, handover, reports |
| 63 | Acceptable Oracle resources | 🟡 | Measured 42/59 MB; VM check at deploy |
| 64 | Actual costs reported | ✅ | NZD 0/month |


## Owner change requests after V2.0

| Date | Request (owner, Vietnamese, paraphrased) | Implementation |
|---|---|---|
| 2026-12-01 | "If no car is found, no email is needed; the app shows only about 2 cars closest to the criteria." | `ACF_EMAIL_ONLY_CONFIRMED=1`: no email unless ≥ 1 confirmed match (also none on collection failure). `ACF_POTENTIAL_SHOWN=2`: app and email list the 2 potential matches with the fewest open items. Tests: test_worker, test_api, Flutter |
| 2026-12-01 | "Add a Help/About tab describing in Vietnamese what the app does, where the data comes from (which websites) and the selection criteria." | 4th tab "Giới thiệu", built from `GET /api/v1/about` (live criteria and sources with last successful read). Flutter test |
| 2026-12-01 | "Refresh takes very long and ends with an error" → owner chose option A: "Refresh Now re-checks only the cars shown" | `pipeline.quick_check` (≈ 1 min): re-checks the confirmed + 2 closest potential cars, follows cars moving up when one is gone; full search remains the daily job (and the fallback when older than 26 h). App shows "Last check" and "Last full search", explains the button; About tab updated. Tests: test_worker (4 new), Flutter |
