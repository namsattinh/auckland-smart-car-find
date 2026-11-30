#!/usr/bin/env bash
# Install (or repair) the CI deploy key for user acfdeploy: one authorized_keys line restricted to the
# acf-deploy forced command. Used by acf_setup_host.sh; can also be run alone (root) to repair an installation.
# Usage (root): bash acf_deploy_key.sh <public_key_file>
# Touches ONLY /home/acfdeploy/.ssh/authorized_keys and the acfdeploy account's password field.
set -euo pipefail
PUB=${1:?public key file}
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
id acfdeploy >/dev/null 2>&1 || { echo "user acfdeploy does not exist (run acf_setup_host.sh first)" >&2; exit 1; }

key=$(tr -d '\r' < "$PUB")
[ "$(printf '%s\n' "$key" | grep -c .)" = 1 ] || { echo "public key file must contain exactly one key" >&2; exit 1; }
[[ "$key" =~ ^(ecdsa-sha2-nistp(256|384|521)|ssh-ed25519|rsa-sha2-(256|512)|ssh-rsa)\ [A-Za-z0-9+/=]+(\ .*)?$ ]] \
  || { echo "not an OpenSSH public key" >&2; exit 1; }

# Literal backslash-quotes are required by sshd inside command="..."; never pass this through printf's format.
# shellcheck disable=SC2016
opts='restrict,command="sudo -n /usr/local/sbin/acf-deploy --ssh \"$SSH_ORIGINAL_COMMAND\""'
install -d -m 0700 -o acfdeploy -g acfdeploy /home/acfdeploy/.ssh
tmp=$(mktemp /home/acfdeploy/.ssh/.authorized_keys.XXXXXX)
printf '%s %s\n' "$opts" "$key" > "$tmp"
chmod 0600 "$tmp" && chown acfdeploy:acfdeploy "$tmp"
mv -f "$tmp" /home/acfdeploy/.ssh/authorized_keys

# A '!'-locked password field can make sshd refuse key logins (UsePAM no); '*' = no password login, not locked.
case "$(getent shadow acfdeploy | cut -d: -f2)" in '!'*) usermod -p '*' acfdeploy ;; esac

grep -qxF "$opts $key" /home/acfdeploy/.ssh/authorized_keys || { echo "authorized_keys verification failed" >&2; exit 1; }
echo "deploy key installed for acfdeploy: $(ssh-keygen -lf "$PUB" | cut -d' ' -f1-2)"
