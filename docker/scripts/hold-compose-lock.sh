#!/usr/bin/env bash
# Holds the compose lock across several shells or SSH commands, without root
# (docs/GAMES-ORIGIN-CUTOVER.md):
#   scripts/hold-compose-lock.sh hold|status|release
#
# While it is held, the nightly docker-compose-update waits and nobody else can
# deploy. Give your own commands HOMESERVER_COMPOSE_LOCK_HELD=1, and check
# `status` before each. The lock lets go by itself after 12 hours.
set -euo pipefail

lock=/run/lock/homeserver-compose.lock
dir=${GAMES_ORIGIN_DIR:-$HOME/games-origin}
pid_file=$dir/lock.pid

die() { echo "$*" >&2; exit 1; }

# Whether our process is alive and has the lock file open, not just its number.
held() {
    [ -s "$pid_file" ] && [ "$(readlink "/proc/$(cat "$pid_file")/fd/9" 2>/dev/null)" = "$(readlink -f "$lock")" ]
}

case "${1:-}" in
    hold)
        held && die "Already held by process $(cat "$pid_file")"
        mkdir -p "$dir"
        rm -f "$pid_file"
        # Opened for reading: the file is root's. `exec` keeps the process ID.
        setsid nohup bash -c 'exec 9<"$1"; flock -n -x 9 || exit 1; echo $$ >"$2"; exec sleep 43200' \
            _ "$lock" "$pid_file" </dev/null >/dev/null 2>&1 &
        for _ in 1 2 3 4 5 6 7 8 9 10; do
            held && { echo "locked by process $(cat "$pid_file")"; exit 0; }
            sleep 0.3
        done
        die "NOT locked: a deploy or update has it" ;;
    status)
        held || die "NOT locked"
        echo "locked by process $(cat "$pid_file"), for $(ps -o etime= -p "$(cat "$pid_file")" | tr -d ' ')" ;;
    release)
        held || die "NOT locked"
        kill "$(cat "$pid_file")"
        rm -f "$pid_file"
        echo released ;;
    *) die "Usage: $0 hold|status|release" ;;
esac
