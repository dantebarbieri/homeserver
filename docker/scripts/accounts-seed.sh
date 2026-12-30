#!/usr/bin/env bash
# accounts-seed.sh: sync each game's bot manifest and import its calibration
# pool into the shared accounts service (docs/ACCOUNTS.md). Files come from the
# commits pinned in games.lock.env. Idempotent; re-run after a game changes them.
#
#   scripts/accounts-seed.sh [game...]      default: pandemic stratego sorry skyjo fivecrowns flip7 rage
set -euo pipefail

cd "$(dirname "$0")/.."
# shellcheck source=/dev/null
. ./games.lock.env

games=("$@")
[ "${#games[@]}" -eq 0 ] && games=(pandemic stratego sorry skyjo fivecrowns flip7 rage)

raw() { curl -fsSL "https://raw.githubusercontent.com/dantebarbieri/$1/$2/$3"; }
# accounts runs read-only with a tmpfs /tmp, so files are streamed in by exec.
admin_with_file() { # admin_with_file NAME accounts-admin-args... < file
    local name=$1
    shift
    docker exec -i accounts sh -c 'f=/tmp/$1; shift; cat >"$f"; accounts-admin "$@" "$f"; rc=$?; rm -f "$f"; exit $rc' \
        sh "$name" "$@"
}

status=0
for game in "${games[@]}"; do
    case "$game" in
        pandemic) repo=pandemic-game ref=$PANDEMIC_REF cal=calibration/pandemic-coop.json ;;
        stratego) repo=field-tactics-game ref=$STRATEGO_REF cal="calibration/stratego-1v1.json calibration/fieldtactics-1v1.json" ;;
        sorry) repo=sorry-game ref=$SORRY_REF cal=calibration.json ;;
        fivecrowns) repo=five-crowns-game ref=$FIVECROWNS_REF cal="calibration/standard.json calibration/aunt_janet.json" ;;
        flip7) repo=flip7-game ref=$FLIP7_REF cal=calibration.json ;;
        rage) repo=rage-game ref=$RAGE_REF cal=calibration/standard.json ;;
        skyjo) repo=skyjo ref=$SKYJO_REF cal=skyjo ;;
        *) echo "unknown game: $game" >&2; exit 64 ;;
    esac
    echo "== $game ($ref)"
    raw "$repo" "$ref" bots.json | admin_with_file "$game-bots.json" bots sync --manifest || status=1
    case "$cal" in
        "") echo "$game: no calibration pool yet" ;;
        skyjo)
            # The checked-in pool names the build it was simulated on; the live
            # image restamps it (after re-verifying) to the deployed commit.
            if docker exec skyjo_server skyjo-calibrate restamp --engine-build "$SKYJO_REF" \
                --file /usr/share/skyjo/calibration/skyjo-ffa.json --out /tmp/skyjo-ffa.json >/dev/null; then
                docker exec skyjo_server cat /tmp/skyjo-ffa.json |
                    admin_with_file skyjo-ffa.json calibration import || status=1
                docker exec skyjo_server rm -f /tmp/skyjo-ffa.json || true
            else
                echo "skyjo: restamp failed" >&2
                status=1
            fi ;;
        *)
            for f in $cal; do
                raw "$repo" "$ref" "$f" | admin_with_file "$game-${f##*/}" calibration import || status=1
            done ;;
    esac
done
exit "$status"
