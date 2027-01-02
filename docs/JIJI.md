# Jiji (Steam Machine)

Jiji runs SteamOS and is set up by hand. Its DHCP reservation is in the
[README](../README.md#lan-reservations-and-names); its `home.arpa` tailnet record and
Dante's intents for it are in [`macos/DECISIONS.md`](../macos/DECISIONS.md).
These notes were recorded from 2026-11-28 to 2026-11-30; recheck after SteamOS,
router firmware or `wake` updates.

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
| Admin keys | `~deck/.ssh/authorized_keys`: the eight admin keys declared in [`users.nix`](../nixos/modules/users.nix), plus Calcifer's `~danteb/.ssh/id_ed25519.pub`; existing restrictions preserved | delete the relevant line |
| Tailscale binaries | Official static release in `/var/lib/tailscale-bin/{tailscale,tailscaled}`; CLI symlink `~deck/.local/bin/tailscale` | stop the service, remove these files |
| Tailscale service and state | `/etc/systemd/system/tailscaled.service`, enabled at boot; root-only `/var/lib/tailscale/` state | `sudo /var/lib/tailscale-bin/tailscale logout`, disable the service, delete its unit/state and remove the machine from the tailnet |
| Tailnet DNS | No-Face's `/etc/tailnet-dns.conf`: `host-record=jiji.home.arpa,100.105.146.77` | remove that record and restart `com.danteb.tailnet-dns` |
| Wi-Fi wake | Saved NetworkManager Wi-Fi profile: `802-11-wireless.wake-on-wlan=magic` | restore `default` and reapply the profile ([below](#sleep-and-wake)) |
| fastfetch | official release binary in `~deck/.local/bin/fastfetch` | delete it |
| Logo and config | `~deck/.config/fastfetch/{jiji.txt,config.jsonc}` (truecolor `file-raw`, 34×28) | delete the folder |
| Launch | `~deck/.bashrc` block between `>>> jiji fastfetch >>>` markers: first interactive shell, logo on top below 108 columns | delete the block |
| Ghostty SSH colours | `~deck/.config/ghibli/ssh-theme.bash`, `~deck/.config/ghostty/themes/`, and the `~deck/.bashrc` block between `>>> ghostty ssh theme >>>` markers ([below](#ghostty-ssh-colours)) | delete the files and the block |
| Ghostty terminal type | `~deck/.terminfo/{x/xterm-ghostty,g/ghostty}` | delete the folder |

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

## Ghostty SSH colours

`ssh` in an interactive shell on Jiji recolours the Ghostty tab for the next
host, then restores Jiji's own theme on exit. It is the bash port of the wrapper
described in [`nixos/README.md`](../nixos/README.md#ghostty-ssh-colours). Jiji
has no SSH key of its own, so hopping onwards needs agent forwarding
(`ssh -A jiji`).

To install or update it, run this from a clone of this repository:

```bash
ssh jiji 'mkdir -p ~/.config/ghibli ~/.config/ghostty/themes'
scp nixos/home/ghostty/themes/* jiji:.config/ghostty/themes/
scp nixos/home/ghostty/ssh-theme.bash jiji:.config/ghibli/
```

Then, the first time only, add this to `~deck/.bashrc`:

```bash
# >>> ghostty ssh theme >>>
[[ -r ~/.config/ghibli/ssh-theme.bash ]] && . ~/.config/ghibli/ssh-theme.bash
# <<< ghostty ssh theme <<<
```

SteamOS 3.9.10 has no `xterm-ghostty` terminfo entry, which can break Backspace
and screen clearing. Install it in `deck`'s home from a Mac with Ghostty:

```bash
TERMINFO=/Applications/Ghostty.app/Contents/Resources/terminfo \
  infocmp -x xterm-ghostty | ssh jiji 'tic -x -o ~/.terminfo -'
```

The colour files survived the 3.9.8 to 3.9.10 update on 2027-01-01. The terminfo
entry was added after it.

## Sleep and wake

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

