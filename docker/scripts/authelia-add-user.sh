#!/usr/bin/env bash
# Adds one user to Authelia's file backend (users_database.yml). Run on the server:
#   sudo docker/scripts/authelia-add-user.sh [group]      (group defaults to "vacation")
# Prompts for everything; the password is read hidden, hashed by Authelia's own
# argon2id tooling inside the authelia container, and never written to argv, logs or
# shell history on the host. Refuses existing users, backs the file up first, and
# restarts Authelia, restoring the backup if Authelia does not come back healthy.
set -euo pipefail
umask 077

group="${1:-vacation}"
[[ "$group" =~ ^[a-z][a-z0-9_-]{0,31}$ ]] || { echo "Invalid group name: $group" >&2; exit 1; }
[[ -t 0 ]] || { echo "Run interactively; this script prompts for a password." >&2; exit 1; }

config_dir="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/config"}}{{.Source}}{{end}}{{end}}' authelia)"
users="$config_dir/users_database.yml"
[[ -n "$config_dir" && -f "$users" && ! -L "$users" ]] || { echo "Cannot find Authelia's users_database.yml" >&2; exit 1; }
grep -qx 'users:' "$users" || { echo "$users has no top-level 'users:' key" >&2; exit 1; }
grep -Eq '^  [A-Za-z0-9._@-]+:$' "$users" ||
  { echo "Expected existing users indented by two spaces; edit $users by hand." >&2; exit 1; }

read -r -p "Username (login name): " username
[[ "$username" =~ ^[a-z0-9][a-z0-9._-]{0,31}$ ]] || { echo "Use 1-32 lowercase letters, digits, '.', '_' or '-'." >&2; exit 1; }
grep -qx "  $username:" "$users" && { echo "User '$username' already exists; not changing it." >&2; exit 1; }
read -r -p "Display name: " displayname
[[ -n "$displayname" && ${#displayname} -le 64 && "$displayname" != *[\"\\]* && ! "$displayname" =~ [[:cntrl:]] ]] ||
  { echo "Display name must be 1-64 characters without quotes or backslashes." >&2; exit 1; }
read -r -p "Email: " email
[[ "$email" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || { echo "Invalid email address." >&2; exit 1; }
read -r -s -p "Password: " password; echo
read -r -s -p "Password again: " confirm; echo
[[ "$password" == "$confirm" ]] || { echo "Passwords do not match." >&2; exit 1; }
unset confirm
(( ${#password} >= 12 )) || { echo "Use at least 12 characters." >&2; exit 1; }
[[ "$password" != *$'\n'* ]] || exit 1

# The password travels over stdin; it only appears in argv inside the authelia container.
digest="$(printf '%s\n' "$password" | docker exec -i authelia sh -c \
  'IFS= read -r p; exec authelia crypto hash generate argon2 --password "$p"' | sed -n 's/^Digest: //p')"
unset password
digest_pattern='^[$]argon2id[$]v=19[$][A-Za-z0-9=,+/$]+$'
[[ "$digest" =~ $digest_pattern ]] || { echo "Authelia did not return an argon2id digest." >&2; exit 1; }

backup="$users.bak-$(date -u +%Y%m%dT%H%M%SZ)"
cp -p -- "$users" "$backup"
tmp="$(mktemp "$users.new-XXXXXX")"
trap 'rm -f -- "$tmp"' EXIT
awk -v u="$username" -v n="$displayname" -v e="$email" -v d="$digest" -v g="$group" '
  { print }
  $0 == "users:" && !done {
    printf "  %s:\n    disabled: false\n    displayname: \"%s\"\n    password: \"%s\"\n    email: \"%s\"\n    groups:\n      - %s\n", u, n, d, e, g
    done = 1
  }' "$users" > "$tmp"
chown --reference="$users" -- "$tmp"
chmod --reference="$users" -- "$tmp"
[[ "$(grep -cx "  $username:" "$tmp")" == 1 ]] || { echo "Generated file failed verification; nothing changed." >&2; exit 1; }
sync -- "$tmp"
mv -f -- "$tmp" "$users"
trap - EXIT

healthy() {
  for _ in $(seq 1 30); do
    sleep 2
    [[ "$(docker inspect -f '{{.State.Health.Status}}' authelia 2>/dev/null)" == healthy ]] && return 0
  done
  return 1
}
echo "Restarting Authelia to load the new user..."
docker restart authelia >/dev/null
if ! healthy; then
  echo "Authelia is unhealthy with the new file; restoring $backup." >&2
  cp -p -- "$backup" "$users"
  docker restart authelia >/dev/null
  healthy || echo "Authelia is still unhealthy; check: docker logs authelia" >&2
  exit 1
fi
echo "Added '$username' to group '$group'. Backup: $backup"
