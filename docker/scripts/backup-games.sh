#!/usr/bin/env bash
# Backs up Accounts, Skyjo's database and every game's state without root, and
# reads all of it back (docs/GAMES-ORIGIN-CUTOVER.md):
#   scripts/backup-games.sh DIRECTORY      # must not exist yet
#
# The same method as the nightly backup (nixos/modules/backups.nix): pg_dump,
# and SQLite's own .backup, so a game writing meanwhile cannot tear a copy.
# The games' volumes are mounted read-only. Nothing running is changed.
set -euo pipefail

[ "$#" = 1 ] || { echo "Usage: $0 DIRECTORY" >&2; exit 1; }
umask 077
mkdir -p "$(dirname "$1")"
mkdir "$1"
dir=$(cd "$1" && pwd)

for database in accounts skyjo; do
    docker exec "${database}_postgres" pg_dump -U "$database" "$database" | gzip >"$dir/${database}_postgres.sql.gz"
done

for entry in pandemic:/data stratego:/var/lib/field-tactics sorry:/data fivecrowns:/data flip7:/data rage:/data \
    skyjo:/var/lib/skyjo; do
    container=${entry%%:*}_server
    volume=$(docker inspect --format "{{range .Mounts}}{{if eq .Destination \"${entry#*:}\"}}{{.Name}}{{end}}{{end}}" "$container")
    [ -n "$volume" ] || { echo "$container has no state volume" >&2; exit 1; }
    docker run --rm -v "$volume:/state:ro" --entrypoint sh alpine:3 -c '
        set -e
        apk add -q --no-cache sqlite >/dev/null
        out=$(mktemp -d)
        cd /state
        find . -type f ! -name "*-wal" ! -name "*-shm" ! -name "*-journal" >/tmp/files
        while IFS= read -r f; do
            mkdir -p "$out/${f%/*}"
            if [ "$(head -c 15 "$f")" = "SQLite format 3" ]; then
                sqlite3 -cmd ".timeout 10000" "$f" ".backup \"$out/$f\"" ||
                    # A cleanly closed database cannot be opened read-only, but
                    # then nobody is writing to it and a plain copy is whole.
                    { [ ! -e "$f-wal" ] && [ ! -e "$f-journal" ] && cp "$f" "$out/$f"; }
                [ -s "$out/$f" ]
                chown "$(stat -c %u:%g "$f")" "$out/$f"
            else
                cp -p "$f" "$out/$f"
            fi
        done </tmp/files
        tar -C "$out" -cf - .' | gzip >"$dir/$container.tar.gz"
done

# Read back what was written, not what was meant to be.
docker run --rm -v "$dir:/b:ro" --entrypoint sh alpine:3 -c '
    set -e
    apk add -q --no-cache sqlite >/dev/null
    for f in /b/*.sql.gz; do
        gzip -t "$f"
        gunzip -c "$f" >/tmp/dump
        tail -n 20 /tmp/dump | grep -q "PostgreSQL database dump complete" || { echo "$f is cut short" >&2; exit 1; }
        tables=$(grep -c "^COPY " /tmp/dump) || { echo "$f has no tables" >&2; exit 1; }
        echo "ok ${f#/b/}: $tables tables"
    done
    for f in /b/*.tar.gz; do
        rm -rf /tmp/state; mkdir /tmp/state
        gzip -t "$f"
        tar -xzf "$f" -C /tmp/state
        databases=0
        find /tmp/state -type f >/tmp/files
        while IFS= read -r x; do
            [ "$(head -c 15 "$x")" = "SQLite format 3" ] || continue
            [ "$(sqlite3 "$x" "PRAGMA integrity_check")" = ok ] || { echo "$f: ${x#/tmp/state/} is damaged" >&2; exit 1; }
            databases=$((databases + 1))
        done </tmp/files
        echo "ok ${f#/b/}: $(wc -l </tmp/files) files, $databases SQLite"
    done'
[ "$(ls "$dir" | wc -l)" -eq 9 ] || { echo "Expected nine files" >&2; exit 1; }
echo "readable: $dir"
