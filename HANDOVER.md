# HANDOVER — Auckland Smart Car Finder

Read this first when you RESUME PROJECT. Update it when you HANDOVER PROJECT. Detailed history: `PROJECT_HANDOVER.md`,
`CHANGELOG.md`; full implementation description: `docs/ACF_cach_hoat_dong_latest.txt`.

## Current focus
- v3.3.0 is live (deployed 2026-12-02 22:06 UTC = 2026-12-03 11:06 NZDT, CI 5/5 green, pre-deploy backup + restore
  drill ok, NASDAQ /healthz 200 before/after, schema 8). Trade Me alert e-mails are a live source; the first mail
  poll ran right after the start (collection run succeeded 22:06:03Z).

## Done recently
- v3.3.0: Trade Me card parser (owner patch) + genuine-alert filter (sender/subject/DKIM-DMARC), server-side IMAP
  search, stable identity, `trademe_messages` (label `CarFinder/Processed` + archive after storing, ≤3 retries, 30-day
  Trash in dry-run), Refresh Now reads alerts, 20-min late poll (no report), defaults NZD 35,000 + Hatchback/Station
  wagon/RV-SUV + separate size rule (legacy `suv_evoque` filter migrated), `/api/v1/diagnostics` + History section and
  start–finish times, `acf-admin ci tools-version`, Maven mirror in CI/release. 243 backend + 30 Flutter tests.
- v3.2.x: language switch, origin/engine filters, SQLite thread-affinity fix for the daily collection.

## Unfinished work (exact state)
- The VM's root tool `/usr/local/sbin/acf-deploy` is still the v3.2.1 copy (no self-update, no `admin` action), so the
  Deploy-workflow actions `trademe-check`, `collect`, `app-status` and `tools-version` answer "unknown command".
  acf-admin itself is current (installed by each deploy). Fix = owner action below (once; later deploys update it).
- Real Trade Me message/listing counts on production therefore not yet read back (ingestion itself ran).
- Two potential cars (Corolla Fielder Hybrid, Jeep Renegade 4xe) still lack cited dimensions.

## Next steps
1. After the owner reinstalls acf-deploy: run Deploy workflow `trademe-check` and `app-status`
   (confirm `I APPROVE <action> v3.3.0`) and record message/listing counts, archive results and tools-version.
2. Keep `ACF_TRADEME_TRASH_MODE=dry-run` until the dry-run counts have been reviewed; then the owner decides on `on`.
3. Knowledge: cited dimensions (Corolla Fielder, Jeep Renegade, Haval H6), reliability/cost data for the score.
4. More permitted dealer sources.

## Blockers and owner actions
- **VM tool (once):** `sudo install -m 0755 /opt/auckland-smart-car-finder/current/deployment/vm/acf-deploy /usr/local/sbin/acf-deploy && sudo acf-admin ci tools-version`
- **Phone:** install APK v3.3.0 (release asset; sha256 5726d328…48a4).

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
