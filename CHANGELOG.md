# Changelog

## Unreleased (region list)
- Owner decision 2026-12-28: the Cars-tab filter has a region list (default Auckland). Hamilton and Waikato cars are assessed when selected; other towns are still rejected.

## 3.18.17 (app + server)

- App: the Update button is always enabled and reloads the car list with the saved regions; the Auckland-only wording is replaced by the regions ticked (owner 2026-12-30).
- Server: Waikato choice no longer read as other (3.18.16); end-to-end test that Auckland cars are not listed when Auckland is unticked.

## 3.18.16 (server-only)

- Fix: the Cars-tab choice "Waikato" was read as "other", which also listed Christchurch, Lower Hutt, Wellington and other regions the owner had not ticked. Now only Waikato towns are Waikato (owner 2026-12-30).

## 3.18.15 (server-only)

- Gaps report (read-only): the saved region choice, and counts per region of what the Cars tab lists before and after the region filter. Counts only.

## 3.18.14 (app + server)

- App: Update in the Cars tab reloads the car list at once, so the saved regions (default Auckland; Hamilton and Waikato optional) show straight away (owner 2026-12-30).

## 3.18.13 (server-only)

- The read-only `gaps` report now also shows the saved Cars-tab region choice (diagnostic only; no matching or list change).

## 3.18.12 (server-only)

- Migration 0016 sets the saved Cars-tab filter to Auckland, Hamilton and Waikato (owner 2026-12-29), so Hamilton and Waikato cars show now. The owner can untick any region afterwards.

## 3.18.11 (server-only)

- The server assesses cars in every region (owner 2026-12-29). The region choice no longer rejects a car; it only decides which cars the app lists and the e-mail sends. The app's default is Auckland. My Car Search and the availability-unknown and still-tracking sections follow the same choice. The source finder accepts any region that has a known yard suburb.

## 3.18.10 (server-only)

- Region default changed (owner 2026-12-29): the Cars filter now selects Auckland, Hamilton and Waikato by default, because the dealers in the sources sell in all three. A saved filter keeps its own choice; untick a region to exclude it.

## 3.18.9 (server-only)

- Source candidate added: www.projectjauto.co.nz (Project J Auto, Te Rapa, Hamilton; MotorCentral platform; robots.txt read, Disallow only for admin and MotorCentral service paths; no terms page found). The source finder checks it automatically before adding it. Owner request 2026-12-29.

## 3.18.8 (server-only)

- Source finder accepts Hamilton and Waikato yards (complete adverts at an Auckland, Hamilton or Waikato yard), with yard suburbs for Hamilton, Ngaruawahia, Te Awamutu, Cambridge, Morrinsville, Matamata, Tokoroa, Thames and Taupo for the Guide. Candidate added: www.inghamdriven.nz (its platform is checked automatically; it is rejected if the app cannot read it). Owner request 2026-12-29.

## 3.18.7 (app + server)

- Cars tab: region checkboxes in the filter (default Auckland; Hamilton and Waikato optional), matching the region rule from 3.18.6 (owner, 2026-12-28).
- Availability-unknown cars are shown in the same list, labelled, not counted in totals (3.18.4/3.18.5 follow-up).

## 3.18.5 (app + server)
- App: cars whose availability is not yet confirmed ("chưa rõ còn bán") appear in the Cars list after the potential cars, each labelled. They are never counted as confirmed or potential.
- Server: unchanged behaviour from 3.18.4; release carries the matching signed APK.

## 3.18.4 (server-only)
- Cars API: cars whose availability is not yet confirmed ("chưa rõ còn bán") are returned in `availability_unknown`, labelled. They are never counted as confirmed or potential, never e-mailed, and are not duplicated. The app label needs a new APK.

## 3.18.3 (server-only)
- `gaps` report (owner check, read-only): adds a Hyundai summary (counts per model and year, classification, rejection rule words; no prices, links or reason text).

## v3.18.2 — 2026-12-23 (APK, owner approved)
- Android app with the Sort box (no server change).

## v3.18.1 — 2026-12-23 (server + web; Android with the next APK)
- Sort box under the search field in Cars, My Search and Shortlist (owner 2026-12-23): Default (new first, as
  before), cheapest vs market, newest year, newest listed, lowest advertised price, lowest km. Cars without that
  value go last; ties keep the default order; the choice is shared by the three lists. "Newest listed" uses the date
  the server first found the car (dealers do not publish a listing date), now returned by the API as `first_seen_at`.

## v3.18.0 — 2026-12-22 (server only)
- Idle-time catch-up re-check (owner request: the server is mostly idle, so cars should not wait a day for a
  check). Every 15 minutes, when no job is queued or running and the daily search is not due within the hour, the
  worker re-checks up to 40 tracked cars (at most 6 per source, same polite client and rate limits) whose last check
  is older than 18 hours, oldest first. Cars that newly match after a filter change (e.g. adding Hatchback) therefore
  appear within minutes instead of the next morning. Never e-mails; these runs (kind `catchup`) are hidden from
  History and do not count as a daily search. Settings: `ACF_CATCHUP_MIN` (0 = off), `ACF_CATCHUP_AGE_H`,
  `ACF_CATCHUP_BATCH`, `ACF_CATCHUP_PER_SOURCE`.
- Car cards show the exterior colour as the listing states it ("Colour: …", or "not stated"; owner 2026-12-22).
  The API returns `colour`; the web version has it with this release, the Android app with APK 3.18.0 (owner approved). The e-mail
  keeps its six fields.

## v3.17.1 — 2026-12-22 (server only)
- Fix (owner report: no Ford in the list): in the daily search, cars a dealer's list page no longer shows were queued
  behind permanently rejected cars and cut off by the per-source batch bound, so some live matches (e.g. 2023/2025
  Ford Escape hybrids at South Auckland Motors) were not re-checked for 8-11 days and dropped out of the lists. The
  queue is now ordered: new listings, then cars that can still appear in a list, then the rest, each oldest check
  first.

## v3.17.0 — 2026-12-14 (server + web)
- New source: AutoTrader NZ saved-search alert e-mails (owner request; the owner subscribed with the same Gmail as the
  Trade Me alerts). Parsed from the first real alert (sender `mailer@autotrader.co.nz`): title, odometer, engine cc,
  transmission, fuel, location, price (`*` = excludes on-road costs, otherwise ORC not stated). Cards are paired
  with their links in order and must agree on the make, otherwise the e-mail is left unparsed (never guessed).
  Like Trade Me: autotrader.co.nz is never requested, availability is not re-checked (at most Potential, never
  Confirmed or My Car Search), links are hidden from public web visitors, processed alerts are archived and moved
  to Trash after 30 days. The late-arrival mail poll now counts both kinds of alert.

