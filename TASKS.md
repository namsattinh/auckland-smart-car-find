# TASKS — Auckland Smart Car Finder

The single task list shared by Claude Code and ChatGPT. `- [ ]` = open, `- [x]` = done. Keep unfinished work here
with enough detail to continue without the previous conversation. Newest priorities first.

<!-- AUTO:BEGIN summary -->
Open: 11 | Done: 5 | Updated: 2026-12-02 21:25 UTC
<!-- AUTO:END summary -->

## Open
- [ ] v3.3.0: integrate ACF_TRADEME_PATCH.zip and the v3.3.0 requirements agreed with ChatGPT — waiting for the owner to upload both (the ACF_SOURCE.zip received on 2026-12-03 was identical to main v3.2.1 and contained no patch).
- [ ] Production Trade Me test with the owner's existing alert mailbox: Deploy workflow action `trademe-check` (v3.2.2) after acf-deploy has the `admin` action on the VM.
- [ ] Import, validate in CI, release and verify the daily collection SQLite fix on production (next scheduled run or controlled full collection). Local backend tests: 229 passed; production not yet verified.
- [ ] Owner: Trade Me — dedicated Gmail + App Password + Trade Me saved searches + `sudo acf-admin set-trademe-mail` on the VM; then validate the parser on the first real alert e-mail (format not yet verified).
- [ ] Owner: add an email recipient in Settings; then verify a real email delivery.
- [ ] Owner: confirm on the phone that the km Min/Max dialog and the Body label work (v3.2.0).
- [ ] Knowledge: cited dimensions for Toyota Corolla Fielder (E160), Jeep Renegade, GWM Haval H6; cited ADAS equipment for Haval H6 HEV.
- [ ] Knowledge: cited reliability / running-cost / NVH data so the score is not mostly neutral.
- [ ] Sources: look for more permitted Auckland dealer sites with hybrid SUVs; record real reasons for unusable ones.
- [ ] Testing: independent equipment check (4 mandatory features) on a sample of real listings; false-positive rate of Confirmed once confirmed cars exist.
- [ ] NASDAQ Scanner: install the transfer kit there from a NASDAQ session (`tools/transfer/Install-Transfer.ps1`); not done from this project because its rules forbid modifying the NASDAQ repo.

## Done
- [x] Reproduce and fix scheduled collection SQLite thread-affinity error: snapshot saved searches before provider threads start; regression test passes.
- [x] Dual AI Project Transfer kit (`tools/transfer`): export, import, save-progress, installer, managed docs, GitHub workflow, tests.
- [x] v3.2.0 bilingual app, Body label, km Min/Max dialog.
- [x] v3.1.0 country-of-origin and engine-size filters.
- [x] v3.0.1 owner's complete requirements (eligibility, score, lists, My Car Search, Refresh Now/ETA, Guide, Trade Me provider).
