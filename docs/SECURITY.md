# Security

| Area | Control |
|---|---|
| Secrets | None in git. `.env.example` only. Server secrets live in `/etc/auckland-smart-car-finder/acf.env` (0640 root:acf). The Gmail App Password is entered through a hidden prompt (`acf-admin set-email`). CI secrets are repository secrets. gitleaks and a repo scan test run in CI. |
| App authentication | No shared secret in the APK. A one-time enrollment code (10 chars from a 31-symbol alphabet ≈ 49 bits, 15 min TTL, single use, IP rate limit 10 attempts/h) is exchanged for a random 256-bit device token. The server stores only its SHA-256; the phone keeps it in Android Keystore-backed `flutter_secure_storage`. Tokens can be revoked (`acf-admin revoke <id>`). |
| API | Everything except `/api/v1/health` and `/api/v1/auth/enroll` needs a bearer token. Pydantic validates all inputs. SQL uses parameters only. Refresh is rate-limited (6/h per device). Responses send `Cache-Control: no-store`, `nosniff` and `no-referrer`. The health endpoint returns no paths, hosts, emails or secrets. |
| Recipients | Readable and writable only by authenticated devices. Each recipient gets a separate message, so addresses are never exposed to each other. |
| Untrusted listing content | Parsed as data. HTML-escaped in emails. Only `https` URLs are opened by the app (`isSafeListingUrl`). Description stored truncated. |
| SSRF / redirects | Outbound fetches are restricted to each provider's host allowlist. Every redirect hop is re-checked. IP literals, credentials, non-https and non-443 URLs are refused. |
| Network | API binds to 127.0.0.1 only. Public access only through HTTPS (Caddy). The app permits no cleartext traffic and trusts only system CAs. |
| Least privilege | Services run as `acf` with `ProtectSystem=strict`, `NoNewPrivileges` and no capabilities; the only writable path is `/var/lib/auckland-smart-car-finder`. CI deploys through a forced-command SSH key (`acfdeploy`) that can only run `acf-deploy` (charset-checked arguments, release SHA-256, private-key scan). |
| Database | Never exposed. Backups are local (0750), with gzip, SHA-256 and a restore drill. |
| NASDAQ Scanner | Separate users, paths, units, port, DB, credentials and keys. The only shared change is the optional, owner-approved Caddy route. It is reversible (`acf_caddy_route.sh rollback`) and restores itself automatically if NASDAQ health fails. |

## Web version without login (v3.5.0, owner decision 2026-12-07)
- `/acf/` serves the Flutter web build. Requests **without** a token are public visitors (`ACF_PUBLIC_WEB`, default
  true): cars, car details, filters (read/update/save), catalog, My Car Search, Shortlist (v3.6.0), Refresh Now
  (re-filter only), history,
  providers and the Guide. Anyone with the address can change the shared filter, which also drives the daily e-mail.
- Still token-only: settings (recipients, time, automatic e-mail), e-mail deliveries, diagnostics, research backlog,
  knowledge summary, app update/download, Trade Me missing prices and owner prices, imports, `/me`.
- A presented but wrong/revoked token gets 401 (no silent downgrade to public).
- Trade Me click-tracking links (`link.mail.trademe.co.nz`) are replaced by `null` for public visitors.
- Rate limits for public visitors: 120 filter/search/shortlist changes per hour per client address; Refresh Now uses the
  per-address refresh limit. The web is served with `X-Frame-Options: DENY`; API answers are `Cache-Control: no-store`.