## v3.16.8 — 2026-12-13 (server only)
- AutoTrader saved-search alert e-mails (owner subscribed with the same Gmail as the Trade Me alerts; terms forbid
  automated access to autotrader.co.nz, so only the owner's own e-mails will be read, like Trade Me): the read-only
  `trademe-check` now also previews AutoTrader alerts (sender, subject, Gmail DKIM/DMARC result, text with e-mail
  addresses redacted, links cut to host + path) so the parser can be written from a real alert. No AutoTrader cars
  are collected yet.

## v3.16.7 — 2026-12-12 (server + web + APK, owner approved)
- The owners line is shortened to "Owner: N" (owner request). APK with the owners line of v3.16.6.

## v3.16.6 — 2026-12-12 (server + web; Android from the next APK)
- Number of NZ owners on each car card when the listing states it (owner request): read from the "NZ Owners" row
  of MotorCentral dealer pages (most dealers; "-" = not stated → nothing shown; 0 = recent import). Other sources
  do not state it, so their cars show no owners line. Values fill in as cars are re-checked in the daily search.
  Informational only: matching and e-mail (six fields) are unchanged. Migration 0015 (additive, `nz_owners`).

## v3.16.5 — 2026-12-12 (server only)
- Refresh Now / filter Update / My Car Search no longer fail on the phone (owner report): re-filtering every stored
  car takes ~16 s on the 1/8-OCPU VM, longer than the app waits (20 s incl. network). The re-filter now runs in a
  background thread; the request waits up to 8 s and otherwise returns the running job, which the app already polls
  until it is finished (no APK needed). Vehicle-knowledge matches are memoised (about 15 % less work).

## v3.16.4 — 2026-12-12 (server + web + APK, owner approved)
- APK with the new list order of v3.16.3 (new → cheapest vs market → name A–Z → newest year → lowest price).

## v3.16.3 — 2026-12-12 (server + web; Android from the next APK)
- New list order (owner request), in Cars, My Search and Shortlist: new cars first, then the cheapest compared with
  the market (lowest price-vs-market %, cars without a comparison after those with one), then name A–Z, newest year,
  lowest advertised price.

## v3.16.2 — 2026-12-12 (server only)
- Faster lists (owner report: adding an Exclude name took long to answer): the price-vs-market note is now computed
  only for the cars a list shows instead of for every stored car on each load of Cars, My Search and Shortlist
  (seconds on the 1 GB VM; about 30x less work at 3,600 stored cars). Same results.

## v3.16.1 — 2026-12-12 (server + web + APK, owner approved)
- Guide, "Where does the data come from?": the sources are grouped by the suburb of their yards (a dealer with
  several yards is listed under each), the groups ordered by distance from home (Forrest Hill, North Shore) with an
  approximate distance (`acf/areas.py`, `/about` `source_areas`). On the web and in the 3.16.1 APK.
- 1 more Auckland dealer: Motor Brothers (Manukau, about 90 cars from 2016; JSON-LD `/stock` platform, UUID car ids).
- Test: every enabled source has a known Auckland yard suburb.
- Daily search time per source: a site whose robots.txt asks for a long Crawl-delay (e.g. 20 s) gets at most
  `ACF_SOURCE_TIME_BUDGET_S` (default 1,200 s) of detail pages per run (60 pages at 20 s); the rest are fetched by the
  next runs. The first daily search after three such dealers were added took hours and held up the e-mail.
- Source health (owner request): a source that fails 3 daily searches in a row is retired - left out of the daily
  search and the Guide - and re-tried once a week inside the daily search; one good run brings it back. Nothing is
  deleted (`acf/sourcehealth.py`, migration 0014).
- Automatic source finder (owner request: add new Auckland dealers by itself, without asking): once a day, after the
  daily e-mail, the server checks up to 10 candidate dealer websites (`acf/data/dealer_candidates.json`, extended each
  development session) within 15 minutes and adds each one that passes every permission check (robots.txt, no
  AI-crawler block, no bot challenge, terms of use say nothing about automated access or copying), runs on a platform
  the app reads (MotorCentral, Autostock, JSON-LD `/stock`), lists at least 3 cars from the minimum year and has
  complete Auckland adverts at a known suburb. Added sources are used from the next daily search and appear in the
  Guide under their suburb. Rejected candidates are re-checked after 30 days (`acf/sourcefinder.py`;
  `ACF_SOURCE_FINDER`, `ACF_SOURCE_FINDER_BUDGET_S`, `ACF_SOURCE_FINDER_MAX_CHECKS`).

## v3.16.0 — 2026-12-11 (server + web + APK, owner approved)
- Daily search and e-mail time default 05:00 Pacific/Auckland (was 08:00); the current setting moved to 05:00 once
  (migration 0013; still changeable in Settings).
- Price vs the market (owner request): each car card shows how many percent its advertised price is below or above
  the median advertised price of similar cars held on the server (same make, model and fuel type, model year ±1,
  odometer ±30,000 km, each physical car once, at least 3 similar cars; otherwise nothing is shown). Green =
  cheaper, red = dearer, "about market price" within ±2 %. `acf/market.py`; fields `market_pct`,
  `market_median_nzd`, `market_count` on every car list. Shown on the web and in the 3.16.0 APK.
- More Auckland dealers on two further dealer-website platforms (`providers/dealerplatforms.py`): Autostock sites
  GM Car Wholesalers, Best Cars 4 U, Motor Mates, Esteem Cars, 13 Autos, Ute Direct; PHP "vehicle-detail" sites
  Osaka Carz, G Class Motors, Automax Cars, NZ Auto Hub, Silver Fern Autos. A POA car is never shown without a price; a removed car (empty page) is read as gone.

## v3.15.1 — 2026-12-11 (server only)
- 10 more Auckland dealers (owner request, Wairau Valley focus): Jan Japan / NJ Japan Motors (incl. 96 Wairau Road),
  Grande Motors, Bro Cars, A2Z Cars, Wheels Online (MotorCentral); Auckland MINI Garage, Manukau Autos, Roger Gill
  Motors, Forthing Auckland, Fasst Auto (JSON-LD `/stock` sites). About 690 more cars from 2016 before filtering.

## v3.15.0 — 2026-12-11 (server + web + APK)
- Guide: text can be selected and copied again (one selection area per tab); "Where does the data come from?" is a
  short list of the sources with a one-line Trade Me note; unusable sources, the current filter and the fixed rules
  are no longer listed (owner request).
- Listing limit: cars first seen longer ago than the limit are now deleted from the server at each daily search
  (Shortlist and owner-added cars stay); a deleted car that is still advertised is not downloaded again.
- Duplicates across sources: the same car advertised by a dealer and elsewhere is shown once — the exact same price
  with odometers within 1,000 km, or the same basic colour ("Pearl White" = "White") within 100 km.
- Only the newest APK is kept: old APK files removed from the GitHub releases (backend packages kept for rollback);
  `acf-deploy` keeps one APK on the server. Old APK files on GitHub are removed by the hand-run workflow
  "Clean up old APKs" (`.github/workflows/cleanup-apks.yml`; releases and backend packages are kept).

## v3.14.0 — 2026-12-11 (server only)
- 44 more Auckland dealers (owner request): 43 MotorCentral dealer websites found through the public
  Yardstock dealer directory (about 2,289 cars from 2016 before filtering) and Tristram Auckland (JSON-LD parser).
- MotorCentral parser: "Electric Mirrors"/"Electric Windows" in a feature list no longer makes a car electric (the
  energy label "Motive Power" or a bare fuel word is used); a sale price "was $X now $Y" reads Y; the older template
  (`small-8` rows, "Address:" in the dealer text) is parsed; a dealer whose yards are all in Auckland may give its
  yard list as the location when the car page names none.

## v3.13.1 — 2026-12-11 (server only)
- 4 more Auckland dealers: Mr Motors and Lincoln Road Cars (MotorCentral); South Auckland Motors and Auckland
  Central Nissan (Andrew Simms) through the JSON-LD parser (used stock only). "$X Drive Away" prices are read as
  ORC included. A stock list whose first page has no car links now fails the source for that run.

## v3.13.0 — 2026-12-11 (server only)
- More Auckland dealers (owner request "find every dealer that can be a source"), all with robots.txt and terms
  checked: MotorCentral sites Industry Motor Group, Shore Prestige, Planet Cars, Sharp Cars, Acme Cars, DJ Auto and
  Trust Motors; and a new parser for dealer sites that publish schema.org `Car` JSON-LD (`providers/jsonld.py`):
  MotorCom, Motor Traders, Kaitiaki Cars. About 860 more cars from 2016 before filtering.
- Yard addresses without the word "Auckland" (e.g. "Manukau 2104") are recognised by Auckland suburb; a postcode
  after the city no longer hides it ("Wellington 5010" -> Wellington).

## v3.12.1 — 2026-12-10 (server only)
- Source list: the Winger Motors note added in 3.12.0 removed again (owner request).

## v3.12.0 — 2026-12-10 (web + APK)
- "Add car" (owner request; VI "Thêm xe") in the Shortlist tab of the Android app: paste the link of a car seen
  elsewhere (e.g. Facebook Marketplace) with the details you saw; it is listed under "Added by you" with Delete
  (asks Yes/No). Uses the existing `/api/v1/imports`: other sites are never fetched; a link on a permitted dealer
  site is checked through that source. Added cars never enter the other lists or the e-mail. Hidden on the web
  (admin function of the enrolled phone).

## v3.11.0 — 2026-12-10 (server only)
- New source: GVI Genuine Vehicle Imports (www.gvi.kiwi, Penrose), a MotorCentral dealer site read with the existing
  parser (robots.txt allows everything; no terms of use). Owner request.

## v3.10.2 — 2026-12-09 (web + APK)
- Ticking a car's Shortlist box asks "Move to Shortlist?" with Yes / No (owner request); the car moves only on Yes.
  Applies wherever the box is shown (Cars, My Search, Trade Me cars without a price).

## v3.10.1 — 2026-12-09 (web + APK)
- Tapping a car's name opens its listing (owner request); the "View Listing" button inside the "+" details is gone.

## v3.10.0 — 2026-12-09 (server + web + APK; the APK also carries the v3.9.0 app changes)
- Exterior colour filter (owner request): the Cars-tab filter has "Exterior colour" with **Include** / **Exclude**
  and a checkbox list of 7 basic colours (Black, White, Grey/Silver, Red, Blue, Green, Brown/Beige/Gold); Include
  also has **Any** (every colour). A colour covers every shade naming it ("Light Blue", "Black Blue", "Navy" = blue).
  Default = Exclude Black + Blue (the previous fixed rule). Applies to the lists, the e-mail and My Car Search.
- The open item "Exterior colour not verified" is gone: only the colour list decides (an unstated colour passes
  Exclude; under Include with specific colours it is not shown).

## v3.9.0 — 2026-12-09 (server + web; no APK yet — owner asked to hold the APK, app version stays 3.8.0)
- Sold detection (owner report): MotorCentral dealer sites with the newer template (e.g. The Garage) mark a sold car
  with a "sold" badge, "SOLD" in place of the price and "This vehicle sold at" while the title is unchanged; these
  pages are now classified SOLD (was "verification failed: missing price", kept in "Still tracking"). The "similar
  vehicles" strip's SOLD labels do not count.
- Compact car cards (owner request): name, year, km, fuel, advertised price and search source; a "+" at the end
  shows the rest (tracking status, score/evidence, matched searches, open items, View Listing).
- Listing limit (owner request): Cars tab, between the filter and "Search the list": "Listing limit: [30] days".
  Cars first found more than that many days ago are hidden from every list and the e-mail even while still
  advertised; Shortlisted cars stay. Stored server-side (kv `listing_max_age_days`, default 30, 1–3650;
  `GET/PUT /api/v1/listing-limit`), applied with the exclusion list in `acf/exclusions.keep`.

## v3.8.0 — 2026-12-09 (server + app + APK)
- My Search tab: new **Exclude** box (owner request). Type a car name (e.g. "Mazda MX-30", "Mitsubishi Eclipse Cross",
  "Toyota C-HR") and press Add: every car whose make/model/variant or advert title contains it is hidden from all app
  lists (Cars, Potential, My Search, Still tracking, Trade Me without a price, Shortlist) and from the daily e-mail.
  Case, spaces and punctuation are ignored ("toyota chr" = "Toyota C-HR"). The names are listed below with tick boxes
  and the number of cars each hides; tick and press Remove to show those cars again. Nothing is deleted.
  Stored server-side (kv `excluded_names`, shared by web and app; `acf/exclusions.py`); API `GET/POST /api/v1/exclusions`,
  `POST /api/v1/exclusions/remove`.

## v3.7.5 — 2026-12-09 (server + app + APK)
- Shortlist (owner request): no availability line on each car; a car no longer advertised (sold/removed/expired) is
  removed from the Shortlist by the daily re-check and never listed there. The Shortlist is sorted like the Cars tab
  (new → name A–Z → newest year → lowest price) and has the same "Search the list" box.
- Bottom tab bar: labels stay on one line on phones (compact 10.5 px labels, no system text scaling in the bar,
  non-breaking spaces), so "My Search", "Shortlist" and "Settings" are no longer cut or wrapped.

## v3.7.4 — 2026-12-09 (server + app + APK)
- "Trade Me cars without a price" now works like the Cars tab (owner request): sorted new → name A–Z → newest year →
  lowest entered price; cars new in the latest daily search have a light-blue title; each car has the Shortlist tick
  box, which moves it to the Shortlist tab. API: `is_new` and `shortlisted` on `/trademe/missing-prices`.

## v3.7.3 — 2026-12-08 (web)
- Web names (owner request): home-screen name "Auckland Smart Car Finder" / "Smart Car Finder" (manifest), iOS title,
  and link-preview titles (`og:title`, `og:site_name`, `application-name`). The page title already was
  "Auckland Smart Car Finder". The address keeps the existing shared DuckDNS name (no new domain).

## v3.7.2 — 2026-12-08 (server + app + APK + web)
- Default maximum kms is **120,000 km** (owner request; was 100,000).
- The filter **Defaults** button puts back the system defaults (bodies RV/SUV + Station wagon, seats 5/6/7, year ≥ 2016,
  HEV + PHEV, the four options, 0–120,000 km, EU/Japan/Korea, engine ≥ 1.5 L, price 0–35,000) **and applies them at
  once**. Changes made by a user apply to the shared filter but never change these defaults.

## v3.7.1 — 2026-12-08 (server + app + APK + web)
- Owner request: the **maximum price is removed from Settings**; the price range is only in the Cars filter, with
  defaults **From 0, To 35,000**. The compared price is the advertised price, whether or not it includes on-road
  costs (the filter and Guide texts no longer mention ORC). The API keeps `max_price_nzd` in Settings optional and
  unchanged (used only for a v3.7.0 filter saved with an empty "To").

## v3.7.0 — 2026-12-08 (server + app + APK + web)
- Cars filter: **advertised price From / To** (owner request). From (default 0) rejects cheaper cars; To empty = the
  maximum price in Settings, otherwise it replaces it (`price_from` / `price_to`, `pipeline.effective_max_price`).
- Lists shown in the order: **new cars first, then make A–Z, newest year, lowest price** (Cars and My Search tabs).
- **Search box** above the Cars and My Search lists: every typed word must appear in the car's name, year, fuel,
  source or price (e.g. "outlander 2021").

## v3.6.6 — 2026-12-07 (app + APK + web)
- The web page **updates itself** (owner report: a phone kept showing the old light-blue card after v3.6.5 was
  deployed, because the browser restored the open tab). `index.html` now checks `version.json` (no-store) when the page
  is shown again and every 10 minutes and reloads once when the server has a newer version (guarded against loops).
  `scripts/build_release.sh` bakes the app version into `index.html` and fails the build if it is missing.

## v3.6.5 — 2026-12-07 (app + APK + web)
- New cars (light-blue title) are listed **first** in Confirmed, My Car Search and Potential and in the My Search tab;
  within the new and the other cars the price order is kept (owner request).
- Text can be **selected and copied** everywhere in the tabs (owner request): long-press on Android, drag with the
  mouse on the web (`SelectionArea`).

## v3.6.4 — 2026-12-07 (app + APK + web)
- New cars (owner request): only the **title is light blue**; the light card background, border and "NEW" badge are
  removed (the background was unreadable in dark mode).
- Faster first web load: CanvasKit (≈3 MB) now comes from Google's CDN (gstatic.com, cached across sites) instead of
  the VM; the VM serves only the app code (≈1 MB gzipped).

## v3.6.3 — 2026-12-07 (server + web, no APK)
- Web loading screen: "Loading… / Đang tải…" with a spinner while the app (about 4 MB on the first visit) downloads,
  instead of a blank page; removed on Flutter's first frame. Clear bilingual messages when the browser lacks
  WebAssembly/WebGL (e.g. in-app browsers), when a file fails to download, or after 60 s, with a Reload link.

## v3.6.2 — 2026-12-07 (app + APK + web)
- Shortlist cars are re-checked **only with the daily search** (owner request), inside the same job: the cars the
  search itself did not check are fetched once through their known link. The 3-hourly check and
  `ACF_SHORTLIST_CHECK_HOURS` are removed. The Shortlist tab shows the last and next check.
- **New cars in blue** (owner request): a car first seen in the latest daily (full) search is shown with a light-blue
  card, blue border, blue title and a "NEW" badge; the Cars header says how many are new. Cars seen before keep the
  normal colour. API: `is_new` on car lists (`first_seen_at >= start of the latest full search`).

## v3.6.1 — 2026-12-07 (app + APK + web)
- Shortlist now **moves** cars (owner request): a ticked car leaves the Cars / My Search lists and appears only in the
  Shortlist tab. In the Shortlist tab each car has a selection box, with **Select all** and a **Delete** button that
  moves the selected cars back to the results, where they reappear in their place (lists are ordered by price).
  Server data and e-mail are unchanged (the shortlist does not affect matching or the daily e-mail).

## v3.6.0 — 2026-12-07 (app + APK + web)
- **Shortlist** (owner request; Vietnamese "Xe đã chọn"): every car card in Cars and My Search has a tick box; a ticked
  car is kept in the new **Shortlist** tab. The list is stored on the server (table `shortlist`, migration 0011,
  additive), so the web and the Android app share it (at most 100 cars).
- The worker re-checks shortlisted cars through their known link (changed in v3.6.2: daily search only); no
  discovery, no e-mail. Cars known to be sold are not fetched again; Trade Me alert cars keep their last state (never requested).
- A shortlisted car that is sold or leaves the results stays in the Shortlist, labelled "Still advertised",
  "No longer available (sold or removed)" or "Could not be checked last time", until the viewer unticks it.
- API: `GET /api/v1/shortlist`, `PUT|DELETE /api/v1/shortlist/{id}` (public like the filters, rate-limited);
  car lists carry `shortlisted`.

## v3.5.1 — 2026-12-07 (server-only, no APK)
- The web address works without the trailing slash: `https://nst-nasdaq-scanner.duckdns.org/acf` answers with a
  permanent redirect to `/acf/` (owner request). New `acf_caddy_route.sh redirect` adds one `redir` line inside the ACF
  block of the shared Caddyfile with the usual safety (backup, `caddy validate`, NASDAQ + ACF health before/after,
  automatic restore). Run from GitHub through the deploy workflow action `caddy-redirect` (`caddy-status` reads it).

## v3.5.0 — 2026-12-07 (app + APK + web)
- **Web version** (owner request) at `https://nst-nasdaq-scanner.duckdns.org/acf/`: the same Flutter app built for the
  browser (`flutter build web --base-href /acf/`), served by the ACF API from the release's `web/` folder. **No login**
  (owner decision): opening the address shows the Cars page at once; anyone with the address can view cars, change
  and save the filter, use My Car Search, Refresh Now, History and the Guide. Same server data as the Android app.
- Admin functions stay on the enrolled phone only (device token): e-mail recipients, daily time, automatic e-mail
  switch, app updates, source diagnostics, owner-entered Trade Me prices, imports. Web Settings shows only the language.
- Trade Me click-tracking links stay private: the server hides them from web visitors (the phone app still opens them).
- Public changes are rate-limited (120 filter/search changes per hour per address; Refresh Now per address).
  `ACF_PUBLIC_WEB=false` closes the web version again. A wrong or revoked token is still refused (phone re-enrols).
- CI builds the web version; releases include it (debug `*.symbols` removed).

## v3.4.5 — 2026-12-07 (server-only, no APK)
- **The server finds missing model facts by itself** (owner request): after each scheduled collection it learns engine
  size and seat count per make/model/year/powertrain from the adverts it already holds (>= 2 sources agreeing, no
  contradiction), stores them in `learned_specs` (migration 0010, additive) and re-uses them for every car whose advert
  is silent, with no new search. Equipment is never learned this way (per-car).
- Curated model-code `specs` in the Vehicle Knowledge Database (Toyota C-HR hybrid ZYX10: 1797 cc, 5 seats; Corolla
  Fielder hybrid: 1496 cc, 5 seats; toyota.jp sources).

## v3.4.4 — 2026-12-07 (app + APK)
- Filter defaults (owner): body styles RV/SUV + Station wagon; engine size 1.5 L or larger. A filter the owner already
  stored keeps its own values.
- New **Save** button in the filter: keeps the filter on the server (`PUT /filters` with `"save": true`, returned as
  `saved` by `GET /filters`); whenever the app opens (also after an update) it re-applies the saved filter.
  Update applies a filter without changing the saved one.
- Kilometres shown as "100" + "000 km" (Min "0 km") instead of "nghìn km".

## v3.4.3 — 2026-12-07 (server-only, no APK)
- New read-only diagnostic `acf gaps` (`acf-admin ci gaps`, deploy workflow action `gaps`): aggregate open items of
  potential matches per make/model/year/variant/fuel (no links, prices or personal data), so the Vehicle Knowledge
  Database can be extended where it removes the most "not evidenced" items.
- When the knowledge database or the rules change (new release), the worker re-scores every car once with the full
  evaluation at start-up (`pipeline.apply_new_knowledge`), so cars whose open items are now evidenced move to
  Confirmed at once instead of at the next daily search.

## v3.4.2 — 2026-12-07 (app + APK)
- Cars tab: the Refresh Now button reads "Running…" while it runs and "Refresh Now" again afterwards, with
  "Finished" shown underneath after a successful run (owner request).
- Cars tab: the Refresh Now hint and the coverage note are shortened to one line each.

## v3.4.1 — 2026-12-07 (server-only, no APK)
- **Fix: Refresh Now failed with "Máy chủ không phản hồi"** on the production VM. The re-filter re-read every advert's
  full text for equipment evidence (~2,500 listings) and committed once per listing; on the 1-OCPU VM this took
  longer than the app's 20 s limit. The re-filter now re-uses the stored equipment evidence (it depends only on the
  advert and the knowledge data, never on the filter) and commits in batches: 26x faster in the benchmark with
  identical results (test `test_fast_refilter_reuses_stored_evidence_and_matches_the_full_evaluation`). Collections
  still run the full evaluation.

