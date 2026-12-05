#!/bin/bash
# Installs or updates the clean-edit API (macos/clean-edit/) under the _studio
# worker and (re)starts its LaunchDaemon on 127.0.0.1:9100. Run as root from a
# copy of macos/:
#
#   sudo bash macos/install/install-clean-edit.sh
#
# Root writes only root-owned paths; files under the worker's home are written
# by the worker itself (as install-tdarr-node.sh explains), and the worker also
# syncs the locked environment and fetches the pinned HTDemucs weights.
set -euo pipefail
umask 022
[[ "$(uname -s)" == Darwin && "$(id -u)" == 0 ]] || {
    echo "Run this script as root on the Mac Studio." >&2
    exit 1
}

src="$(cd "$(dirname "${BASH_SOURCE[0]}")/../clean-edit" && pwd)"
home=/var/lib/studio-worker
label=com.danteb.studio-clean-edit
plist=/Library/LaunchDaemons/$label.plist
files=(pyproject.toml uv.lock clean_edit.py clean_worker.py)

as_worker() {
    (cd / && /usr/bin/sudo -n -H -u _studio /usr/bin/env -i \
        HOME="$home" USER=_studio LOGNAME=_studio TMPDIR="$home/tmp" \
        PATH=/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin "$@")
}

IFS= read -r -d '' worker_install <<'WORKER' || true
set -eu
umask 077
stage=$1
app=$HOME/clean-edit
/bin/mkdir -p "$app" "$HOME/tmp" "$HOME/logs"
for file in pyproject.toml uv.lock clean_edit.py clean_worker.py; do
    tmp=$(/usr/bin/mktemp "$HOME/.install.XXXXXX")
    /bin/cat "$stage/$file" >"$tmp" && /bin/chmod 600 "$tmp" && /bin/mv -f "$tmp" "$app/$file"
    [ -f "$app/$file" ] && [ ! -L "$app/$file" ] && /usr/bin/cmp -s "$stage/$file" "$app/$file" || {
        echo "Could not install $app/$file." >&2
        exit 1
    }
done
uv sync --project "$app" --frozen --no-dev --python 3.13
# Demucs resolves its weights through refs/main, so fetch main and insist it is the pinned commit.
"$app/.venv/bin/python" -I -c '
from huggingface_hub import snapshot_download
path = snapshot_download("adefossez/HTDemucs", revision="main")
assert path.endswith("/cbc8a9b1a87023b7fd74e7b3412e6321c0eab003"), path
'
HF_HUB_OFFLINE=1 "$app/.venv/bin/python" -I -c '
from huggingface_hub import snapshot_download
snapshot_download("mlx-community/whisper-large-v3-mlx", revision="49e6aa286ad60c14352c404340ded53710378a11")
'
WORKER

for file in "${files[@]}" "$label.plist"; do
    [[ -s "$src/$file" ]] || { echo "Missing $src/$file." >&2; exit 1; }
done
/usr/bin/plutil -lint "$src/$label.plist"
[[ "$(as_worker /usr/bin/id -un)" == _studio ]] || { echo "Cannot run commands as _studio." >&2; exit 1; }

work="$(mktemp -d /private/tmp/studio-clean-edit-install.XXXXXX)"
trap 'rm -rf "$work"' EXIT
chmod 711 "$work"
stage=$work/stage
mkdir -m 755 "$stage"
for file in "${files[@]}"; do
    install -m 644 "$src/$file" "$stage/$file"
done
as_worker /bin/bash -c "$worker_install" _ "$stage"

/bin/launchctl bootout "system/$label" 2>/dev/null || true
install -o root -g wheel -m 644 "$src/$label.plist" "$plist"
for attempt in 1 2 3; do
    /bin/launchctl bootstrap system "$plist" && break
    (( attempt < 3 )) || { echo "launchctl bootstrap failed; $label is not running." >&2; exit 1; }
    sleep 3
done
for attempt in $(seq 30); do
    /usr/bin/curl -fsS http://127.0.0.1:9100/status && echo && break
    (( attempt < 30 )) || { echo "$label did not answer on 127.0.0.1:9100." >&2; exit 1; }
    sleep 1
done
printf 'Clean-edit API running as _studio on 127.0.0.1:9100.\n'
