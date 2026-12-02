# HANDOVER — Auckland Smart Car Finder

Read this first when you RESUME PROJECT. Update it when you HANDOVER PROJECT. Detailed history: `PROJECT_HANDOVER.md`,
`CHANGELOG.md`; full implementation description: `docs/ACF_cach_hoat_dong_latest.txt`.

## Current focus
- v3.2.0 is live (2026-12-02): bilingual app (English default / Vietnamese), country-of-origin and engine-size filters,
  km filter Min:/Max: entered in a dialog, Body label fix.
- Dual AI Project Transfer kit (`tools/transfer/`) added for Claude Code ⇄ ChatGPT hand-overs.

## Done recently
- v3.2.0: language switch (Settings → Language), Body label, km Min/Max dialog.
- v3.1.0: origin (brand home region; default Europe/Japan/Korea) and engine size (≥ choice; default 2.0 L) filters.
- v3.0.x: owner's complete requirements (`docs/REQUIREMENTS.md`): HEV/PHEV, size ≥ Evoque, colour rule, score rubric,
  three lists, My Car Search, Refresh Now with progress/ETA, incremental daily search, Trade Me e-mail provider, Guide.

## Unfinished work (exact state)
- Production daily collection of 2026-12-02 07:13 NZDT failed with SQLite thread-affinity errors for all three dealer sources (owner History screenshot). Root cause reproduced locally: Worker.extra_tracked queried the main-thread connection from provider threads. Worker.run_job now builds mysearch.make_tracker on the owning thread and passes the in-memory predicate to both collection paths. Saved searches are snapshotted at job start. New regression test reproduces the failure before the fix and passes after it. Full backend suite: 229 passed (Python 3.13.5). Ruff unavailable locally; Android unchanged and not tested. Import, CI, release and production verification remain pending.
- Two potential cars (Corolla Fielder Hybrid with dealer body "Rv/suv", Jeep Renegade 4xe) are probably smaller than
  the Evoque but have no cited dimensions yet.

## Next steps
1. Integrate the validated import branch, release through normal CI, and verify a real scheduled/full collection on production. Do not resend the failed daily email automatically.
2. Owner actions below (Trade Me Gmail, VM tool update, email recipient).
3. Knowledge: cited dimensions for more models (Corolla Fielder, Jeep Renegade, Haval H6), cited reliability/cost
   data for the score.
4. Look for more permitted dealer sources (record real reasons for unusable ones).

## Blockers and owner actions
- **Trade Me:** create a dedicated Gmail + App Password, create Trade Me saved searches that e-mail it, then on the VM
  run `sudo acf-admin set-trademe-mail` (hidden prompt).
- **VM tools (once):** reinstall `/usr/local/sbin/acf-deploy` and `acf-admin` from `/opt/auckland-smart-car-finder/current/deployment/vm/`
  (enables pre-deploy backup + restore drill and the resource report in production).
- **Email:** add at least one recipient in Settings.
- **Phone:** install the latest APK; confirm the km dialog and Body label on the real device.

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
| Version | 3.2.2 |
| Branch / commit | `main` / `f66b6a7ceed3` |
| Working tree | 12 uncommitted change(s) (unfinished work is included in exports) |
| Open tasks | 11 (done: 5) |
| Updated | 2026-12-02 21:25 UTC - v3.2.2 |

**Open tasks (from TASKS.md):**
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

**Tests:**
Recorded 12/01/2026 23:42:55 (local run (Unix)):
- **backend (pytest)**: passed - ........................................................................ [ 94%] | ............                                                             [100%] | 228 passed in 6.55s
- **app (flutter test)**: passed - 00:09 +24: offline shows an error and retry, never fake data | 00:09 +25: revoked token returns to enrollment | 00:09 +26: All tests passed!
<!-- AUTO:END snapshot -->