## v3.4.0 — 2026-12-07 (owner requests; app + server, APK built)
- **Size vs Evoque is no longer a condition** (owner): it neither rejects a car nor appears as an open item
  ("Size vs Evoque not verified"); the Size field is removed from the Cars-tab filters. Default bodies stay
  Hatchback, Station wagon, RV/SUV; the other filters (engine ≥ 2.0 L, seats, fuel, ...) still apply.
- **On-road costs are not a condition** (unchanged rule, clearer app text): a price without stated ORC shows as
  "NZD $x (giá rao)" instead of "không ghi chi phí lăn bánh".
- App: **total number** of Confirmed and Potential cars under each section title ("Tổng số: N xe"); the Potential
  section is always shown (with "Hiện chưa có xe gần đạt." when empty).
- **Refresh Now is instant** (owner): it re-applies the filter to the data already on the server (latest daily search)
  and returns within seconds (about 1 s for 2,500 listings in the benchmark); no website is opened. Cars-tab Update and
  My Car Search changes work the same way. Availability is re-verified by the daily search and before every e-mail;
  late Trade Me alerts by the 20-minute mail poll.
- **Reliable app releases** (owner: the in-app Update kept saying "latest"): the v3.4.0 APK build had failed on a
  transient Google Maven lookup that Gradle cached, so every retry failed within seconds and no APK was published.
  `scripts/ci_build_apk.sh` (CI + Release) now retries 5 times with growing pauses and fresh dependency resolution.
  The release signature check now uses one `apksigner` and fails if no signer was verified (with several build-tools
  versions installed the old glob ran the wrong command and the check silently passed).
