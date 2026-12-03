#!/bin/sh
# Keeps slskd's Soulseek listen port equal to gluetun-slskd's forwarded port.
# slskd's run-time option overlay is volatile (lost on restart), so the port is
# re-checked every CHECK_INTERVAL seconds and re-applied whenever it differs.
# Also alerts when slskd stays logged out of the Soulseek server: its own
# reconnect only follows a clean disconnect, so a tunnel swapped underneath it
# can leave it stuck in "Disconnecting" until restarted.
set -u

. /usr/local/lib/ntfy-curl.sh
. /usr/local/lib/ntfy-outbox.sh

log() { echo "[$(date -Iseconds)] $*"; }

ntfy() {
  ntfy_outbox_queue "$1" "$2" "${3:-high}" "${4:-warning,computer}" ||
    { log "WARNING: ntfy alert could not be queued"; return 1; }
}

api() {
  curl -sf -m 15 -H "X-API-Key: ${SLSKD_API_KEY}" -H "Content-Type: application/json" "$@"
}

check_login() {
  SERVER="$(api "http://${SLSKD_HOST}/api/v0/server" || true)"
  case "$SERVER" in
    *'"isLoggedIn":true'*)
      [ "$SERVER_DOWN_COUNT" -gt 0 ] && log "slskd logged in to Soulseek again"
      SERVER_DOWN_COUNT=0
      if [ "$SERVER_ALERTED" -eq 1 ] &&
        ntfy "slskd: Soulseek Reconnected" "slskd is logged in to Soulseek again" "low" "white_check_mark"; then
        SERVER_ALERTED=0
      fi
      return 0
      ;;
  esac
  STATE="$(printf '%s' "$SERVER" | grep -o '"state":"[^"]*"' | cut -d'"' -f4)"
  STATE="${STATE:-API unreachable}"
  SERVER_DOWN_COUNT=$((SERVER_DOWN_COUNT + 1))
  [ "$SERVER_DOWN_COUNT" -eq 1 ] && log "slskd not logged in to Soulseek (state: ${STATE})"
  if [ "$SERVER_DOWN_COUNT" -ge "$MAX_SERVER_DOWN" ] && [ "$SERVER_ALERTED" -eq 0 ]; then
    if ntfy "slskd: Not Logged In to Soulseek" \
      "slskd has been logged out of Soulseek for $((SERVER_DOWN_COUNT * CHECK_INTERVAL / 60)) min (state: ${STATE}). Searches and downloads fail until it reconnects; if it stays stuck, run: docker compose restart slskd"; then
      SERVER_ALERTED=1
    fi
  fi
}

# 60 polls * 5s = 5 minutes without a forwarded port before alerting.
PORT_MISSING_COUNT=0
MAX_PORT_MISSING="${MAX_PORT_MISSING:-60}"
PORT_ALERTED=0
FAIL_ALERTED=0
# Checks (one per CHECK_INTERVAL) without a Soulseek login before alerting.
SERVER_DOWN_COUNT=0
MAX_SERVER_DOWN="${MAX_SERVER_DOWN:-15}"
SERVER_ALERTED=0

log "[slskd-port-sync] starting (host=${SLSKD_HOST}, port_file=${PORT_FILE})"
ntfy_outbox_start || { log "ERROR: ntfy outbox unavailable"; exit 1; }

while :; do
  PORT="$(cat "$PORT_FILE" 2>/dev/null || true)"
  if [ -z "$PORT" ]; then
    PORT_MISSING_COUNT=$((PORT_MISSING_COUNT + 1))
    if [ "$PORT_MISSING_COUNT" -ge "$MAX_PORT_MISSING" ] && [ "$PORT_ALERTED" -eq 0 ]; then
      if ntfy "slskd Port Sync: No Forwarded Port" \
        "gluetun-slskd has supplied no forwarded port for $((PORT_MISSING_COUNT * 5))s -- check gluetun-slskd logs."; then
        PORT_ALERTED=1
      fi
    fi
    sleep 5
    continue
  fi
  if [ "$PORT_ALERTED" -eq 1 ]; then
    if ntfy "slskd Port Sync: Port Restored" "gluetun-slskd is forwarding port ${PORT} again" "low" "white_check_mark"; then
      PORT_ALERTED=0
    fi
  fi
  PORT_MISSING_COUNT=0

  CURRENT="$(api "http://${SLSKD_HOST}/api/v0/options" | grep -o '"listenPort":[0-9]*' | head -n1 | cut -d: -f2)"
  if [ -z "$CURRENT" ]; then
    log "slskd API not ready; retrying"
  elif [ "$CURRENT" = "$PORT" ]; then
    FAIL_ALERTED=0
  elif api -X PATCH -d "{\"soulseek\":{\"listenPort\":${PORT}}}" "http://${SLSKD_HOST}/api/v0/options" >/dev/null; then
    log "slskd listen port ${CURRENT} -> ${PORT}"
    FAIL_ALERTED=0
  else
    log "ERROR: failed to set slskd listen port to ${PORT}"
    if [ "$FAIL_ALERTED" -eq 0 ]; then
      if ntfy "slskd Port Sync: Update Failed" "Could not set slskd listen port to ${PORT}"; then
        FAIL_ALERTED=1
      fi
    fi
  fi
  check_login
  sleep "${CHECK_INTERVAL}"
done
