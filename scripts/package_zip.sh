#!/usr/bin/env bash
# Reconstructable project package: tracked source + docs (+ APK if present). Excludes secrets, DBs, keys.
# Usage: bash scripts/package_zip.sh v1.0.0 [output_dir]
set -euo pipefail
ver=${1:?version}
root=$(cd "$(dirname "$0")/.." && pwd)
out=${2:-$root/dist}
mkdir -p "$out"
zip="$out/auckland-smart-car-finder-$ver.zip"
rm -f "$zip"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
dir="$stage/auckland-smart-car-finder-$ver"
mkdir -p "$dir"
(cd "$root" && git archive --format=tar HEAD) | tar -xf - -C "$dir"
for f in "$root"/dist/auckland-smart-car-finder-"$ver"*.apk "$root"/dist/auckland-smart-car-finder-"$ver"*.apk.sha256 \
         "$root"/dist/acf-"$ver".tar.gz "$root"/dist/acf-"$ver".tar.gz.sha256; do
  [ -f "$f" ] && { mkdir -p "$dir/dist"; cp "$f" "$dir/dist/"; }
done
if grep -rIl -E -- "-----BEGIN [A-Z ]*PRIVATE KEY-----" "$dir" >/dev/null; then echo "private key found; aborting" >&2; exit 1; fi
find "$dir" \( -name '*.db' -o -name '*.jks' -o -name '*.keystore' -o -name '.env' -o -name key.properties \) -print | grep . && { echo "forbidden file; aborting" >&2; exit 1; }
(cd "$stage" && zip -q -r -X "$zip" "auckland-smart-car-finder-$ver")
(cd "$out" && sha256sum "$(basename "$zip")" > "$(basename "$zip").sha256")
echo "$zip"
