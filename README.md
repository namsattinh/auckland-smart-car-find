# Auckland Smart Car Finder

A personal application that finds **real, currently active** SUV listings in Auckland that meet the owner's requirements. It shows them in an Android app and emails the list every day at a configurable Auckland time.

- Backend: Python 3.12, FastAPI, SQLite. It runs as independent `acf-*` systemd services on the existing Oracle Always Free VM, next to NASDAQ Scanner, which it never modifies.
- Android: Flutter app with three tabs (Cars, Settings, History). Phones are enrolled with a one-time code; no secret is embedded in the APK.
- Data sources: only legitimate access. Today that is **2 Cheap Cars**, through robots.txt-permitted public pages. Trade Me, AutoTrader, Turners, Driven and Toyota/Lexus NZ were investigated and cannot be used without permission; see [PROVIDER_COVERAGE.md](PROVIDER_COVERAGE.md).
- Accuracy first: a car is shown only when the listing is verified active and the mandatory rules are met **with evidence**. Those rules are price incl. on-road costs, year ≥ 2016, Auckland, SUV, and touchscreen + Adaptive Cruise + Blind Spot + AEB.

| Document | Purpose |
|---|---|
| [REQUIREMENTS.md](REQUIREMENTS.md) | Owner requirements (summary) and acceptance criteria status |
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
