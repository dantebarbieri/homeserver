#!/usr/bin/env bash
# Install (or reinstall) Arnis city worlds into minecraft-cities-server.
# Run from docker/ on the server, after copying the generated worlds over:
#
#   minecraft-cities/install-worlds.sh /srv/docker/data/minecraft-cities/worlds austin seattle
#
# Reinstalling a world replaces it: anything built there since is lost. With no worlds
# named, it only rewrites the /<world> and /<place> shortcuts. Private places (homes)
# go in places.json next to the worlds, never in the repository; see docs/MINECRAFT.md.
# The server restarts once. COMPOSE_PROJECT_NAME and SERVICE override the target, for tests.
set -euo pipefail

SERVICE=${SERVICE:-minecraft-cities-server}
[ $# -ge 1 ] || { sed -n '2,12p' "$0"; exit 2; }
SRC=$(realpath "$1"); shift
for w in "$@"; do
    for f in level.dat arnis_one_world.json; do
        [ -f "$SRC/$w/$f" ] || { echo "$SRC/$w/$f is missing" >&2; exit 1; }
    done
done

rcon() { docker compose exec -T "$SERVICE" rcon-cli -- "$*"; }

wait_healthy() {
    local id status
    for _ in $(seq 120); do
        id=$(docker compose ps -q "$SERVICE")
        status=$(docker inspect -f '{{.State.Health.Status}}' "$id" 2>/dev/null || true)
        [ "$status" = healthy ] && return 0
        sleep 5
    done
    echo "$SERVICE did not become healthy" >&2
    exit 1
}

# The main world (the lobby) must exist before the worlds' maps and datapack go into it.
docker compose up -d "$SERVICE"
wait_healthy

# Let go of worlds being replaced, so Multiverse imports the new copy from scratch.
# A world it doesn't know only gets an error message back.
for w in "$@"; do
    rcon mv remove "$w" --remove-players
done

docker compose stop "$SERVICE"
docker compose run --rm --no-deps -T -v "$SRC:/import:ro" --entrypoint bash "$SERVICE" -s -- "$@" <<'EOF'
set -euo pipefail
python3 /cities/cities.py verify --saves /import
maps=/data/cities/data/minecraft/maps
mkdir -p "$maps"
for w; do
    echo "copying $w"
    rm -rf "/data/$w" "/data/cities/dimensions/minecraft/$w"
    cp -a "/import/$w" "/data/$w"
    # Paper keeps every world's map items in the main world; cities.py gave each world its own ids.
    for f in /import/$w/data/map_*.dat; do
        [ -e "$f" ] || continue
        n=${f##*/map_}
        cp "$f" "$maps/${n%.dat}.dat"
    done
    # The tall-world datapack is global too, and every world must agree on it.
    pack=/import/$w/datapacks/arnis_tall
    if [ -d /data/cities/datapacks/arnis_tall ] && ! diff -rq "$pack" /data/cities/datapacks/arnis_tall >/dev/null; then
        echo "replacing the arnis_tall datapack with $w's"
    fi
    rm -rf /data/cities/datapacks/arnis_tall
    mkdir -p /data/cities/datapacks
    cp -a "$pack" /data/cities/datapacks/arnis_tall
done
python3 /cities/cities.py commands-yml --saves /import --places /import/places.json > /data/commands.yml
python3 /cities/cities.py help-yml --saves /import --places /import/places.json 2>/dev/null > /data/help.yml
python3 /cities/cities.py server-commands --saves /import "$@" > /data/cities-setup.rcon
chown -R 1000:1000 /data/cities /data/commands.yml /data/help.yml /data/cities-setup.rcon "${@/#//data/}"
EOF

docker compose up -d "$SERVICE"
wait_healthy
docker compose exec -T "$SERVICE" cat /data/cities-setup.rcon | while IFS= read -r cmd; do
    echo "> $cmd"
    rcon "$cmd" </dev/null
done
echo "Installed: $*"
