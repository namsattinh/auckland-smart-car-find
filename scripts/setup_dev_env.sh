#!/usr/bin/env bash
# Reproducible, idempotent development environment for Auckland Smart Car Finder (Linux, x86-64).
# Installs ONLY project-specific tooling; never touches NASDAQ Scanner or system Python packages.
#   - backend: uv + Python 3.12 venv at ./.venv with hash-pinned requirements
#   - Flutter SDK (pinned, SHA-256 verified) at $ACF_FLUTTER_DIR (default /opt/flutter)
#   - Android SDK command-line tools + platform-tools at $ANDROID_HOME (default /opt/android-sdk)
#   - Gradle: Maven Central mirror init script ONLY if Maven Central is unreachable from this machine
#   - Flutter packages (pub get)
#   - PowerShell 7 (pinned, SHA-256 verified) at /opt/powershell for the Dual AI transfer kit (tools/transfer)
# Usage: bash scripts/setup_dev_env.sh [--no-android]     (safe to run repeatedly; fast when already set up)
set -euo pipefail

FLUTTER_VERSION=3.47.9
FLUTTER_SHA256=25ed8c3c29d51a7353f2a944310b478af8214920639524b19c50a19e6c044c5a
ANDROID_CLT=commandlinetools-linux-16111833_latest.zip
UV_VERSION=0.9.13
PWSH_VERSION=7.4.6
PWSH_SHA256=6f6015203c47806c5cc444c19d8ed019695e610fbd948154264bf9ca8e157561
ROOT=$(cd "$(dirname "$0")/.." && pwd)
FLUTTER_DIR=${ACF_FLUTTER_DIR:-/opt/flutter}
ANDROID_HOME=${ANDROID_HOME:-/opt/android-sdk}
WITH_ANDROID=1
[ "${1:-}" = "--no-android" ] && WITH_ANDROID=0

log() { printf '[acf-setup-dev] %s\n' "$*"; }

# ---- Python backend -------------------------------------------------------------------------
if ! command -v uv >/dev/null 2>&1; then
  log "installing uv $UV_VERSION (user-level)"
  python3 -m pip install --quiet --user "uv==$UV_VERSION" 2>/dev/null || python3 -m pip install --quiet "uv==$UV_VERSION"
  export PATH="$HOME/.local/bin:$PATH"
fi
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  log "creating Python 3.12 venv"
  uv venv -q -p 3.12 "$ROOT/.venv"
fi
log "syncing hash-pinned backend dependencies"
VIRTUAL_ENV="$ROOT/.venv" uv pip sync -q "$ROOT/backend/requirements.txt" "$ROOT/backend/requirements-dev.txt"
VIRTUAL_ENV="$ROOT/.venv" uv pip install -q shellcheck-py==0.11.0.1 2>/dev/null || true

# ---- PowerShell 7 (tools/transfer: Export/Import/Save-Progress) -----------------------------------------
# shellcheck disable=SC2016  # the PowerShell expression is meant literally
if ! command -v pwsh >/dev/null 2>&1 || ! pwsh -NoProfile -Command '$PSVersionTable.PSVersion.ToString()' 2>/dev/null | grep -q "^$PWSH_VERSION$"; then
  log "installing PowerShell $PWSH_VERSION"
  tmp=$(mktemp -d)
  curl -fsSL --retry 4 -o "$tmp/pwsh.tgz" \
    "https://github.com/PowerShell/PowerShell/releases/download/v$PWSH_VERSION/powershell-$PWSH_VERSION-linux-x64.tar.gz"
  echo "$PWSH_SHA256  $tmp/pwsh.tgz" | sha256sum -c - >/dev/null
  mkdir -p /opt/powershell && tar -xzf "$tmp/pwsh.tgz" -C /opt/powershell && chmod +x /opt/powershell/pwsh
  ln -sf /opt/powershell/pwsh /usr/local/bin/pwsh 2>/dev/null || true
  rm -rf "$tmp"
fi

# ---- Flutter SDK ----------------------------------------------------------------------------
if [ ! -x "$FLUTTER_DIR/bin/flutter" ] || ! "$FLUTTER_DIR/bin/flutter" --version 2>/dev/null | grep -q "Flutter $FLUTTER_VERSION "; then
  log "installing Flutter $FLUTTER_VERSION"
  tmp=$(mktemp -d)
  curl -fsSLo "$tmp/flutter.tar.xz" \
    "https://storage.googleapis.com/flutter_infra_release/releases/stable/linux/flutter_linux_${FLUTTER_VERSION}-stable.tar.xz"
  echo "$FLUTTER_SHA256  $tmp/flutter.tar.xz" | sha256sum -c - >/dev/null
  rm -rf "$FLUTTER_DIR" && mkdir -p "$(dirname "$FLUTTER_DIR")"
  tar -xJf "$tmp/flutter.tar.xz" -C "$(dirname "$FLUTTER_DIR")"
  [ "$(dirname "$FLUTTER_DIR")/flutter" = "$FLUTTER_DIR" ] || mv "$(dirname "$FLUTTER_DIR")/flutter" "$FLUTTER_DIR"
  rm -rf "$tmp"
fi
git config --global --add safe.directory "$FLUTTER_DIR" 2>/dev/null || true
export PATH="$FLUTTER_DIR/bin:$PATH"
flutter --disable-analytics >/dev/null 2>&1 || true

# ---- Android SDK ----------------------------------------------------------------------------
if [ "$WITH_ANDROID" = 1 ]; then
  if [ ! -x "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" ]; then
    log "installing Android command-line tools"
    tmp=$(mktemp -d)
    curl -fsSLo "$tmp/clt.zip" "https://dl.google.com/android/repository/$ANDROID_CLT"
    mkdir -p "$ANDROID_HOME/cmdline-tools"
    unzip -q -o "$tmp/clt.zip" -d "$tmp/x"
    rm -rf "$ANDROID_HOME/cmdline-tools/latest" && mv "$tmp/x/cmdline-tools" "$ANDROID_HOME/cmdline-tools/latest"
    rm -rf "$tmp"
  fi
  export ANDROID_HOME
  if [ ! -d "$ANDROID_HOME/platform-tools" ]; then
    log "accepting Android SDK licences and installing platform-tools"
    yes | "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" --licenses >/dev/null 2>&1 || true
    "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" "platform-tools" >/dev/null
  fi
  flutter config --android-sdk "$ANDROID_HOME" >/dev/null 2>&1 || true

  # Gradle: some sandboxes cannot reach Maven Central (Cloudflare blocks the egress IP). Only then route
  # Maven Central through Google's official mirror, via a USER-level init script (never committed to builds).
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 https://repo1.maven.org/maven2/junit/junit/4.13.2/junit-4.13.2.pom || true)
  if [ "$code" != 200 ]; then
    log "Maven Central unreachable here (HTTP $code); enabling Google Maven Central mirror for Gradle"
    mkdir -p "$HOME/.gradle/init.d"
    cp "$ROOT/scripts/gradle/sandbox-maven-mirror.gradle" "$HOME/.gradle/init.d/sandbox-maven-mirror.gradle"
  fi
fi

# ---- Flutter packages -----------------------------------------------------------------------
(cd "$ROOT/android/app" && flutter pub get --enforce-lockfile >/dev/null)

log "done: backend venv $ROOT/.venv, Flutter $(flutter --version 2>/dev/null | head -1 | cut -d' ' -f2), Android SDK ${WITH_ANDROID/1/$ANDROID_HOME}"
