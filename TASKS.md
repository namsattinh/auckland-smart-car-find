# TASKS — Auckland Smart Car Finder

The single task list shared by Claude Code and ChatGPT. `- [ ]` = open, `- [x]` = done. Keep unfinished work here
with enough detail to continue without the previous conversation. Newest priorities first.
Owner tag at the start of a task: `[ChatGPT]` or `[Claude]` (that assistant only); untagged = unassigned (the
owner decides). An assistant never works on a task tagged for the other one.

<!-- AUTO:BEGIN summary -->
Open: 10 | Done: 7 | Updated: 2026-12-04
<!-- AUTO:END summary -->

## Open
- [x] Owner (once): reinstall `/usr/local/sbin/acf-deploy` from the current release (command in HANDOVER.md); then run Deploy workflow `trademe-check` / `app-status` and record the real Trade Me message + listing counts and archive results.
- [x] Gmail Trash after 30 days turned on by default (v3.3.1, owner request); first real trash due ~2027-01-02 — check `trademe-check` then.
- [ ] Owner: install APK v3.3.2 and try "Trade Me cars without a price"; the next APK adds Settings → Update.
- [ ] Owner: add an email recipient in Settings if none; then verify a real email delivery.
- [x] [ChatGPT] Knowledge: sourced dimensions for Toyota Corolla Fielder E160, Jeep Renegade 4xe and GWM Haval H6; grade-specific NZ-new Lux/Ultra HEV equipment evidence and regression test (2026-12-04). Ultra Hybrid BSM intentionally remains UNKNOWN pending grade-specific proof.
- [x] [ChatGPT] Scope reset (owner direction 2026-12-04): stop reliability / running-cost / NVH research; focus on matching cars to the owner's filters and advertised-price ranking.
- [x] [ChatGPT] Verify price-first ranking and the new uncapped, accumulating app lists in CI; confirm daily collection retains still-active matches and adds new ones, removing only sold/expired/withdrawn or no-longer-matching listings. No deployment without owner approval.
- [ ] [Claude] Sources (Southern Autos added 2026-12-03; candidates 13Autos, GVI): look for more permitted Auckland dealer sites with hybrid SUVs; record real reasons for unusable ones.
- [ ] [Claude] Testing: independent equipment check (4 mandatory features) on a sample of real listings; false-positive rate of Confirmed once confirmed cars exist.
- [x] [Claude] Release v3.3.3 (in-app Update button) - released by ChatGPT 2026-12-04; v3.3.5 is live.
- [ ] [Claude] Merge PR `fix/unverified-section-filter` (Still-tracking filter) after CI is green; ship with the next owner-approved version.
- [ ] Owner: confirm the "Still tracking" section (v3.3.5, requested via ChatGPT) is wanted.
- [ ] NASDAQ Scanner: install the transfer kit there from a NASDAQ session (`tools/transfer/Install-Transfer.ps1`); not done from this project because its rules forbid modifying the NASDAQ repo.

## Done
- [x] v3.3.0 (2026-12-03): Trade Me patch integrated + all v3.3.0 requirements; CI green; released; deployed to the VM (backup ok, NASDAQ 200); first mail poll ran on production.
- [x] Daily collection SQLite fix released (v3.2.1) and verified by a succeeded production collection (2026-12-02 20:49 UTC).
- [x] Reproduce and fix scheduled collection SQLite thread-affinity error: snapshot saved searches before provider threads start; regression test passes.
- [x] Dual AI Project Transfer kit (`tools/transfer`): export, import, save-progress, installer, managed docs, GitHub workflow, tests.
- [x] v3.2.0 bilingual app, Body label, km Min/Max dialog.
- [x] v3.1.0 country-of-origin and engine-size filters.
- [x] v3.0.1 owner's complete requirements (eligibility, score, lists, My Car Search, Refresh Now/ETA, Guide, Trade Me provider).
