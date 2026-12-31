#!/bin/sh
# Fails while any pin is still a release from before the single-origin move
# (docker/docs/GAMES-ORIGIN-CUTOVER.md). Those builds expect the old addresses.
set -eu
cd "$(dirname "$0")/.."

status=0
check() { # check NAME FILE OLD_COMMIT
  if grep -q "$3" "$2"; then
    echo "$1 is still pinned to $3, from before the move" >&2
    status=1
  fi
}
check Accounts compose.websites.yml e216d0fd
check Pandemic games.lock.env 281afec3d485651c761ce27f73651036c7a0b691
check Stratego games.lock.env 3b79d1641f386740e05c3ad061de3180b940b914
check Sorry games.lock.env 204e44c546af65882c7bb26858a4ec451421d560
check "Five Crowns" games.lock.env f36017cb2e9f81a8ad418bb9ec3ab51ebdd50a29
check "Flip 7" games.lock.env 5855fe551069af251747983d47d1c833b6ba4430
check Rage games.lock.env 47ae4873cd3b88aead21ec344d5b1d355e1ab272
check Skyjo games.lock.env 8171c4ed37402efef6ea66e31a702d8541812c23
skyjo=$(sed -n 's/^SKYJO_REF=//p' games.lock.env)
grep -q "ACCOUNTS_ENGINE_BUILD_SKYJO: $skyjo\$" compose.websites.yml ||
  { echo "ACCOUNTS_ENGINE_BUILD_SKYJO differs from SKYJO_REF" >&2; status=1; }
exit "$status"
