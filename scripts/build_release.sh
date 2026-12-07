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
# web version (owner 2026-12-07): `flutter build web --base-href /acf/` output, served by the API at /acf/
if [ -n "${ACF_WEB_BUILD:-}" ]; then
  [ -f "$ACF_WEB_BUILD/index.html" ] || { echo "ACF_WEB_BUILD has no index.html" >&2; exit 1; }
  cp -r "$ACF_WEB_BUILD" "$stage/rel/web"
  find "$stage/rel/web" -name '*.symbols' -delete   # debug symbols are not needed to run the app
  # the page reloads itself when the server has a newer version (index.html); bake in this build's version
  webver=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$stage/rel/web/version.json")
  sed -i "s/__ACF_BUILD__/$webver/" "$stage/rel/web/index.html"
  grep -q "var built = '$webver'" "$stage/rel/web/index.html"   # fail the build if the version was not baked in
fi
if grep -rIl -- "-----BEGIN [A-Z ]*PRIVATE KEY-----" "$stage/rel" >/dev/null; then echo "private key material found" >&2; exit 1; fi
out="$root/dist/acf-$ver.tar.gz"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime='2026-01-01 00:00Z' -C "$stage/rel" -cf - . | gzip -n -9 > "$out"
(cd "$root/dist" && sha256sum "acf-$ver.tar.gz" > "acf-$ver.tar.gz.sha256")
cat "$root/dist/acf-$ver.tar.gz.sha256"
