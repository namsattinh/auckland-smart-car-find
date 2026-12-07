# Deployment (Oracle Always Free VM, shared with NASDAQ Scanner)

Target: the existing VM `nasdaq-scanner-vm` (VM.Standard.E2.1.Micro, 1 GB RAM, Ubuntu 24.04, 159.13.63.133).
No new VM, no paid services. Everything for this app lives in its own namespace:

| Item | Auckland Smart Car Finder | NASDAQ Scanner (untouched) |
|---|---|---|
| Code / venv / Python | `/opt/auckland-smart-car-finder/{releases,current,venv,python,bin/uv}` | `/opt/nasdaq-scanner-v2` |
| Data, DB, backups | `/var/lib/auckland-smart-car-finder/{acf.db,backups}` | `/var/lib/nasdaq-scanner-v2` |
| Config / secrets | `/etc/auckland-smart-car-finder/{acf.env,port.env}` | `/etc/nasdaq-scanner-v2` |
| Services | `acf-api`, `acf-worker`, `acf-backup.timer` in `acf.slice` (MemoryMax 220M, CPUQuota 60 %) | `nsv2-*` in `nsv2.slice` |
| Users | `acf` (service), `acfdeploy` (forced-command CI deploy) | `nsv2*` |
| Port | first free of 127.0.0.1:8741–8760 (checked, saved in `port.env`) | 127.0.0.1:8731 |
| Logs | journald (`acf-api`, `acf-worker`, `acf-backup` identifiers), app events in DB with retention | own |
| HTTPS | `https://nst-nasdaq-scanner.duckdns.org/acf/` via one owner-approved `handle_path` block | the domain itself |

Measured memory (synthetic, 400 listings × 2 runs, `scripts/membench.py`): worker peak **41 MB**, API peak **62 MB**.

## First-time setup (owner, OCI Cloud Shell — browser only)
Prerequisite: the GitHub repository `namsattinh/auckland-smart-car-find` exists and contains this code.
```bash
gh repo clone namsattinh/auckland-smart-car-find ~/.auckland-smart-car-finder/src 2>/dev/null || git -C ~/.auckland-smart-car-finder/src pull -q; bash ~/.auckland-smart-car-finder/src/deployment/oci/acf_cloudshell_setup.sh
```
The script (`deployment/oci/acf_cloudshell_setup.sh`) goes through seven steps:
1. **Read-only inspection** of the VM and NASDAQ health (`deployment/vm/acf_inspect.sh`).
2. Asks you to type **`DEPLOY ACF`**, then installs (`acf_setup_host.sh`): users, directories, private uv/Python 3.12, free port, units, first release, health check. It refuses to run if less than 200 MB RAM or 1.5 GB disk is free.
3. Optional: the Gmail sender (address + App Password, hidden input, typed on the VM).
4. GitHub repository secrets for deploys (`ACF_DEPLOY_SSH_KEY`, `ACF_DEPLOY_HOST`, `ACF_DEPLOY_KNOWN_HOSTS`).
5. Optional **`ROUTE ACF`**: adds `/acf/` to the existing HTTPS site, after a backup and `caddy validate`, checking NASDAQ health before and after, with automatic restore on any failure.
6. Shows a one-time **Android enrollment code**.
7. Read-only inspection afterwards, with the NASDAQ health comparison.

Android release signing key, once (`deployment/oci/acf_android_signing_setup.sh`). This is a new key for this app only, stored as repository secrets, with a recovery copy in `~/.auckland-smart-car-finder/android-signing/`:
```bash
bash ~/.auckland-smart-car-finder/src/deployment/oci/acf_android_signing_setup.sh
```

## Automatic release and deploy (owner decision 2026-12-01)
`.github/workflows/auto-deploy.yml` runs after every successful CI run on `main` (push). If the version in
`backend/acf/__init__.py` (and the matching `pubspec.yaml`) has no GitHub release yet, it calls the Release workflow for
the exact CI-tested commit (signed APK + backend tarball), then the Deploy workflow (all CI checks on the tagged commit
must be green incl. `vm-e2e`; NASDAQ health before/after; automatic rollback if the new version does not serve).
Bumping the version is therefore the deploy decision. Unchanged version = nothing is deployed. The manual workflows
below remain available (e.g. for a rollback).

