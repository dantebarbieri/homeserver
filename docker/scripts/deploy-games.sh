#!/usr/bin/env bash
# deploy-games.sh: gated builds and promotions for the web games
# (Pandemic, Stratego, Sorry, Skyjo, Five Crowns, Flip 7, Rage). docs/GAMES-DEPLOY.md.
#
#   scripts/deploy-games.sh [--nightly|--build-only] [game...]
#                                    games: pandemic stratego sorry skyjo fivecrowns flip7 rage
#
# For each game it builds the commit pinned in games.lock.env as :candidate
# images. If they differ from :live it runs the design §13.1 sequence:
#   accounts `games accepting-new off` -> `game-admin drain on` -> candidate
#   check-compat/export-replays (+ Pandemic's frontend replay check) ->
#   quiesce -> check-compat again -> :live becomes :prev, :candidate becomes
#   :live (backend and frontend together) -> recreate both -> health gate,
#   rolling back to :prev on failure -> `accepting-new on`.
# Compose never builds or pulls these images (pull_policy: never).
#
# Holds /run/lock/homeserver-compose.lock unless HOMESERVER_COMPOSE_LOCK_HELD=1
# (the nightly docker-compose-update unit already holds it). Exits 1 if any
# game failed; with --nightly the remaining games still run. --build-only builds
# the :candidate images and changes nothing that is running.
set -euo pipefail

cd "$(dirname "$0")/.."
# shellcheck source=/dev/null
. ./games.lock.env

HEALTH_TIMEOUT=${HEALTH_TIMEOUT:-180}
ALL_GAMES=(pandemic stratego sorry skyjo fivecrowns flip7 rage)

nightly=no
build_only=no
games=()
for arg in "$@"; do
    case "$arg" in
        --nightly) nightly=yes ;;
        --build-only) build_only=yes ;;
        -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
        pandemic|stratego|sorry|skyjo|fivecrowns|flip7|rage) games+=("$arg") ;;
        *) echo "unknown argument: $arg" >&2; exit 64 ;;
    esac
done
[ "${#games[@]}" -eq 0 ] && games=("${ALL_GAMES[@]}")

if [ "${HOMESERVER_COMPOSE_LOCK_HELD:-0}" != 1 ]; then
    exec 9</run/lock/homeserver-compose.lock
    flock -x -w 600 9
fi

PROJECT=$(docker compose config 2>/dev/null | sed -n 's/^name: //p' | head -n1)
PROJECT=${PROJECT:-compose}

log() { printf '[%s] %s\n' "$(date +%T)" "$*"; }
warn() { printf '[%s] WARNING: %s\n' "$(date +%T)" "$*" >&2; }

image_id() { docker image inspect --format '{{.Id}}' "$1" 2>/dev/null || true; }
running() { [ "$(docker inspect --format '{{.State.Running}}' "$1" 2>/dev/null)" = true ]; }

# --- per-game settings -------------------------------------------------------
setup_game() {
    GAME=$1
    REPLAY_IMG=""
    case "$GAME" in
        pandemic)
            REPO=pandemic-game REF=$PANDEMIC_REF
            BACK_SVC=pandemic_server FRONT_SVC=pandemic
            BACK_IMG=pandemic-server FRONT_IMG=pandemic-frontend
            VOLUME=pandemic-state STATE=/data VOLUME_UID=65534
            QUIESCE=(quiesce 120) STATE_ARGS=(--state-dir /data)
            REPLAY_IMG=pandemic-replay-check ;;
        stratego)
            REPO=field-tactics-game REF=$STRATEGO_REF
            BACK_SVC=stratego_server FRONT_SVC=stratego
            BACK_IMG=field-tactics-server FRONT_IMG=field-tactics-frontend
            VOLUME=stratego-state STATE=/var/lib/field-tactics VOLUME_UID=""
            QUIESCE=(quiesce --ttl 60) STATE_ARGS=() ;;
        sorry)
            REPO=sorry-game REF=$SORRY_REF
            BACK_SVC=sorry_server FRONT_SVC=sorry
            BACK_IMG=sorry-server FRONT_IMG=sorry-frontend
            VOLUME=sorry-state STATE=/data VOLUME_UID=""
            QUIESCE=(quiesce --ttl 120) STATE_ARGS=(--state-dir /data) ;;
        fivecrowns)
            REPO=five-crowns-game REF=$FIVECROWNS_REF
            BACK_SVC=fivecrowns_server FRONT_SVC=fivecrowns
            BACK_IMG=five-crowns-server FRONT_IMG=five-crowns-frontend
            VOLUME=fivecrowns-state STATE=/data VOLUME_UID=65534
            QUIESCE=(quiesce --ttl 120) STATE_ARGS=(--state-dir /data) ;;
        flip7)
            REPO=flip7-game REF=$FLIP7_REF
            BACK_SVC=flip7_server FRONT_SVC=flip7
            BACK_IMG=flip7-server FRONT_IMG=flip7-frontend
            VOLUME=flip7-state STATE=/data VOLUME_UID=65534
            QUIESCE=(quiesce --ttl 120) STATE_ARGS=(--state-dir /data) ;;
        rage)
            REPO=rage-game REF=$RAGE_REF
            BACK_SVC=rage_server FRONT_SVC=rage
            BACK_IMG=rage-server FRONT_IMG=rage-frontend
            VOLUME=rage-state STATE=/data VOLUME_UID=65534
            QUIESCE=(quiesce --ttl 120) STATE_ARGS=(--state-dir /data) ;;
        skyjo)
            REPO=skyjo REF=$SKYJO_REF
            BACK_SVC=skyjo_server FRONT_SVC=skyjo
            BACK_IMG=skyjo-server FRONT_IMG=skyjo-frontend
            VOLUME="" STATE="" VOLUME_UID=""
            QUIESCE=(quiesce --ttl 120) STATE_ARGS=() ;;
    esac
    URL="https://github.com/dantebarbieri/$REPO.git#$REF"
    LABELS=(--label "org.opencontainers.image.source=https://github.com/dantebarbieri/$REPO"
            --label "org.opencontainers.image.revision=$REF")
}

