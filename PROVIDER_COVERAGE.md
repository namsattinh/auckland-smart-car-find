# Provider coverage report

_Investigated 2026-11-30 (NZDT). Live results are from real runs from the development sandbox; the production VM run is
pending deployment (see PROJECT_HANDOVER.md). The application never claims complete Auckland market coverage._

## Live results (run 4, 2026-11-30 15:05–15:28 UTC, development sandbox)
| Source | Active listings checked | Confirmed | Potential | Rejected | Hidden (unknown basics) |
|---|---|---|---|---|---|
| Andrew Simms | 320 | 1 | 65 | 248 | 6 |
| Hyundai NZ (4 Auckland dealers) | 117 | 0 | 14 | 103 | 0 |
| 2 Cheap Cars (run 3) | 91 (53 Auckland) | 0 | 37 | 48 | 6 |

Rejections are confirmed failures only: over budget, before 2016, outside Auckland, or not an SUV (utes, hatchbacks,
people movers, sedans). One duplicate (same VIN at two sources) was merged.

## Summary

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
| AutoTrader NZ | — | **Unavailable** | — | Terms: content may only be downloaded/viewed "using an industry-standard Web browser" for personal use; copying/republishing prohibited. No public API. |
| Turners Cars | — | **Unavailable** | — | Website Terms (May 2025) 5.1(e): may not "use automated scripts to collect information from or otherwise interact with the Website"; 4.2 forbids storing content in a database. Turners e-mail alerts exist, but whether their content may be processed and stored under 4.2 is an **owner legal decision**. |
| Driven Car Guide (NZME) | — | **Unavailable** | — | NZME terms forbid forming "a database … by systematically downloading or storing" material, and forbid access for software development without written consent. |
| Toyota NZ used vehicles (incl. Auckland City Toyota) | — | **Unavailable** | Written permission from Toyota NZ | Legal terms: "use a harvesting bot, robot, spider, scraper, or other unauthorised automated means … for any purpose" is prohibited. aucklandcitytoyota.co.nz redirects to toyota.co.nz dealer pages. |
| Lexus NZ pre-owned (incl. Lexus of Auckland) | — | **Unavailable** | Written permission | Same Toyota NZ legal terms. lexusofauckland.co.nz did not respond. |
| Honda NZ | — | **Unavailable** | — | HTTP 403 to automated clients (bot protection). Not bypassed. |
| NZC (nzc.co.nz) | — | **Unavailable** | — | Upstream connection failures during investigation; terms not reviewable. |
| Mazda NZ | — | Not applicable | — | No used-vehicle listings found on mazda.co.nz. |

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

## Adding a provider
See CLAUDE.md → Conventions. Each provider needs a documented permission basis before it is enabled.
