# Daily scheduler (Pacific/Auckland)

The worker (`acf-worker`, systemd `Restart=always`) wakes every 15 s and runs `Worker.tick()`:
1. It runs one queued manual refresh, if any. Refresh Now never sends an email. Since v2.4.0 (owner choice A) Refresh Now
   is a **quick check**: it re-fetches only the cars the app shows (all confirmed + the `ACF_POTENTIAL_SHOWN` closest
   potential matches), and if one is gone it also checks the car that moves up (up to 5 rounds). It takes about a minute
   and is recorded as a `collection_runs` row with `kind='quick'`. It runs the full search instead when no full search
   finished within `ACF_VERIFY_MAX_AGE_HOURS` (26 h). Quick checks are excluded from the daily lead-time estimate.
2. It advances the daily report for today's Auckland date (table `daily_reports`, one row per date).

## State machine
`pending → collecting → ready → sending → sent | skipped | failed`, or `missed`.

| Rule | Behaviour |
|---|---|
| Delivery instant | Configured HH:MM on the Auckland date, converted with `zoneinfo` |
| DST start (last Sunday of September, 02:00–02:59 does not exist) | Shifted forward by the gap (02:30 → 03:30 NZDT) |
| DST end (first Sunday of April, 02:00–02:59 occurs twice) | First occurrence (NZDT) |
| Collection start | delivery − lead, where lead = 1.5 × slowest of the last 7 runs + 5 min, clamped to [20, 120] min (45 min before any run has been measured) |
| Collection finishes late | Email sent as soon as verified results are ready (never with unverified data); the delay is recorded in `note` |
| Pre-send | Every confirmed listing is re-fetched; only listings verified within the last 60 min are emailed |
| Time changed while pending/collecting/ready | The new time is used |
| Time changed to a time already passed today (before today's report started) | Next delivery is tomorrow, with no immediate email (tracked via kv `schedule_changed_at`) |
| Time changed after today's email | Applies from tomorrow; no second email for the same date |
| Server down at delivery time | Caught up on restart if within `ACF_CATCHUP_HOURS` (12 h); otherwise `missed` |
| Worker restart mid-collection | Running job → failed, report → pending, collection retried |
| Worker restart mid-send | Delivery rows still `sending` → `unknown`, **not re-sent** (avoids duplicates) |
| Automatic switch OFF | No report created; pending/ready reports → skipped; manual refresh still works |
| No recipients | List still updated; report `skipped` ("no email recipients configured") |
| No confirmed match (owner rule 2026-12-01, `ACF_EMAIL_ONLY_CONFIRMED=1`) | No email; report `skipped` ("no confirmed matches; no email sent"). The app still shows the 2 closest potential matches |
| Collection failed (same owner rule) | No email; report `skipped` ("collection failed; no email sent"); visible in the app's History tab |
| Email content | Confirmed matches + the `ACF_POTENTIAL_SHOWN` (2) closest potential matches |
| Collection failed (all sources) | Short failure notice, never "No matching vehicles found today" |
| Partial source failure | List sent with a one-line partial-coverage note |
| Manual refresh running at collection time | Scheduled collection waits (DB unique index on running jobs) |
| Email retries | Definite SMTP failures retried up to `ACF_EMAIL_MAX_ATTEMPTS` (3) on later ticks |

All of these behaviours are covered in `backend/tests/test_worker.py`, using a simulated clock.