build_candidates() {
    log "$GAME: building $REPO@$REF"
    case "$GAME" in
        pandemic|sorry|fivecrowns|rage)
            docker build --pull -q "${LABELS[@]}" -f docker/backend.Dockerfile -t "$BACK_IMG:candidate" "$URL" >/dev/null || return 1
            docker build --pull -q "${LABELS[@]}" -f docker/frontend.Dockerfile -t "$FRONT_IMG:candidate" "$URL" >/dev/null || return 1 ;;
        stratego)
            docker build --pull -q "${LABELS[@]}" --build-arg "ENGINE_BUILD=$REF" \
                -f docker/backend.Dockerfile -t "$BACK_IMG:candidate" "$URL" >/dev/null || return 1
            docker build --pull -q "${LABELS[@]}" -f docker/frontend.Dockerfile -t "$FRONT_IMG:candidate" "$URL" >/dev/null || return 1 ;;
        flip7)
            docker build --pull -q "${LABELS[@]}" -f docker/backend.Dockerfile -t "$BACK_IMG:candidate" "$URL" >/dev/null || return 1
            docker build --pull -q "${LABELS[@]}" --build-arg VITE_ACCOUNTS_URL=https://games.danteb.com \
                --build-arg PUBLIC_URL=https://games.danteb.com/flip7 \
                -f docker/frontend.Dockerfile -t "$FRONT_IMG:candidate" "$URL" >/dev/null || return 1 ;;
        skyjo)
            local accounts_url=""
            [ "${SKYJO_ACCOUNTS:-0}" = 1 ] && accounts_url=https://games.danteb.com
            # The root Dockerfile: unlike docker/backend.Dockerfile it ships
            # game-admin, skyjo-calibrate and the calibration files.
            docker build --pull -q "${LABELS[@]}" --build-arg "VITE_ACCOUNTS_URL=$accounts_url" \
                -f Dockerfile -t "$BACK_IMG:candidate" "$URL" >/dev/null || return 1
            # FROMs the local server candidate, so no --pull; refresh nginx instead.
            docker pull -q nginx:alpine >/dev/null || return 1
            docker build -q "${LABELS[@]}" --build-arg "SKYJO_SERVER_IMAGE=$BACK_IMG:candidate" \
                --build-arg "SKYJO_REF=$REF" -t "$FRONT_IMG:candidate" dockerfiles/skyjo-frontend >/dev/null || return 1 ;;
    esac
    if [ -n "$REPLAY_IMG" ]; then
        docker build -q "${LABELS[@]}" -f docker/frontend.Dockerfile --target replay-check \
            -t "$REPLAY_IMG:candidate" "$URL" >/dev/null || return 1
    fi
}

# --- deploy-gate helpers -------------------------------------------------------
accepting_new() {
    if ! running accounts; then
        warn "$GAME: accounts is not running; skipping accepting-new $1"
        return 0
    fi
    docker exec accounts accounts-admin games accepting-new "$GAME" "$1" >/dev/null ||
        { warn "$GAME: accounts-admin games accepting-new $1 failed"; return 1; }
}

