# Changelog

## v1.0.0 — 2026-11-30 (built and tested in development; not yet deployed)
- Backend: FastAPI `/api/v1`, SQLite schema 0001, 2 Cheap Cars provider, listing validation engine, evidence-based
  equipment checks, matching engine + internal score, conservative dedup, Pacific/Auckland scheduler with DST rules,
  idempotent six-field daily email (HTML + text), device enrollment auth, backup/restore with drill.
- Android (Flutter): Cars / Settings / History, Refresh Now with progress, 24-hour time picker, recipients editor,
  automatic switch, encrypted token storage, HTTPS-only.
- Ops: independent `acf-*` services in `acf.slice`, forced-command deploy with immutable releases + rollback,
  read-only VM inspection, optional owner-approved HTTPS route with auto-rollback, Cloud Shell bootstrap, Android
  signing setup, CI / Release / Deploy workflows.
