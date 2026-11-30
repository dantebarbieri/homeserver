# homeserver

Monorepo for my NixOS-based home server infrastructure. 50+ Docker containers, NVIDIA RTX 2070 SUPER for transcoding/ML, ~66TB RAID6 XFS storage, reverse-proxied via [Nginx Proxy Manager](https://nginxproxymanager.com/) with [Authelia](https://www.authelia.com/) SSO.

## Services

| Category | Services |
|----------|----------|
| **Media** | Plex, Jellyfin, Komga, Komf, Suwayomi, Calibre-web, Audiobookshelf, Storyteller, BookBridge |
| **Starr** | Radarr, Sonarr, Lidarr, Bazarr, Prowlarr, Jellyseerr, Aurral, Tdarr, Recyclarr |
| **Downloads** | qBittorrent (via Gluetun VPN), SABnzbd, FlareSolverr |
| **Photos** | Immich |
| **Cloud** | Nextcloud |
| **Chat** | Matrix (Synapse + Element + LiveKit) |
| **Auth** | Authelia + LDAP |
| **Utilities** | Vaultwarden, Syncthing, ntfy, SearXNG |
| **Networking** | Nginx Proxy Manager, ddclient, Endlessh |
| **Gaming** | RomM, Minecraft, Satisfactory |
| **Dashboards** | Homepage, DashDot |

## Repository Layout

```
docker/              Docker Compose orchestration (18 category files)
nixos/               NixOS system configuration (flake + modules + Home Manager)
macos/               Isolated native Mac Studio compute and private transport
homepage/            Homepage dashboard YAML config
mail-config/         Optional legacy terminal mail/calendar config (not installed on server)
recyclarr-configs/   TRaSH Guides quality profiles for Sonarr/Radarr
production-configs/  Gitignored production config copies for debugging
```

## How It Works

**NixOS** is the declarative OS layer — it manages the Docker daemon, a daily auto-update timer, RAID/drive health monitoring, and SSH. Terminal mail/calendar tooling and its synchronization timer have been retired; existing data is preserved.

**Docker Compose** is the service orchestration layer. `docker-compose.yml` uses the `include:` directive to pull in self-contained category files (`compose.*.yml`). Each category can run independently. Services extend from shared base templates in `compose.common.yml`.

**Mac Studio** is an isolated compute companion for native speech, advisory models,
and a native Tdarr node that takes the CPU x265 encoding of TV episodes over from
the server (active since 2026-11-22: [the offload](docker/docs/TDARR-STUDIO.md)).
See [setup and rollout boundaries](macos/README.md);
working transport is not production media or subtitle cutover approval. Its
[intents and decisions](macos/DECISIONS.md) record what Dante wants, what an
agent chose and may be replaced, and where every piece lives.

**Daily auto-update** (04:00): a NixOS systemd timer pulls this repo and runs `docker compose pull && build && up -d`.

## Quick Start

```bash
# Clone
git clone git@github.com:dantebarbieri/homeserver.git
z homeserver

# Configure environment (see sample.env for all variables)
cp docker/sample.env docker/.env
# Edit docker/.env with your paths, credentials, and API keys

# Start everything
z docker
docker compose up -d

# Start a single service using the main index (preserves shared networks)
docker compose up -d plex

# Validate config
docker compose config
```

See [`CLAUDE.md`](CLAUDE.md) for detailed architecture documentation.

## Hardware admin portals

Use [modem.danteb.com](https://modem.danteb.com/) for the ARRIS S33,
[router.danteb.com](https://router.danteb.com/) for the ASUS GT-BE98 Pro,
and [ipmi.danteb.com](https://ipmi.danteb.com/) for the BMC. These public
URLs require an Authelia **admins** account and two factors, then the
device's own login. Tailscale is not required. NPM verifies the modem's
and router's TLS identities separately from the browser-facing wildcard
certificate. See [trust, recovery and renewal](docker/docs/DEVICE-ADMIN.md).

## Tailscale remote access

Hosted Tailscale replaces the server-as-VPN-gateway dependency: install and
authenticate a client on **calcifer**, **no-face**, **Windows**, and each
remote phone/laptop, all in the same tailnet. It is split-tunnel access,
not an exit node: ordinary internet traffic stays on the client's network.

If calcifer or SSO is down, No-Face still routes directly to the
[ASUS router](https://192.168.50.1:8443/Main_Login.asp?redirct=false).
Use the numeric address for DNS-independent recovery; `router.home.arpa`
is not in the HTTPS certificate. `redirct=false` keeps the login page
from switching to `www.asusrouter.com`. Direct access presents the router's
own certificate, not NPM's.

For the [cable modem over Tailscale](https://192.168.100.1/Login.html),
bookmark that exact HTTPS URL: the modem's root page redirects to plain
HTTP.

- **calcifer:** native NixOS daemon, managed by
  [`nixos/modules/tailscale.nix`](nixos/modules/tailscale.nix); after deployment,
  run `sudo tailscale up --accept-dns=false --accept-routes=false --ssh=false`
  and complete browser login. Explicit flags preserve existing DNS and
  key-only SSH on port 28 during first enrollment.
- **no-face:** boot-time `tailscaled` plus `wake`; see
  [`macos/DECISIONS.md`](macos/DECISIONS.md) for the installed paths and
  startup details. It advertises three single-host subnet routes, each
  approved on the Tailscale Machines page: `192.168.50.50/32` (the BMC),
  `192.168.50.1/32` (the ASUS router) and `192.168.100.1/32` (the ARRIS
  SURFboard S33 cable modem). No other LAN address is routed. FileVault
  must be unlocked after a cold boot before any macOS daemon can run.
- **Windows:** install the official `Tailscale.Tailscale` WinGet package,
  sign in, then run `tailscale set --unattended=true`. The automatic
  Tailscale service must stay running when the Windows user signs out so
  RDP is available at the login screen. Keep Windows authentication and its
  RDP firewall rules; do not expose port 3389 on the internet.
- **jiji:** native Linux static binaries and a boot-time systemd service,
  without unlocking SteamOS's root filesystem. Keeps LAN DNS and ordinary
  key-only SSH (`--accept-dns=false --accept-routes=false --ssh=false`);
  see [Jiji's inventory](#jiji-steamos-by-hand).

In the hosted admin console, disable key expiry for trusted infrastructure
nodes that must remain reachable unattended (revoke lost devices promptly).
Restrict tailnet access to your administrator identity/devices. Do not make
calcifer's AdGuard the tailnet's sole global DNS server: recovery should
work without it. MagicDNS is on, so clients that accept Tailscale DNS (the
Windows/macOS/phone default) reach `no-face`, `calcifer` and `dante-pc` by
name, or as `<name>.<tailnet>.ts.net`. The same name works at home: peers on
the LAN connect directly, not through a relay. calcifer and No-Face do not
accept Tailscale DNS, so use the numeric addresses from `tailscale ip -4`
there.

The existing tailnet split-DNS rule for `home.arpa` uses No-Face
(`100.94.21.37:53`). Its dedicated dnsmasq configuration,
`/etc/tailnet-dns.conf`, returns the native Tailscale addresses for
`calcifer`, `no-face`, `totoro`, `okkoto` and `jiji` under that suffix.
AdGuard independently returns LAN addresses. Keep **Use Tailscale DNS**
enabled on remote clients; existing saved profiles can use the same name
on either network. This DNS service depends on No-Face, not calcifer;
keep the native MagicDNS name or Tailscale IP as a fallback.

From a remote client on cellular or another network, with only Tailscale
connected, verify:

1. SSH to calcifer's Tailscale IP on port 28 and no-face's on port 22,
   using their normal accounts and keys.
2. RDP to Windows's Tailscale IP. Windows must be awake; Tailscale is not
   a Wake-on-LAN broadcast tunnel.
3. Open `https://192.168.50.50` through No-Face's approved route. Use the
   BMC's own credentials and expect its existing self-signed certificate.
   `ipmi.danteb.com` still depends on calcifer's NPM/Authelia and is **not**
   the recovery path.
4. Open the router and modem bookmarks above through No-Face's other two
   routes.
5. SSH to no-face and use `wake pc` when the PC is intentionally
   asleep. This sends the magic packet locally on the LAN.

The modem presents its own ARRIS device certificate, which never matches
`192.168.100.1`, so every browser warns. Before accepting the warning,
check that the certificate's SHA-256 fingerprint is
`59:FE:5C:BE:68:03:7A:84:EC:E4:AA:50:0D:8D:6D:CC:4F:C9:25:13:F8:22:DB:DC:14:25:D3:1F:9B:DA:D5:87`
(checked 2026-11-26; a modem firmware update may legitimately replace it).
The modem's own password is still required. Repeated failed logins lock its
web user until the modem reboots; a reboot drops the home internet and with
it this remote path. Unlike the public portals, these numeric recovery
URLs do not depend on calcifer, NPM or Authelia.

On Linux remote clients, enable route acceptance with
`sudo tailscale set --accept-routes=true`; Windows/macOS normally accept
routes by default. Checking these addresses from a machine already on the
home LAN does not by itself prove subnet routing works. Do not shut down
calcifer just to test it without a planned maintenance window.

## LAN reservations and names

Reservations are made by hand on the ASUS router (LAN → DHCP Server → Manual
Assignment) and local names are AdGuard DNS rewrites under `home.arpa`
(AdGuard UI → Filters → DNS rewrites). Neither is stored in Git. Dante's
convention for new reservations: a wireless NIC takes `**9`, a wired NIC `**8`.

| Device | Reservation | Name | Notes |
|---|---|---|---|
| **jiji** (Steam Machine) | `192.168.50.9` | `jiji.home.arpa` | Wi-Fi NIC `5C:BA:75:EA:85:9B`. Key-only SSH as `deck`; custom fastfetch logo ([below](#jiji-steamos-by-hand)); Wi-Fi wake from sleep ([below](#sleep-and-wake)) |

The Studio's reservation and names are in [`macos/DECISIONS.md`](macos/DECISIONS.md).
A new reservation applies when the device next renews its lease or reconnects.

### Jiji (SteamOS) by hand

Nothing here needs Developer Mode, but enabling SSH needed Desktop Mode once
(Konsole: `passwd`, then `sudo systemctl enable --now sshd`). SteamOS's root is
still read-only; `/etc` is an overlay kept in `/var/lib/overlays/etc/upper`.
The setup uses the writable `/etc`, `/var` and `/home` locations instead
of modifying `/usr`; recheck the services after SteamOS upgrades.

| Piece | Where | Remove |
|---|---|---|
| sshd enabled | `systemctl enable sshd` (in the `/etc` overlay) | `sudo systemctl disable --now sshd` |
| Key-only login | `/etc/ssh/sshd_config.d/10-key-only.conf` (`PasswordAuthentication no`) | delete it, `sudo systemctl reload sshd` |
| Sudo password feedback | `/etc/sudoers.d/90-deck-pwfeedback`: `Defaults:deck pwfeedback` (root-owned, mode `0440`) | `sudo rm /etc/sudoers.d/90-deck-pwfeedback`, then `sudo visudo -c` |
| Admin keys | `~deck/.ssh/authorized_keys`: the eight admin keys declared in [`users.nix`](nixos/modules/users.nix), plus Calcifer's `~danteb/.ssh/id_ed25519.pub`; existing restrictions preserved | delete the relevant line |
| Tailscale binaries | Official static release in `/var/lib/tailscale-bin/{tailscale,tailscaled}`; CLI symlink `~deck/.local/bin/tailscale` | stop the service, remove these files |
| Tailscale service and state | `/etc/systemd/system/tailscaled.service`, enabled at boot; root-only `/var/lib/tailscale/` state | `sudo /var/lib/tailscale-bin/tailscale logout`, disable the service, delete its unit/state and remove the machine from the tailnet |
| Tailnet DNS | No-Face's `/etc/tailnet-dns.conf`: `host-record=jiji.home.arpa,100.105.146.77` | remove that record and restart `com.danteb.tailnet-dns` |
| Wi-Fi wake | Saved NetworkManager Wi-Fi profile: `802-11-wireless.wake-on-wlan=magic` | restore `default` and reapply the profile ([below](#sleep-and-wake)) |
| fastfetch | official release binary in `~deck/.local/bin/fastfetch` | delete it |
| Logo and config | `~deck/.config/fastfetch/{jiji.txt,config.jsonc}` (truecolor `file-raw`, 34×28) | delete the folder |
| Launch | `~deck/.bashrc` block between `>>> jiji fastfetch >>>` markers: first interactive shell, logo on top below 108 columns | delete the block |

`deck`'s password is still needed for `sudo`; its prompt shows asterisks in
local terminals and SSH sessions with a TTY (`ssh -t`). The deck-only
`pwfeedback` rule was validated with `visudo` before and after installation;
it changes password display, not authorization. On the Mac, `ssh jiji` is
a `Host jiji` entry in `~/.ssh/config` with `HostKeyAlias jiji`.

Keep the built-in `deck` username: SteamOS update authorization and the
developer service refer to it explicitly. From other clients use
`ssh deck@jiji.home.arpa` (port 22). In iPhone Termius, select the existing
iPhone key, which is already in the admin key list. Private keys stay on
their originating devices; Tailscale SSH is not enabled.
Calcifer and Totoro also have Jiji's verified host key in their
`~/.ssh/known_hosts` for `jiji`, `jiji.home.arpa` and its LAN IP.

The key list is a snapshot, not automatically synchronized with NixOS.
When adding or revoking an admin key, update Jiji too. The Studio key
retains its LAN-only restriction; service/tunnel keys are not admin keys.
The pre-expansion backup is `~deck/.ssh/authorized_keys.before-jiji-devices`.

Tailscale was installed from the checksum-verified `1.104.7` amd64 static
release. It is not managed by pacman or updated automatically: verify a new
official release, replace the two root-owned binaries, then restart
`tailscaled`. The service follows the upstream static-release unit with
binary paths moved under `/var/lib`, leaving `/usr` untouched. Verify it
after SteamOS upgrades; a working service now is not a future-update test.
Re-enrolling Jiji with a different Tailscale IP also requires updating the
No-Face DNS record. Disable node key expiry in the Tailscale admin console
if unattended access must not require periodic re-authentication.

#### Sleep and wake

Jiji keeps SteamOS's normal sleep and HDMI-CEC behavior. Wi-Fi magic packets
add a wake source without changing idle sleep timers or adding scheduled jobs;
the front light bar has its
own brightness and colour setting (Settings → Customization, per Valve's
[Steam Machine LED page](https://help.steampowered.com/en/faqs/view/6945-03B8-1EC9-0237)).

While asleep, SSH and Tailscale cannot answer even though their services are
enabled. The Wi-Fi adapter can still listen for a magic packet and resume
the system. Jiji's Qualcomm QCNFA765 (`ath11k_pci`) successfully woke from
`s2idle` on 2026-11-29, including after a reboot: SSH answered about one
second after the packet, and the boot ID stayed unchanged across sleep.
No Ethernet cable or keep-awake workaround is needed. One router setting is
needed: group key rotation on the 6 GHz radios is turned off (below).

**Router: no group key rotation on 6 GHz.** A sleeping Wi-Fi client has to
stay associated for a magic packet to reach it. The router used to rotate
the broadcast (group) key hourly, and Jiji did not complete that handshake
while asleep. Its log showed `wl1.1: Deauth_ind 5C:BA:75:EA:85:9B, …
reason: Group key update timeout (10)` 15 minutes into a 2-hour sleep, at
the first rotation; after that no magic packet could reach Jiji. This
identifies the lost association, not whether the adapter powered off or why
its rekey offload failed. Earlier short tests crossed no rotation and woke;
Ethernet has no Wi-Fi association or key to lose. On 2026-11-29 the interval
was set to `0` (no periodic rotation) on both
6 GHz radios over the router's SSH (`ssh router`, port 2882). With
Smart Connect and the main SSID managed as an SDN network, the web UI hides
this field and its Save skips it:

```bash
for k in wl1 wl1.1 wl2 wl2.1; do nvram set ${k}_wpa_gtk_rekey=0; done
nvram commit
service restart_wireless   # restarts Wi-Fi; no router reboot (uptime continued)
grep -E '^(bss|ssid|wpa_group_rekey)=' /tmp/wl1_hapd.conf /tmp/wl2_hapd.conf
```

The post-restart readback showed `wpa_group_rekey=0` for `Aggies R Us` on
both `wl1.1` and `wl2.1`, in the configuration files used by the running
hostapd processes. hostapd starts no periodic rekey timer at 0. This disables
periodic group-key refresh for all clients on these 6 GHz radios, not just
Jiji. To undo, set `3600` (the previous value) and restart Wi-Fi again.
The 2.4/5 GHz radios (`wl0`, `wl3`) still rotate hourly. Check
the setting after router firmware updates. Router syslog (`/jffs/syslog.log`,
CST) shows each client's deauth reason via `wlceventd`.

The setting is saved on the Wi-Fi connection, not just applied with `iw`.
To reproduce it on an awake Jiji:

```bash
profile=$(nmcli -g GENERAL.CON-UUID device show wlan0)
sudo nmcli connection modify uuid "$profile" 802-11-wireless.wake-on-wlan magic
sudo nmcli device reapply wlan0
nmcli -f 802-11-wireless.wake-on-wlan connection show uuid "$profile"
iw phy phy0 wowlan show
cat /sys/class/net/wlan0/device/power/wakeup
```

The checks should show `0x8 (magic)`, magic-packet wake enabled, and `enabled`.
These survived the reboot automatically; no sysfs startup script or extra
service was needed. To undo, run the same modify command with `default`
instead of `magic`, then reapply. This is per connection: configure a new
Wi-Fi profile separately and recheck after SteamOS upgrades.

Run `wake jiji` directly on Okkoto, Totoro, calcifer or No-Face when on the
home LAN. From away, SSH into an awake LAN machine to send the broadcast;
Tailscale itself doesn't forward it. The wake check only needs Jiji's SSH
port to answer; it does not log in.

```bash
wake jiji                  # wake over Wi-Fi and wait for SSH
ssh calcifer 'wake jiji'   # away from home: calcifer is one possible LAN sender
wake jiji --sleep          # ask Steam to sleep over SSH as deck@jiji.home.arpa
```

The sleep command needs an authorized SSH key and access to
`jiji.home.arpa`; no `Host jiji` alias is needed. Starting in 0.1.7, it asks
the running Steam client to handle `steam://shortpowerpress`. It checks for
`deck`'s Steam process and `~/.steam/steam.pipe`, then runs the launcher as
a transient user service. No sudo password is needed and there is no fallback
to `systemctl suspend`. Success means the launcher exited successfully, not
that Jiji is asleep: Steam can defer sleep, for example to finish downloads.
If SSH disconnects before returning a status, the result is unconfirmed.

**If Jiji wakes without a packet:** Check the kernel's record on Jiji:
`journalctl -b -k -g 'PM: suspend (entry|exit)' -o short-iso`. No new entry
after a sleep request is different from entering sleep and waking immediately.
On November 29, Steam's idle timer suspended Jiji at 16:15:54 CST; it stayed
asleep until 17:31:22. A Steam short-power-press trial also stayed asleep
with the TV initially on, but another entered `s2idle` at 18:22:31 and exited
at 18:22:33 before a test packet was sent. IRQ 1 (`i8042`) and a CEC timeout after resume are
consistent with an embedded controller wake, but do not identify which device
initiated it. A later trial resumed after 20m 33s without a test packet; the
cause is unknown. Sleep timers and HDMI-CEC settings are unchanged. Network
wakes also turned on the TV during short tests.

**Verified direct Wi-Fi wakes** (Jiji's Ethernet disconnected):

| LAN sender | Time Jiji stayed asleep | Time until SSH answered, as reported by `wake` |
|---|---:|---:|
| No-Face | 1h 12m 31s, past the former hourly rekey interval | 1.0s |
| Totoro | 2m 4s | 1.0s |
| Okkoto | 11h 28m 35s overnight | 1.1s |

For the overnight trial, Jiji's kernel logged a single `s2idle` entry at
20:33:31 CST on November 29, 2026 and exit at 08:02:06 on November 30 in
the same boot. SSH timed out before Okkoto ran `wake jiji`.

Calcifer booted with `wake` 0.1.8 and the correct LAN broadcast route, but
its direct wake remains unverified. In both attempts on November 30, the
Steam sleep launcher returned success, SSH stayed up and the kernel logged
no new suspend entry. Calcifer therefore sent no wake packet. Waking Jiji
from shutdown also remains untested. If Jiji does not wake, use the front
button, controller or TV's CEC wake before connecting.

On senders without the `jiji` preset (before 0.1.5), use
`wake 5C:BA:75:EA:85:9B --check 192.168.50.9:22 --wait 60`.
Versions 0.1.5–0.1.6 use the older sudo/systemctl sleep path.

## Wake machines on the LAN

[`wake`](https://github.com/dantebarbieri/wake) sends Wake-on-LAN magic
packets to the machines in the house. It is installed on calcifer (from the
flake input in `nixos/flake.nix`, via `nixos/modules/users.nix`), No-Face,
Okkoto and the Windows PC, and skips the machine it runs on when waking.
Over Tailscale, SSH to No-Face to wake the PC even while calcifer is down.

```bash
wake pc            # send and wait for RDP (default: up to 240 s)
wake pc -W         # send one burst without waiting
wake all -w 60     # every other machine
wake status        # which machines are up
wake list          # presets in 0.1.5+: totoro (pc), no-face, calcifer, jiji
```

- **pc** (`74:56:3C:B4:F5:4E`, RDP on `192.168.50.180:3389`): its **Ethernet
  cable must be connected**; the wired adapter can't receive a magic packet
  while unplugged, even if RDP works over Wi-Fi.
- **no-face** wakes only from sleep (Apple Silicon can't be woken from
  shutdown), and it is set never to sleep, so this is rarely needed.
- **calcifer** gets the packet on both bonded NICs' permanent MACs. The
  `wake-on-lan` unit in `nixos/modules/networking.nix` arms WoL on them at
  boot; check it with `systemctl status wake-on-lan`, since X550 support
  depends on the card. If `WAKE_IPMI_USER` and `IPMI_PASSWORD` are set (in
  `~/.zshrc.local`, never in the repo) and `ipmitool` is installed, `wake
  calcifer` also asks the BMC for `chassis power on`.

`wake` checks the machine's port first and skips one that already answers
(`--force` sends anyway). The target MAC is repeated in the UDP payload sent
to the LAN broadcast `192.168.50.255:9`; no port forwarding is needed. From
0.1.8, while waiting for a port to answer, `wake` repeats its three-packet
burst about every two seconds until the target answers or the wait expires.
`-W` sends only the initial burst. See the
[wake README](https://github.com/dantebarbieri/wake#readme) for presets and
installers. macOS and Windows copies update themselves daily; calcifer gets
the pinned version when its new NixOS generation is activated.

## Starr installer hosting

For a fresh Linux server without NixOS, use the independent public
[Starr installer source](https://github.com/dantebarbieri/starr-installer) and
[installer documentation](https://github.com/dantebarbieri/starr-installer#readme).
The [hosted guide and command builder](https://starr.danteb.com) is live and
serves `/i`, `/install.sh` and `/install.py`.

This repository only hosts the installer using
`ghcr.io/dantebarbieri/starr-installer:latest`. Required checks and gated image
publication belong to the installer repository. The image is publicly pullable,
and the existing homeserver updater pulls new published images. The image bundles its
source and public profile snapshot at `/source` (`SOURCE_ROOT`); the authoritative
Recyclarr profiles remain here in `recyclarr-configs/`. There are no runtime
source/profile mounts, Docker socket access, or host ports. The image's own
entrypoint runs as UID/GID 65534 with a read-only filesystem.

For subsequent deployments, use the main Compose entry point and retain the
production project name (`compose`), so NPM and `starr` share the existing proxy
network. Do not deploy the websites category file independently:

```bash
z /srv/homeserver/docker
docker compose --project-name compose pull starr
docker compose --project-name compose up -d --no-deps --wait starr
```

Nginx Proxy Manager routes `starr.danteb.com` to HTTP upstream `starr:8080`
using the existing wildcard TLS certificate, Force SSL and Block Common Exploits.
Keep `PUBLIC_URL` set to
`https://starr.danteb.com`. Do not add Authelia or a login access list: the guide
and installer downloads are intentionally public, read-only resources with no
accounts or privileged API. Health checks use `/healthz`; Homepage's Development
group includes Starr Installer and monitors that URL and the `starr` container.
No NixOS, router or firewall changes are
needed because NPM provides the existing HTTPS ingress.

For music, see [Lidarr + Plexamp](docker/docs/MUSIC.md): a shared FLAC library,
lossless download stores, and iPhone/Windows/macOS playback using the existing
Plex server.