# game-admin in the running backend. Exit 2 = admin listener unreachable and
# 126/127 = an old image without game-admin: both are expected on a first
# deploy, so they only warn.
live_admin() {
    running "$BACK_SVC" || { warn "$GAME: $BACK_SVC is not running; skipping game-admin $*"; return 0; }
    local rc=0
    docker exec "$BACK_SVC" game-admin "$@" >/dev/null 2>&1 || rc=$?
    case "$rc" in
        0) return 0 ;;
        2|126|127) warn "$GAME: game-admin $* unavailable (exit $rc)"; return 0 ;;
        *) warn "$GAME: game-admin $* failed (exit $rc)"; return 1 ;;
    esac
}

has_state() {
    [ -n "$VOLUME" ] || return 1
    docker volume inspect "${PROJECT}_$VOLUME" >/dev/null 2>&1 || return 1
    [ -n "$(docker run --rm -v "${PROJECT}_$VOLUME:/s:ro" alpine:3 ls -A /s)" ]
}

# Skyjo's gates read its Postgres directly. The URL never reaches argv or logs.
SKYJO_ENV=$(mktemp)
chmod 600 "$SKYJO_ENV"
trap 'rm -f "$SKYJO_ENV"' EXIT
skyjo_env() {
    [ -s "$SKYJO_ENV" ] && return 0
    local url
    url=$(docker exec skyjo_server printenv DATABASE_URL) || return 1
    printf 'DATABASE_URL=%s\n' "$url" >"$SKYJO_ENV"
}

# Runs a candidate game-admin gate against the live state. Prints nothing on
# success; returns non-zero (and shows the report) on failure.
candidate_gate() {
    local out rc=0
    case "$GAME" in
        stratego) return 0 ;;
        skyjo)
            running skyjo_server || { warn "skyjo: no live server; skipping $1"; return 0; }
            skyjo_env || { warn "skyjo: could not read the live DATABASE_URL"; return 1; }
            # Rooms persist from migration 006 on; an older database has none to check.
            [ "$(docker exec skyjo_postgres psql -U skyjo -d skyjo -tAc "SELECT to_regclass('public.game_rooms') IS NOT NULL")" = t ] ||
                { log "skyjo: no saved rooms yet (before migration 006); skipping $1"; return 0; }
            out=$(docker run --rm --env-file "$SKYJO_ENV" --network "${PROJECT}_skyjo" \
                "${@:2}" "$BACK_IMG:candidate" game-admin "$1" "${GATE_ARGS[@]}" 2>&1) || rc=$? ;;
        *)
            has_state || { log "$GAME: no saved state yet; skipping $1"; return 0; }
            out=$(docker run --rm --user 0 -v "${PROJECT}_$VOLUME:$STATE:ro" "${@:2}" \
                "$BACK_IMG:candidate" game-admin "$1" "${GATE_ARGS[@]}" "${STATE_ARGS[@]}" 2>&1) || rc=$? ;;
    esac
    if [ "$rc" -ne 0 ]; then
        printf '%s\n' "$out" | tail -n 40 >&2
        warn "$GAME: candidate game-admin $1 failed (exit $rc)"
    fi
    return "$rc"
}

check_compat() { GATE_ARGS=(); candidate_gate check-compat; }

# The bundles are written by the candidate's user, so clean them up as root.
drop_dir() {
    docker run --rm -v "$1:/d" alpine:3 sh -c 'rm -rf /d/* /d/.[!.]*' >/dev/null 2>&1 || true
    rm -rf "$1"
}

replay_gate() {
    [ "$GAME" = stratego ] && return 0
    local dir out rc=0
    dir=$(mktemp -d)
    chmod 777 "$dir"
    GATE_ARGS=(/replays)
    candidate_gate export-replays -v "$dir:/replays" || rc=$?
    if [ "$rc" -eq 0 ] && [ -n "$REPLAY_IMG" ]; then
        out=$(docker run --rm -v "$dir:/replays:ro" "$REPLAY_IMG:candidate" /replays 2>&1) || rc=$?
        if [ "$rc" -ne 0 ]; then
            printf '%s\n' "$out" | tail -n 40 >&2
            warn "$GAME: frontend replay check failed (exit $rc)"
        fi
    fi
    drop_dir "$dir"
    return "$rc"
}

ensure_volume() {
    [ -n "$VOLUME" ] || return 0
    local name="${PROJECT}_$VOLUME"
    if ! docker volume inspect "$name" >/dev/null 2>&1; then
        docker volume create --label "com.docker.compose.project=$PROJECT" \
            --label "com.docker.compose.volume=$VOLUME" \
            --label "com.docker.compose.version=$(docker compose version --short)" "$name" >/dev/null || return 1
    fi
    # The Pandemic image's /data is root-owned and the server runs as 65534.
    if [ -n "$VOLUME_UID" ]; then
        docker run --rm -v "$name:/v" alpine:3 sh -c \
            "[ \"\$(stat -c %u /v)\" = $VOLUME_UID ] || chown $VOLUME_UID:$VOLUME_UID /v"
    fi
}

