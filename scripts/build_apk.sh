#!/usr/bin/env bash
# Build the Android APK into dist/. Release-signed when ACF_KEYSTORE_PATH (+ passwords) or
# android/app/android/key.properties is present; otherwise debug-signed and named *-debugsigned.apk.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
ver=$(sed -n 's/^version: \([0-9.]*\)+.*/\1/p' "$root/android/app/pubspec.yaml")
cd "$root/android/app"
flutter pub get --enforce-lockfile
flutter test
flutter build apk --release
mkdir -p "$root/dist"
suffix=""
if [ -z "${ACF_KEYSTORE_PATH:-}" ] && [ ! -f android/key.properties ]; then suffix="-debugsigned"; fi
out="$root/dist/auckland-smart-car-finder-v$ver$suffix.apk"
cp build/app/outputs/flutter-apk/app-release.apk "$out"
(cd "$root/dist" && sha256sum "$(basename "$out")" > "$(basename "$out").sha256")
echo "$out"
