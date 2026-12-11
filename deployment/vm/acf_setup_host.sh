#!/usr/bin/env bash
# Idempotent host setup for Auckland Smart Car Finder on the shared Oracle VM.
# Touches ONLY the acf namespace: users acf/acfdeploy, /opt|/var/lib|/etc/auckland-smart-car-finder,
# units acf-*, /usr/local/sbin/acf-{deploy,admin}, /etc/sudoers.d/acf-deploy.
# Never reads or modifies NASDAQ Scanner (nsv2*) files, units, ports or users.
# Usage (root): bash acf_setup_host.sh <release.tar.gz> <sha256> [deploy_pubkey_file]
set -euo pipefail

TARBALL=${1:?release tarball}
SHA=${2:?sha256}
PUBKEY=${3:-}
APP=auckland-smart-car-finder
OPT=/opt/$APP
VAR=/var/lib/$APP
ETC=/etc/$APP
UV_VER=0.9.13
here=$(cd "$(dirname "$0")" && pwd)

log() { printf '[acf-setup] %s\n' "$*"; }
die() { printf '[acf-setup] ERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run as root"
command -v systemctl >/dev/null || die "systemd required"

# ---- preflight (read-only) -----------------------------------------------------------------
avail_mb=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
disk_mb=$(df -Pm / | awk 'NR==2 {print $4}')
log "MemAvailable ${avail_mb} MB, free disk ${disk_mb} MB"
[ "$avail_mb" -ge 200 ] || die "less than 200 MB RAM available; refusing to add load next to NASDAQ Scanner"
[ "$disk_mb" -ge 1500 ] || die "less than 1.5 GB disk free"
echo "$SHA  $TARBALL" | sha256sum -c - >/dev/null || die "release checksum mismatch"
for p in "$OPT" "$VAR" "$ETC"; do
  if [ -e "$p" ] && [ ! -e "$p/.acf-owned" ] && [ "$p" != "$ETC" ]; then die "$p exists but was not created by this installer"; fi
done

# ---- users & directories -------------------------------------------------------------------
id acf >/dev/null 2>&1 || useradd --system --home "$VAR" --shell /usr/sbin/nologin acf
id acfdeploy >/dev/null 2>&1 || useradd --create-home --shell /bin/bash acfdeploy
install -d -m 0755 -o root -g root "$OPT" "$OPT/releases" "$OPT/bin"
touch "$OPT/.acf-owned"
install -d -m 0750 -o acf -g acf "$VAR" "$VAR/backups"
touch "$VAR/.acf-owned" && chown acf:acf "$VAR/.acf-owned"
install -d -m 0750 -o root -g acf "$ETC"

# ---- uv + Python 3.12 (private copy; independent from NASDAQ's toolchain) --------------------
if [ ! -x "$OPT/bin/uv" ] || ! "$OPT/bin/uv" --version | grep -q "$UV_VER"; then
  arch=$(uname -m)
  tmp=$(mktemp -d)
  curl -fsSL --retry 4 --retry-all-errors --retry-delay 5 -o "$tmp/uv.tgz" "https://github.com/astral-sh/uv/releases/download/$UV_VER/uv-$arch-unknown-linux-gnu.tar.gz"
  curl -fsSL --retry 4 --retry-all-errors --retry-delay 5 -o "$tmp/uv.tgz.sha256" "https://github.com/astral-sh/uv/releases/download/$UV_VER/uv-$arch-unknown-linux-gnu.tar.gz.sha256"
  (cd "$tmp" && sed "s#\\S*uv-$arch-unknown-linux-gnu.tar.gz#uv.tgz#" uv.tgz.sha256 | sha256sum -c -) >/dev/null || die "uv checksum mismatch"
  tar -xzf "$tmp/uv.tgz" -C "$tmp"
  install -m 0755 "$tmp/uv-$arch-unknown-linux-gnu/uv" "$OPT/bin/uv"
  rm -rf "$tmp"
fi
export UV_PYTHON_INSTALL_DIR=$OPT/python UV_CACHE_DIR=$OPT/.uv-cache
"$OPT/bin/uv" python install 3.12 >/dev/null

# ---- port selection (never reuse an occupied port) ---------------------------------------------
if [ -f "$ETC/port.env" ]; then
  # shellcheck disable=SC1091
  . "$ETC/port.env"
else
  ACF_PORT=""
  for p in $(seq 8741 8760); do
    if ! ss -ltn "( sport = :$p )" | grep -q LISTEN; then ACF_PORT=$p; break; fi
  done
  [ -n "$ACF_PORT" ] || die "no free port in 8741-8760"
  echo "ACF_PORT=$ACF_PORT" > "$ETC/port.env"
fi
chmod 0640 "$ETC/port.env" && chown root:acf "$ETC/port.env"
log "API port 127.0.0.1:$ACF_PORT"

# ---- config (secrets are added separately by the owner's hidden prompt) ------------------------
if [ ! -f "$ETC/acf.env" ]; then
  cat > "$ETC/acf.env" <<EOF
ACF_DB_PATH=$VAR/acf.db
ACF_BACKUP_DIR=$VAR/backups
ACF_PROVIDERS=twocheapcars,hyundainz,andrewsimms,southernautos,easyauto123,ajmotors,infinitycars,pearcebrothers,nzcheapcars,bestdeal0800,autozone,thegarage,carsconnect,alexandermotors,luxxio,gvi,industrymotors,shoreprestige,planetcars,sharpcars,acmecars,djauto,trustmotors,mrmotors,lincolnroadcars,acev,aucklandpetrolheads,auracars,auto4u,autocentral,autocorner,autoglobe,autolegend,autosave,autostation,carplanet,carpoint,championmotors,cmknz,countiescommercial,croydons,devcars,dreamlinemotors,driveandsavecars,dtrmotors,frontlinecars,fusioncars,futuremotors,highbeamcars,ichinenautos,justqualitycars,mhm,merlionmotors,millcars,number1motors,oceaniccars,oracleautos,paragonmotors,philgoodmotors,precisionautos,sitharicars,supercheaprides,carwarehouse,takapunamotorgroup,uniquecarsltd,vdomotors,visionautos,wilkinsontrading,motorcom,motortraders,kaitiakicars,southaucklandmotors,andrewsimmsnissan,tristramauckland,aucklandminigarage,manukauautos,rogergillmotors,forthingauckland,fasstauto,janjapan,grandemotors,brocars,a2zcars,wheelsonline,gmcars,bestcars4u,motormates,esteemcars,13autos,utedirect,osakacarz,gcmotors,automaxcars,nzautohub,silverfernautos,motorbrothers
EOF
fi
chmod 0640 "$ETC/acf.env" && chown root:acf "$ETC/acf.env"

# ---- deploy tooling ----------------------------------------------------------------------------
install -m 0755 "$here/acf-deploy" /usr/local/sbin/acf-deploy
install -m 0755 "$here/acf-admin" /usr/local/sbin/acf-admin
echo "acfdeploy ALL=(root) NOPASSWD: /usr/local/sbin/acf-deploy --ssh *" > /etc/sudoers.d/acf-deploy
chmod 0440 /etc/sudoers.d/acf-deploy
visudo -cf /etc/sudoers.d/acf-deploy >/dev/null || { rm -f /etc/sudoers.d/acf-deploy; die "sudoers validation failed"; }
if [ -n "$PUBKEY" ]; then
  bash "$here/acf_deploy_key.sh" "$PUBKEY"
fi

# ---- systemd units -----------------------------------------------------------------------------
for u in acf.slice acf-api.service acf-worker.service acf-backup.service acf-backup.timer; do
  install -m 0644 "$here/../systemd/$u" "/etc/systemd/system/$u"
done
systemctl daemon-reload

# ---- install the release (same code path as later deploys) ------------------------------------
/usr/local/sbin/acf-deploy install-local "$TARBALL" "$SHA"

systemctl enable --now acf-api.service acf-worker.service acf-backup.timer >/dev/null
sleep 3
curl -fsS --max-time 10 "http://127.0.0.1:$ACF_PORT/api/v1/health" >/dev/null || die "ACF API health check failed"
log "Auckland Smart Car Finder is running on 127.0.0.1:$ACF_PORT"
