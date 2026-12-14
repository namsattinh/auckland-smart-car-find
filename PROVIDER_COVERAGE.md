# Provider coverage report

_Investigated 2026-11-30 (NZDT). Live results are from real runs from the development sandbox; the production VM run is
pending deployment (see PROJECT_HANDOVER.md). The application never claims complete Auckland market coverage._

## v3.0.0 real-data checks (2026-12-01, development sandbox, polite client 3 s/host)
- **Refresh Now** (re-check of every tracked listing, no discovery): 86 listings (Andrew Simms 45, Hyundai NZ 40,
  2 Cheap Cars 1) in **139.8 s**, sources in parallel, measured pace 3.07–3.09 s per listing, peak RSS 70 MB.
  Before: v2.3.0 full search 25–30 min; v2.4.0 quick check ≈ 1 min but only the cars on screen.
- Found and fixed: 8 Andrew Simms pages (GWM Haval H6 **HEV**, GWM Tank 300) publish `fuelType: "Unknown"`; the fuel
  is now read from the dealer's own title/badge ("Ultra HEV 1.5P", "Lux 2.4D"). Haval H6 HEV is classified as a full
  hybrid from GWM NZ's own powertrain page (cited rule `gwm-haval-h6-hev`).

## Live results (run 4, 2026-11-30 15:05–15:28 UTC, development sandbox)
| Source | Active listings checked | Confirmed | Potential | Rejected | Hidden (unknown basics) |
|---|---|---|---|---|---|
| Andrew Simms | 320 | 1 | 65 | 248 | 6 |
| Hyundai NZ (4 Auckland dealers) | 117 | 0 | 14 | 103 | 0 |
| 2 Cheap Cars (run 3) | 91 (53 Auckland) | 0 | 37 | 48 | 6 |

Rejections are confirmed failures only: over budget, before 2016, outside Auckland, or not an SUV (utes, hatchbacks,
people movers, sedans). One duplicate (same VIN at two sources) was merged.

## Summary

_Re-verified 2026-12-03: AutoTrader NZ (browser-only personal-use terms), Toyota/Lexus NZ (bots forbidden "for any purpose"), Honda NZ (HTTP 403 bot protection), Mitsubishi NZ (no national used listing, 404), Kia NZ (dealers only), Turners and Driven (terms unchanged: no automated collection). Update frequency of working sources: dealer sites are re-read by the daily search and by Refresh Now; Trade Me alerts arrive when Trade Me sends them and are read every poll and by Refresh Now. Missing prices on Trade Me alert cards: no authorised source exists (the API is unavailable and trademe.co.nz is never requested), so they stay unknown and such cars are not shown._

