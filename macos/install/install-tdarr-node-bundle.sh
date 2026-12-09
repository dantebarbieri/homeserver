#!/bin/bash
# Replaces the Studio's native Tdarr node program with a reviewed official
# bundle, or puts the previous one back. Run as root on the Studio with the
# node stopped by install-tdarr-node.sh --stop:
#
#   sudo bash macos/install/install-tdarr-node-bundle.sh --bundle Tdarr_Node.zip
#   sudo bash macos/install/install-tdarr-node-bundle.sh --rollback
#
# Tdarr's built-in node auto-update cannot do this here (docker/docs/TDARR-STUDIO.md),
# so the controller and this node are upgraded together by hand.
#
# Only bundles whose SHA-256 is pinned below are accepted. Tdarr publishes no
# checksums or signatures, so a new release is reviewed and pinned here first.
#
# The new tree is built beside the live one: an APFS clone of the live tree
# with the bundle unpacked over it, exactly as Tdarr's updater overlays its
# files. Configuration, logs, downloaded plugins and Custom/ modules therefore
# carry over. One rename swaps it in, and the old tree stays beside it as
# tdarr.previous-<UTC time> for --rollback. Nothing else changes: not the
# launcher or its Full Disk Access grant, the LaunchDaemon, the startup policy,
# the API key or the worker limits. The node is left stopped.
#
# As in install-tdarr-node.sh, root only reads the bundle into a root-owned
# directory. Everything under the worker's home is done by the worker itself
# (as_worker), so a link planted there cannot redirect a root write.
set -euo pipefail
umask 022
[[ "$(uname -s)" == Darwin && "$(id -u)" == 0 ]] || {
    echo "Run this script as root on the Mac Studio." >&2
    exit 1
}

home=/var/lib/studio-worker
label=com.danteb.studio-tdarr
# Reviewed official bundles: <version> <SHA-256 of
# https://storage.tdarr.io/versions/<version>/darwin_arm64/Tdarr_Node.zip>
pins=(
    "3.12.00 60c0372a2d721f56e87258888e66d28dbf3de795ae1b4022d0721f4d8c0f78b9"
    "3.08.00 571c935dffcb05e12b66e5c28cea9479577a01d3bdc01ac39c41e86105668488"
)
bundle=
action=
while (( $# )); do
    case "$1" in
        --bundle | --rollback)
            [[ -z "$action" ]] || { echo "Choose either --bundle ZIP or --rollback." >&2; exit 2; }
            action="${1#--}"
            if [[ "$action" == bundle ]]; then
                bundle="${2:?--bundle needs the downloaded Tdarr_Node.zip}"
                shift
            fi ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done
[[ -n "$action" ]] || {
    echo "Usage: sudo bash $0 --bundle Tdarr_Node.zip | --rollback" >&2
    exit 2
}

# Same checks as install-tdarr-node.sh --stop: the job is gone, stays off
# across a reboot, and leaves no node, start script or encoder behind.
loaded() { /bin/launchctl print "system/$label" >/dev/null 2>&1; }
disabled() {
    /bin/launchctl print-disabled system 2>/dev/null \
        | /usr/bin/grep -q -F -e "\"$label\" => disabled" -e "\"$label\" => true"
}
workers() {
    /usr/bin/pgrep -u _studio -f "Tdarr_Node|start-tdarr\\.sh|$home/mounts/" 2>/dev/null
}
if loaded || ! disabled || workers >/dev/null; then
    echo "The Tdarr node must be stopped and disabled first:" >&2
    echo "  sudo bash $(dirname "$0")/install-tdarr-node.sh --stop" >&2
    workers >&2 || true
    exit 1
fi
[[ "$(id -u _studio)" -gt 0 ]] || {
    echo "Refusing a privileged compute worker." >&2
    exit 1
}

as_worker() {
    (cd / && /usr/bin/sudo -n -H -u _studio /usr/bin/env -i \
        HOME="$home" USER=_studio LOGNAME=_studio PATH=/usr/bin:/bin:/usr/sbin:/sbin "$@")
}
[[ "$(as_worker /usr/bin/id -un)" == _studio ]] || {
    echo "Cannot run commands as _studio." >&2
    exit 1
}
as_worker /bin/test -w "$home" || {
    echo "_studio cannot write to $home." >&2
    exit 1
}
stamp="$(/bin/date -u +%Y%m%dT%H%M%SZ)"

# Runs as the worker: builds the new tree, proves it and swaps it in. Until the
# swap, a failure leaves the live tree exactly as it was.
IFS= read -r -d '' worker_install <<'WORKER' || true
set -eu
umask 022
zip=$1 version=$2 stamp=$3
live=$HOME/tdarr
previous=$HOME/tdarr.previous-$stamp
fail() { echo "$*" >&2; exit 1; }
[ -d "$live" ] && [ ! -L "$live" ] || fail "$live is not a directory."
[ ! -e "$previous" ] && [ ! -L "$previous" ] || fail "$previous already exists."
next=$(/usr/bin/mktemp -d "$HOME/.tdarr-next.XXXXXX")
trap '/bin/rm -rf "$next"' EXIT
/bin/chmod "$(/usr/bin/stat -f %Lp "$live")" "$next"
for entry in "$live"/* "$live"/.[!.]* "$live"/..?*; do
    [ -e "$entry" ] || [ -L "$entry" ] || continue
    name=${entry##*/}
    case $name in
        # Root-owned plugin directories an earlier installer moved aside; the
        # worker cannot read them. They stay in the previous tree.
        Custom.superseded.*) continue ;;
    esac
    # ditto follows a link given as its source, so links are recreated as links.
    if [ -L "$entry" ]; then
        /bin/ln -s "$(/usr/bin/readlink "$entry")" "$next/$name"
    else
        /usr/bin/ditto --clone "$entry" "$next/$name"
    fi
