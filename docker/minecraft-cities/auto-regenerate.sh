#!/usr/bin/env bash
# Regenerate every Cities world with the newest Arnis after the server moves to a new
# Minecraft version, then install them while nobody is online. The
# minecraft-cities-regenerate timer runs it daily (nixos/modules/minecraft-cities.nix);
# to run it now:
#
#   sudo systemctl start --no-block minecraft-cities-regenerate
#   journalctl -fu minecraft-cities-regenerate
#
# The worlds record what they were generated for in worlds/generated.json; a missing
# record adopts the current worlds. Generation (hours) goes into worlds-next/ and
# resumes where it stopped, so a reboot or a busy server only delays it. Installing
# replaces the worlds: anything built in them since is lost (see docs/MINECRAFT.md).
set -euo pipefail

cd "$(dirname "$0")/.."
SERVICE=${SERVICE:-minecraft-cities-server}
DATA=${DATA:-$(sed -n 's/^DATA=//p' .env | tail -n1 | tr -d "\"'")}
WORLDS=$DATA/minecraft-cities/worlds
STAGING=$DATA/minecraft-cities/worlds-next
OWNER=${OWNER:-1000:1000}
CPUS=${CPUS:-16}
LOCK=${COMPOSE_LOCK_FILE:-/run/lock/homeserver-compose.lock}

log() { echo "[cities-regenerate] $*"; }

if [ -z "$(docker compose ps -q --status running "$SERVICE")" ]; then
    log "$SERVICE isn't running; nothing to do"
    exit 0
fi
running=$(docker compose exec -T "$SERVICE" cat /opt/cities/release.json | jq -r .minecraft)
[ -n "$running" ] && [ "$running" != null ] || { log "can't read the server's Minecraft version" >&2; exit 1; }
release=$(curl -fsSL https://api.github.com/repos/louis-e/arnis/releases/latest)
arnis=$(jq -r .tag_name <<<"$release")
digest=$(jq -r '.assets[] | select(.name == "arnis-linux.tar.gz") | .digest // empty' <<<"$release")
[[ $digest == sha256:* ]] || { log "Arnis $arnis has no arnis-linux.tar.gz digest" >&2; exit 1; }

if [ ! -f "$WORLDS/generated.json" ]; then
    jq -n --arg m "$running" --arg a "$arnis" '{minecraft: $m, arnis: $a}' > "$WORLDS/generated.json"
    log "adopted the current worlds as Minecraft $running, Arnis $arnis"
    exit 0
fi
generated=$(jq -r .minecraft "$WORLDS/generated.json")
if [ "$generated" = "$running" ]; then
    log "worlds are current (Minecraft $running)"
    exit 0
fi

target=$(jq -nc --arg m "$running" --arg a "$arnis" '{minecraft: $m, arnis: $a}')
if [ "$(cat "$STAGING/target.json" 2>/dev/null)" != "$target" ]; then
    log "starting over in $STAGING for $target"
    rm -rf "$STAGING"
    # The new worlds sit beside the current ones until they are installed.
    need=$(( $(du -s -BG "$WORLDS" | cut -f1 | tr -dc 0-9) + 20 ))
    free=$(df --output=avail -BG "$WORLDS" | tail -n1 | tr -dc 0-9)
    [ "$free" -ge "$need" ] || { log "needs ${need}G free beside $WORLDS, has ${free}G" >&2; exit 1; }
    mkdir -p "$STAGING"
    echo "$target" > "$STAGING/target.json"
fi
chown "$OWNER" "$STAGING"
mapfile -t worlds < <(jq -r '.worlds | keys_unsorted[]' minecraft-cities/cities.json)

log "generating ${worlds[*]} for Minecraft $running with Arnis $arnis"
docker build -q -t cities-arnis:local --build-arg "ARNIS_VERSION=$arnis" \
    --build-arg "ARNIS_SHA256=${digest#sha256:}" dockerfiles/cities-arnis
# A run left behind by a killed client would write into the same staging folder.
docker rm -f cities-arnis >/dev/null 2>&1 || true
arnis_run() {
    docker run --rm --name cities-arnis --user "$OWNER" -e HOME=/tmp --cpus "$CPUS" \
        -v "$STAGING:/saves" -v "$PWD/minecraft-cities:/cities:ro" cities-arnis:local "$@"
}
arnis_run python3 /cities/cities.py generate --arnis arnis --saves /saves "${worlds[@]}"
arnis_run python3 /cities/cities.py verify --saves /saves
[ ! -f "$WORLDS/places.json" ] || cp -p "$WORLDS/places.json" "$STAGING/places.json"

players=$(docker compose exec -T "$SERVICE" rcon-cli list | sed -n 's/.*There are \([0-9]*\) of.*/\1/p')
[ -n "$players" ] || { log "can't read the player count" >&2; exit 1; }
if [ "$players" != 0 ]; then
    log "generated; $players player(s) online, so installing on the next run"
    exit 0
fi

exec 9>"$LOCK"
flock 9
if [ -e /run/safe-reboot/pending ]; then
    log "a reboot is pending; installing on the next run"
    exit 0
fi
log "installing"
minecraft-cities/install-worlds.sh "$STAGING" "${worlds[@]}"
for w in "${worlds[@]}"; do
    rm -rf "${WORLDS:?}/$w"
    mv "$STAGING/$w" "$WORLDS/$w"
done
echo "$target" > "$WORLDS/generated.json"
rm -rf "$STAGING"
flock -u 9
log "installed Minecraft $running worlds from Arnis $arnis"

# Far terrain for the spawns and places, in the background.
if command -v systemctl >/dev/null && systemctl cat minecraft-cities-pregen.service >/dev/null 2>&1; then
    systemctl start --no-block minecraft-cities-pregen.service
fi
