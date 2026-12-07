#!/usr/bin/env bash
# OPTIONAL, OWNER-APPROVED shared-infrastructure change: publish the ACF API over the EXISTING HTTPS
# endpoint of the VM at https://<nsv2 domain>/acf/ by adding ONE handle_path block to NASDAQ Scanner's
# Caddyfile. Everything else in that file is left byte-for-byte unchanged.
# Safety: backup -> edit copy -> `caddy validate` -> NASDAQ health before -> restart nsv2-caddy ->
#         NASDAQ + ACF health after -> automatic restore of the backup if anything fails.
# Usage (root): bash acf_caddy_route.sh apply|redirect|rollback|status
#   redirect (owner 2026-12-07): add "redir /acf /acf/ 308" inside the ACF block so the address works without the
#   trailing slash; same safety (backup, validate, NASDAQ health before/after, automatic restore).
set -euo pipefail
CF=/etc/nsv2-caddy/Caddyfile
BK=/etc/auckland-smart-car-finder/Caddyfile.nsv2.before-acf
MARK_BEGIN="# >>> auckland-smart-car-finder (added by acf_caddy_route.sh; remove with 'rollback')"
MARK_END="# <<< auckland-smart-car-finder"
# shellcheck disable=SC1091
. /etc/auckland-smart-car-finder/port.env
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
[ -f "$CF" ] || { echo "$CF not found; nothing changed" >&2; exit 1; }
domain=$(sed -n 's/^SCANNER_DOMAIN=//p' /etc/default/nsv2-caddy 2>/dev/null || true)

nsv2_ok() { [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 "https://$domain/healthz" || true)" = 200 ]; }
acf_ok() { curl -fsS --max-time 8 "https://$domain/acf/api/v1/health" >/dev/null; }
redir_ok() { # bare /acf answers with a permanent redirect to /acf/
  local out; out=$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 8 "https://$domain/acf" || true)
  [ "$out" = "308 https://$domain/acf/" ]; }
REDIR_LINE="redir /acf /acf/ 308"

restore() {
  echo "restoring original Caddyfile"
  install -m 0644 "$BK" "$CF"
  systemctl restart nsv2-caddy.service
}

case "${1:-}" in
  status)
    grep -q "$MARK_BEGIN" "$CF" && echo "route present" || echo "route absent"
    nsv2_ok && echo "NASDAQ https health: ok" || echo "NASDAQ https health: FAIL"
    acf_ok && echo "ACF https health: ok" || echo "ACF https health: not reachable"
    grep -qF "$REDIR_LINE" "$CF" && echo "redirect /acf -> /acf/: present" || echo "redirect /acf -> /acf/: absent"
    ;;
  redirect)
    grep -q "$MARK_BEGIN" "$CF" || { echo "ACF route absent; run 'apply' instead; nothing changed" >&2; exit 1; }
    if grep -qF "$REDIR_LINE" "$CF"; then echo "redirect already present"; redir_ok && echo "redirect works"; exit 0; fi
    nsv2_ok || { echo "NASDAQ Scanner is not healthy right now; refusing to change shared config" >&2; exit 1; }
    BK2=/etc/auckland-smart-car-finder/Caddyfile.nsv2.before-acf-redirect
    cp -p "$CF" "$BK2"
    tmp=$(mktemp)
    awk -v b="$MARK_BEGIN" -v r="$REDIR_LINE" '
      { print }
      index($0, b) && !done { match($0, /^[ \t]*/); print substr($0, 1, RLENGTH) r; done = 1 }' "$CF" > "$tmp"
    grep -qF "$REDIR_LINE" "$tmp" || { rm -f "$tmp"; echo "could not place the redirect; nothing changed" >&2; exit 1; }
    SCANNER_DOMAIN=$domain /usr/local/bin/caddy validate --adapter caddyfile --config "$tmp" >/dev/null 2>&1 \
      || { rm -f "$tmp"; echo "caddy validate failed; nothing changed" >&2; exit 1; }
    install -m 0644 "$tmp" "$CF" && rm -f "$tmp"
    systemctl restart nsv2-caddy.service
    sleep 3
    back() { echo "restoring the Caddyfile from before the redirect"; install -m 0644 "$BK2" "$CF"; systemctl restart nsv2-caddy.service; }
    if ! nsv2_ok; then back; echo "NASDAQ health failed after change -> restored" >&2; exit 1; fi
    if ! acf_ok; then back; echo "ACF not reachable via HTTPS -> restored" >&2; exit 1; fi
    if ! redir_ok; then back; echo "redirect did not answer as expected -> restored" >&2; exit 1; fi
    echo "redirect active: https://$domain/acf -> /acf/  (NASDAQ health ok, ACF health ok)"
    ;;
  apply)
    if grep -q "$MARK_BEGIN" "$CF"; then echo "route already present"; exit 0; fi
    nsv2_ok || { echo "NASDAQ Scanner is not healthy right now; refusing to change shared config" >&2; exit 1; }
    cp -p "$CF" "$BK"
    tmp=$(mktemp)
    awk -v b="$MARK_BEGIN" -v e="$MARK_END" -v port="$ACF_PORT" '
      /reverse_proxy 127\.0\.0\.1:8731/ && !done {
        match($0, /^[ \t]*/); ind = substr($0, 1, RLENGTH)
        print ind b
        print ind "redir /acf /acf/ 308"
        print ind "handle_path /acf/* {"
        print ind "\treverse_proxy 127.0.0.1:" port
        print ind "}"
        print ind e
        done = 1
      }
      { print }' "$CF" > "$tmp"
    grep -q "$MARK_BEGIN" "$tmp" || { rm -f "$tmp"; echo "could not find NASDAQ reverse_proxy line; nothing changed" >&2; exit 1; }
    SCANNER_DOMAIN=$domain /usr/local/bin/caddy validate --adapter caddyfile --config "$tmp" >/dev/null 2>&1 \
      || { rm -f "$tmp"; echo "caddy validate failed; nothing changed" >&2; exit 1; }
    install -m 0644 "$tmp" "$CF" && rm -f "$tmp"
    systemctl restart nsv2-caddy.service
    sleep 3
    if ! nsv2_ok; then restore; echo "NASDAQ health failed after change -> restored" >&2; exit 1; fi
    if ! acf_ok; then restore; echo "ACF not reachable via HTTPS -> restored" >&2; exit 1; fi
    echo "route active: https://$domain/acf/  (NASDAQ health ok)"
    ;;
  rollback)
    [ -f "$BK" ] || { echo "no backup found" >&2; exit 1; }
    restore
    nsv2_ok && echo "NASDAQ https health: ok"
    ;;
  *) echo "usage: $0 apply|redirect|rollback|status"; exit 2 ;;
esac