wait_healthy() {
    local ctr=$1 waited=0 status
    while [ "$waited" -lt "$HEALTH_TIMEOUT" ]; do
        status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$ctr" 2>/dev/null || echo missing)
        case "$status" in
            healthy) return 0 ;;
            unhealthy|exited|dead|missing) break ;;
        esac
        sleep 3
        waited=$((waited + 3))
    done
    warn "$ctr is $status after ${waited}s"
    docker logs --tail 30 "$ctr" 2>&1 | sed 's/^/    /' >&2 || true
    return 1
}

start_pair() {
    docker compose up -d --no-deps --no-build --force-recreate "$BACK_SVC" &&
        wait_healthy "$BACK_SVC" &&
        # nginx resolves `backend` once at startup, so the frontend always follows.
        docker compose up -d --no-deps --no-build --force-recreate "$FRONT_SVC" &&
        wait_healthy "$FRONT_SVC"
}

retag() { # retag <from-tag> <to-tag> for both images
    docker tag "$BACK_IMG:$1" "$BACK_IMG:$2" && docker tag "$FRONT_IMG:$1" "$FRONT_IMG:$2"
}

# --- one game --------------------------------------------------------------------
deploy_game() {
    setup_game "$1"
    build_candidates || { warn "$GAME: candidate build failed; live images unchanged"; return 1; }
    [ "$build_only" = no ] || return 0

    local cand_b cand_f live_b live_f
    cand_b=$(image_id "$BACK_IMG:candidate") cand_f=$(image_id "$FRONT_IMG:candidate")
    live_b=$(image_id "$BACK_IMG:live") live_f=$(image_id "$FRONT_IMG:live")
    if [ "$cand_b" = "$live_b" ] && [ "$cand_f" = "$live_f" ]; then
        log "$GAME: :live already matches $REF"
        if ! running "$BACK_SVC" || ! running "$FRONT_SVC"; then
            ensure_volume && start_pair
        fi
        return
    fi

    local bootstrap=no
    if [ -z "$live_b" ] || [ -z "$live_f" ]; then
        bootstrap=yes
        log "$GAME: first gated deploy (no :live images)"
        # Keep whatever the containers run now as :prev, for rollback.
        local ctr img
        for ctr in "$BACK_SVC" "$FRONT_SVC"; do
            img=$(docker inspect --format '{{.Image}}' "$ctr" 2>/dev/null || true)
            [ -n "$img" ] || continue
            if [ "$ctr" = "$BACK_SVC" ]; then docker tag "$img" "$BACK_IMG:prev"; else docker tag "$img" "$FRONT_IMG:prev"; fi
        done
    fi

    log "$GAME: deploying $REF"
    # Before the gates, so their mounts don't create an unlabelled volume.
    ensure_volume || return 1
    accepting_new off || { [ "$bootstrap" = yes ] || return 1; }
    local quiesced=no
    # From here on, a failure before promotion lifts the drain and the pause.
    abort() {
        [ "$quiesced" = yes ] && live_admin release || true
        [ "$GAME" != stratego ] && live_admin drain off || true
        accepting_new on || true
        return 1
    }

    if [ "$GAME" != stratego ]; then
        live_admin drain on || abort || return 1
    fi
    check_compat || abort || return 1
    replay_gate || abort || return 1
    log "$GAME: quiescing"
    live_admin "${QUIESCE[@]}" || abort || return 1
    quiesced=yes
    check_compat || abort || return 1

    if [ "$bootstrap" = no ]; then retag live prev || abort || return 1; fi
    retag candidate live || abort || return 1
    if start_pair; then
        log "$GAME: live at $REF"
        accepting_new on || return 1
        return 0
    fi

    warn "$GAME: candidate failed its health gate; rolling back to :prev"
    if [ -n "$(image_id "$BACK_IMG:prev")" ] && [ -n "$(image_id "$FRONT_IMG:prev")" ]; then
        retag prev live
        start_pair || warn "$GAME: rollback did not become healthy either"
    else
        warn "$GAME: no :prev images to roll back to"
    fi
    accepting_new on || true
    return 1
}

failed=()
for g in "${games[@]}"; do
    if ! (deploy_game "$g"); then
        failed+=("$g")
        [ "$nightly" = yes ] || break
    fi
done

if [ "${#failed[@]}" -ne 0 ]; then
    echo "deploy-games: failed: ${failed[*]}" >&2
    exit 1
fi
log "deploy-games: done"
