#!/usr/bin/env bash
# Hourly Skyjo legacy-account sync (docs/ACCOUNTS.md, "Enabling Skyjo").
# Run by the NixOS skyjo-legacy-sync timer. Does nothing until
# games.lock.env sets SKYJO_ACCOUNTS=1.
set -euo pipefail

cd "$(dirname "$0")/.."
# shellcheck source=/dev/null
. ./games.lock.env
[ "${SKYJO_ACCOUNTS:-0}" = 1 ] || exit 0

# Skip this hour if a compose update or game deploy holds the lock; it may be
# recreating skyjo_server.
exec 9</run/lock/homeserver-compose.lock
flock -s -n 9 || { echo "compose lock busy; skipping"; exit 0; }

if [ "$(docker inspect --format '{{.State.Running}}' skyjo_server 2>/dev/null)" != true ]; then
    echo "skyjo_server is not running; skipping"
    exit 0
fi
# Prints a JSON summary; exits 1 on a mapping conflict, which alerts via ntfy.
docker exec skyjo_server game-admin legacy-sync
