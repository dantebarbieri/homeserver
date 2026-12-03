# wake-web: wake.danteb.com

A phone-friendly PWA for checking which machines in the house are up and for
waking or sleeping them without SSH. The app is
[dantebarbieri/wake-web](https://github.com/dantebarbieri/wake-web), a single
Rust binary built on the [`wake`](https://github.com/dantebarbieri/wake)
crate. It serves the PWA and a JSON API. This document covers how it is
deployed from this monorepo.

| | Primary | Fallback |
|---|---|---|
| Host | calcifer | No-Face (Mac Studio) |
| URL | `https://wake.danteb.com` (public, Authelia) | `https://no-face.tail6bd558.ts.net` (tailnet only) |
| Runs as | NixOS unit `wake-web`, user `wake-web` ([module](../../nixos/modules/wake-web.nix)) | LaunchDaemon `com.danteb.wake-web`, account `_wakeweb` ([installer](../../macos/install/install-wake-web.sh)) |
| Listens | `0.0.0.0:8787`, firewall-open only on `br-wake-web` | `127.0.0.1:8787` |
| Identity | Authelia `Remote-User` (admins, two-factor) | Tailscale Serve `Tailscale-User-Login` |
| Can wake | totoro, jiji, No-Face (magic packet) | calcifer (magic packet + BMC), totoro, jiji |

Sleep and uptime use SSH to the same targets as the `wake` CLI (*Dante*):
today that's totoro and jiji. Neither instance has a hardcoded list; both
follow wake's presets.

## Architecture

```mermaid
flowchart LR
    phone[iPhone PWA] -->|HTTPS 443| npm[NPM on calcifer]
    npm -->|forward auth| authelia[Authelia<br/>admins, two_factor]
    npm -->|br-wake-web<br/>10.253.240.49:8787| primary[wake-web<br/>calcifer, native]
    phone -.->|calcifer unreachable<br/>tailnet HTTPS| serve[Tailscale Serve<br/>no-face]
    serve --> fallback[wake-web<br/>no-face, loopback]
    primary -->|WoL 192.168.50.255:9<br/>SSH sleep/uptime| lan[(LAN machines)]
    fallback -->|WoL + SSH| lan
    fallback -->|ipmitool chassis power on| bmc[calcifer BMC<br/>192.168.50.50]
```

**Why native on calcifer, not a container:** a magic packet is a broadcast on
the LAN, which needs host networking. A host-networked container can't join
NPM's `proxy` network, so wake-web runs natively. NPM reaches it through its
own Docker bridge `wake-web` (`br-wake-web`, `10.253.240.48/29`, declared in
[`compose.core.yml`](../compose.core.yml)). NixOS opens port 8787 only on that
bridge. The LAN, the tailnet and other containers can't reach it, so nothing
bypasses Authelia. wake-web also refuses requests without `Remote-User`
(`WAKE_WEB_REQUIRE_REMOTE_USER`). It binds `0.0.0.0` because the bridge
only exists once Docker has started.

**Nothing new is exposed.** It uses NPM's existing 443 and the `*.danteb.com`
wildcard CNAME. There are no port forwards, IPv6 firewall rules or router
changes, and no Caddy.

## Failover

The PWA is served by calcifer. The app's service worker caches its shell, and
`/api/config` reports `WAKE_WEB_FALLBACK_URL`. When calcifer's API stops
answering, the PWA switches to the No-Face URL, whose CORS allows
`https://wake.danteb.com` (`--allowed-origin`). This only works while the
iPhone is on the tailnet, which is why the fallback needs no login: Tailscale
already authenticated the device.

What still works with calcifer down:

- **Waking calcifer**: a magic packet plus `ipmitool chassis power on`
  through the BMC's operator account. This is the main reason for the
  fallback.
- **Waking totoro/jiji**: magic packets don't need DNS.
- **Sleep and uptime**: these SSH to `*.home.arpa`, which only calcifer's
  AdGuard resolves. Since wake v0.2.0 the library then falls back to the
  preset's LAN IP and keeps `HostKeyAlias`, so both keep working.

If the phone opens `wake.danteb.com` fresh, without a cached PWA, while
calcifer is down, nothing loads. Open the No-Face URL directly instead; it
serves the same PWA.

## Setup

Nothing here has been deployed. Do the steps in order; each is safe to stop
after.

### 1. calcifer: service

The `wake-web` flake input must be locked first. It can't be locked until
wake-web publishes its flake. Don't hand-edit `flake.lock`. On calcifer:

```bash
git clone /srv/homeserver /tmp/wake-lock && z /tmp/wake-lock/nixos
nix flake lock          # adds only the new input; then commit flake.lock
```

After merging, `sudo nixos-rebuild switch` starts `wake-web` and creates
`/var/lib/wake-web/id_ed25519`. Then:

1. Recreate NPM once so it joins the new bridge:
   `z /srv/homeserver/docker && docker compose up -d nginxproxymanager`.
2. Print the public key for the targets:
   `journalctl -u wake-web -b | grep 'public key'` (no sudo needed).

### 2. Authelia rule

Add this to `access_control.rules` in
`/srv/docker/data/authelia/config/configuration.yml`, above any broader
`*.danteb.com` rule, then restart Authelia:

```yaml
- domain: wake.danteb.com
  subject: group:admins
  policy: two_factor
- domain: wake.danteb.com
  policy: deny
```

### 3. NPM proxy host

From `/srv/homeserver/docker`, run
[`scripts/setup-wake-web-proxy.sh`](../scripts/setup-wake-web-proxy.sh). It
refuses to continue unless all of these hold:

- Authelia's policy check gives admins `two_factor` and users `deny`.
- NPM's `authelia-authrequest.conf` overwrites `Remote-User`.
- NPM can reach `10.253.240.49:8787`.

It then creates the host through NPM's API, using the same credentials
`bmc-ip-monitor` already holds:

- Wildcard certificate, Force SSL, HSTS, HTTP/2 and Block Common Exploits on.
- WebSockets off.
- The Authelia snippets in Advanced.

Finally it runs `nginx -t`. To do it in the UI instead, create a proxy host
`wake.danteb.com` → `http://10.253.240.49:8787` with those settings and this
Advanced config:

```nginx
include /snippets/authelia-location.conf;
location / {
    include /snippets/proxy.conf;
    include /snippets/authelia-authrequest.conf;
    proxy_pass $forward_scheme://$server:$port;
}
```

A wake request stays open until the machine answers, up to wake-web's
`--wake-wait` (180 s by default). `proxy.conf` sets `proxy_read_timeout 360`,
which covers that. If the snippet ever drops below 180 s, lower
`WAKE_WEB_WAKE_WAIT` in the module to match.

### 4. BMC operator account

In the BMC web UI (`https://ipmi.danteb.com`), go to Settings → User
Management. Add a user `wake` with privilege **Operator** on LAN channel 1 and a
random 16-character password (the BMC's limit is 16 bytes). Operator can power
on but can't change BMC settings or users. It's used only by No-Face. ipmitool
asks for ADMINISTRATOR by default, so wake (v0.3.1 and later) passes
`-L OPERATOR`; `WAKE_IPMI_PRIVILEGE` overrides it.

### 5. No-Face: fallback

Tailscale is already running on No-Face (`100.94.21.37`, see
`install-tailscale.sh`), so only Serve and its certificate are new. In the
Tailscale admin console → DNS, make sure **MagicDNS** is on and enable
**HTTPS Certificates** (Serve needs both). Then, on No-Face, from the repo
checkout:

```bash
sudo bash macos/install/install-wake-web.sh
sudo -e /etc/wake-web/env   # WAKE_IPMI_USER=wake, IPMI_PASSWORD=...
sudo launchctl kickstart -k system/com.danteb.wake-web
```

The installer does the following:

- Installs `ipmitool`.
- Creates `_wakeweb`, which has no shell and no SSH.
- Installs the latest release, the wrapper and the plist, and starts it.
- Runs `tailscale serve --bg http://127.0.0.1:8787` and prints the Serve URL
  and No-Face's public key.

Rerun it to update. `--uninstall` removes it.
[`macos/DECISIONS.md`](../../macos/DECISIONS.md#wake-from-my-iphone-even-with-the-server-down)
lists every piece.

### 6. Target accounts

Each instance has its own passphrase-less key (wake runs SSH with
`BatchMode=yes`, so it can't prompt), and private keys never leave their host.
Every machine either instance checks or sleeps must authorize both keys, or
that machine's uptime shows as unknown and sleep fails. Add the public keys
with restrictions.
Sleep needs a shell command, so totoro and jiji can only restrict the source
address:

| Target | File | Line |
|---|---|---|
| totoro (`Dante`) | `C:\Users\Dante\.ssh\authorized_keys` (or `administrators_authorized_keys` if Dante is an admin) | `from="192.168.50.100,192.168.50.80",restrict <calcifer key>` and the same with the No-Face key |
| jiji (`deck`) | `~/.ssh/authorized_keys` | Same as totoro |
| No-Face (`dantebarbieri`), uptime only | `~/.ssh/authorized_keys` | `command="/usr/local/libexec/wake-uptime-probe",restrict,from="192.168.50.100" <calcifer key>` |
| calcifer (`danteb`), uptime only | `openssh.authorizedKeys.keys` in [`users.nix`](../../nixos/modules/users.nix) | `command="${wakeUptimeProbe}",restrict,from="192.168.50.80" <No-Face key>` |

Notes:

- The forced commands are scripts, so the key lines never change:
  [`macos/wake-web/wake-uptime-probe.sh`](../../macos/wake-web/wake-uptime-probe.sh),
  installed by the No-Face installer, and `wakeUptimeProbe` in `users.nix`.
  They print `<secs since boot> <secs since waking> boot|resume` and must
  match wake's uptime probes in
  [`src/presets.rs` at v0.4.0](https://github.com/dantebarbieri/wake/blob/v0.4.0/src/presets.rs).
  If a later wake changes one, update the script. An older format (total only)
  still works but leaves the time awake and `woke_from` unknown.
- wake pins its built-in host keys in a temporary `known_hosts`, so no
  `known_hosts` setup is needed. It writes that file to calcifer's
  `PrivateTmp` and to No-Face's private `TMPDIR`.
- `restrict` disables forwarding and PTYs, and wake uses `-T`.
- The calcifer line goes in Nix, like every other key there, once the No-Face
  key exists.

### 7. iPhone

The iPhone (`iphone171`) is already on the tailnet.

1. In Tailscale's settings, turn on **VPN On Demand**. Keeping it connected is
   simplest, since only tailnet traffic uses it (split tunnel, no exit node).
2. In Safari, open `https://wake.danteb.com` and sign in with Authelia. Then
   Share → **Add to Home Screen**.
3. Test the fallback once: open `https://no-face.tail6bd558.ts.net` in Safari.
   It should load without an Authelia prompt, and only while Tailscale is
   connected.

### 8. Machine pictures

Tiles show a built-in icon until you add your own pictures. Nothing is
committed here; the images live only on the two hosts. Name each file after the
machine id (`totoro`, `no-face`, `calcifer`, `jiji`), as `<id>.<ext>`, plus an
optional `<id>-asleep.<ext>`. `<ext>` can be `webp`, `png`, `jpg`, `jpeg` or
`gif`. Square images of at least 256×256 work best. Without an asleep picture,
an asleep machine shows the main one in grayscale. wake-web picks up changes on
the next refresh, with no restart.

| Host | Directory (root-owned, 0755) |
|---|---|
| calcifer | `/var/lib/wake-web-icons/` (created by the NixOS module) |
| No-Face | `/usr/local/share/wake-web/icons/` (created by the installer) |

Give both hosts the same files so the fallback looks the same. Copy the
pictures to each host (for example with `scp` into your home directory), then
install them there:

```sh
sudo install -m 0644 totoro.png totoro-asleep.png calcifer.webp … /var/lib/wake-web-icons/          # calcifer
sudo install -m 0644 totoro.png totoro-asleep.png calcifer.webp … /usr/local/share/wake-web/icons/  # No-Face
```

To remove a picture, delete its file.

## Verify

- From outside without a session, `curl -sI https://wake.danteb.com` should
  return a 302 to Authelia.
- From the LAN, `curl -m 3 http://192.168.50.100:8787` should time out
  (firewalled).
- On calcifer: `systemctl status wake-web`, and `journalctl -u wake-web`.
- Off the tailnet, `https://no-face.tail6bd558.ts.net` should not resolve.
  On it, the PWA lists the machines.
- wake skips IPMI for a machine that's already up, so test the BMC account
  directly on No-Face with wake's own arguments. This is a no-op while calcifer
  is on:
  ```bash
  sudo -u _wakeweb /bin/sh -c 'cd /; set -a; . /etc/wake-web/env; /opt/homebrew/bin/ipmitool -I lanplus -H 192.168.50.50 -U "$WAKE_IPMI_USER" -E -L OPERATOR chassis power on'
  ```
  It should print `Chassis Power Control: Up/On`.

## Rollback

- **calcifer:**
  1. Revert the module import and the flake input, then rebuild.
  2. Delete the NPM host and the Authelia rules.
  3. Remove the network from `compose.core.yml` and recreate NPM.
  4. Delete `/var/lib/wake-web` and `/var/lib/wake-web-icons`.
- **No-Face:** run `sudo bash macos/install/install-wake-web.sh --uninstall`,
  then follow its printed steps.
- **Everywhere:** delete the targets' key lines and the BMC operator account.
