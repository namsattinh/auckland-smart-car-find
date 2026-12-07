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

## Accounts and web login (v3.5.0)
- Accounts (`accounts` table) store only scrypt hashes (n=2^14, r=8, p=1, 16-byte salt); usernames 3–32 of
  `[A-Za-z0-9._-]`, passwords ≥ 8 characters. Only an authenticated device/session can list or create accounts.
- `POST /api/v1/auth/login` returns a device token (stored hashed like every device token). Without "Remember me" the
  token expires after 12 h server-side and the client keeps it in memory only. `POST /api/v1/auth/logout` revokes it.
- Login is rate-limited to 20 attempts per hour per client address; wrong username and wrong password give the same 401.
- The web app is served with `X-Frame-Options: DENY`; API responses are `Cache-Control: no-store`.