- App: **Refresh Now reports the result** (owner): a green message "Refresh Now thành công: N xe đạt, M xe gần đạt"
  or a red "Refresh Now thất bại: <reason>" (server error, network error or a failed job).
- App: **update banner on opening** (owner): when the server has a newer APK, a bar at the top of every tab says
  "Đã có app bản X (bạn đang dùng Y)" with **Cập nhật** / **Để sau**; Android still asks to confirm the install
  (an app outside Google Play cannot install itself silently).
- App: the filter summary line ("HEV/PHEV · 2016–Bất kỳ · 0–100k km") is never cut: it scrolls sideways at a readable
  speed (30 px/s, 1.5 s pause at each end) when it does not fit.

## v3.3.6 — 2026-12-06 (server-only: 11 new dealer sources; no APK)
- **Server-only release (owner rule 2026-12-06):** the backend version is bumped, the app stays 3.3.5. Release and
  auto-deploy now build the APK only when `pubspec.yaml` equals the release version; otherwise only the backend
  tarball is published and deployed. Installed apps keep working; the in-app Update button keeps the last APK.
- **New source: easyauto123** (Eagers Automotive; North Harbour + Manukau; AutoPlay platform like Andrew Simms).
  Christchurch cars are rejected from each car's own yard address (`_region` now reads any city, not only Auckland).
