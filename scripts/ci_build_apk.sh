#!/usr/bin/env bash
# CI/release APK build with retries that really retry (owner 2026-12-07: app updates must not fail on network flukes).
# Google Maven / Maven Central sometimes refuse or rate-limit shared CI IPs, and Gradle then CACHES the failed lookup,
# so a plain retry fails again within seconds ("plugin com.android.application:9.1.0 was not found").
# Each retry waits longer and first re-resolves the dependencies with --refresh-dependencies. No build input changes.
# Run from android/app (the Flutter project). Extra arguments go to `flutter build apk`.
set -euo pipefail
mkdir -p ~/.gradle/init.d
cp "$(git rev-parse --show-toplevel)/scripts/gradle/sandbox-maven-mirror.gradle" ~/.gradle/init.d/maven-mirror.gradle
for i in 1 2 3 4 5; do
  if flutter build apk --release "$@"; then exit 0; fi
  [ "$i" = 5 ] && { echo "APK build failed 5 times"; exit 1; }
  wait=$((60 * i)); echo "APK build attempt $i failed; retrying in ${wait}s with fresh dependency resolution"
  sleep "$wait"
  (cd android && ./gradlew --refresh-dependencies -q help) || echo "dependency refresh failed (will retry the build)"
done
