#!/usr/bin/env bash
# Build Distant Horizons LODs for whole city worlds, one world at a time, so players
# get far terrain without visiting first. Run from docker/ on the server:
#
#   setsid nohup minecraft-cities/pregen-lods.sh austin houston > /tmp/cities-pregen.log 2>&1 &
#
# With no worlds named, it does every world in cities.json. Never start two
# `dhs pregen` jobs at once: each holds one of DH Support's scheduler_threads while
# it waits, and when they hold them all no LOD is ever built, for players either.
# A job interrupted by a restart is started again; finished LODs are skipped.
set -euo pipefail

SERVICE=${SERVICE:-minecraft-cities-server}
cd "$(dirname "$0")/.."
worlds=("$@")
[ ${#worlds[@]} -gt 0 ] || mapfile -t worlds < <(docker compose exec -T "$SERVICE" python3 -c \
    'import json; print(*json.load(open("/cities/cities.json"))["worlds"], sep="\n")')

rcon() { docker compose exec -T "$SERVICE" rcon-cli -- "$*" 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g'; }

for w in "${worlds[@]}"; do
    echo "$(date '+%F %T') $w: starting"
    rcon "dhs pregen start $w"
    while sleep 60; do
        status=$(rcon "dhs pregen status $w")
        case $status in
            *"Generation is complete"*) echo "$(date '+%F %T') $w: done"; break ;;
            *"No pre-generator running"*)
                echo "$(date '+%F %T') $w: interrupted, restarting"
                rcon "dhs pregen start $w" ;;
            *Processed*) echo "$(date '+%F %T') $w: $(grep -E 'progress' <<<"$status")" ;;
            *) ;; # server restarting
        esac
    done
done
