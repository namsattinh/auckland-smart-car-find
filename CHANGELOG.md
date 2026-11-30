# Changelog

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