- **New sources: 10 dealer websites on the MotorCentral template** (`acf/providers/motorcentral.py`, one parser):
  AJ Motors, Infinity Cars, Pearce Brothers, NZ Cheap Cars, 0800 Best Deal, Auto Zone, The Garage, Cars Connect,
  Alexander Motors, Luxxio. Only public `/vehicles` and `/vehicle/` HTML pages are read; `/VehicleService` (disallowed
  by robots.txt) is never called. Both template variants, ORC wording ("plus $695 ORC" / drive away), POA (= no price,
  never guessed), "Vehicle-Not-Available" redirect = removed, yard address per car (non-Auckland yards rejected).
- All new sources are on by default (also on VMs whose env file still lists the old three defaults);
  `-<id>` in `ACF_PROVIDERS` disables one.
- Includes the "Still tracking" fix below.

## Fix (ships with v3.3.6)
- "Still tracking" section: only cars that were evaluated and not rejected for a stable reason, and that were verified
  active within `ACF_UNVERIFIED_KEEP_DAYS` (default 7), are listed. v3.3.5 read no rejection reasons, so a source
  outage could list every car of that source (diesel, wrong body, black, ...) in the app. Regression tests added.

## v3.3.5 — 2026-12-04 (tracked-vehicle retention during source failures)
- Vehicles already being tracked remain visible in a dedicated app section when a source cannot be checked temporarily.
- Source discovery failures are recorded as inconclusive checks, not as sold/removed evidence; the last successful verification timestamp is preserved.
- A later successful check restores the listing to the normal confirmed/potential lists; explicit sold/removed outcomes still retire it.
- Added backend and Android regression tests for HTTP 503, incomplete discovery, provider discovery failure, and recovery.

