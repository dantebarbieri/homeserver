#!/bin/sh
# Fails while any pin is the same as in an earlier commit, from before the
# single-origin move (docker/docs/GAMES-ORIGIN-CUTOVER.md). Those builds expect
# the old addresses.
#   scripts/check-games-origin-pins.sh COMMIT
set -eu
[ "$#" = 1 ] || { echo "Usage: $0 COMMIT" >&2; exit 1; }
cd "$(dirname "$0")/.."

old_lock=$(git show "$1:./games.lock.env")
old_web=$(git show "$1:./compose.websites.yml")
status=0
check() { # check NAME OLD NEW
  [ -n "$2" ] && [ -n "$3" ] || { echo "Cannot read the $1 pin" >&2; exit 1; }
  if [ "$2" = "$3" ]; then
    echo "$1 is still pinned to $3, from before the move" >&2
    status=1
  fi
}
accounts() { sed -n 's/.*game-accounts\.git#\([0-9a-f]*\)".*/\1/p'; }
new=$(accounts < compose.websites.yml)
check Accounts "$(printf '%s\n' "$old_web" | accounts)" "$new"
grep -q "image: game-accounts:$(printf %.8s "$new")\$" compose.websites.yml ||
  { echo "The Accounts image tag differs from its commit" >&2; status=1; }
for game in PANDEMIC STRATEGO SORRY FIVECROWNS FLIP7 RAGE SKYJO; do
  ref() { sed -n "s/^${game}_REF=//p"; }
  check "$game" "$(printf '%s\n' "$old_lock" | ref)" "$(ref < games.lock.env)"
done
skyjo=$(sed -n 's/^SKYJO_REF=//p' games.lock.env)
grep -q "ACCOUNTS_ENGINE_BUILD_SKYJO: $skyjo\$" compose.websites.yml ||
  { echo "ACCOUNTS_ENGINE_BUILD_SKYJO differs from SKYJO_REF" >&2; status=1; }
# Docker ignores a build argument the Dockerfile does not know, and Skyjo would
# then ship without sign-in.
curl -fsS "https://raw.githubusercontent.com/dantebarbieri/skyjo/$skyjo/Dockerfile" | grep -q '^ARG VITE_ACCOUNTS=' ||
  { echo "The pinned Skyjo does not know VITE_ACCOUNTS" >&2; status=1; }
exit "$status"
