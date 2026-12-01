# TASKS — Auckland Smart Car Finder

The single task list shared by Claude Code and ChatGPT. `- [ ]` = open, `- [x]` = done. Keep unfinished work here
with enough detail to continue without the previous conversation. Newest priorities first.

<!-- AUTO:BEGIN summary -->
Open: 10 | Done: 4 | Updated: 2026-12-01 23:56 UTC
<!-- AUTO:END summary -->

## Open
- [ ] Find and fix the cause of the failed production daily collection on 2026-12-02 07:13 NZDT (18:13 UTC); needs the error text from the app's History tab or `sudo acf-admin status`.
- [ ] Owner: Trade Me — dedicated Gmail + App Password + Trade Me saved searches + `sudo acf-admin set-trademe-mail` on the VM; then validate the parser on the first real alert e-mail (format not yet verified).
- [ ] Owner: reinstall the VM tools `acf-deploy` / `acf-admin` from `current/deployment/vm/` (pre-deploy backup and resource report in production).
- [ ] Owner: add an email recipient in Settings; then verify a real email delivery.
- [ ] Owner: confirm on the phone that the km Min/Max dialog and the Body label work (v3.2.0).
- [ ] Knowledge: cited dimensions for Toyota Corolla Fielder (E160), Jeep Renegade, GWM Haval H6; cited ADAS equipment for Haval H6 HEV.
- [ ] Knowledge: cited reliability / running-cost / NVH data so the score is not mostly neutral.
- [ ] Sources: look for more permitted Auckland dealer sites with hybrid SUVs; record real reasons for unusable ones.
- [ ] Testing: independent equipment check (4 mandatory features) on a sample of real listings; false-positive rate of Confirmed once confirmed cars exist.
- [ ] NASDAQ Scanner: install the transfer kit there from a NASDAQ session (`tools/transfer/Install-Transfer.ps1`); not done from this project because its rules forbid modifying the NASDAQ repo.

## Done
- [x] Dual AI Project Transfer kit (`tools/transfer`): export, import, save-progress, installer, managed docs, GitHub workflow, tests.
- [x] v3.2.0 bilingual app, Body label, km Min/Max dialog.
- [x] v3.1.0 country-of-origin and engine-size filters.
- [x] v3.0.1 owner's complete requirements (eligibility, score, lists, My Car Search, Refresh Now/ETA, Guide, Trade Me provider).