## v3.3.4 — 2026-12-04 (Android refresh recovery)
- Android pauses foreground refresh polling while the app is backgrounded and reconnects to the existing server-side refresh job when the app resumes.
- Temporary network errors no longer cancel refresh polling; the app retries and clears the connection warning after a successful status response.
- Added a regression test for a temporary network interruption during refresh polling.
- Android-only behavior change; no backend logic, production data, stored settings or NASDAQ Scanner configuration changes.

## Unreleased (ships with the next version; owner request 2026-12-03)
- **Vehicle knowledge evidence (2026-12-04).** Added sourced dimensions for Toyota Corolla Fielder E160, Jeep Renegade 4xe and GWM Haval H6; added grade-specific NZ-new Haval H6 Lux/Ultra HEV touchscreen, ACC, BSM and AEB evidence. No production listing, owner setting or database row was edited; knowledge JSON sync is additive on app startup.
- **In-app update.** Settings shows the installed app version and, when the server has a newer APK, an
  **"Update to X.Y.Z"** button.
  - Every deploy now also uploads the release APK, checksum-verified, to the VM (`acf-deploy apk`,
    `/var/lib/auckland-smart-car-finder/app`; the two newest are kept).
  - The button asks the server for a 10-minute download link (`POST /api/v1/app/download-link`; the browser cannot
    send the device token, and the GitHub repository is private). The phone's browser downloads the APK and Android
    installs it as an update of the same signed app; settings and enrollment are kept.
  - A new link replaces the previous one. A wrong or expired link answers 404.
  - `GET /api/v1/app/latest` reports the newest available version.
- Version bumps must also update `appVersion` in `android/app/lib/app_update.dart` (checked by a Flutter test and by
  the auto-release plan).

## v3.3.2 — 2026-12-03 (owner-entered prices for Trade Me alert cars)
- Some Trade Me alert e-mails show a car without a price, while the Trade Me page shows one. The server still never
  opens Trade Me pages or tracking links.
- New Cars-tab entry **"Trade Me cars without a price"**: the owner opens each car with one tap (user click only),
  reads the price on Trade Me and types it in (NZD 1,000–1,000,000), or removes it again.
- The price is stored separately (`owner_prices`, migration 0009, additive), marked `price_source = "owner"`, and the
  car is re-evaluated at once. The e-mail shows it as "entered by you from the Trade Me page". Trade Me cars stay
  "potential" at most.
- A later alert with no price keeps the owner's price; a later alert with a price replaces it.
- Dealer prices and prices present in an alert can never be overridden (HTTP 409).
- API: `GET /api/v1/trademe/missing-prices`, `PUT /api/v1/cars/{id}/owner-price`.

## v3.3.1 — 2026-12-03 (production check fix + owner's additional Trade Me requirement)
- **New source: Southern Autos** (Botany, AutoPlay platform like Andrew Simms; robots allows `/stock`, no terms found).
  It is enabled by default, also on an existing VM whose `ACF_PROVIDERS` still lists the three earlier sources;
  `-southernautos` disables it.
- **Strict cross-provider dedupe:** VIN or plate decide; without them, make/model/year, odometers within 100 km and the
  exact price or the same colour are all required; complete linkage (no chaining); never within one source.
- **Mailbox clean-up is on by default** (`ACF_TRADEME_TRASH_MODE=on`): only alerts that were processed and archived
  more than 30 days ago go to Gmail Trash (Gmail empties it after 30 more days); nothing else is touched.
- `acf-admin refresh` and the Deploy workflow action `refresh` run the app's Refresh Now (re-check all tracked
  listings + read new Trade Me alerts; never e-mails).
- Source re-investigation (2026-12-03) in PROVIDER_COVERAGE.md; missing Trade Me prices stay unknown (no authorised source).
- **Several Trade Me saved searches.** Trade Me puts at most 10 listings in each saved-search alert e-mail. The owner's
  search has 2,864 cars on the website, but its daily e-mail shows only 10.
  - Every genuine alert in the mailbox is read, with no limit on alerts or listings per day. Alerts can come from any
    number of saved searches, split by make, model or price range.
  - Accepted subjects are "Latest listings in …", "New listings …" and "N new listings …"; the sender and Gmail
    authentication checks are unchanged.
  - A car in several alerts or overlapping searches is stored once; the newest alert is its availability evidence.
  - One message carrying several Gmail labels (Inbox + `CarFinder/Processed`) is counted once.
- **Counters.** Per run and in `/api/v1/diagnostics`: e-mails, saved searches, cars extracted, unique cars,
  duplicates and parsing failures. `/about` reports coverage "partial" and 10 listings per e-mail.
- **App.**
  - The Cars tab states that coverage is partial (dealer sites + Trade Me alert e-mails, at most 10 cars per e-mail).
  - Each Trade Me car shows "Source: Trade Me alert e-mail (partial coverage; availability not re-checked)".
  - History diagnostics show the new counters.
  - The Guide explains the limit and how more saved searches give more cars.
  - The Refresh Now hint mentions that it reads new Trade Me alerts.
- **Official Trade Me API** re-checked on 2026-12-03 (TRADEME_INTEGRATION_REPORT.md): not available for this use
  without Trade Me's written permission. Nothing is scraped.
- Gmail archive: on production the alert received the `CarFinder/Processed` label, but it stayed in the Inbox. Gmail
  answered OK to removing the `\Inbox` label without acting on it.
  - Archiving now uses Gmail's own archive, a `UID MOVE` to the All Mail folder, found by its special-use flag `\All`.
  - It is recorded only after the alert is verified to be gone from the Inbox; nothing is deleted.
  - An alert that cannot be confirmed as archived stays in the Inbox. It is retried by the late poll at most 3 times
    and reported as "archive not confirmed".
- `acf-admin trademe-check` also prints the stored state: per-message status, attempts, processed, archived and trashed
  times, last error, stored listings, last clean-up audit and last poll. It never prints message ids, addresses or links.

