#!/usr/bin/env bash
# One resumable setup for Auckland Smart Car Finder, run by the OWNER in OCI Cloud Shell.
# Reuses the existing Cloud Shell admin access to the shared VM (~/.nasdaq-scanner-v2/{state.env,admin_rsa,known_hosts})
# READ-ONLY: it never modifies NASDAQ Scanner files, and never prints or copies the admin key.
#
# Steps (each gated):
#   1. read-only VM inspection + NASDAQ health (saved to ~/.auckland-smart-car-finder/inspect-before.txt)
#   2. "DEPLOY ACF": install the independent acf-* services (own users, dirs, port, slice, DB)
#   3. optional: Gmail sender (hidden prompt on the VM; never echoed)
#   4. GitHub secrets for CI deploys (dedicated acfdeploy key; forced command)
#   5. optional "ROUTE ACF": add /acf/ to the existing HTTPS endpoint (auto-rollback on any failure)
#   6. one-time Android enrollment code
#   7. read-only inspection after; NASDAQ health compared
set -euo pipefail

REPO=${ACF_REPO:-namsattinh/auckland-smart-car-find}
ST=$HOME/.auckland-smart-car-finder
NS=$HOME/.nasdaq-scanner-v2
mkdir -p "$ST" && chmod 700 "$ST"
DK=$ST/deploy_key  # dedicated CI deploy key (acfdeploy forced command)

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
ask() { local a; read -r -p "$1 " a; printf '%s' "$a"; }

[ -f "$NS/state.env" ] && [ -f "$NS/admin_rsa" ] || { echo "Cloud Shell admin access (~/.nasdaq-scanner-v2) not found."; exit 1; }
# shellcheck disable=SC1091
VM_IP=$(. "$NS/state.env"; echo "${VM_IP:?}")
SSH=(ssh -i "$NS/admin_rsa" -o IdentitiesOnly=yes -o UserKnownHostsFile="$NS/known_hosts" -o StrictHostKeyChecking=yes "ubuntu@$VM_IP")
SCP=(scp -q -i "$NS/admin_rsa" -o IdentitiesOnly=yes -o UserKnownHostsFile="$NS/known_hosts" -o StrictHostKeyChecking=yes)

command -v gh >/dev/null || export PATH=$HOME/bin:$PATH
gh auth status >/dev/null 2>&1 || gh auth login --web --git-protocol https --scopes repo,workflow
if [ -d "$ST/src/.git" ]; then git -C "$ST/src" pull -q --ff-only; else gh repo clone "$REPO" "$ST/src" -- -q; fi
SRC=$ST/src
VER="v$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SRC/backend/acf/__init__.py")"

say "1/7 Read-only inspection of $VM_IP (nothing is changed)"
"${SCP[@]}" "$SRC/deployment/vm/acf_inspect.sh" "ubuntu@$VM_IP:/tmp/acf_inspect.sh"
"${SSH[@]}" "sudo bash /tmp/acf_inspect.sh; rm -f /tmp/acf_inspect.sh" | tee "$ST/inspect-before.txt"

if "${SSH[@]}" "test -f /etc/auckland-smart-car-finder/port.env"; then
  say "2/7 Already installed — skipping install (use the Deploy workflow for upgrades)"
else
  say "2/7 Install Auckland Smart Car Finder $VER (independent acf-* services, ~100 MB RAM, port auto-selected)"
  [ "$(ask 'Type DEPLOY ACF to continue:')" = "DEPLOY ACF" ] || { echo "Stopped. Nothing was installed."; exit 0; }
  # OCI Cloud Shell runs in FIPS mode (ED25519 is refused): use FIPS-approved ECDSA P-256, RSA 3072 as fallback.
  [ -f "$DK" ] || ssh-keygen -q -t ecdsa -b 256 -N "" -C "acf-deploy-ci" -f "$DK" 2>/dev/null \
    || ssh-keygen -q -t rsa -b 3072 -N "" -C "acf-deploy-ci" -f "$DK"
  (cd "$SRC" && bash scripts/build_release.sh "$VER") > "$ST/release.sha256"
  SHA=$(cut -d' ' -f1 "$ST/release.sha256")
  RD=$("${SSH[@]}" "mktemp -d /tmp/acf-setup.XXXXXX")
  "${SCP[@]}" -r "$SRC/dist/acf-$VER.tar.gz" "$SRC/deployment" "$DK.pub" "ubuntu@$VM_IP:$RD/"
  "${SSH[@]}" "sudo bash $RD/deployment/vm/acf_setup_host.sh $RD/acf-$VER.tar.gz $SHA $RD/deploy_key.pub; rm -rf $RD"
fi

say "3/7 Email sender (Gmail App Password; typed on the VM with hidden input)"
if [ "$(ask 'Configure the Gmail sender now? [y/N]')" = "y" ]; then
  "${SSH[@]}" -t "sudo acf-admin set-email"
fi

say "4/7 GitHub secrets for deploys (repository $REPO)"
gh secret set ACF_DEPLOY_SSH_KEY -R "$REPO" < "$DK"
printf '%s' "$VM_IP" | gh secret set ACF_DEPLOY_HOST -R "$REPO"
grep -v '^#' "$NS/known_hosts" | gh secret set ACF_DEPLOY_KNOWN_HOSTS -R "$REPO"
echo "secrets set (values not shown)"

say "5/7 HTTPS route https://<existing domain>/acf/ (one added block in the shared Caddyfile; auto-rollback)"
if [ "$(ask 'Type ROUTE ACF to apply, or press Enter to skip:')" = "ROUTE ACF" ]; then
  "${SSH[@]}" "sudo bash /opt/auckland-smart-car-finder/current/deployment/vm/acf_caddy_route.sh apply"
fi

say "6/7 Android enrollment code (single use, 15 minutes)"
"${SSH[@]}" "sudo acf-admin enroll"

say "7/7 Read-only inspection after"
"${SCP[@]}" "$SRC/deployment/vm/acf_inspect.sh" "ubuntu@$VM_IP:/tmp/acf_inspect.sh"
"${SSH[@]}" "sudo bash /tmp/acf_inspect.sh; rm -f /tmp/acf_inspect.sh" | tee "$ST/inspect-after.txt"
echo
grep -E 'nsv2 /healthz|nsv2 /api/status|MemAvailable' "$ST/inspect-before.txt" | sed 's/^/before: /'
grep -E 'nsv2 /healthz|nsv2 /api/status|MemAvailable' "$ST/inspect-after.txt" | sed 's/^/after:  /'
say "Done. Reports: $ST/inspect-before.txt and $ST/inspect-after.txt"