done
/usr/bin/ditto -x -k --noqtn "$zip" "$next"
node=$next/Tdarr_Node
[ -f "$node" ] && [ ! -L "$node" ] && [ -x "$node" ] || fail "The bundle has no executable Tdarr_Node."
/usr/bin/grep -a -q -F "$version" "$node" || fail "The unpacked Tdarr_Node does not report $version."
/usr/bin/codesign --verify --strict "$node"
/usr/bin/codesign --verify --strict "$next/runtime/Tdarr_Node_Runtime"
/bin/mv "$live" "$previous"
if [ -e "$live" ] || [ -L "$live" ] || ! /bin/mv "$next" "$live"; then
    [ -e "$live" ] || [ -L "$live" ] || /bin/mv "$previous" "$live"
    fail "Could not swap in the new tree; check $live and $previous."
fi
trap - EXIT
echo "Installed Tdarr node $version in $live."
echo "The previous tree is $previous."
WORKER

# Runs as the worker: swaps the newest previous tree back in and keeps the
# replaced one as tdarr.failed-<UTC time>.
IFS= read -r -d '' worker_rollback <<'WORKER' || true
set -eu
stamp=$1
shift
live=$HOME/tdarr
failed=$HOME/tdarr.failed-$stamp
fail() { echo "$*" >&2; exit 1; }
latest=
# The UTC stamps sort in time order, so the last match is the newest.
for dir in "$HOME"/tdarr.previous-*; do
    [ -d "$dir" ] && [ ! -L "$dir" ] && latest=$dir
done
[ -n "$latest" ] || fail "There is no $HOME/tdarr.previous-* tree to roll back to."
node=$latest/Tdarr_Node
[ -f "$node" ] && [ ! -L "$node" ] && [ -x "$node" ] || fail "$latest has no executable Tdarr_Node."
[ ! -e "$failed" ] && [ ! -L "$failed" ] || fail "$failed already exists."
if [ -e "$live" ] || [ -L "$live" ]; then
    /bin/mv "$live" "$failed"
fi
if ! /bin/mv "$latest" "$live"; then
    [ -e "$failed" ] && /bin/mv "$failed" "$live"
    fail "Could not restore $latest; $live is unchanged."
fi
version=unknown
for known in "$@"; do
    /usr/bin/grep -a -q -F "$known" "$live/Tdarr_Node" && { version=$known; break; }
done
echo "Rolled back $live to $latest (Tdarr node $version)."
[ ! -e "$failed" ] || echo "The replaced tree is $failed."
WORKER

if [[ "$action" == rollback ]]; then
    as_worker /bin/bash -c "$worker_rollback" _ "$stamp" "${pins[@]%% *}"
else
    [[ -f "$bundle" ]] || { echo "$bundle is not a file." >&2; exit 1; }
    [[ -d "$home/tdarr" && ! -L "$home/tdarr" ]] || {
        echo "The Tdarr node is not installed under $home/tdarr." >&2
        exit 1
    }
    # The worker can read the copy but neither list nor change this directory,
    # so the bundle it unpacks is the one hashed here.
    work="$(mktemp -d /private/tmp/studio-tdarr-bundle.XXXXXX)"
    trap 'rm -rf "$work"' EXIT
    chmod 711 "$work"
    install -m 644 "$bundle" "$work/Tdarr_Node.zip"
    digest="$(/usr/bin/shasum -a 256 "$work/Tdarr_Node.zip")"
    digest="${digest%% *}"
    version=
    for pin in "${pins[@]}"; do
        [[ "${pin#* }" == "$digest" ]] && version="${pin%% *}"
    done
    [[ -n "$version" ]] || {
        echo "$bundle (SHA-256 $digest) is not a reviewed Tdarr node bundle; review and pin it in $0 first." >&2
        exit 1
    }
    echo "Verified $bundle as the official Tdarr node $version bundle."
    as_worker /bin/bash -c "$worker_install" _ "$work/Tdarr_Node.zip" "$version" "$stamp"
fi

cat <<EOF
The node is still stopped and disabled. Start it only once the Tdarr controller
runs the same version:
  sudo bash $(dirname "$0")/install-tdarr-node.sh --start
To put the other tree back while the node is stopped:
  sudo bash $0 --rollback
Delete old $home/tdarr.previous-* and tdarr.failed-* trees with sudo rm -rf once
the node is confirmed healthy.
EOF