## v3.3.0 — 2026-12-03 (Trade Me alert e-mails live, mailbox clean-up, diagnostics)
- **Trade Me alert e-mails** (`providers/trademe_email.py`): parses the current card layout of the saved-search
  e-mail (title, year, km, fuel, body, location, price, link; struck-out old prices ignored; a missing price is never
  guessed, so such a car is not shown) and still the older direct-link layout.
  - Only genuine alerts are read: Trade Me sender (`motors-favourites@mail.trademe.co.nz`, `favourites@trademe.co.nz`),
    a "Latest/New listings" subject and Gmail's own Authentication-Results (DKIM or DMARC pass for trademe.co.nz).
  - The IMAP search runs on the server (SINCE + FROM), headers are read first, bodies only for matching messages.
  - Identity: the Trade Me listing id when the e-mail shows one, otherwise a conservative hash of title, year, km, body,
    fuel and location. The closing time, price and tracking token are excluded, so a re-sent alert updates the same car.
  - Tracking links stay as received; the server never opens or resolves them and never logs them.
- **Mailbox clean-up** (table `trademe_messages`, migration 0008): after the cars of an alert are stored, the e-mail is
  labelled `CarFinder/Processed` and archived. Failed or partly parsed e-mails stay in the Inbox and are retried at most
  3 times. Processed e-mails older than 30 days may be moved to Gmail Trash, never deleted permanently. This step is
  `ACF_TRADEME_TRASH_MODE=dry-run` by default (it only counts).
- **Refresh Now** also reads new alert e-mails. A late-alert poll (`ACF_TRADEME_POLL_MIN`, 20 min) ingests alerts that
  arrive after the daily search, without sending a report.
- **Defaults:** maximum price NZD 35,000 for new installs (stored settings are kept); body styles Hatchback, Station
  wagon and RV/SUV, with a separate **Size** rule (at least a 2013 Evoque, the default, or Any size) for every body style.
  - A stored v3.2 default filter (`suv_evoque` only) moves to the new default body styles with the size rule kept.
  - Other stored settings are unchanged.
- **Diagnostics:** `GET /api/v1/diagnostics` and a History section. They show each source's last run against its stored
  totals, Trade Me alert e-mails (incoming) apart from the daily report (outgoing), and never show links or credentials.
- **History:** shows the start and finish time (Pacific/Auckland with DST, formatted by the server; storage stays UTC).
- **Operations:**
  - `acf-admin ci tools-version` checks that the installed VM tools match the release.
  - The Deploy workflow and vm-e2e run it.
  - CI and release builds use Google's Maven Central mirror (avoids HTTP 429).

## v3.2.2 — 2026-12-03 (operations; no app or matching change)
- `acf-admin trademe-check [days]`: reads the Trade Me alert mailbox read-only (IMAP read-only, BODY.PEEK, no DB
  writes) and prints counts and the parsed public listing facts; never the mailbox address or password.
- Production checks from GitHub without SSH access for people: Deploy workflow actions `trademe-check`, `collect`,
  `app-status` run allow-listed `acf-admin ci <name>` commands through the acfdeploy forced command (`admin <name>`).
- `acf-deploy` updates itself (and `acf-admin`) from each checksum-verified release, so the VM tools no longer need
  manual reinstalls. `acf-admin collect` refuses to run while a worker job is running.

## Unreleased — 2026-12-02 (tooling only; no app/backend change, no deploy)
- Dual AI Project Transfer kit `tools/transfer/` (Claude Code ⇄ ChatGPT): Export-Project.ps1 (PROJECT_TRANSFER.zip),
  Import-Project.ps1 (validated, conflict-checked, backed-up import on a `chatgpt/import-*` branch with rollback),
  Save-Progress.ps1 (milestone checkpoints; unfinished work on `wip/` branches), Install-Transfer.ps1 (reuse in other
  projects), managed documents (PROJECT_REQUIREMENTS/PROJECT_STATUS/HANDOVER/TASKS/CLAUDE/CHATGPT), GitHub workflow
  *Transfer* (export artifact after CI, import from `transfer/inbox/`), 65 kit tests on PowerShell 7 and 5.1.
- CI also runs on `chatgpt/**` and `wip/**` branches (never deploys from them). Dev setup installs PowerShell 7.4.6.

## v3.2.0 — 2026-12-01 (owner feedback on the phone)
- App language: Settings → Language (English / Tiếng Việt, default English, remembered on the phone). Every app text,
  filter choice, open-item note, error message and the Guide tab follow the choice; Material dialogs too
  (flutter_localizations). Dealer/source texts (car names, colours, source reasons) stay as published.
- Filters: the "Body" label was clipped at the top of the panel (padding fixed).
- Kms filter: labels "Min:" / "Max:" (defaults 0 / 100 thousand km); the number is typed in a small dialog, because
  typing in the field inside the scrolling filter list did not work on the owner's phone.

## v3.1.0 — 2026-12-01 (owner request)
- Cars-tab filter: **Country of origin** (multi-select: Americas, Europe (EU + UK), Japan, Korea, China; default
  Europe + Japan + Korea; the brand's home region) and **Engine size** (single choice 1.0–4.0 L or Any; default 2.0 L;
  cars with an engine of at least that size). Unknown origin/engine size ⇒ at most potential; BEVs exempt from the
  engine rule. Engine size is stored from the listing (migration 0007 `vehicle_listings.engine_cc`, additive).
- Guide tab explains both filters; CI/release retry the APK build after Maven Central 429 responses.

## v3.0.1 — 2026-12-01
- Daily search: the per-run detail-page bound (`ACF_MAX_DETAIL_PAGES`, 400 per source) now records how many listings
  were deferred to the next run (application event + job progress); tracked listings are re-verified first.
- docs/ACF_cach_hoat_dong_latest.txt: full description of the implementation, real measurements and the
  PASS/FAIL/BLOCKED report for independent review.

## v3.0.0 — 2026-12-01 (owner's complete requirements + amendment; docs/REQUIREMENTS.md)
- **Eligibility:** full hybrid (HEV) or plug-in hybrid (PHEV) by default (cited powertrain rules; mild hybrid ≠ HEV);
  SUV at least the size of a Range Rover Evoque 2013 TD4 (length ≥ 4355 mm and wheelbase ≥ 2660 mm, cited
  dimensions); seats 5/7 stated by the listing; odometer 0–100,000 km as a hard filter; **advertised price** ≤ max
  (default NZD 30,000; on-road costs never added or subtracted, shown separately); exterior colour not black/blue in
  any variant (unknown ⇒ never confirmed).
- **Owner filter** on the Cars tab: drop-down check-box lists (Body, Seats, Year, Fuel, Options, Kms) stored on the
  server; **Update** re-filters all stored listings at once and re-checks the newly relevant ones (no discovery).
- **Score rubric** (reliability 25, running cost 20, stability 15, NVH 10, interior 10, space 10, technology 5,
  km + value 5), neutral without evidence, with a separate evidence-completeness figure and a stable tie-break.
