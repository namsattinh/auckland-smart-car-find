# Daily scheduler (Pacific/Auckland)

**Since v3.4.0 (owner decision 2026-12-07):** Refresh Now (`POST /api/v1/refresh`), the Cars-tab **Update** and My Car
Search changes do not queue a network job any more: the API re-applies the filters to the stored listings at once
(`pipeline.reevaluate_all`, about 1 s for 2,500 listings) and returns a job of kind `refilter` that is already
`succeeded`. New cars and availability come from the daily search; e-mailed cars are re-checked before sending; late
Trade Me alerts are read by the 20-minute mail poll. `recheck_tracked` remains for the admin `refresh` command.

The worker (`acf-worker`, systemd `Restart=always`) wakes every 15 s and runs `Worker.tick()`:
1. It runs one queued job (Refresh Now, or the re-check queued by the Cars-tab **Update** / a My Car Search change).
   Refresh Now (`pipeline.recheck_tracked`, run kind `refresh`) re-fetches **every listing already tracked in the
   database at job start** — confirmed, potential, My Car Search candidates and listings whose rejection could change
   on a re-check (price, unknown basics) — and **never discovers** new listings or sends email. Sources run in
   parallel (`ACF_MAX_PARALLEL_SOURCES`, 3), each host at most one request per `ACF_HTTP_MIN_INTERVAL_S` (3 s).
   Progress (`acf/jobs.py`) is written to `scheduled_jobs.progress_json` every 2 s: per-source status/done/total,
   elapsed, and an ETA computed only from the measured per-listing pace (`MIN_SAMPLES` = 3; "estimating" before).
   The app polls every 3 s, reconnects to a running job after a restart, and shows the total time, which is also
   stored in `collection_runs.duration_s` (History). Typical: 1–5 min.
   The **daily search** (`pipeline.run_collection`, kind `scheduled`) discovers new listings on every source,
   fetches only new or changed listings plus tracked ones (incremental), and skips listings already known to be
   permanently irrelevant while still listed.
2. It advances the daily report for today's Auckland date (table `daily_reports`, one row per date).
3. **Late Trade Me alerts** (`Worker.poll_mail`, v3.3.0): at most every `ACF_TRADEME_POLL_MIN` minutes (20, minimum 5),
   when no job is queued or running, it reads only the headers of the alert mailbox. If a genuine, unprocessed alert is
   waiting (failed ones only while attempts < 3), it runs a `mail` job: discover, fetch and classify the Trade Me
   provider only, then label and archive. It never sends a report. A late car appears in the app at once and in the next
   daily e-mail. The result is kept in kv `trademe_last_poll` / `trademe_last_poll_result` and shown in Diagnostics.
   Refresh Now (kind `refresh`) also reads new alert e-mails.

## State machine
`pending → collecting → ready → sending → sent | skipped | failed`, or `missed`.