## Day-to-day (GitHub Actions)
- **Release**: Actions → Release → `vX.Y.Z`. The version must match `backend/acf/__init__.py` and `android/app/pubspec.yaml`. It publishes the backend tarball, the release-signed APK and SHA-256s.
- **Deploy**: Actions → Deploy backend → `deploy`, `vX.Y.Z`, confirm `I APPROVE deploy vX.Y.Z`. It is refused unless every check on that commit is green, including `vm-e2e`. The VM reports NASDAQ `/healthz` before and after.
- **Rollback**: Deploy backend → `rollback`, previous version, `I APPROVE rollback vX.Y.Z`. Code only; migrations are additive. Releases are immutable, and re-deploying an installed version is refused.
- **Status**: Deploy backend → `status` (any version string) → `I APPROVE status vX.Y.Z`.

## Production checks from GitHub (no SSH needed)
Deploy workflow → action `trademe-check` (Trade Me alert mailbox, read-only), `collect` (one collection now, no email;
refused while a job runs) or `app-status` (version, last run, settings without secrets); confirm phrase
`I APPROVE <action> <current version>`. They run `acf-admin ci <name>` through the forced command.

## Admin on the VM (Cloud Shell admin SSH)
```bash
sudo acf-admin status            # versions, last run, last report, settings (no secrets)
sudo acf-admin enroll            # new one-time Android code
sudo acf-admin devices           # list enrolled phones;  sudo acf-admin revoke <id>
sudo acf-admin set-email         # (re)configure the Gmail sender (hidden prompt)
sudo acf-admin collect           # run one collection now (no email)
sudo acf-admin backup            # backup + restore drill (also daily 03:40 NZ time)
sudo acf-admin restore-check /var/lib/auckland-smart-car-finder/backups/acf-<stamp>.db.gz
sudo acf-admin logs
sudo bash /opt/auckland-smart-car-finder/current/deployment/vm/acf_inspect.sh   # read-only health report
```

## Restore a backup (owner decision; never over a live DB automatically)
```bash
sudo systemctl stop acf-worker acf-api
sudo acf-admin restore /var/lib/auckland-smart-car-finder/backups/acf-<stamp>.db.gz /var/lib/auckland-smart-car-finder/restored.db
sudo mv /var/lib/auckland-smart-car-finder/acf.db /var/lib/auckland-smart-car-finder/acf.db.before-restore
sudo mv /var/lib/auckland-smart-car-finder/restored.db /var/lib/auckland-smart-car-finder/acf.db && sudo chown acf:acf /var/lib/auckland-smart-car-finder/acf.db
sudo systemctl start acf-api acf-worker
```

## Remove the HTTPS route (restores NASDAQ's original Caddyfile byte-for-byte)
```bash
sudo bash /opt/auckland-smart-car-finder/current/deployment/vm/acf_caddy_route.sh rollback
```
The redirect `/acf` → `/acf/` (v3.5.1) is part of `apply`; on an existing route add it with
`acf_caddy_route.sh redirect` (GitHub: deploy workflow action `caddy-redirect`). It restores itself on any failure.

If a later NASDAQ host re-setup rewrites its Caddyfile, the `/acf/` route disappears. NASDAQ is unaffected; the app shows "Cannot reach the server". Re-apply the route with `... acf_caddy_route.sh apply`.

## Uninstall (does not touch NASDAQ)
```bash
sudo systemctl disable --now acf-api acf-worker acf-backup.timer
sudo bash /opt/auckland-smart-car-finder/current/deployment/vm/acf_caddy_route.sh rollback
sudo rm -f /etc/systemd/system/acf* /usr/local/sbin/acf-deploy /usr/local/sbin/acf-admin /etc/sudoers.d/acf-deploy && sudo systemctl daemon-reload
```
Data in `/var/lib/auckland-smart-car-finder` is kept until you decide to delete it.
