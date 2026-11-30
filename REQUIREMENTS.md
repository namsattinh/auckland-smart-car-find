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
| 35 | Own Git repository | ⛔ | Local independent repo exists; the GitHub repo must be created by the owner (session cannot create repos) |
| 36 | Own database | ✅ | `/var/lib/auckland-smart-car-finder/acf.db` |
| 37 | Own backend service | ✅/🟡 | `acf-api`, `acf-worker` units; deploy pending |
| 38 | Own scheduler | ✅ | `acf-worker` |
| 39 | Own API credentials | ✅ | device tokens, own deploy key, own signing key |
| 40 | Both apps run without contention | 🟡 | Measured 41/62 MB, slice cap 220 MB; VM check pending |
| 41 | APK doesn't replace the NASDAQ app | ✅ | unique applicationId |
| 42 | Independent upgrade/rollback | ✅/🟡 | `acf-deploy` rollback (CI vm-e2e pending first CI run) |