- **Lists:** Confirmed (best 5), **My Car Search Matches** (unlimited), Closest Potential (10).
- **My Car Search** tab: own saved searches (New & Used, Make, Model by make, Year, Price, Km, Body, Fuel), add /
  edit / delete / enable / disable, stored on the server, run daily, included in the email.
- **Refresh Now** re-checks every tracked listing (no discovery, no email) with parallel sources, live per-source
  progress, elapsed time and an ETA from the measured pace; reconnects after an app restart; total time in History.
- **Daily search** is incremental (only new/changed/tracked listings fetched) with bounded parallelism.
- **Email:** only when ≥ 1 verified Confirmed or My Car Search match; ≤ 5 Confirmed + My Car Search + ≤ 10 Potential;
  every emailed link re-checked within 60 min; no duplicates.
- **Trade Me:** provider for the owner's own saved-search alert e-mails (IMAP, read-only; never requests
  trademe.co.nz); `acf-admin set-trademe-mail`. Awaiting the owner's Gmail + saved searches.
- **App:** Guide tab (renamed from About; Vietnamese; built from live server data), scrolling author line
  (Johnny_Vu), lists update without full-screen flicker, score and evidence shown per car.
- **Operations:** pre-deploy backup with a restore drill, version-matched dependency sync on rollback, read-only
  resource report in the deploy log; uv download retried in the installer.

## v2.4.0 — 2026-12-01 (owner choice A; tested in development; deploy pending owner run)
- Refresh Now is a quick check of the cars shown in the app (confirmed + 2 closest potential), about a minute instead of 25–30 minutes; if a shown car is gone, the next one is checked too. The full search stays the daily job and is the fallback when the last full search is older than 26 h.
- `/cars` adds `last_full_search_local`; the app shows "Last check" and "Last full search", explains the button; History labels "Quick check" / "Manual full search" / "Daily"; About tab explains both.
- Quick checks do not affect the daily collection lead time.

## v2.3.0 — 2026-12-01 (owner change requests; tested in development; deploy pending owner approval)
- No email unless at least one confirmed match exists (none on collection failure either); `ACF_EMAIL_ONLY_CONFIRMED`.
- App and email show only the 2 closest potential matches (fewest open items); `ACF_POTENTIAL_SHOWN`; `/cars` adds `potential_total`.
- New app tab "Giới thiệu" (About, Vietnamese): what the app does, live data sources, unavailable sources, selection criteria, result levels, email rule. New endpoint `GET /api/v1/about`.
- Cloud Shell setup: FIPS-compatible deploy key (ECDSA P-256); Release workflow re-registered.

## v2.2.0 — 2026-11-30 (Korean trim knowledge; built and tested in development; not yet deployed)
- Vehicle Knowledge Database: 16 official sources (Kia NZ brochures and releases, Hyundai NZ brochures, ANCAP) and 30 NZ-new variant entries for Seltos, Sportage, Niro, Niro Plus, Stonic, Tucson Series II and Kona, by trim and model year.
- Live re-evaluation: confirmed 1 → 2 (new: 2020 Kia Seltos LTD, NZD 23,880 drive-away); 2017 Sportage Urban LX correctly rejected (no ACC/AEB).
- Tests for trim patterns (LX vs LX+ vs LX-T, GT Line vs GT Line+, 2WD vs AWD) and for market/year windows.

## v2.1.0 — 2026-11-30 (Korean coverage; built and tested in development; not yet deployed)
- New permitted sources: Hyundai NZ used cars (4 Auckland Hyundai dealers) and Andrew Simms (Auckland Central Kia, multi-brand; drive-away prices, VINs).
- Investigated and recorded as unavailable: Giltrap, Ingham Driven, Ebbett (terms forbid extraction or storage), Kia NZ and Genesis NZ (no used listing).
- Knowledge: Hyundai Tucson NX4 NZ-new (ANCAP: AEB, LKA, LDW standard on all variants); Korean equipment terms (Forward Collision-Avoidance Assist, Blind-Spot Collision Warning, Smart Cruise Control, Highway Driving Assist).
- No brand or origin bias: reliability uses only cited variant evidence (neutral otherwise); SUV detection is brand-neutral and never rejects an unknown "Station Wagon".
- Market detection from explicit listing text (NZ New / Japanese import).
- Fixes: Hyundai NZ sale price (old and new prices were concatenated).
- Live run: 1 confirmed (2021 Kia Seltos), 115 potential, 399 rejected (VEHICLE_KNOWLEDGE_REPORT.md).
- Reproducible development environment: `scripts/setup_dev_env.sh`, persistent permissions, CLAUDE.md directive.

## v2.0.0 — 2026-11-30 (Master Prompt Update V2.0; built and tested in development; not yet deployed)
- Vehicle Knowledge Database (migration 0002, additive):
  - variants, standard/optional equipment and cited sources (Toyota C-HR and RAV4, Mazda CX-5 KF, Nissan X-Trail, Honda Vezel identification);
  - listing-to-variant link with identification confidence;
  - automatic research backlog.
- Individual equipment states: CONFIRMED_PRESENT / CONFIRMED_ABSENT / INFERRED_FROM_STANDARD_SPECIFICATION / UNKNOWN. Missing ad text no longer hides vehicles.
- Three-level classification: confirmed, potential, rejected. Unverified availability is never shown.
- App and email: separate Confirmed and Potential sections, uncertainty indicator, unknown on-road costs shown in the price field.
- API: `potential` in /cars, /research/backlog, /knowledge/summary, /imports (owner-submitted listings; unauthorised sources never fetched).
- Trade Me integration report and permission request; VEHICLE_KNOWLEDGE_REPORT.md; fresh live 2 Cheap Cars run: 91 active, 0 confirmed, 37 potential, 54 rejected.
- Deploy tool requires the exact new version to be serving, otherwise rolls back. Clearer robots.txt errors.

## v1.0.0 — 2026-11-30 (built and tested in development; not yet deployed)
- Backend: FastAPI `/api/v1`, SQLite schema 0001, 2 Cheap Cars provider, listing validation engine, evidence-based
  equipment checks, matching engine + internal score, conservative dedup, Pacific/Auckland scheduler with DST rules,
  idempotent six-field daily email (HTML + text), device enrollment auth, backup/restore with drill.
- Android (Flutter): Cars / Settings / History, Refresh Now with progress, 24-hour time picker, recipients editor,
  automatic switch, encrypted token storage, HTTPS-only.
- Ops: independent `acf-*` services in `acf.slice`, forced-command deploy with immutable releases + rollback,
  read-only VM inspection, optional owner-approved HTTPS route with auto-rollback, Cloud Shell bootstrap, Android
  signing setup, CI / Release / Deploy workflows.
