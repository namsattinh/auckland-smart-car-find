#!/usr/bin/env bash
# READ-ONLY inspection of the shared Oracle VM before/after installing Auckland Smart Car Finder.
# Changes nothing. Prints a report (no secrets: env files are never read, only their presence is shown).
# Usage (on the VM): sudo bash acf_inspect.sh [--json]
set -uo pipefail

ACF_PORT_RANGE_START=8741
ACF_PORT_RANGE_END=8760
NSV2_API_PORT=8731

section() { printf '\n== %s ==\n' "$1"; }

section "System"
. /etc/os-release 2>/dev/null && echo "OS: ${PRETTY_NAME:-unknown}"
echo "Kernel: $(uname -r)  Arch: $(uname -m)"
echo "CPUs: $(nproc)  Load: $(cut -d' ' -f1-3 /proc/loadavg)"
echo "Uptime: $(uptime -p 2>/dev/null || true)"

section "Memory (MB)"
free -m
awk '/MemAvailable/ {printf "MemAvailable: %d MB\n", $2/1024}' /proc/meminfo
swapon --show 2>/dev/null || true
if [ -r /proc/pressure/memory ]; then echo "PSI memory: $(head -1 /proc/pressure/memory)"; fi
echo "OOM kills since boot: $(grep -c -i 'killed process' <(journalctl -k -b --no-pager 2>/dev/null) 2>/dev/null || echo n/a)"

section "Disk"
df -h / /var /opt 2>/dev/null | sort -u

section "Listening TCP ports"
ss -ltnp 2>/dev/null | awk 'NR==1 || /LISTEN/' | sed 's/users:.*pid=\([0-9]*\).*/pid=\1/'

section "Free port for ACF API (127.0.0.1)"
for p in $(seq "$ACF_PORT_RANGE_START" "$ACF_PORT_RANGE_END"); do
  if ! ss -ltn "( sport = :$p )" | grep -q LISTEN; then echo "first free: $p"; break; fi
done

section "Services (nsv2 = NASDAQ Scanner V2, acf = this app)"
systemctl list-units --type=service --type=timer --all --no-pager --plain 2>/dev/null \
  | grep -E 'nsv2|acf-|caddy|nginx|apache|scanner' || echo "(none matched)"
systemctl show nsv2.slice -p MemoryMax -p MemoryCurrent 2>/dev/null || true
systemctl show acf.slice -p MemoryMax -p MemoryCurrent 2>/dev/null || true

section "Reverse proxy / HTTPS"
for f in /etc/nsv2-caddy/Caddyfile /etc/caddy/Caddyfile /etc/nginx/sites-enabled/default; do
  [ -f "$f" ] && { echo "--- $f"; cat "$f"; }
done
[ -f /etc/default/nsv2-caddy ] && echo "nsv2-caddy domain file present"

section "Firewall"
if command -v ufw >/dev/null; then ufw status 2>/dev/null | head -20; fi
iptables -S INPUT 2>/dev/null | head -20 || true

section "NASDAQ Scanner health (read-only)"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:${NSV2_API_PORT}/healthz" || true)
echo "nsv2 /healthz -> HTTP ${code:-none}"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:${NSV2_API_PORT}/api/status" || true)
echo "nsv2 /api/status without token -> HTTP ${code:-none} (401 expected)"
systemctl is-active nsv2-api 2>/dev/null | sed 's/^/nsv2-api: /' || true
systemctl list-timers --all --no-pager 2>/dev/null | grep -E 'nsv2' || true

section "Auckland Smart Car Finder (if installed)"
if [ -f /etc/auckland-smart-car-finder/port.env ]; then
  # shellcheck disable=SC1091
  . /etc/auckland-smart-car-finder/port.env
  echo "ACF port: ${ACF_PORT:-?}"
  curl -s --max-time 5 "http://127.0.0.1:${ACF_PORT:-0}/api/v1/health" || echo "acf health: unreachable"
  echo
  systemctl is-active acf-api acf-worker acf-backup.timer 2>/dev/null | paste -sd' ' | sed 's/^/acf units: /'
  [ -f /etc/auckland-smart-car-finder/acf.env ] && echo "acf.env present (contents not shown)"
  du -sh /var/lib/auckland-smart-car-finder 2>/dev/null || true
else
  echo "not installed"
fi
exit 0