| Rule | Behaviour |
|---|---|
| Delivery instant | Configured HH:MM on the Auckland date, converted with `zoneinfo` |
| DST start (last Sunday of September, 02:00–02:59 does not exist) | Shifted forward by the gap (02:30 → 03:30 NZDT) |
| DST end (first Sunday of April, 02:00–02:59 occurs twice) | First occurrence (NZDT) |
| Collection start | delivery − lead, where lead = 1.5 × slowest of the last 7 runs + 5 min, clamped to [20, 120] min (45 min before any run has been measured) |
| Collection finishes late | Email sent as soon as verified results are ready (never with unverified data); the delay is recorded in `note` |
| Pre-send | Every listing to be emailed is re-fetched (up to 4 rounds, so a car moving up is also checked); only listings verified within the last 60 min are emailed |
| Time changed while pending/collecting/ready | The new time is used |
| Time changed to a time already passed today (before today's report started) | Next delivery is tomorrow, with no immediate email (tracked via kv `schedule_changed_at`) |
| Time changed after today's email | Applies from tomorrow; no second email for the same date |
| Server down at delivery time | Caught up on restart if within `ACF_CATCHUP_HOURS` (12 h); otherwise `missed` |
| Worker restart mid-collection | Running job → failed, report → pending, collection retried |
| Worker restart mid-send | Delivery rows still `sending` → `unknown`, **not re-sent** (avoids duplicates) |
| Automatic switch OFF | No report created; pending/ready reports → skipped; manual refresh still works |
| No recipients | List still updated; report `skipped` ("no email recipients configured") |
| No confirmed and no My Car Search match (`ACF_EMAIL_ONLY_CONFIRMED=1`) | No email; report `skipped` ("no confirmed or My Car Search match; no email sent"). The app still shows the closest potential matches |
| Collection failed (same owner rule) | No email; report `skipped` ("collection failed; no email sent"); visible in the app's History tab |
| Email content | The best `ACF_CONFIRMED_SHOWN` (5) confirmed + all My Car Search Matches + the `ACF_POTENTIAL_SHOWN` (10) closest potential; no car twice; six fields per car |
| Collection failed (all sources) | Short failure notice, never "No matching vehicles found today" |
| Partial source failure | List sent with a one-line partial-coverage note |
| Manual refresh running at collection time | Scheduled collection waits (DB unique index on running jobs) |
| Email retries | Definite SMTP failures retried up to `ACF_EMAIL_MAX_ATTEMPTS` (3) on later ticks |

All of these behaviours are covered in `backend/tests/test_worker.py`, using a simulated clock.

## Shortlist re-check (v3.6.2: daily search only)
Inside the daily (scheduled or forced full) search job, after `run_collection`, `shortlist.check()` re-checks the
shortlisted cars the search did not check since it started, through their known link
(`pipeline.revalidate_listings(..., fast=True)`). Sold/expired/withdrawn cars are not fetched again; sources that
cannot be re-checked (Trade Me alert e-mails) are skipped. No other periodic shortlist check; never an extra e-mail.

## New cars (v3.6.2)
`/cars` and `/mysearch` flag `is_new` when the listing's `first_seen_at` is at or after the start of the latest
successful full search (`pipeline.last_full_search_started`); the app shows those cards in blue with a "NEW" badge.

## Source health and source finder (v3.16.1)
- After each daily search, `sourcehealth.record` counts consecutive failed searches per source; at 3 the source is
  retired (`listing_sources.retired_at`) and left out of the daily search (`sourcehealth.active`), except a re-try
  every 7 days. A successful run clears it. Manual CLI runs use every source.
- Once per Auckland date, when the day's report is in a terminal state (sent/skipped/failed/missed), the worker runs
  `sourcefinder.Finder.run` (budget `ACF_SOURCE_FINDER_BUDGET_S`, default 900 s; at most
  `ACF_SOURCE_FINDER_MAX_CHECKS`, default 10 sites; one site at a time at the polite rate). Added sources join the
  worker's provider list at once and are loaded from `auto_sources` at start-up. Disabled with `ACF_SOURCE_FINDER=false`
  or when automatic delivery is off.
- Per-source time budget (v3.16.1): detail pages per source and run = min(`ACF_MAX_DETAIL_PAGES`,
  `ACF_SOURCE_TIME_BUDGET_S` / the site's request interval). A 20 s robots.txt Crawl-delay gives 60 pages per run;
  the rest stay "new" and are fetched by the next runs (logged as deferred).

## Idle-time catch-up re-check (v3.18.0, owner 2026-12-22)
Between daily searches the worker is mostly idle. Every `ACF_CATCHUP_MIN` (15) minutes, when no job is queued or
running and the daily search does not start within the next hour, `Worker.catch_up` re-checks a small batch of
tracked cars (`pipeline.stale_tracked`: still able to appear in a list, re-checkable source, last check older than
`ACF_CATCHUP_AGE_H` = 18 h; oldest first; at most `ACF_CATCHUP_BATCH` = 40 in total and `ACF_CATCHUP_PER_SOURCE` = 6
per source) through `recheck_tracked(only=..., kind="catchup")`. Same polite client, robots and rate limits; no
discovery, no mailbox, no e-mail. Catch-up runs are hidden from History and are not a "full search" (new-car marking).
Effect: cars that start matching after a filter change are verified within minutes, and no tracked car goes more than
about a day without a check.
