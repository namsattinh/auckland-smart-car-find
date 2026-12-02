# TASKS — Auckland Smart Car Finder

The single task list shared by Claude Code and ChatGPT. `- [ ]` = open, `- [x]` = done. Keep unfinished work here
with enough detail to continue without the previous conversation. Newest priorities first.

<!-- AUTO:BEGIN summary -->
Open: 11 | Done: 5 | Updated: 2026-12-02 21:25 UTC
<!-- AUTO:END summary -->

## Open
- [ ] Owner (once): reinstall `/usr/local/sbin/acf-deploy` from the current release (command in HANDOVER.md); then run Deploy workflow `trademe-check` / `app-status` and record the real Trade Me message + listing counts and archive results.
- [ ] Review the Gmail Trash dry-run counts after 30 days of processed alerts; the owner decides whether to set `ACF_TRADEME_TRASH_MODE=on`.
- [ ] Owner: install APK v3.3.0 and check the Size filter, History diagnostics and Guide on the phone.
- [ ] Owner: add an email recipient in Settings if none; then verify a real email delivery.
- [ ] Knowledge: cited dimensions for Toyota Corolla Fielder (E160), Jeep Renegade, GWM Haval H6; cited ADAS equipment for Haval H6 HEV.
- [ ] Knowledge: cited reliability / running-cost / NVH data so the score is not mostly neutral.
- [ ] Sources: look for more permitted Auckland dealer sites with hybrid SUVs; record real reasons for unusable ones.
- [ ] Testing: independent equipment check (4 mandatory features) on a sample of real listings; false-positive rate of Confirmed once confirmed cars exist.
- [ ] NASDAQ Scanner: install the transfer kit there from a NASDAQ session (`tools/transfer/Install-Transfer.ps1`); not done from this project because its rules forbid modifying the NASDAQ repo.

## Done
- [x] v3.3.0 (2026-12-03): Trade Me patch integrated + all v3.3.0 requirements; CI green; released; deployed to the VM (backup ok, NASDAQ 200); first mail poll ran on production.
- [x] Daily collection SQLite fix released (v3.2.1) and verified by a succeeded production collection (2026-12-02 20:49 UTC).
- [x] Reproduce and fix scheduled collection SQLite thread-affinity error: snapshot saved searches before provider threads start; regression test passes.
- [x] Dual AI Project Transfer kit (`tools/transfer`): export, import, save-progress, installer, managed docs, GitHub workflow, tests.
- [x] v3.2.0 bilingual app, Body label, km Min/Max dialog.
- [x] v3.1.0 country-of-origin and engine-size filters.
- [x] v3.0.1 owner's complete requirements (eligibility, score, lists, My Car Search, Refresh Now/ETA, Guide, Trade Me provider).
