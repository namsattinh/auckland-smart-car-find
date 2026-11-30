#!/usr/bin/env bash
# Reproducible backend release tarball: dist/acf-<version>.tar.gz + .sha256
# Usage: bash scripts/build_release.sh v1.0.0
set -euo pipefail
ver=${1:?version like v1.0.0}
[[ "$ver" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "bad version" >&2; exit 1; }
root=$(cd "$(dirname "$0")/.." && pwd)
code_ver=$(sed -n 's/^__version__ = "\(.*\)"/v\1/p' "$root/backend/acf/__init__.py")
[ "$code_ver" = "$ver" ] || { echo "version $ver does not match backend/acf/__init__.py ($code_ver)" >&2; exit 1; }
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/rel" "$root/dist"
echo "$ver" > "$stage/rel/VERSION"
(cd "$root" && git ls-files -z backend/acf backend/requirements.txt deployment | xargs -0 -I{} cp --parents {} "$stage/rel/")
find "$stage/rel" -name '__pycache__' -prune -exec rm -rf {} +
if grep -rIl -- "-----BEGIN [A-Z ]*PRIVATE KEY-----" "$stage/rel" >/dev/null; then echo "private key material found" >&2; exit 1; fi
out="$root/dist/acf-$ver.tar.gz"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime='2026-01-01 00:00Z' -C "$stage/rel" -cf - . | gzip -n -9 > "$out"
(cd "$root/dist" && sha256sum "acf-$ver.tar.gz" > "acf-$ver.tar.gz.sha256")
cat "$root/dist/acf-$ver.tar.gz.sha256"