| Source | Integration | Status | Authorization / cost | Basis (evidence) |
|---|---|---|---|---|
| **2 Cheap Cars** (2cheapcars.co.nz) | Public inventory sitemap + listing pages | **Working** | None / $0 | robots.txt `User-agent: *` allows `/car/` pages and advertises `sitemap-inventory.xml`. The site publishes no website terms of use (only a privacy policy and finance T&Cs); no clause forbidding automated access was found. We send at most 1 request every 3 s with an identifying User-Agent. |
| **Hyundai NZ used cars** (hyundai.co.nz, Auckland dealers: North Harbour Hyundai, Winger Greenlane / West Auckland / Pukekohe) | Public used-car search filtered to the 4 Auckland dealers + SUV body styles, then listing pages | **Working** (added 2026-11-30) | None / $0 | robots.txt allows `/used-hyundai` and `/used-cars/`. Website Terms 5.2: "You may access, view, reproduce and print the material on the website for your private, informational and non-commercial purposes only"; 4.1(b) forbids unreasonable load, so we send ≤ 1 request per 3 s. Limits: no trim name (engine code only), no equipment list, no NZ-new flag, no on-road costs → **potential at best** |
| **Andrew Simms** (andrewsimms.co.nz: Auckland Central Kia Newmarket, Botany; multi-brand) | Used-stock list + listing pages with schema.org JSON-LD | **Working** (added 2026-11-30) | None / $0 | robots.txt allows `/stock` and publishes a sitemap. The site publishes no website terms of use (only a privacy policy). Data includes VIN, plate, trim, **drive-away price**, availability, and dealer comments that often list equipment explicitly |
| Giltrap (incl. Kia North Shore) | — | **Unavailable** | Written permission | Terms: must not "use any data gathering and extraction tools or software to extract information" |
| Ingham Driven (Auckland Kia/Hyundai branches) | — | **Unavailable** | Written permission | Terms: no reproducing, adapting, distributing or **storing** without written permission |
| Ebbett (incl. Pukekohe) | — | **Unavailable** | Written permission | Terms: content must not be copied or "used in any other way" without written permission |
| Kia NZ (national) | — | Not applicable | — | No national used-car listing (`/used-cars/` redirects to the home page); used Kias are listed by dealers only |
| Genesis NZ | — | Unavailable | — | No reachable NZ used-vehicle listing |
| Trade Me Motors | Official API | **Unavailable** | Approval at Trade Me's discretion | The developer site says the API "is not available for personal or non-commercial use". It lists "buyer-side tools", "price monitoring" and "data aggregation" as unsupported. robots.txt disallows `/a/*listing/`. Search needs application credentials (HTTP 401 without them). |
| AutoTrader NZ (website) | — | **Unavailable** | — | Terms (autotrader.co.nz/help/terms-and-conditions, re-read 2026-12-13): content may only be downloaded/viewed "using an industry-standard Web browser" for personal use; copying/republishing prohibited without written permission. No public API. The website is never requested. |
| **AutoTrader NZ saved-search alert e-mails** | Owner's own alerts from `mailer@autotrader.co.nz`, read over IMAP from the same dedicated Gmail as the Trade Me alerts (`providers/autotrader_email.py`) | **Working (owner request 2026-12-13, v3.17.0)** | None / $0 | The owner's own e-mails; autotrader.co.nz is never requested (links only stored for the owner to click, hidden from public web visitors). Only genuine alerts (sender + subject + Gmail DKIM/DMARC pass). Cards give title, km, engine cc, transmission, fuel, location, price (`*` = excludes ORC). Availability = e-mail send time (not re-checked): at most Potential, never Confirmed or a My Car Search Match. Partial coverage: only cars in the alerts. |
| Turners Cars | — | **Unavailable** | — | Website Terms (May 2025) 5.1(e): may not "use automated scripts to collect information from or otherwise interact with the Website"; 4.2 forbids storing content in a database. Turners e-mail alerts exist, but whether their content may be processed and stored under 4.2 is an **owner legal decision**. |
| Driven Car Guide (NZME) | — | **Unavailable** | — | NZME terms forbid forming "a database … by systematically downloading or storing" material, and forbid access for software development without written consent. |
| Toyota NZ used vehicles (incl. Auckland City Toyota) | — | **Unavailable** | Written permission from Toyota NZ | Legal terms: "use a harvesting bot, robot, spider, scraper, or other unauthorised automated means … for any purpose" is prohibited. aucklandcitytoyota.co.nz redirects to toyota.co.nz dealer pages. |
| Lexus NZ pre-owned (incl. Lexus of Auckland) | — | **Unavailable** | Written permission | Same Toyota NZ legal terms. lexusofauckland.co.nz did not respond. |
| Honda NZ | — | **Unavailable** | — | HTTP 403 to automated clients (bot protection). Not bypassed. |
| NZC (nzc.co.nz) | — | **Unavailable** | — | Upstream connection failures during investigation; terms not reviewable. |
| Mazda NZ | — | Not applicable | — | No used-vehicle listings found on mazda.co.nz. |
| Armstrong's Motor Group (armstrongs.co.nz; incl. Auckland City Toyota, Armstrong's Mazda/Nissan/Peugeot Auckland) | — | **Unavailable** (checked 2026-12-01) | Written consent | robots.txt allows crawling and publishes a vehicle sitemap, but the Terms of use 2.5(d)–(e) forbid "systematic or automated data collection activities (including … scraping, data mining, data extraction and data harvesting)" and access "using any robot, spider or other automated means" without express written consent. |
| Mitsubishi Motors NZ (mmnz.co.nz) | — | Not applicable (checked 2026-12-01) | — | No national used-vehicle listing (/used-vehicles/, /diamond-approved/ → 404); used Mitsubishis are listed by dealers. |
| Trade Me via the owner's saved-search alert e-mails | IMAP of a dedicated Gmail (owner's alerts only; label + archive after storing) | **Working (v3.3.0); partial: at most 10 cars per alert e-mail, all alerts of all saved searches are merged** | Owner's own e-mails; $0 | trademe.co.nz is never requested; tracking links are never opened. Listings are at most "potential" (availability cannot be re-checked). TRADEME_INTEGRATION_REPORT.md |
| **Southern Autos** (southernautos.co.nz, Botany; multi-brand used stock) | AutoPlay used-stock list + listing pages with schema.org JSON-LD (same platform as Andrew Simms) | **Working (added 2026-12-03)** | None / $0 | robots.txt allows `/stock`; no website terms of use found (checked 2026-12-03). Live run: 23 used cars, all ACTIVE, each with VIN and plate; mostly petrol Suzuki, a few diesel; drive-away price. ≤ 1 request / 3 s. |
| **easyauto123** (easyauto123.co.nz; Eagers Automotive; North Harbour + Manukau, also Christchurch) | AutoPlay used-stock list + listing pages with schema.org JSON-LD (same platform as Andrew Simms) | **Working (added 2026-12-06)** | None / $0 | robots.txt `User-agent: *` disallows only system paths and publishes `/stock/sitemap`; Eagers Automotive "Website Terms of Use" (June 2024) have no clause on automated access. Live check: 219 cars from 2016, sampled pages ACTIVE with VIN; Christchurch cars rejected by yard address. ≤ 1 request / 3 s. |
| **MotorCentral dealer websites** (AJ Motors, Infinity Cars, Pearce Brothers, NZ Cheap Cars, 0800 Best Deal, Auto Zone, The Garage, Cars Connect, Alexander Motors, Luxxio) | Public `/vehicles?Page=N` list + `/vehicle/{Year-Make-Model}/{id}` pages (one parser, two template variants; the "NZ Owners" row is stored as `nz_owners` since v3.16.6) | **Working (added 2026-12-06)** | None / $0 | robots.txt on each site disallows only `/VehicleService` (internal search API, never called) and admin paths; no website terms of use published. Live check 2026-12-06 (cars from 2016): AJ Motors 641, Pearce Brothers 243, easyauto123 219, The Garage 125, Luxxio 98, NZ Cheap Cars 90, Auto Zone 52, 0800 Best Deal 29; Alexander Motors had no stock. Yards outside Auckland (AJ Motors Lower Hutt, 0800 Best Deal Christchurch, ...) rejected per car. POA cars stay unverified (no price is ever guessed). |
| **MotorCentral dealer websites, added 2026-12-11** (Industry Motor Group, Shore Prestige, Planet Cars, Sharp Cars, Acme Cars, DJ Auto, Trust Motors, Mr Motors, Lincoln Road Cars) | Same parser | **Working (owner request 2026-12-11)** | None / $0 | robots.txt on each disallows only `/Motorcentral/`, `/BuyerScore/`, `/VehicleService` and admin paths (never called); Industry Motors' PDF terms of use read (no clause on automated access), the others publish none. Live check 2026-12-11 (cars from 2016): Trust Motors 167, Industry Motors 162 (+ Hamilton yard, rejected), DJ Auto 112 (+ Christchurch yard, rejected), Shore Prestige 63, Planet Cars 48, Acme Cars 15, Sharp Cars 1, Mr Motors 94 (21 hybrids), Lincoln Road Cars 3. Addresses without the word "Auckland" (Trust Motors, Manukau) are recognised by Auckland suburb. |
| **MotorCentral dealer websites, Yardstock directory round 2026-12-11** (ACEV, Auckland Petrolheads, Aura Cars, Auto4U Direct Import, Auto Central Cars, Auto Corner, Auto Globe, Auto Legend, Autosave, Autostation, Car Planet, Car Point, Champion Motors, CMK, Counties Commercial Centre, Croydons Wholesalers, Devonport Car Company, Dreamline Motor Company, Drive N Save Cars, DTR Motors, Frontline Cars, Fusion Cars, Future Motors, High Beam Cars, Ichinen Autos, Just Quality Cars, Macdonald Halligan Motors, Merlion Motor Group, Millar Car Centre, Number 1 Motors, Oceanic Cars, Oracle Autos, Paragon Motors, Phil Good Motors, Precision Autos, Sithari Cars, Supercheap Rides, The Car Warehouse, Takapuna Motor Group, Unique Cars (NZ) Ltd, V Do Motors, Vision Auto Sales, Wilkinson Trading) | Same parser | **Working (owner request 2026-12-11)** | None / $0 | Found through the public Yardstock dealer directory (stock.yardstock.nz/dealers; robots.txt allows it), Auckland dealers only. robots.txt on each allows `/vehicles` and `/vehicle/` (only `/Motorcentral/`, `/BuyerScore/`, `/VehicleService` and admin paths disallowed, never called); none publishes website terms of use (checked 2026-12-11). Live check 2026-12-11 (cars from 2016, 2289 in total): Car Point 340, Oracle Autos 221, Vision Auto Sales 160, Sithari Cars 104, DTR Motors 103, Precision Autos 99, Auto Central Cars 97, Auto Legend 88, Drive N Save Cars 81, Ichinen Autos 77, Just Quality Cars 58, Wilkinson Trading 54, Auto Corner 52, Autostation 52, ACEV 49, V Do Motors 45, Takapuna Motor Group 42, Auto4U Direct Import 41, Auto Globe 41, Devonport Car Company 41, Unique Cars (NZ) Ltd 40, Oceanic Cars 36, Merlion Motor Group 32, CMK 31, Macdonald Halligan Motors 30, Millar Car Centre 28, High Beam Cars 26, Counties Commercial Centre 22, Autosave 20, Champion Motors 20, Dreamline Motor Company 19, Future Motors 18, Frontline Cars 17, Croydons Wholesalers 16, Paragon Motors 16, Aura Cars 14, The Car Warehouse 11, Phil Good Motors 10, Auckland Petrolheads 8, Number 1 Motors 8, Supercheap Rides 8, Car Planet 7, Fusion Cars 7. Older template (`small-8` rows, sale "was/now" price, "Address:" in the dealer text) supported; Auto Legend has two Auckland yards and its car pages do not say which, so its yard list is the location. Tristram Auckland (Takapuna / Mt Wellington) added to the JSON-LD parser (robots.txt disallows only `/wp-admin/`, no terms of use; privacy policy has no automation clause). |
| **More Auckland dealers, round 2026-12-11 (Wairau Valley focus)** (MotorCentral: Jan Japan / NJ Japan Motors incl. 96 Wairau Road, Grande Motors, Bro Cars, A2Z Cars, Wheels Online; JSON-LD `/stock` sites: Auckland MINI Garage, Manukau Autos, Roger Gill Motors, Forthing Auckland, Fasst Auto) | Same parsers | **Working (owner request 2026-12-11)** | None / $0 | MotorCentral sites: robots.txt disallows only `/Motorcentral/`, `/BuyerScore/`, `/VehicleService` and admin paths, no terms of use published. `/stock` sites: robots.txt disallows only `/wp-admin/`, no terms of use (privacy policy only). Checked 2026-12-11. Live check (cars from 2016): Jan Japan 231 (46 hybrid-ish), Grande Motors 201, Bro Cars 50, Fasst Auto 43, Wheels Online 62 (some POA, never shown without a price), Roger Gill 25, A2Z 23, Auckland MINI Garage 21, Manukau Autos 19, Forthing Auckland 15. |
| **Motor Brothers (Manukau)** (JSON-LD `/stock` platform, UUID car ids) | Same parser as the other `/stock` sites | **Working (owner request 2026-12-11)** | None / $0 | robots.txt disallows only `/wp-admin/`, no terms of use published; checked 2026-12-11. Live check: 87 cars from 2016. |
| **Dealer-website platforms Autostock and PHP vehicle-detail** (Autostock: GM Car Wholesalers, Best Cars 4 U, Motor Mates, Esteem Cars, 13 Autos, Ute Direct; vehicle-detail: Osaka Carz, G Class Motors, Automax Cars, NZ Auto Hub, Silver Fern Autos) | Public stock list (`/vehicles.xhtml?page=N` or `/vehicles.php?&pageNum=N`) + car pages (`providers/dealerplatforms.py`) | **Working (owner request 2026-12-11)** | None / $0 | Autostock sites: robots.txt allows everything, no terms of use published. Vehicle-detail sites: robots.txt sets only a Crawl-delay (20 s, honoured) or has no restrictions; no terms of use (NZ Auto Hub's terms read: nothing on automated access). Single-yard addresses from each dealer's contact page. Checked 2026-12-11. Live check (cars from 2016): GM Car Wholesalers 24, Best Cars 4 U 11, Motor Mates 3, Esteem Cars 17, 13 Autos 30 (Hamilton yard rejected), Ute Direct 29; vehicle-detail sites (all years listed, filtered later): G Class Motors 397, Osaka Carz 74, Silver Fern Autos 42, NZ Auto Hub 40, Automax Cars 18 (four page templates parsed). |
| **schema.org Car JSON-LD dealer websites** (MotorCom, Motor Traders, Kaitiaki Cars, South Auckland Motors, Auckland Central Nissan / Andrew Simms) | Public stock list `?page=N` + car pages whose `application/ld+json` `Car` object gives the facts (`providers/jsonld.py`, one parser, per-site config) | **Working (owner request 2026-12-11)** | None / $0 | MotorCom: robots.txt disallows only account/trade/compare/alert paths, terms and conditions read (nothing on automated access). Motor Traders: robots.txt disallows only `/api/`, no terms published. Kaitiaki Cars: robots.txt disallows only `/wp-admin/`, no terms published. Live check 2026-12-11 (cars from 2016): MotorCom 242 (Wellington yard rejected), Kaitiaki Cars 29, Motor Traders 28, South Auckland Motors 141, Auckland Central Nissan 371 (used stock only; `?condition=Used`). South Auckland Motors and Auckland Central Nissan: robots.txt disallows only `/wp-admin/`, no terms of use published (privacy policy only). A list page 1 without car links fails the source for that run (never read as "everything sold"). |
| Auto Spot | — | Not applicable | — | MotorCentral site, but the yard is in Whangarei (outside Auckland). |
| Endeavour Motors | — | Not applicable | — | A workshop (servicing), not a car dealer. |
| MotorCentral / Limelight / AutoPlay data APIs | — | **Unavailable** | Dealer B2B contracts | Dealer-management feeds for the dealer's own stock; not offered to buyers. |
| AutoTrader NZ dealer API | — | **Unavailable** | — | Push-only (dealers send stock in); no buyer-side read API. |
| MotorWeb / InfoAgent | — | **Unavailable** | Paid | Paid vehicle-data services ($0-cost rule). |
| Armstrong's | — | **Unavailable** | — | Website terms prohibit automated collection (re-checked 2026-12-06). |
| Ford NZ | — | **Unavailable** | — | HTTP 403 (bot protection) — never bypassed. |
| Enterprise Cars (enterprisecars.co.nz) | — | **Not used** (checked 2026-12-03) | — | robots.txt disallows the ClaudeBot / anthropic-ai user agents; respected. |
| 13Autos (New Lynn) | — | Candidate (checked 2026-12-03) | — | Autostock platform, robots.txt allows all; stock is mostly older than the 2016 default; not implemented yet. |
| GVI Genuine Vehicle Imports (www.gvi.kiwi, Penrose) | MotorCentral template (same parser) | **Working (added 2026-12-10, owner request)** | None / $0 | robots.txt (checked 2026-12-10): `User-agent: * / Disallow:` (everything allowed); no website terms of use published (sitemap has about-us, contact, finance, service pages only). Live check 2026-12-10: 226 cars from 2016, hybrids parsed with price, ORC, km, colour, engine and the Penrose yard address. |

Machine-readable copy: `GET /api/v1/providers` (from `backend/acf/providers/registry.py`).

## 2 Cheap Cars — live integration test results (real data, 2026-11-30 04:57–05:02 UTC)
- Inventory sitemap: 654 vehicle URLs. Pre-filter by slug (year ≥ 2016, SUV-like body): 90 candidate pages fetched, at 3 s spacing (≈ 4.5 min).
- 89 listings verified **active**; 1 failed verification. The failure was a missing fuel type in the engine field; the parser now falls back to the features list.
- 52 of those are at Auckland branches (Greenlane, Henderson, Manukau, Sylvia Park, Wairau ×2). The rest are in Christchurch, Hamilton, Tauranga and Wellington and are rejected by the location rule.
- Published on-road cost: **NZD 755** (vehicle FAQ). It is read on every run; if it cannot be read, ORC is "unknown" and nothing can be confirmed. The Tyrewise stewardship fee is covered by a configurable NZD 40 allowance in the budget check.
- **Confirmed matches: 0.** Of the 52 Auckland listings, 36 pass every hard rule but lack evidence for mandatory equipment, and 16 are rejected (body type, age or budget).
  - The dealer feature lists use generic labels: "Cruise Control" 57/80, "Parking Sensors" 23/80, "Apple CarPlay" 2/80.
  - No listing mentions Blind Spot Monitoring or a touchscreen.
  - Package names (Honda Sensing, EyeSight, Emergency Brake Package) give only partial evidence.
  - By the accuracy rules (`docs/MATCHING.md`) such vehicles are "unverified", not "confirmed". Showing them would mean guessing.
- Validation behaviour observed on the real site, and used by the engine:
  - removed or sold listing → HTTP 301 to a generic search page `/used-cars/<make>/<model>`;
  - invalid ID → HTTP 200 soft-404 titled "Sorry - Not Found";
  - live listing → canonical URL + matching "Stock Code".

## V2 fresh live run (2026-11-30 13:59–14:03 UTC, V2 code + Vehicle Knowledge Database)
- 91 listing pages checked, 91 verified active, 0 verification failures.
- 53 in Auckland (all 2016+); 50 with advertised price ≤ NZD 30,000.
- Classification: **0 confirmed · 37 potential · 54 rejected**.
  - Rejected: 38 outside Auckland, 14 not SUV/crossover, 2 over budget.
- Duplicates: none (single source, distinct stock numbers).
- 6 potential matches are one item from confirmation (touchscreen): 4 × C-HR Hybrid G and 2 × CX-5 20S Proactive New Shape. Details: VEHICLE_KNOWLEDGE_REPORT.md.
- Trade Me: see TRADEME_INTEGRATION_REPORT.md (no authorised integration; 0 % coverage; request prepared).
- Owner-submitted listings: `POST /api/v1/imports`, kept separate from the active lists.

## Re-evaluation with the sourced equipment KB (earlier V1 data)
With the official Toyota and Mazda entries, the Auckland Toyota C-HR **G** (4 listings) and Mazda CX-5 **PROACTIVE** (2 listings) now have ACC, BSM and AEB confirmed by manufacturer documents. They are still "unverified" for one reason only: **touchscreen** is not evidenced (JDM head units are usually dealer- or aftermarket-fitted). C-HR **S** grades also lack BSM, as the source says.

## Known coverage limitations
- The only working source is one Japanese-import dealer chain, so this is not the whole Auckland market. Marketplaces (Trade Me, AutoTrader) and franchise dealers (Toyota/Lexus NZ) cannot be used legitimately without written permission.
- Japanese-import (JDM) equipment is grade-specific and dealer lists are sparse. Confirmed matches will be rare until:
  (a) equipment knowledge-base entries with cited JDM grade specifications are added (`backend/acf/data/equipment_kb.json`), or
  (b) the owner obtains permission from a source with richer data (see PROJECT_HANDOVER.md → Owner actions).
- Private-seller listings are not covered (they are mostly on Trade Me).

## Automatic sources (v3.16.1)
The server adds dealers by itself from `backend/acf/data/dealer_candidates.json` (`acf/sourcefinder.py`): each candidate
must pass the same permission checks as a hand-added source (robots.txt permits the pages, no AI-crawler block, no bot
challenge, terms of use say nothing about automated access, scraping or copying), run on a platform the app reads and
show complete Auckland adverts at a known suburb. The permission basis is stored per source (`auto_sources.permission`,
`/api/v1/sources`). Sources failing 3 daily searches in a row are retired and re-tried weekly (`acf/sourcehealth.py`).

## Adding a provider
See CLAUDE.md → Conventions. Each provider needs a documented permission basis before it is enabled.
