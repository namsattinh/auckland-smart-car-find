# Changelog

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
