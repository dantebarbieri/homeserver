#!/bin/bash
# Install or update the wake-web tailnet fallback on No-Face, the Mac Studio
# (docker/docs/WAKE-WEB.md, macos/DECISIONS.md). Safe to rerun: it updates
# the binary and service files and never overwrites the key or env file.
#   sudo bash macos/install/install-wake-web.sh             # install / update
#   sudo bash macos/install/install-wake-web.sh --uninstall
# Run from the Homebrew owner's account (dantebarbieri).
set -euo pipefail

[[ "$(uname -s)" == Darwin && "$(id -u)" == 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != root ]] || {
    echo "Run with sudo from the Homebrew owner's account." >&2
    exit 1
}
label=com.danteb.wake-web
account=_wakeweb
home=/var/lib/wake-web
etc=/etc/wake-web
share=/usr/local/share/wake-web
icons=$share/icons
logs=/var/log/wake-web
plist=/Library/LaunchDaemons/$label.plist
run=/usr/local/libexec/wake-web-run
probe=/usr/local/libexec/wake-uptime-probe
bin=/usr/local/bin/wake-web
brew=/opt/homebrew/bin/brew
tailscale=/opt/homebrew/bin/tailscale
url=https://github.com/dantebarbieri/wake-web/releases/latest/download/wake-web-aarch64-apple-darwin.tar.gz
here="$(cd "$(dirname "$0")/../wake-web" && pwd)"

if [[ "${1:-}" == --uninstall ]]; then
    "$tailscale" serve --https=443 off 2>/dev/null || true
    launchctl bootout "system/$label" 2>/dev/null || true
    rm -f "$plist" "$run" "$probe" "$bin"
    rm -rf "$logs"
    echo "Stopped and removed $label. Kept $etc (BMC credentials), $home (SSH key)"
    echo "and $share (pictures, public key); delete them, the $account account"
    echo "(dscl . -delete /Users/$account) and the key's authorized_keys lines on the"
    echo "targets to finish."
    exit 0
fi

# ipmitool powers calcifer on through its BMC. Homebrew's tree is
# admin-only here, so grant the service account runtime access, as
# allow-worker-tools.sh does for _studio.
sudo -H -u "$SUDO_USER" "$brew" install ipmitool >/dev/null

users="$(dscl . -list /Users UniqueID)"
if ! awk '{print $1}' <<<"$users" | grep -qx "$account"; then
    uid=498
    while awk '{print $2}' <<<"$users" | grep -qx "$uid"; do
        uid=$((uid - 1))
        (( uid >= 450 )) || { echo "No unused service UID." >&2; exit 1; }
    done
    dscl . -create "/Users/$account"
    dscl . -create "/Users/$account" UniqueID "$uid"
    dscl . -create "/Users/$account" PrimaryGroupID -2
    dscl . -create "/Users/$account" NFSHomeDirectory "$home"
    dscl . -create "/Users/$account" UserShell /usr/bin/false
    dscl . -create "/Users/$account" RealName "wake-web tailnet fallback"
    dscl . -create "/Users/$account" Password '*'
    dscl . -create "/Users/$account" IsHidden 1
fi
[[ "$(dscl . -read "/Users/$account" UserShell)" == "UserShell: /usr/bin/false" ]] || {
    echo "Refusing an unexpected $account shell." >&2
    exit 1
}
if id -Gn "$account" | tr ' ' '\n' | grep -Eq '^(admin|wheel|com\.apple\.access_ssh)$'; then
    echo "Refusing a privileged or SSH-enabled $account." >&2
    exit 1
fi

grant() {
    ls -lde "$1" | grep -q "user:$account allow .*$2" || chmod +a "$account allow $3" "$1"
}
for directory in bin opt Cellar lib; do
    grant "/opt/homebrew/$directory" search search
done
for package in ipmitool $(sudo -H -u "$SUDO_USER" "$brew" deps --installed --formula ipmitool); do
    actual="$(cd "$(sudo -H -u "$SUDO_USER" "$brew" --prefix "$package")" && pwd -P)"
    [[ "$actual" == /opt/homebrew/Cellar/*/* ]] || { echo "Refusing $actual" >&2; exit 1; }
    grant "$(dirname "$actual")" search search
    ls -lde "$actual" | grep -q "user:$account allow list,search" ||
        chmod -R -P +a "$account allow read,execute,readattr,readextattr" "$actual"
done
sudo -u "$account" /opt/homebrew/bin/ipmitool -V >/dev/null

# Check the download before anything is replaced.
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
tarball="$work/${url##*/}"
curl -fsSL --proto '=https' "$url" -o "$tarball"
curl -fsSL --proto '=https' "$url.sha256" -o "$tarball.sha256"
(cd "$work" && shasum -a 256 -c "${tarball##*/}.sha256" >/dev/null) || {
    echo "The wake-web download doesn't match its published checksum." >&2
    exit 1
}
tar -xzf "$tarball" -C "$work"
new="$work/wake-web-aarch64-apple-darwin/wake-web"
[[ -f "$new" && -x "$new" ]] || { echo "No wake-web binary at ${new#"$work"/} in the release." >&2; exit 1; }

# Root-owned directories only; files inside $home are written by the account.
install -d -o "$account" -g wheel -m 0700 "$home"
install -d -o "$account" -g wheel -m 0750 "$logs"
install -d -o root -g wheel -m 0755 "$etc"
# Tile pictures, dropped in by hand; root-owned so the service only reads them.
install -d -o root -g wheel -m 0755 "$icons"
mkdir -p /usr/local/libexec /usr/local/bin
[[ -e "$etc/env" ]] || {
    printf '# BMC operator account for powering calcifer on (docker/docs/WAKE-WEB.md)\n#WAKE_IPMI_USER=\n#IPMI_PASSWORD=\n' > "$etc/env"
    chown "$account:wheel" "$etc/env"
    chmod 0400 "$etc/env"
}
sudo -u "$account" sh -c "[ -e $home/id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -C wake-web@no-face -f $home/id_ed25519"
# Read as the account (root must not follow a link it planted); publish the
# public half where the admin can read it without sudo.
# shellcheck disable=SC2024  # root writes the copy into its own temp dir
sudo -u "$account" cat "$home/id_ed25519.pub" > "$work/id_ed25519.pub"
install -o root -g wheel -m 0644 "$work/id_ed25519.pub" "$share/id_ed25519.pub"

launchctl bootout "system/$label" 2>/dev/null || true
install -o root -g wheel -m 0755 "$new" "$bin"
install -o root -g wheel -m 0755 "$here/wake-web-run.sh" "$run"
# Forced command for calcifer's wake-web key in the admin's authorized_keys.
install -o root -g wheel -m 0755 "$here/wake-uptime-probe.sh" "$probe"
install -o root -g wheel -m 0644 "$here/$label.plist" "$plist"
plutil -lint "$plist" >/dev/null
launchctl enable "system/$label"
launchctl bootstrap system "$plist"

for _ in 1 2 3 4 5 6 7 8 9 10; do
    curl -s -o /dev/null http://127.0.0.1:8787/api/health && break
    sleep 1
done
curl -s -o /dev/null http://127.0.0.1:8787/api/health || {
    echo "wake-web did not start; see $logs/wake-web.log" >&2
    exit 1
}

# Tailnet-only HTTPS on :443. Never Funnel.
"$tailscale" serve --bg http://127.0.0.1:8787 >/dev/null
"$tailscale" serve status
echo "wake-web is running. Its SSH public key, also in $share/id_ed25519.pub"
echo "(add to targets, docker/docs/WAKE-WEB.md):"
cat "$share/id_ed25519.pub"
