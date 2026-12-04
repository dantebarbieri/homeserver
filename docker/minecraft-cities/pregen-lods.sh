#!/usr/bin/env bash
# Build Distant Horizons LODs ahead of players, so they get far terrain without
# visiting first. Run from docker/ on the server, detached:
#
#   setsid nohup minecraft-cities/pregen-lods.sh --spots > /tmp/cities-pregen.log 2>&1 &
#
#   pregen-lods.sh --spots [radius...]  around every world spawn and /<place> shortcut,
#                                       one pass per radius in chunks (default 64 128)
#   pregen-lods.sh [world...]           whole worlds (days for the big ones); with no
#                                       worlds named, every world in cities.json
#
# Never start two `dhs pregen` jobs at once: each holds one of DH Support's
# scheduler_threads while it waits, and when they hold them all no LOD is ever built,
# for players either. A job interrupted by a restart is started again; finished LODs
# are skipped, so a later, wider pass only builds the new ring.
set -euo pipefail

SERVICE=${SERVICE:-minecraft-cities-server}
cd "$(dirname "$0")/.."

rcon() { docker compose exec -T "$SERVICE" rcon-cli -- "$*" 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g'; }
log() { echo "$(date '+%F %T') $*"; }

# pregen <label> <world> [x z radius]
pregen() {
    local label=$1 w=$2; shift 2
    log "$label: starting"
    rcon "dhs pregen start $w $*" >/dev/null
    while sleep 30; do
        status=$(rcon "dhs pregen status $w")
        case $status in
            *"Generation is complete"*) log "$label: done"; break ;;
            *"No pre-generator running"*)
                log "$label: interrupted, restarting"
                rcon "dhs pregen start $w $*" >/dev/null ;;
            *Processed*) log "$label: $(grep -E 'progress' <<<"$status")" ;;
            *) ;; # server restarting
        esac
    done
}

worlds() {
    docker compose exec -T "$SERVICE" python3 -c \
        'import json; print(*json.load(open("/cities/cities.json"))["worlds"], sep="\n")'
}

# "<name> <world> <x> <z>": each world's spawn, then each place shortcut.
spots() {
    local w spawn
    for w in $(worlds); do
        spawn=$(rcon "mv info $w" | grep -m1 'Spawn Location' | tr -d ,) || continue
        awk -v w="$w" '{ for (i = 1; i <= NF; i++) { if ($i == "X:") x = $(i+1); if ($i == "Z:") z = $(i+1) } }
            END { if (x != "") printf "%s %s %d %d\n", w, w, x, z }' <<<"$spawn"
    done
    # commands.yml: "  <name>:" then "  - mvtp e:<world>:<x>,<y>,<z>:..."
    docker compose exec -T "$SERVICE" cat /data/commands.yml | awk '
        /^  [a-z0-9]+:$/ { name = $1; sub(":", "", name) }
        /mvtp e:/ { split($3, p, ":"); split(p[3], c, ","); printf "%s %s %d %d\n", name, p[2], c[1], c[3] }'
}

if [ "${1:-}" = --spots ]; then
    shift
    radii=("$@"); [ ${#radii[@]} -gt 0 ] || radii=(64 128)
    mapfile -t list < <(spots)
    for r in "${radii[@]}"; do
        for s in "${list[@]}"; do
            read -r name w x z <<<"$s"
            pregen "$name ($w, ${r} chunks)" "$w" "$x" "$z" "$r"
        done
    done
    exit
fi

list=("$@")
[ ${#list[@]} -gt 0 ] || mapfile -t list < <(worlds)
for w in "${list[@]}"; do pregen "$w" "$w"; done
