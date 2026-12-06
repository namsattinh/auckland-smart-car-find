# Auckland Smart Car Finder

A personal application that finds **real, currently active** SUV listings in Auckland that meet the owner's requirements. It shows them in an Android app and emails the list every day at a configurable Auckland time.

- Backend: Python 3.12, FastAPI, SQLite. It runs as independent `acf-*` systemd services on the existing Oracle Always Free VM, next to NASDAQ Scanner, which it never modifies.
- Android: Flutter app with five tabs (Cars, My Search, Settings, History, Guide). Phones are enrolled with a one-time code; no secret is embedded in the APK.
- Data sources: only legitimate access — Andrew Simms, Southern Autos, easyauto123, Hyundai NZ used cars, 2 Cheap Cars and 10 MotorCentral dealer websites (AJ Motors, Infinity Cars, Pearce Brothers, NZ Cheap Cars, 0800 Best Deal, Auto Zone, The Garage, Cars Connect, Alexander Motors, Luxxio) (robots.txt-permitted public pages) and Trade Me through the owner's own saved-search alert e-mails (read from a dedicated Gmail; processed alerts are labelled and archived; Trade Me pages and tracking links are never opened). Sources that cannot be used, and why, are in [PROVIDER_COVERAGE.md](PROVIDER_COVERAGE.md).
- Accuracy first: a car is confirmed only when the listing is verified active and every mandatory rule is met **with evidence** — by default: Auckland, hybrid (HEV/PHEV) SUV at least the size of a Range Rover Evoque 2013, 5 or 7 seats, 2016+, ≤ 100,000 km, advertised price ≤ NZD 30,000, not black/blue, and touchscreen + Adaptive Cruise + Blind Spot + AEB. The owner changes the adjustable rules in the app (Cars → Filters → Update) and adds own searches (My Car Search). See [docs/MATCHING.md](docs/MATCHING.md).

| Document | Purpose |
|---|---|
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Owner's complete, authoritative requirements (+ 2026-12-01 amendment) |
| [REQUIREMENTS.md](REQUIREMENTS.md) | Earlier requirement summary and change log |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, data model, decisions |
| [docs/MATCHING.md](docs/MATCHING.md) | Mandatory rules, equipment evidence, validation, dedup, score |
| [docs/SCHEDULER.md](docs/SCHEDULER.md) | Auckland-time scheduling, DST, idempotency |
| [docs/SECURITY.md](docs/SECURITY.md) | Security controls |
| [docs/openapi.json](docs/openapi.json) | REST API (`/api/v1`) |
| [DEPLOYMENT.md](DEPLOYMENT.md) | VM install, deploy, rollback, backup/restore |
| [PROVIDER_COVERAGE.md](PROVIDER_COVERAGE.md) | Data sources and live results |
| [TEST_REPORT.md](TEST_REPORT.md) | Actual test results |
| [PROJECT_HANDOVER.md](PROJECT_HANDOVER.md) | Current state, remaining work, owner actions |
| [CLAUDE.md](CLAUDE.md) | Rules for AI coding agents |

Quick start (local, synthetic data):
```bash
bash scripts/dev.sh setup && bash scripts/dev.sh test && bash scripts/dev.sh start && bash scripts/dev.sh enroll
```
