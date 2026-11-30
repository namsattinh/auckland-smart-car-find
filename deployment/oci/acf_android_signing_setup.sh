#!/usr/bin/env bash
# One-time Android release signing key for Auckland Smart Car Finder (run by the OWNER in OCI Cloud Shell).
# Creates a NEW key dedicated to this app (never reuses the NASDAQ Scanner key), stores it as GitHub
# repository secrets for the Release workflow, and keeps a private recovery copy in Cloud Shell.
# NEVER delete the key: every future APK update must be signed with it.
set -euo pipefail
REPO=${ACF_REPO:-namsattinh/auckland-smart-car-finder}
D=$HOME/.auckland-smart-car-finder/android-signing
KS=$D/acf-release.jks
ALIAS=acf-release
mkdir -p "$D" && chmod 700 "$D"
command -v keytool >/dev/null || { echo "keytool (Java) not found in Cloud Shell"; exit 1; }
command -v gh >/dev/null || export PATH=$HOME/bin:$PATH

if [ -f "$KS" ]; then
  echo "Key already exists at $KS — reusing it (never generate a second key)."
  # shellcheck disable=SC1091
  . "$D/passwords.env"
else
  STOREPW=$(openssl rand -base64 30 | tr -dc 'A-Za-z0-9' | head -c 32)
  KEYPW=$STOREPW   # PKCS12 keystores use one password
  keytool -genkeypair -v -keystore "$KS" -storetype PKCS12 -alias "$ALIAS" -keyalg RSA -keysize 4096 -validity 10000 \
    -storepass "$STOREPW" -keypass "$KEYPW" -dname "CN=Auckland Smart Car Finder, O=Personal, C=NZ" >/dev/null 2>&1
  umask 077
  printf 'STOREPW=%q\nKEYPW=%q\n' "$STOREPW" "$KEYPW" > "$D/passwords.env"
fi
chmod 600 "$KS" "$D/passwords.env"
base64 -w0 "$KS" | gh secret set ACF_KEYSTORE_B64 -R "$REPO"
printf '%s' "$STOREPW" | gh secret set ACF_KEYSTORE_PASSWORD -R "$REPO"
printf '%s' "$ALIAS" | gh secret set ACF_KEY_ALIAS -R "$REPO"
printf '%s' "$KEYPW" | gh secret set ACF_KEY_PASSWORD -R "$REPO"
echo "Signing secrets stored in $REPO (values not shown). Recovery copy: $D (keep it)."
keytool -list -v -keystore "$KS" -storepass "$STOREPW" 2>/dev/null | grep -E 'SHA256:' | head -1 | sed 's/^/Certificate fingerprint /'
