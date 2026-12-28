# Mac Studio: intents, decisions and inventory

macOS setup is not declarative like `nixos/`: nothing rebuilds the Studio from
this repository, and hand-made changes are easy to lose track of. This file is
the Studio's record of **what Dante wants**, **how that is met today** and
**where every piece lives**, so any future agent (on the Windows PC, the Studio,
a MacBook or elsewhere) can audit, rebuild, improve or remove it. Update it in
the same change as any Studio change. Server cooling and hardware are in
[`docs/SERVER-COOLING.md`](../docs/SERVER-COOLING.md).

## How to read this

- **Intent** is Dante's goal and the actual requirement. His requests were
  mostly basic; they are kept close to his words.
- **Current** describes how the intent is met today. Unless marked *Dante*, an
  agent chose it and it is not a requirement. Replace it whenever something
  better meets the intent: remove the old pieces instead of layering on top,
  then update this file.
- Approval of an agent-offered implementation does not make that mechanism
  an enduring requirement. Dante clarified this for service isolation and
  container tooling: the goals are secure services and suitable container
  management, not a particular account, tunnel or runtime.

> "If in the future, an agent can better solve one of my requests, it should be
> allowed to clean up your work without feeling like I had my heart set on doing
> it that specific way." (Dante)

Operational detail: [`README.md`](README.md) (worker account, transport, Tdarr
install), [`ai/README.md`](ai/README.md) and [`ai/SPEECH.md`](ai/SPEECH.md)
(speech services and models), [`docker/docs/TDARR.md`](../docker/docs/TDARR.md).

## Portable coding guidance

**Intent** (*Dante*, 2026-12-10): consolidate the homeserver's Copilot/Claude
guidance for OpenCode as well, including the user-level setup on TOTORO and
No-Face, without retiring either existing harness or changing active services.

**Current:** repository instructions are rooted in `AGENTS.md` with scoped
files and native import adapters; shared development skills use `.agents/skills`.
On No-Face, the personal Python/uv preference is
`~/.copilot/portable/AGENTS.md`, imported by `~/.copilot/copilot-instructions.md`
and `~/.claude/CLAUDE.md`. OpenCode's existing
`~/.config/opencode/opencode.json` adds only an `instructions` reference to that
same source. The Copilot-contained location accommodates its user import
boundary without requiring Windows symlink privileges or a synchronization
service.

Provider credentials, model selection, web search, helper question permissions,
and launch services are unchanged. Conversation contents are retained; the
later disposable-chat cleanup below uses native archival. Mirklurk's Windows
workflow remains on TOTORO. See the [harness inventory, discovery checks and
limits](../docs/AGENT-HARNESSES.md), including Claude's nested-start import
approval and the separate Windows Claude authentication issue.

**Remove/restore:** the exact-file backup and hash manifest are under
`~/.agent-harness-backups/20261210-portable/` on each host. Remove only the new
instruction references/files, or restore unchanged targets from their backups;
retain later edits such as a user-added Browse MCP entry. No shared server
restart is necessary just to undo these instruction files.

### Editable projects and worktrees

**Intent** (*Dante*, 2026-12-10): use OpenCode's normal project/worktree workflow,
prepare homeserver first by reusing its existing clone, and default new coding
sessions to isolated worktrees. Choose the directory on technical merits, not
just because it was used before.

**Current:** `/Users/dantebarbieri/src/homeserver` is the canonical clone and a
registered native OpenCode Git project. Its location is writable, local and
outside synced folders/reference caches, with no symlink or dataless directory
indirection. `~/Developer` would be equally valid; relocation has no technical
benefit. The clean, idle `main` was fetched and fast-forwarded to `origin/main`.
Native managed worktrees retain their default location under
`~/.local/share/opencode/worktree/`; no sync job or wrapper was installed.

Dante confirmed **New worktree** as the Windows desktop's default environment.
That preference is client-local. The native iPhone 1.0.2 settings shown in his
screenshots have no equivalent default. Dante also wants to start tasks from
the phone, not only resume desktop sessions. Native OpenCode-only guidance now
lives at `~/.config/opencode/AGENTS.md`: an editing task in a canonical Git
checkout fetches, creates a native worktree, moves its own session at a safe
boundary, and branches from the freshly fetched remote default before editing.
Read-only questions can stay put; dirty/busy canonical checkouts and existing
task worktrees must not be pulled/reset. Cleanup is offered, not forced.
The shared personal Python guidance and repository instructions are unchanged.
Phone settings and pre-existing user session locations were not changed.
See the [normal Git workflow and
verification](../docs/AGENT-HARNESSES.md#no-face-projects-and-native-worktrees).

**Undo:** restore the desktop's default environment to **Last used per project**
in its native Preferences UI if desired. The clone was not relocated, and
there is no new background service to remove. The phone-rule manifest is in
`~/.agent-harness-backups/20261210-phone-workflow/`; its native `AGENTS.md` was
new, so remove only that file if its installed hash still matches. One bounded
agent check verified the phone-started editing flow; all check worktrees and
branches were removed and their sessions archived.

**Project cleanup:** keep `homeserver` and the `dantebarbieri` home project for
repo work and general chats respectively. Seven fixture chats were archived,
and `/private/tmp/opencode-client-check.NMpWvo` (two clean stub repos and the
report Dante explicitly chose to delete) was removed. Server records await
OpenCode's native missing-directory sweep; desktop **Close** is separate,
client-local hiding. Native iPhone manual hiding remains unverified. Keep the
real OpenCode configuration, private backups and OS temporary root intact.

## The machine and how to reach it

Dante bought this Mac Studio as a compute companion for the homeserver.

> **Reinstalled 2026-11-21 as `No-Face`** (*Dante*: new hardware, fresh
> macOS install, new admin account). Restored and verified end to end that
> night: hostname, SSH, DNS, shell, the `_studio` worker and its tool ACLs,
> Ollama with `qwen3.5:9b-q4_K_M` and `qwen3:8b`, the Whisper adapter with
> both pinned models and the `mlx-whisper` CLI, the `_bazarr`/`_arrmaint`
> forwarding accounts, and the server's two tunnels (re-pinned host key;
> previous `known_hosts` kept as `known_hosts.before-no-face-20261121`). New:
> [Tailscale BMC route and `wake`](#tailnet-lan-admin-routes-and-wake).
> The Tdarr tunnel and disabled native node were restored the following day
> ([current status](#offload-video-encoding-tdarr)); historical mount and
> canary results are not evidence for this install. The benchmark/comparison
> files under `~/Services/ai-staging` were lost with the old disk.
>
> A temporary non-admin `copilot` account with passwordless sudo
> (`/etc/sudoers.d/zz-copilot-temp`, member of `com.apple.access_ssh`) did
> the overnight work; Dante removed it the same night.

| | |
|---|---|
| Hardware | Mac Studio (`Mac17,14`, MHL64LL/A): Apple M5 Max, 18-core CPU, 36 GB unified memory, 512 GB SSD |
| OS | macOS 27.2.1, FileVault off (*Dante*, so it can restart unattended) |
| Names | `ComputerName` and `LocalHostName` `No-Face` (Apple's mixed-case style, *Dante*); `HostName` left unset as on a fresh install. Part of Dante's Ghibli naming theme |
| Network | Ethernet `BC:89:C1:E2:01:2B`; router DHCP reservation `192.168.50.80` (*Dante*); DNS name `no-face.home.arpa`, with `ai-studio.home.arpa` kept as a transitional CNAME to it |
| Admin account | `dantebarbieri`. Membership in macOS's `admin` group is what grants sudo; macOS does not use `wheel` for that |
| Remote access | SSH (port 22) and Screen Sharing (VNC, port 5900), both enabled by *Dante* |

| From | How | Key |
|---|---|---|
| Windows PC | `ssh no-face` (or `ssh ai-studio`) -> MagicDNS `no-face.tail6bd558.ts.net`, or `no-face.local` while the PC's Tailscale is stopped; `HostKeyAlias no-face` | `~/.ssh/id_ed25519` |
| MacBook Pro | Not yet updated for the reinstall | The MacBook's own key |
| Homeserver (`danteb`) | `ssh studio` (or `ssh no-face`) -> `no-face.home.arpa`, `HostKeyAlias no-face` | `~/.ssh/id_ed25519_studio` |
| Studio | `ssh homeserver` -> `homeserver.home.arpa` (port 28) | `~/.ssh/id_ed25519` (`dantebarbieri@no-face`) |

## Facts any replacement must handle

- **Tdarr's free tier ignores node tags and library exclusions** (they are Pro
  features; the API stores them anyway). Any node on the shared production
  controller can be given any library's work, so isolation has to come from
  flows, worker limits and library schedules
  ([details](#offload-video-encoding-tdarr)).
- Only the validated production flow may replace original media.
- Tdarr reports, node configs and backups can contain credentials. Never print
  or commit them.
- FileVault is off, so LaunchDaemons should start after a power loss without
  anyone unlocking the disk. LaunchAgents still wait for `dantebarbieri` to log
  in; automatic login is not set up.
- Assume any router setting change reboots the router.
- On the server, never run `docker compose -f compose.<category>.yml up`.

## Headless, and back on its own after power loss

**Intent:** run without a monitor or keyboard, managed remotely, at a stable
address.

**Current**

- Remote Login (SSH), Screen Sharing and the DHCP reservation (*Dante*).
  Remote Management (Apple Remote Desktop) is not needed.
- Power (*Dante*): Energy → "Start up when power is connected" is set to
  **After power failure**. `pmset -g` shows it as `autorestart 1` with
  `autorestartatconnect 0` (checked 2026-12-02; an earlier note here claimed
  the reverse). That starts the Mac when power returns after an outage, which
  meets the intent. **Always** (`autorestartatconnect 1`) would also start it
  whenever power is reconnected after a deliberate shutdown
  ([Apple](https://support.apple.com/125517)); it is not needed.
  `sleep 0` and `womp 1` keep it awake and wakeable.
- FileVault is **off** (*Dante*, confirmed 2026-12-28; `fdesetup status`
  agrees): this is a headless server at home, and with it on a cold boot would
  wait for someone to unlock the disk. Don't turn it back on without asking him.
  Automatic login is not configured, so user LaunchAgents such as the shared
  OpenCode server start only after `dantebarbieri` logs in, for example over
  Screen Sharing. **A full power loss has not been tested in this state.**
- 2026-11-14: a loose power cable cut the Studio's power (a hard power loss, not
  a shutdown) while the Tdarr offload was being prepared. After the cable was
  re-seated it stayed off the network (no ping, SSH or Screen Sharing) for
  hours; after a forced shutdown the status light pulsed white, Apple's sleep
  indicator. Whether it was waiting at a FileVault unlock was never
  confirmed. Secure the power connection (a UPS would also ride out an outage):
  an unplanned power loss may still need someone at the machine, and how the
  offload behaves while the Studio is gone is an open check (see
  [Offload](#offload-video-encoding-tdarr)).

## SSH should be secure

**Intent:** "SSH should be secure" (Dante's examples: no password or root
login), and convenient: the keys allowed on the server may reach the Studio.
Follow current best practice; the mechanisms below are today's choice, not the
requirement.

**Current**

- [`admin/000-studio-hardening.conf`](admin/000-studio-hardening.conf) in
  `/etc/ssh/sshd_config.d/`: public keys only, no root login. It leaves Apple's
  `100-macos.conf` and PAM alone. The `000-` prefix wins because sshd keeps the
  first value it reads. macOS starts sshd per connection, so new logins use it;
  keep an existing session open while testing:

  ```sh
  sudo install -o root -g wheel -m 644 admin/000-studio-hardening.conf /etc/ssh/sshd_config.d/
  sudo sshd -t && sudo sshd -T | grep -E '^(permitrootlogin|passwordauthentication|kbdinteractiveauthentication|authenticationmethods|usepam) '
  ```

- `~/.ssh/authorized_keys` is a one-time copy of the server's keys from
  `nixos/modules/users.nix` (*Dante* wanted the same set). Nothing syncs them.
  The `WorkPC` and retired `DESKTOP-DD5K2PO` keys are no longer on the Studio
  (checked 2026-12-02). Commit `effca18` removes them from `users.nix`, which
  applies on the server at its next NixOS rebuild after merging.
- Host-to-host: each host has its own key, so private keys never move between
  machines. They have no passphrase (automation) and are limited by
  `from="192.168.50.0/24"`. The Studio's key is in the server's live
  `authorized_keys` and declared in `users.nix`.
- The worker account `_studio` cannot log in over SSH
  ([`001-studio-worker.conf`](001-studio-worker.conf)).
- Bazarr's forward-only account `_bazarr` can log in only with the server's
  key from the server's address, and can only forward to the Whisper adapter
  ([`ai/002-bazarr-forwarding.conf`](ai/002-bazarr-forwarding.conf),
  [setup](ai/README.md#bazarr-transport-and-cutover)).
- Maintenance's independent `_arrmaint` account has the same forward-only
  restrictions but can reach only Ollama at `127.0.0.1:11434`
  ([setup](ai/README.md#ollama-transport)); it cannot reach Whisper.
- The Spotify mirror's `_musicedit` account has the same restrictions and can
  reach only the clean-edit API at `127.0.0.1:9100`
  ([`ai/004-clean-edit-forwarding.conf`](ai/004-clean-edit-forwarding.conf),
  [setup](clean-edit/README.md#setup)).
- Alternative Dante raised: reach the Studio only through the server
  (`ProxyJump`).

## Shell like my other devices

**Intent:** Homebrew, zsh with Zim and fastfetch at sign-in, like Dante's other
devices.

**Current**

- Homebrew owned by `dantebarbieri` (the admin account). Formulae: `bat`,
  `fastfetch`, `zimfw`, `zoxide`; `ffmpeg`, `ollama` and `uv` serve the AI work
  once restored.
- [`admin/`](admin/) holds the dotfiles: `zimrc` uses the server's Zim modules,
  without asciiship; the prompt comes from the shared
  [`shell/prompt.zsh`](../shell/prompt.zsh) (reads `user on host in dir`, the
  host coloured per Ghibli character) which `zshrc` sources after Zim.
  `zshrc` runs fastfetch only for interactive login terminals, so scripted SSH
  and `scp` stay clean. Like calcifer, it puts the logo above the info on
  terminals narrower than the side-by-side layout (104 columns here). Zim downloads its modules on the first shell.
  Machine-specific or secret settings belong in untracked
  `~/.zprofile.local` / `~/.zshrc.local`.
- fastfetch keeps its default Apple logo for now; Dante will supply artwork for
  a custom one.

  ```sh
  brew install zimfw fastfetch zoxide bat
  sh admin/install-shell.sh   # dotfiles plus ~/.config/ghibli/prompt.zsh
  ```

## Names, not IPs

**Intent:** reach the Studio at a known name through AdGuard local DNS "so we
don't need to save random IPs in the server or the Mac".

**Current**

- AdGuard (on the server) rewrites `no-face.home.arpa` to `.80`,
  `ai-studio.home.arpa` to `no-face.home.arpa` (transitional CNAME), and both
  `calcifer.home.arpa` and `homeserver.home.arpa` to `.100`. `home.arpa` is the
  suffix reserved for home networks (RFC 8375).
- On the Mac, [`home.arpa`](home.arpa) installed as `/etc/resolver/home.arpa`
  sends only that suffix to AdGuard.
- Verified resolving on Windows, the server host, Docker containers (Bazarr,
  NPM) and the Mac.
- Admin SSH profiles use the names on Windows, the Studio and the
  homeserver; the MacBook profile has not been updated for No-Face. The
  server's profile is managed by Home Manager (`nixos/home/danteb.nix`) and
  the Studio's host key is pinned in `nixos/modules/ssh.nix`. Windows and the
  server keep their pre-No-Face profiles at
  `~/.ssh/config.before-no-face-20261121`.
- Windows's `ssh no-face` no longer uses AdGuard (*Dante*, 2026-11-21:
  "preferably the same one so that it works on lan or tailscale with one
  hostname"). It uses the MagicDNS name, which works at home too because
  Tailscale connects LAN peers directly (7 ms over Wi-Fi). A `Match` block
  falls back to Bonjour's `no-face.local` when
  `~/.ssh/tailscale-running.cmd` (`tailscale status --peers=false`) fails.
  Both paths were verified, including with Tailscale stopped. The previous
  profile is at `~/.ssh/config.before-magicdns-20261121`.

**Guidance:** use these names in new configuration (web services, Bazarr's
Whisper URL, notification hooks, SSH, Screen Sharing). Caveats:

- AdGuard runs on the server, so anything needed to repair the server should
  keep an IP fallback. From the Studio:
  `ssh -o HostName=192.168.50.100 homeserver`. From the server:
  `ssh -o HostName=192.168.50.80 studio`. Windows's `ssh no-face` needs no
  override (above).
- Windows also lists 1.1.1.1 as a DNS server, which cannot answer `home.arpa`,
  so lookups can fail intermittently. Its stale `hosts` entry
  (`192.168.50.140 ai-studio`) should be removed; the explicit IP override
  above bypasses DNS.
- Keep host-key verification when changing names. Windows and the server use
  `HostKeyAlias no-face`, and the Studio uses
  `HostKeyAlias [homeserver.home.arpa]:28` for the server. That value is the
  pinned identity, not the network destination; `HostName` controls DNS
  resolution.

## Exposing Studio services

Dante asked whether to use SSH tunnels or a real reverse proxy. Bazarr's
Whisper connection now uses a server-only SSH forward
([below](#offload-speech-to-text-whisper)); the rest is a recommendation not
yet applied. DNS naming and transport are independent: use
`home.arpa` with either. A private DNS name does not authenticate clients.

- **Web UIs for people:** an NPM proxy host pointing at
  `http://ai-studio.home.arpa:<port>`, with Authelia when the app has no login.
  This matches the server's convention, and NPM resolves `home.arpa`.
- **APIs for machines** (Whisper for Bazarr, Ollama for automations): these
  apps have no authentication. Prefer an authenticated TLS reverse proxy for
  shared HTTP access; an API key or client certificate can suit clients that
  cannot use Authelia's interactive login. A server-only SSH tunnel is also a
  secure option while there is just one consumer. An IP allowlist alone does
  not encrypt traffic or authenticate individual clients.
- **SSH tunnels** remain appropriate for private non-HTTP resources (today:
  Samba and the Tdarr node port); an HTTP reverse proxy does not replace them.

Whisper and Ollama listen only on the Studio's loopback. Only Bazarr reaches
Whisper. The three *arr maintenance helpers reach Ollama through their
separate `studio-ollama` SSH forward on the private `arr-ai` Docker network,
which the Spotify playlist mirror also joins to classify love songs. The mirror
alone reaches the clean-edit API, through `studio-clean-edit` on `clean-edit`.

## Shared OpenCode sessions

**Intent** (*Dante*, 2026-12-10): drive one coding session from TOTORO, Okkoto or
the iPhone, whether at home on the LAN or away on Tailscale. No public relay, no
cloud sessions, no second host on calcifer. This is in addition to the Copilot
app for Projects and Mirklurk. Keep OpenCode's default tool permissions except
for [letting two helpers ask questions](#helper-questions).

**Current**

- The official clients connect by address to **`http://no-face.home.arpa:49374`**.
  Home DNS returns the Studio's Ethernet address `192.168.50.80`; tailnet split
  DNS returns `100.94.21.37` for the same name via the Studio's
  [tailnet DNS override](#tailnet-lan-admin-routes-and-wake), not a route to
  `.80`. Tailscale is needed away from home unless another trusted private
  route reaches the Studio. The old `.140` is not
  this Mac. Both private IPv4 addresses returned 401 without authentication
  and 200 with it. Dante confirmed continuing the same Copilot chat between
  TOTORO and the iPhone. Use a Mac project path (e.g. `~/src/homeserver`),
  not a Windows path.
- **Okkoto**, Dante's MacBook Pro, is also paired using OpenCode Desktop
  **2.5.1**; Dante confirmed it is connected. It has no inbound SSH and needs
  none. The desktop's local helper does not move No-Face sessions onto Okkoto.
  Use the client-local **New worktree** default and **Media in the timeline**
  setting; see [desktop setup and project icons](../docs/AGENT-HARNESSES.md#desktop-clients).
  Homeserver uses its repo-root `icon.svg`; the non-Git home uses
  `~/icon.png` on No-Face. Both are file-discovered, server-shared icons, not
  overrides; the personal avatar stays outside the repository.
- OpenCode CLI **2.5.1** runs as the interactive account `dantebarbieri`, not
  root or `_studio`: its work belongs to Dante's repositories and uses his
  git access and GitHub Copilot sign-in. The [user LaunchAgent](com.danteb.opencode.plist)
  invokes `serve --service`, which registers the same managed server the CLI
  discovers. `KeepAlive` restarts it after an exit; no second standalone or
  SSH-installed server is needed. A supervised restart kept the Copilot
  account. After power loss it is unavailable until **`dantebarbieri` logs
  in**.
- The IPv4 wildcard `0.0.0.0:49374` is **deliberate**: a single server accepts
  LAN and Tailscale connections without waiting for Tailscale at login. It does
  not listen on IPv6. There is no Tailscale Serve/Funnel route for OpenCode,
  NPM host, OpenTunnel or new router rule. Keep `remote` false; **do not forward this
  port** or use `pair --remote`. The IPv4 wildcard is not an access list:
  recheck exposure if adding an interface, port forward or public IP.
  *Dante chose native HTTP on the trusted home LAN*: traffic there, including
  reusable credentials, is not encrypted. Tailscale encrypts the VPN leg.
  A paired client can act as Dante; pair only devices he controls.
  **Away from home, connect Tailscale before opening the paired app.** HTTP
  doesn't authenticate the server: on unfamiliar Wi-Fi with the VPN off,
  that network can answer `home.arpa` itself and receive the client's reusable
  credential. This profile does **not** fail closed. Keep Tailscale connected
  while using it; [iOS VPN On Demand](https://tailscale.com/kb/1291/ios-vpn-on-demand)
  can help reconnect, but isn't server authentication. Use certificate-validated
  HTTPS instead if the client must be safe to reconnect on untrusted Wi-Fi
  without a working VPN.
- The verified arm64 binary lives at `~/.opencode/bin/opencode`.
  `~/.config/opencode/opencode.json` sets `"update": "disable"`; upgrade the
  pin manually when no task is running. The CLI-generated server password is
  private to `~/.config/opencode/service.json`; the runtime registration in
  `~/.local/state/opencode/service.json` is also sensitive (both mode 0600).
  Sessions **and OpenCode-managed provider credentials** live in
  `~/.local/share/opencode/opencode.db`. Don't print, sync or commit these
  files. Normal logs are under `~/.local/share/opencode/log/`.

**Pair a client:** from TOTORO PowerShell, run
`ssh -t no-face '/Users/dantebarbieri/.opencode/bin/opencode pair --url http://no-face.home.arpa:49374'`.
Keep the remote command quoted and the path absolute: unquoted `~` expanded
to the Windows home and failed. Paste the **whole link into Add server >
Pairing link** in the desktop app, or scan the
QR from the [official iPhone app](https://apps.apple.com/us/app/opencode/id6788226734).
Run the command **again for each additional device**: links expire in five minutes
and work only once. Don't open them in a browser first or post them in chat.
If iOS says it cannot reach the server, check its Local Network permission,
home Wi-Fi or Tailscale, and try the address with `/api/info` in Safari: a
login prompt/401 confirms the route without revealing a credential. Use
`auth login github-copilot` on the Mac for device authorization; respect any
organization denial.

**Rebuild or upgrade:** as `dantebarbieri`, install the pinned
[official CLI](https://opencode.ai/docs/) in `~/.opencode/bin` (the v2
installer takes `--version 2.5.1 --no-modify-path`). Set the global update
policy above; use `opencode service set hostname 0.0.0.0`,
`opencode service set port 49374` and `opencode service set remote false`.
Use the full binary path if it isn't on `PATH`. Let OpenCode generate the
password. Stop any running managed server before installing the plist at
`~/Library/LaunchAgents/com.danteb.opencode.plist` and loading it with
`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.danteb.opencode.plist`.
For an existing agent, boot it out before maintenance and bootstrap it again
afterward. The Copilot login and pairing belong to the server, not each project.

**Remove:** disconnect the server in all paired apps and use `opencode auth logout`
on the Studio to remove its saved Copilot account (revoke the OpenCode OAuth
grant in GitHub as well if no longer used elsewhere). Run
`launchctl bootout gui/$(id -u)/com.danteb.opencode`, remove its user plist,
then run `~/.opencode/bin/opencode uninstall --dry-run` before `uninstall`.
Remove the manually installed binary when prompted. Uninstall deliberately
keeps sessions, settings and state; treat their directories above as private
and delete them only if intentionally discarding the history and credentials.
Nothing to remove from calcifer, the router or Tailscale Serve.

### Claude Pro as an optional OpenCode provider

**Intent** (*Dante*, 2026-12-10): use his Claude Pro plan when he chooses a
Claude Agent model on either paired client. Keep GitHub Copilot for his usual
work; don't switch web search or enable API billing.

**Current:** [Claude Agent](https://opencode.ai/docs/claude-agent) delegates
model calls to Anthropic's unmodified Claude Code on No-Face as `dantebarbieri`.
The stable Homebrew cask `claude-code` installed the Anthropic-signed
**2.1.332** binary at `/opt/homebrew/Caskroom/claude-code/2.1.332/claude`.
Its `/opt/homebrew/bin/claude` link is already on the OpenCode LaunchAgent's
`PATH`; no service override, restart or client-side install is needed.
This cask does not self-update by default. Use `brew upgrade --cask claude-code`
between tasks; OpenCode 2.5.1 requires Claude Code 2.1.248 or later.

**Connect:** run `/opt/homebrew/bin/claude auth login --claudeai` on No-Face
as `dantebarbieri`, complete Anthropic's subscription login privately, then run
`~/.opencode/bin/opencode auth login claude-agent`. Claude Code owns its login;
do not extract tokens, add an API key, or put OAuth credentials in OpenCode.
In a No-Face chat, select **Claude Agent** explicitly: a similarly named model
under **GitHub Copilot** uses Copilot instead. Dante verified one no-tools
reply from `claude-agent/haiku` in a paired app.

Selecting Haiku also changed OpenCode's implicit fallback for new sessions.
The global `~/.config/opencode/opencode.json` now sets `"model"` to
`"github-copilot/claude-opus-5.5"` (the model in the existing Copilot chats).
`opencode api get /api/model/default` confirmed that default after reload.
Claude remains selectable per chat; web search was not changed.

**Remove only Claude:** run `~/.opencode/bin/opencode auth logout claude-agent`
on the Mac and select the Claude Agent entry. If Claude Code is no longer used
on its own, run `/opt/homebrew/bin/claude auth logout`, then
`brew uninstall --cask claude-code`. Leave the OpenCode service, its database,
the paired apps and Copilot login in place.

### Helper questions

**Intent** (*Dante*, 2026-12-10): General and Explore may ask him directly
rather than guess or send a clarification back through the parent. OpenCode
2.5.1 [denies questions for both by default](https://opencode.ai/docs/permissions#defaults).
In the Studio user's `~/.config/opencode/opencode.json`, append this one rule
to **each** of `agents.general.permissions` and `agents.explore.permissions`:

```json
{ "action": "question", "resource": "*", "effect": "allow" }
```

The trial enabled **General alone**. Its child session opened a form; Dante
answered **General and Explore** in the paired app, and the server recorded
that answer on the child's form. Only then was Explore enabled. Other rules
are unchanged: Explore's `edit` action is still denied. An interactive form
belongs to the child; open its entry from the parent if necessary.
To revert, remove just the two added rules and run
`~/.opencode/bin/opencode reload` when no questions or approvals are pending.

### iPhone dictation vs. live calls

**Intent** (*Dante*, 2026-12-10): use private, no-key speech input if possible,
without disrupting Bazarr. **Use the microphone in the iPhone chat composer**:
Dante verified it produced editable text without an API key or download prompt.
The [official iOS client](https://github.com/anomalyco/opencode-mobile/blob/5a3b36cd5fecf4d6f32e180dd1684bbe1c177395/ios/OpenCode/Composer/DictationClient.swift#L350-L406)
uses Apple's on-device `SpeechAnalyzer` and `SpeechTranscriber` (a missing
language asset may need a download). It doesn't upload the recording to a
server transcription model. Registering a Whisper provider would not switch
that microphone to No-Face.

**Live calls are separate.** OpenCode 2.5.1's
[voice broker](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/core/src/voice.ts#L87-L131)
matches built-in engines to catalogued provider/model IDs. No-Face listed nine
OpenAI, xAI and Google realtime models, none available; the session endpoint
rejected a custom `local-whisper` model as unsupported. Self-hostable realtime
servers [do exist](https://localai.io/docs/api/openai-realtime/), but the stock
broker doesn't offer an arbitrary local endpoint. Batch transcription alone
wouldn't provide interactive playback or turn-taking anyway.

No voice provider, relay, key or model was installed. The unchanged
[Bazarr adapter](ai/README.md#bazarr-compatible-adapter) serves raw PCM at
`POST /asr` on `127.0.0.1:9000`: `/status` returned 200 and an empty
`POST /v1/audio/transcriptions` returned 404. Keep it on loopback.

### Personal memory

**Intent** (*Dante*, 2026-12-28): OpenCode should remember him between sessions,
in home chats and repository work alike. Keep the memories on No-Face, out of
any public repository, and backed up through the homeserver.

**Current:** Markdown files in the private folder `~/.memory/`. The global
OpenCode `instructions` array loads only `INDEX.md`, which holds the rules for
saving, sources and privacy; agents read topic files when needed. There is no
plugin or MCP server. **Never copy memory contents into this repository.**

The folder is a local Git repository with one remote,
`calcifer:/data/backups/no-face-memory.git` (bare, mode 0700).
`com.danteb.memory-backup` runs `~/.local/bin/memory-backup` at login and
hourly to commit and push. Calcifer's `rclone-offsite-weekly` job already
covers `/data/backups`, so NixOS needed no change. Failures go only to
`~/.local/state/memory-backup.log`; there is no ntfy alert.

On 2026-12-28 a home session loaded the index, a repository session read a
topic file, and a fresh clone from Calcifer matched the folder.

**Restore:** `git clone calcifer:/data/backups/no-face-memory.git ~/.memory`,
rename the remote from `origin` to `calcifer`, set the folder's local Git
identity and run `chmod 700 ~/.memory`.

**Remove:** `launchctl bootout gui/$(id -u)/com.danteb.memory-backup`, delete its
plist and script, and drop `~/.memory/INDEX.md` from `instructions`. Delete the
folder and Calcifer's copy only if the memories are no longer wanted.

## Tailnet: LAN admin routes and wake

**Intent** (*Dante*, 2026-11-21): "get it onto hosted tailscale and lets get a
wake-pc running on the no-face machine too". The tailnet should reach the
server's BMC even while the server is down, and the Studio should be able to
wake the Windows PC like the server can. The tailnet-wide migration
(server, Windows, docs) is owned by `docs`/`nixos` changes outside this file.

**Intent** (*Dante*, 2026-11-23): replace `wake-pc` with a prettier tool that
has presets for every machine in the house, is installed on all of them, skips
the machine it runs on, and auto-updates from its own git repository.

**Intent** (*Dante*, 2026-11-26): keep direct tailnet access to the modem.
For everyday use Dante also chose public, admins-only Authelia portals for
the modem and router on calcifer, like IPMI; these do not replace the
No-Face recovery routes.

**Intent** (*Dante*, 2026-11-28): use `jiji.home.arpa` both at home and over
Tailscale, like the other computers.

**Intent** (*Dante*, 2026-11-29): keep Jiji on SteamOS's stock sleep, wake and
HDMI-CEC behavior (CEC is a big feature) and do not script around its
design, for example no scheduled jobs to dim the light bar. No cable can be
run to Jiji, which is not negotiable. Remote reach while it sleeps is wanted
only if Wi-Fi wake works without bending that design. Okkoto, Totoro and
calcifer must each be able to wake Jiji directly with the latest `wake`;
No-Face is one sender, not the only path. `wake jiji --sleep` should go
through Steam's own sleep handler, not `sudo systemctl suspend`.

**Current**

- Open-source `tailscaled` from Homebrew, installed as the boot-time
  LaunchDaemon `com.tailscale.tailscaled` by `tailscaled install-system-daemon`
  ([installer](install/install-tailscale.sh)). Tailscale's GUI variants only
  run after a user logs in; this one starts at boot with no login. It
  copies the binary to `/usr/local/bin/tailscaled`, which `brew upgrade` does not update: rerun
  `sudo tailscaled install-system-daemon` after upgrading.
- Logged in as machine `no-face` (`100.94.21.37`) with
  `--accept-routes=false --accept-dns=false` so local routing and DNS stay on
  the LAN and AdGuard. It advertises three single-host routes, all approved in
  the admin console (checked 2026-11-26), and nothing else on the LAN:
  - `192.168.50.50/32`: the server's BMC (approved 2026-11-21);
  - `192.168.50.1/32`: the ASUS router's web UI;
  - `192.168.100.1/32`: the ARRIS SURFboard S33 cable modem's web UI.
- The tailnet's restricted nameserver for `home.arpa` is `100.94.21.37`.
  On No-Face, `/Library/LaunchDaemons/com.danteb.tailnet-dns.plist` runs
  Homebrew `dnsmasq` with `--conf-file=/etc/tailnet-dns.conf`. It binds to
  the tailnet IP, serves `home.arpa` locally (`local=/home.arpa/`, `no-resolv`)
  and does not forward these queries to AdGuard. Restore
  `host-record=no-face.home.arpa,ai-studio.home.arpa,100.94.21.37` there for
  the OpenCode name. `router.home.arpa` is also a static record (`192.168.50.1`).
  Check from a tailnet client with `nslookup no-face.home.arpa 100.94.21.37`;
  it should return `100.94.21.37`, not the home LAN's `.80`.
  Jiji runs its own Tailscale client; its record
  `host-record=jiji.home.arpa,100.105.146.77` was added on 2026-11-28
  (backup `/etc/tailnet-dns.conf.before-jiji-20261128`). While Jiji sleeps
  the address does not answer; that is expected. See
  [`docs/JIJI.md`](../docs/JIJI.md).
- No NAT, IP forwarding or pf rules are needed: on macOS `tailscaled` serves
  subnet routes through its userspace network stack, so the targets see
  ordinary connections from `192.168.50.80`. Verified from DANTE-PC: its route
  to `192.168.50.50` is via the Tailscale interface and HTTPS returns 200;
  verified from the MacBook (2026-11-26): its route to `192.168.100.1` is via
  the Tailscale interface, `https://192.168.100.1/Login.html` returns 200 and
  the leaf certificate matches the fingerprint in the README. (A pf NAT helper
  tried first matched no packets and was removed.)
- Not used: Tailscale Serve for a warning-free modem URL (evaluated
  2026-11-26). Serve's HTTPS proxy either verifies the upstream against the
  system roots and its hostname, which the modem's ARRIS device certificate
  (only a URI SAN) can never pass, or skips verification entirely
  (`https+insecure://`). It cannot pin a certificate (`ipn/ipnlocal/serve.go`
  in 1.104.7 sets only `InsecureSkipVerify`), so a Serve URL would stop anyone
  checking that the page really comes from the modem. The only Serve config on
  No-Face is [wake-web's](#wake-from-my-iphone-even-with-the-server-down), on
  its own loopback service. Use the [verified NPM portal](../docker/docs/DEVICE-ADMIN.md) or,
  for direct recovery, check the device certificate fingerprint.
- `/usr/local/bin/wake` is the `aarch64-apple-darwin` release of
  [dantebarbieri/wake](https://github.com/dantebarbieri/wake), installed by
  its `install/install.sh` (run with sudo), which also deleted the old
  `/usr/local/bin/wake-pc`. The root LaunchDaemon `com.danteb.wake-update`
  (`/Library/LaunchDaemons/com.danteb.wake-update.plist`) runs
  `wake self-update --quiet` daily at 04:15, logging to
  `/var/log/wake-update.log`. No-Face is on the same LAN, so the broadcast
  default works, and `wake all` skips No-Face itself. The `pc` preset's MAC is
  DANTE-PC's wired NIC, which must be plugged in: on 2026-11-21 it was
  disconnected and the PC was on Wi-Fi (`.190`), so a magic packet could not
  wake it. No-Face itself can only be woken from sleep (never from shutdown),
  and `pmset` has `sleep 0`, so its preset mostly reports status.

## Wake from my iPhone, even with the server down

**Intent** (*Dante*, 2026-12-02): "a wake pwa for my iphone so i can remotely
check status and issue wakes without needing to ssh first", behind Authelia
"since we dont want anyone public to be waking my devices", with No-Face as
the fallback when calcifer is down. *Dante* chose Tailscale for the
fallback (no public exposure, no new port forwards), a separate BMC
operator account for No-Face's power-on, and the same sleep targets as the
`wake` CLI.

**Current** ([full design](../docker/docs/WAKE-WEB.md))

- `/usr/local/bin/wake-web` is the `aarch64-apple-darwin` release of
  [dantebarbieri/wake-web](https://github.com/dantebarbieri/wake-web), run by
  the LaunchDaemon `com.danteb.wake-web` as the hidden, non-SSH account
  `_wakeweb` through [`wake-web/wake-web-run.sh`](wake-web/wake-web-run.sh).
  It listens on `127.0.0.1:8787` only. Installed and updated by rerunning
  [`install/install-wake-web.sh`](install/install-wake-web.sh); there is no
  auto-update yet.
- Tailscale Serve publishes it at `https://no-face.tail6bd558.ts.net`
  (tailnet only, never Funnel). This is No-Face's only Serve config; the
  modem decision above is unaffected. Serve adds `Tailscale-User-Login`, which
  wake-web requires (`--require-remote-user`), and wake-web's CORS allows
  `https://wake.danteb.com` so the PWA can fail over to it.
- Accepted risk (agent): any local account can reach the loopback port and
  set that header, so a compromised `_studio` could wake or sleep machines,
  never more. A Unix-socket listener readable only by `tailscaled` would close
  this if wake-web adds one.
- `/etc/wake-web/env` (`_wakeweb`, 0400) holds `WAKE_IPMI_USER` and
  `IPMI_PASSWORD` for the BMC's operator-privilege account (*Dante*), used
  only to power calcifer on. Homebrew `ipmitool` and its dependencies carry
  `_wakeweb` runtime ACLs like `_studio`'s; rerun the installer after
  `brew upgrade`.
- `/var/lib/wake-web/id_ed25519` is No-Face's own sleep/uptime key. It has no
  passphrase because wake runs SSH with `BatchMode=yes`. Its public half sits
  only on the targets, restricted to `from="192.168.50.80"`. `TMPDIR` points
  at the same 0700 directory, so wake's temporary pinned `known_hosts` stays
  out of the shared `/tmp`.
- Calcifer's wake-web key is in `dantebarbieri`'s `authorized_keys`, limited
  to `from="192.168.50.100"` and forced to run
  `/usr/local/libexec/wake-uptime-probe` (root, 0755, installed from
  [`wake-web/wake-uptime-probe.sh`](wake-web/wake-uptime-probe.sh)), which
  only prints uptime.
- Without calcifer, `*.home.arpa` doesn't resolve; wake (v0.2.0+) then uses
  the preset's LAN IP and keeps `HostKeyAlias`.
- `/usr/local/share/wake-web/icons/` (root, 0755) holds the tile pictures
  Dante supplies, a copy of calcifer's `/var/lib/wake-web-icons/`
  (docker/docs/WAKE-WEB.md). No artwork is committed.

## Offload speech-to-text (Whisper)

**Intent:** run Whisper subtitle work on the Studio instead of the server, with
good results for Dante's media: English, Japanese anime and Telugu mythological
films. Dante asked to try all three languages.

**Installed:** `mlx-whisper` 0.4.3 with `mlx-community/whisper-large-v3-mlx`
(pinned revision `49e6aa2`), plus faster-whisper 1.2.1 with the server's
`Systran/faster-whisper-large-v3` (revision `edaa852`) for Telugu, behind a
Bazarr-compatible adapter:
LaunchDaemon `com.danteb.studio-whisper` as `_studio` on `127.0.0.1:9000`. It
turns off `condition_on_previous_text` for English transcription only.
The worker now applies bounded SRT timing repair (reordering, overlap trimming
and estimated ends) with sanitized repair counts; excessive or unsalvageable
timing defects still fail closed. These repairs do not verify audio alignment
or correct the words.

**Initial Studio-only tests on full episodes.** The score is how many word-bearing reference
subtitle cues overlap generated words. It measures timing coverage, not
whether the words are right.

| Model | English, 22m50s (630 cues) | Japanese → English, 22m51s (309) | Telugu → English, 46m36s (319) | Outcome |
|---|---|---|---|---|
| Whisper large-v3, default | 527, 70 s; punctuation loop | **304**, 104 s | **313**, 196 s; bad timestamps and repeats | Used for Japanese and Telugu |
| Whisper large-v3, previous-text conditioning off | **623** (621 through the service, 53 s) | 285 | 301; timestamps fixed, repeats remain | Used for English only |
| Qwen3-ASR 1.7B + aligner | 615, 54 s; three zero-length cues | Cannot translate | No Telugu | Close second for English; not a service |
| SeamlessM4T v2 | Not run | Hallucinated a short synthetic sentence | Correct on a short synthetic greeting | Not run on episodes; non-commercial licence, no timings |
| turbo, Parakeet, Omnilingual, IndicConformer | Not run | | | Ruled out on paper ([why](ai/SPEECH.md#candidates-and-constraints)) |

**Subsequent same-input comparison and AI word review:**
[`ai/COMPARISON.md`](ai/COMPARISON.md) compares both deployed endpoints on
Brooklyn Nine-Nine S01E01 (English), Parasyte S01E01 (Japanese), and Vishnu
Puran (2003) S01E01 (explicit Telugu audio). Studio English was faster
(54.8 vs 106.0 seconds) and the preferable proofread fallback draft in this
test. Neither Japanese output was good enough unattended. Studio Telugu
initially returned HTTP 422 for invalid timing; the server returned materially
unreliable translation despite HTTP 200. After the timing repair, a Studio-only
rerun on the same PCM returned valid SRT in 254.9 seconds, but its translation
was materially worse than the server's on this episode: substantially more
repetition, omitted dialogue and additional meaning reversals. The original
422 evidence is preserved separately. This is AI review against subtitle
references, not listening-based multilingual verification.

**Decision (*Dante*, 2026-11-13):** move Bazarr's Whisper work to the
Studio. English and Japanese were about as good or better there; for Telugu,
copy the server's approach to get as close as possible, and accept some loss
because "Telugu is a minority of subs". This supersedes his earlier condition
that Telugu first match the server.

**Current (agent-chosen):**

- Telugu input runs faster-whisper on the CPU with the server's model
  snapshot and decoding (beam size 5); MLX Whisper has no beam search.
  Everything else stays on MLX. Results: [Telugu on the CPU](ai/SPEECH.md#telugu-on-the-cpu).
- Bazarr uses a patched image ([`docker/dockerfiles/bazarr`](../docker/dockerfiles/bazarr))
  that rejects HTTP errors instead of saving them as subtitles. The build
  fails, keeping the previous container, if the patch stops matching upstream.
- Bazarr's **Test Connection** appends `/status` to the provider URL. The
  adapter route for that check returns the engine versions without running inference.
- Bazarr reaches the Studio's loopback adapter through the server's
  `studio-whisper` SSH forward as the forward-only Mac account `_bazarr`
  ([transport](ai/README.md#bazarr-transport-and-cutover)). An
  authenticated TLS proxy would also work; SSH reuses existing tooling and
  needs no certificates.
- **Cut over on 2026-11-13:** Bazarr's live endpoint is
  `http://studio-whisper:9000`, with a 30,000-second job timeout; its existing
  60-second connection timeout and all other settings were preserved.
  The installed Bazarr provider completed language detection, English
  transcription and Telugu-to-English translation through that endpoint.
  Both subtitle responses had valid, nonoverlapping timing. These bounded
  checks did not write library subtitles or establish translation quality.
  The original server `whisperasr` was removed on 2026-11-14 (*Dante*) after
  detection, English transcription and the Telugu engine were rechecked from
  the Bazarr container through this endpoint.
- Bazarr still picks the first audio stream of multi-audio files when no
  audio language matches; audio-language preferences were not changed.

Timing overlap and API success are not quality approval, and this is AI
review against subtitle references, not listening-based verification.

[`ai/compare_speech.py`](ai/compare_speech.py) computes these scores. The
reference and generated subtitles stay private on the Studio in
`~/Services/ai-staging/benchmark-20261113/`; they derive from copyrighted
media, so they are not in git.

## Local LLM for automations

**Intent:** local models that can later add judgement to maintenance
automations and notifications (for example, AI-enhanced notification events).

**Current:** Ollama's `com.danteb.studio-ollama` LaunchDaemon runs as `_studio`
on `127.0.0.1:11434`, with cloud features off. The *arr maintenance integration
selects `qwen3.5:9b-q4_K_M` (6.6 GB); the original `qwen3:8b` (5.2 GB) is
retained. Both runtime and model remain agent-chosen implementations.

**Dante's requirement (2026-11-14):** reduce manual interventions and reliance
on the cloud "Lidarr queue watch" by using local decisions for Radarr, Sonarr
and Lidarr (possibly Bazarr later). He permits model-assisted removal and
blocklisting only when independent checks also agree.

**Implementation:** existing deterministic maintenance runs first, then a
bounded local decision layer can request native import/metadata retries,
recheck missing-file torrents, or remove confirmed imported orphan torrent
entries **without deleting any files**. The model cannot execute code, force
identity mappings, override profiles or delete library files. State, retries,
pre-execution checks and later verification live in the server helpers.
The new `_arrmaint` SSH account and server-only key give only the helpers
access to Ollama. Bazarr's subtitle work is unchanged. Production helpers run
in `auto` since 2026-11-14; at Dante's choice the cloud watch's 15-minute
schedule was disabled then (it remains available for manual runs).

The old model chose the expected action on 6/10 synthetic raw cases (7/10 with
thinking); the selected 9B GGUF model chose 10/10 with thinking off, around a
second per warm request. Hard code vetoes remain mandatory. The plain
`qwen3.5:9b` alias selected a runtime variant without structured-output support,
so the explicit quantized tag is deliberate. These results are not a general
safety or accuracy guarantee. See [scope, evaluation and rollout](../docker/docs/ARR-MAINT-AI.md).

The same model also sorts the music library's songs into romantic, longing,
heartbreak and not-love for the wedding's love-song candidates playlist
(about 0.2 s a song when warm; see the
[mirror](../docker/docs/MUSIC.md#wedding-playlists)). It only picks a category.

## Clean edits for the wedding

**Intent (*Dante*, 2026-12-05):** children will be at the reception, so the
Wedding Reception playlist should play clean versions of explicit songs.
Use an official clean version when the library has one. Otherwise mute the
words. Dante liked the muted demo. Swapping in a substitute word ("messes up")
would sound smoother, but it was set aside as much harder.

**Implementation (agent-chosen, replaceable):**

- The server's Spotify mirror decides which songs need cleaning and sends
  each one to `com.danteb.studio-clean-edit`, which runs as `_studio` on
  `127.0.0.1:9100`.
- HTDemucs separates the vocals, and Whisper large-v3 (the pinned MLX
  snapshot Bazarr's adapter uses, fine for sung English) times the words.
- Each listed word is replaced by the song's own instrumental, so the music
  carries on under the gap.
- One job runs at a time, in a short-lived worker process, so
  nothing stays in memory between edits.
- Edits are FLACs in the server's music library under `Clean Edits/`. The
  originals are never changed.

Details are in the [clean-edit README](clean-edit/README.md).

## Offload video encoding (Tdarr)

**Production cutover, 2026-11-22:** Dante chose to move TV
encoding to No-Face while Calcifer keeps the Tdarr controller, Linux validation
and publication, and NVIDIA DV5 processing. The production controller is 3.08.00
with both `HomeServer` and `Studio-Native` connected and unpaused. TV Shows,
Anime TV and Indian TV now use `homeserver-hevc-offload-v2`, CRF 20 and
`/temp/studio-native`, with all schedule slots open. A real TV episode was
observed encoding on No-Face after the copied-media acceptance run. Remaining
operational checks are recorded in
[`TDARR-STUDIO.md`](../docker/docs/TDARR-STUDIO.md#open-checks-before-cutover).

**Deployment:** Dante requested committing and activating
the offload to reduce Calcifer's heat and fan activity. The corrected handoff is
packaged as `hevc-offload-v2.cjs` / `homeserver-hevc-offload-v2`, leaving the
older deployed v1 module and flow untouched. The deployment configuration now
seeds zero Linux CPU encoders, one GPU-type publisher, one CPU health-check
worker, and a four-CPU container quota. These settings were verified after
controller recreation. No-Face uses one CPU encoder with an x265 pool of nine
threads; it reported no thermal/performance warning during the observed run.

**Restart behavior (Dante):** automatically resume encoding after a node
restart. The installer now supports `--auto-resume` (opt-in; new installations
still start paused) and `--start-paused` to reverse it. The choice is stored in
`/var/lib/studio-worker/tdarr-start-paused`, written as `_studio` with mode 0600
and preserved by ordinary updates. It is now enabled and was verified after a
real node stop/start. Stop and disable the Mac daemon before rolling back to
Linux-only encoding.
The controller image is pinned to the deployed 3.12.00 digest so unattended
updates cannot advance it beyond the matching native node.

**Upgrades (Dante, 2026-12-09):** upgrade the controller and the native node
together, with Dante running the privileged step on No-Face himself; Tdarr's own
node auto-update failed here. The agent-chosen tool is
`macos/install/install-tdarr-node-bundle.sh`: it installs only reviewed official
bundles pinned by SHA-256, only while the node is stopped and disabled, and keeps
the previous tree for `--rollback`. The sequence is in
[`TDARR-STUDIO.md`](../docker/docs/TDARR-STUDIO.md#upgrading-the-controller-and-the-studio-node).

The matching 3.12.00 Apple Silicon node (installed with `install-tdarr-node-bundle.sh`) runs under `_studio`, with its
LaunchDaemon persistently enabled. The current installer and modules are staged
under the No-Face admin's `~/Services/tdarr-cutover-v2`; the earlier restore
package remains at `~/Services/tdarr-no-face-restore`. Both production copies
of `hevc-offload-v2.cjs` were verified by SHA-256
`ac44184bf5d3a9db03a4c14b2db1d9229a1280e6053d4ae6901324c7277a4bee`.
The older v1 module and flow were not overwritten. The root-owned helper
`/Library/PrivilegedHelperTools/com.danteb.studio-tdarr-launcher` is the only
component granted Full Disk Access for Tdarr. The dedicated API key was
provisioned. The transfer daemon authenticates as `studio-tunnel` from `.80`;
the Mac's loopback endpoint reports the live controller healthy. Calcifer's
Nix generation installs the public key as a root-owned regular file because
OpenSSH `StrictModes` rejected the former symlink through `/nix/store`. The
restricted destinations are unchanged.

**Production-pair acceptance:** an accented-name disposable copy completed
the Mac encode, Linux private-copy validation/publication and independent full
decode (125 MiB H.264 to 96,755,901-byte HEVC; AAC/SubRip and 332.559 s
preserved). Its test-only CRF was 24; production remains 20. The Mac manifest
was 0600 with one link and its handover was cleaned. Three original staged
jobs survived more than six minutes while the single Mac CPU worker was paused.
An unchecked schedule also blocked staged pickup; reopening the canary schedule
resumed it. Two controller prepare/recreate/release cycles restored both nodes.
The clean Mac stop/start retained the FDA grant and automatically resumed.
The encode had already finished before that stop: mid-encode node loss,
dead-tunnel recovery and cold boot were **not** tested.

**Earlier isolated end-to-end canary:** the separate `tdarr-noface-test` controller,
`LabPublisher`, and `_tdarrtest` No-Face CPU node used only copied media and a
test-only no-op notification; no production queue, library, media, or
notification was involved. The first CRF 20 encode was larger than its source
and the 5% savings gate correctly retained the original. A second copied
sample encoded at test-only CRF 24 produced a 92 MiB HEVC file from a 125 MiB
H.264 source. The Linux leg copied it into private staging, validated and fully
decoded it, published it over the disposable copy, and the Tdarr job finished
with `Transcode success`. Audio, subtitle and duration were preserved; an
independent full decode passed. The original source checksum remained
unchanged. This validates the encode/return path, not a production cutover.

The larger CRF 20 result was recorded as `Not required`; a valid two-second
sample and an accented-name sample also took the `prepare` skip and were
recorded as `Not required`. No `tdarr-workDir2-*` directories remained in the
shared cache after these jobs.

The canary exposed a stale Tdarr work-file path after the Mac moved its result
to the shared handoff directory. The finish step now returns the original
library file object for the Linux leg; the report confirms Tdarr no longer
attempts its disabled unmapped-file download. The lab-only no-op notification
also had to return `args.inputFileObj`. After production activation, the isolated
controller/SMB containers and private network were removed. Dante stopped and
disabled `com.danteb.tdarr-noface-test` and unmounted its two shares; its
admin-owned SSH forward was closed. The hidden, non-login `_tdarrtest` account,
offline lab files and older source samples remain for inspection, with no
lab Tdarr worker or lab network running. The four `sample-crf24*` copies, two
temporary skip fixtures and stale failed-retry handover were removed. The older
`sample.mkv`, `sample-final.mkv` and `sample-retry.mkv` were left untouched.
The later three production-pair acceptance fixtures were also removed after
disabling their test library; its metadata and job reports remain.

**Intent:** fully migrate TV encoding from Calcifer to No-Face, keeping Calcifer
as Tdarr control plane and Linux validator/publisher. Preserve quality-first
software `libx265`; the flow and settings may change if a better implementation
meets that intent. Planned and announced production pauses/drains are acceptable.

**Encoder fact-check (2026-11-14): software beats hardware per byte.** Measured
on this Studio (M5 Max, FFmpeg 9.0.2, x265 4.3) over eight library clips, scored
with VMAF (including the NEG variant and worst-frame scores) and CAMBI banding:
at equal VMAF, `hevc_videotoolbox` needs about 41% (quality mode, q65) to 101%
(average-bitrate mode) more bytes than x265 `slow`, and its worst frames score
far lower. x265 `medium` costs about 34% more bytes than `slow`, which is
roughly where published comparisons place this server's RTX 2070 NVENC (not
benchmarked here). Caveats: the scores are metrics, not a viewing test; eight
clips; speeds are approximate. The recipe stays x265 `slow` at CRF 20 in the
source's pixel format
([the server's flow](../docker/docs/TDARR.md#why-cpu-libx265-instead-of-nvenc)).
Variants (10-bit about 10% fewer bytes, `slower` 4% fewer for 3-10x the time,
`tune animation` 12% fewer), method and sources:
[TDARR-STUDIO.md](../docker/docs/TDARR-STUDIO.md#encoder-choice-software-x265).
CRF/CQ numbers are not interchangeable across encoders.

**Historical implementation status (2026-11-14; superseded by the No-Face
restore above).**

- Design (agent, with a security reviewer): the Tdarr server, queue, UI and every
  integrity check stay on the server. A *mapped* node as `_studio` encodes
  through a read-only media share and a cache-only writable share (the SSH tunnel
  to loopback relays described below); Linux then re-validates the result and
  publishes it with the unchanged `hevc-safe-v1.cjs` logic, so the Mac can never
  replace originals. The flow is `homeserver-hevc-offload-v1`; its design,
  runbook and open checks are in
  [TDARR-STUDIO.md](../docker/docs/TDARR-STUDIO.md).
- Status: the node is installed and starts paused, and the server still encodes
  the TV libraries on its own CPUs. The cutover waits for a canary-library run
  and the other
  [open checks](../docker/docs/TDARR-STUDIO.md#open-checks-before-cutover). An
  isolated lab passed a complete Mac encode and the Linux handoff. The
  installer and `start-tdarr.sh` were rewritten afterwards (a review found a
  symlink race in the root-run installer and a stall on dead mounts) while the
  Studio was unreachable after a power loss. Their mocked regression tests now
  pass on No-Face, but no live install or launchd operation was run; see the
  [remaining checks](../docker/docs/TDARR-STUDIO.md#studio-script-mocked-tests-live-checks).
- **Per-node library exclusions and node tags are Tdarr Pro features, as are
  unmapped nodes.** The free tier stores and reads back the settings but ignores
  them. On 2026-11-13 the Mac took 23 already-staged production TV jobs despite
  verified exclusions; each failed safely creating Tdarr's unmapped work folder,
  nothing was encoded or replaced, and *Dante* chose to requeue them.
  [Incident](../docker/docs/TDARR-STUDIO.md#free-tier-limits-and-the-2026-11-13-incident).
- **The machines are told apart by worker type.** Linux keeps no CPU transcode
  workers and one GPU-type slot that feeds the Mac and publishes its output; the
  Mac has only CPU workers. A staged job resumes after the last plugin that
  completed, so `Tags: Worker Type` gates hand a job across in both directions
  without Pro. The DV5 movie flow opens with such a gate so the Mac cannot take
  Linux-only work.
- **macOS privacy (TCC) blocks the node in a daemon context**, and the per-user
  mount agent can wedge. The launcher and its one-time Full Disk Access grant
  fix the first ([Isolating untrusted media work](#isolating-untrusted-media-work));
  `start-tdarr.sh` bounds and clears the second
  ([README](README.md#a-wedged-mount-agent)).
- Isolated lab (2026-11-13, removed): a 475 MiB x264 episode encoded in 39m18s
  into a larger file (582,779 KiB from 498,226,784 bytes), so Linux validation
  kept the original. Its server containers, networks, copied media/cache/state
  and temporary SSH forward were removed, and authorized cleanup removed its
  Studio-side files (listed under [On the Studio](#on-the-studio)).

**Earlier custom-tag attempt (not the installed offload flow):**

- Design (agent and a security reviewer): a native node as `_studio` reaches
  the server's controller through the SSH tunnel. The flow
  `homeserver-hevc-studio-v1` has Linux check the source, the Mac encode into a
  cache, then Linux validate and publish, so the Mac can never replace
  originals.
- **The controller/node split worked:** tunnel, registration and job delivery
  all functioned. **Production routing is blocked by two separate issues:**
  custom node-tag routing used by the flow requires Tdarr Pro and is ignored
  without a license; independently, Tdarr 3.07 applies library exclusions
  (`librariesToNotProcess`) only to fresh queue selection, not already-staged
  jobs, and untagged staged jobs match any node. The Mac previously took 23
  staged production TV jobs; each failed safely because it could not create
  Tdarr's `/temp/tdarr-workDir2-*` work folder. Nothing was encoded or
  replaced, and *Dante* chose to requeue the 23 jobs.
  [Incident details](../docker/docs/TDARR-STUDIO.md#free-tier-limits-and-the-2026-11-13-incident).
- An isolated follow-up lab required manually pausing nodes at each handoff;
  a tagged staged item resumed on Linux storage instead of the Studio. A
  full-episode encode took 39m18s and produced 582,779 KiB from a
  498,226,784-byte source, so Linux validation retained the original and its
  SHA-256 was unchanged. A 31-second excerpt padded from 11,687,533 to
  134,217,728 bytes passed private-copy validation, full decode and publication,
  but its apparent savings are not representative. Filesystem/network
  isolation denied an eligible decoy, but a separate queued/staged-decoy
  scheduler test was not performed. This is not production-ready evidence.
- The production Studio Tdarr daemon remains disabled. No production service,
  library or queue changed in the lab. Its server containers, networks, copied
  media/cache/state and temporary SSH forward were removed; production mounts
  remain. After explicit authorization, cleanup removed the three booted-out
  lab plists and two lab directories/logs listed under [On the Studio](#on-the-studio).
  Preflight found only regular files/directories (no symlinks or special
  files); all five targets were absent on post-check, no lab Tdarr process
  remained, production SMB mounts remained mounted, and production Tdarr
  services remained running.

**Next:** monitor the production offload and work through the remaining
operational checks. For changes, use the
[cutover and rollback runbook](../docker/docs/TDARR-STUDIO.md#cutover-and-rollback).
The worker-type design replaces the unsupported custom-tag attempt;
agents may replace its mechanisms with a simpler implementation that meets
Dante's intent.

## Isolating untrusted media work

**Intent:** services in general should be secure. This applies to FFmpeg and
Tdarr because they parse untrusted media, but is not limited to them.

**Current:** agents and a security reviewer chose the SSH-protected share,
private Tdarr port forward, account isolation, Samba restrictions and restricted
launcher. Dante approved the offered options without intending to prescribe
those mechanisms. All are replaceable if another approach meets the security
and data-preservation goals more simply.

- Mac `_studio` (UID 499, private home `/var/lib/studio-worker`, no shell or
  SSH) runs Whisper, Ollama, the tunnel and Tdarr. `allow-worker-tools.sh`
  gives it read/execute ACLs on the Homebrew tools it needs.
- Server `studio-tunnel` (UID 993, nologin) may only forward to
  `127.0.0.1:1445` (Samba) and `:8266` (Tdarr).
- Server containers `studio-media-share` (Samba: media read-only, Studio cache
  writable) and two loopback-only socat relays.
- The Mac LaunchDaemon `com.danteb.studio-transfer` keeps the tunnel up; a
  NetFS helper mounts the share. Its worker SSH config comes from
  [`studio-transfer-ssh.conf`](studio-transfer-ssh.conf). Its `ConnectTimeout 10`
  makes a refused connect fail fast so launchd retries. Without it, one connect
  waited 373 s during calcifer's 2026-11-29 restart. It was added and installed
  on 2026-12-02, when the live file otherwise matched the repo. ssh rereads the
  file at each launch, so an update needs no restart: as `_studio`, replace
  `~/.ssh/config` atomically (`cat > config.new && mv -f config.new config`).
  The Tdarr LaunchDaemon `com.danteb.studio-tdarr`
  runs a small root-only launcher that takes only the path of a root-owned
  session script directly in `/Library/PrivilegedHelperTools` and runs nothing
  else; that script drops to `_studio` for the node.
- **The launcher holds the one privacy exception the node needs: Full Disk
  Access.** macOS privacy (TCC) denies every file open on the SMB mounts to a
  daemon's process tree unless a third-party launcher holding the grant leads it
  ([why and how](README.md#full-disk-access-for-the-nodes-launcher)). The grant
  is bound to the file's path and code hash, so **never rebuild, re-sign or
  replace the launcher.** Installed 2026-11-14 with CDHash
  `951ac16ad48cee8d87d71678b30d87ed91207bf9`. A few harmless denied TCC entries
  (`auth_value` 0, such as `smbd`, Homebrew `ffmpeg` and `siriactionsd`) remain
  from the diagnosis.

Simpler alternatives: a Tdarr Pro unmapped node (no share or tunnel; costs
money, and Pro would also honor node tags and library exclusions), or a read-only
LAN share limited to the Studio's IP. If Mac encoding is abandoned, remove the
tunnel, mounts, relays and Samba too; speech does not use them.

## Docker

**Intent:** use the best suitable way to manage containers on the Studio when
there is a service that needs them. Colima was an agent recommendation, not
Dante's preference over Docker Desktop or other runtimes. Dante requested its
removal until there is an actual container workload.

**Current:** removed on 2026-11-13. Before removal, the VM had no containers or
volumes, only the `hello-world` smoke-test image; no service depended on it.
Removed the `com.danteb.colima` LaunchDaemon and plist, VM and data disk,
Colima, Docker CLI, Compose, Buildx and Lima, plus their Studio-specific
configuration, shared directory, cache and logs. No Colima/Lima processes
remain. Native Whisper and Ollama remain installed and working.

When a service is chosen, evaluate its needs and the available runtimes rather
than automatically restoring Colima. If Colima is still appropriate, the old
LaunchDaemon is recoverable with
`git show 7253f89:macos/com.danteb.colima.plist`. Share only what the service
needs, never admin SSH keys or unrelated production media. MLX/Metal work
cannot run inside Colima's Linux VM, so keep it native. An agent suggested
keeping storage, databases, *arr apps, DNS, NPM and auth on the server.

## Where everything lives

### In git

| Path | Contents |
|---|---|
| `macos/admin/` | sshd hardening and dotfiles |
| `macos/` | Worker provisioning, `home.arpa` resolver, tunnel, share mount helper, the Tdarr launcher (C source), session and start scripts, and plists |
| `macos/install/` | `install-tdarr-node.sh` installs or updates the Studio's Tdarr node and is safe to rerun: it checks and builds everything before replacing anything, builds the launcher only when missing, and has the worker write its own files, so root never writes inside the worker's tree (Linux-tested only so far). `install-tdarr-node-bundle.sh` swaps in a pinned official node bundle (or `--rollback`s to the previous tree) while the node is stopped; its worker half was exercised against the real 3.12.00 bundle in a scratch home on No-Face, not yet on the live tree. The other installers are historical one-time scripts from 2026-11-13, not ready-to-rerun provisioning: their staging inputs and comparison models were removed; reusable sources are in `macos/` and `macos/ai/` |
| `macos/checks/` | Isolation checks: worker boundaries, share access, Tdarr node authentication |
| `macos/install/install-tailscale.sh` | Tailscale installer (`wake` has its own installer in [dantebarbieri/wake](https://github.com/dantebarbieri/wake)) |
| `macos/install/install-wake-web.sh`, `macos/wake-web/` | wake-web fallback installer, LaunchDaemon and wrapper |
| `macos/ai/` | Whisper adapter, Ollama and Whisper plists, `_bazarr` sshd drop-in and provisioning script, comparison/review helpers, model evaluation and `COMPARISON.md` findings |
| `docker/compose.studio.yml` | Server Samba share and relays (opt-in profile `studio-transfer`) |
| `docker/compose.ai.yml`, `docker/dockerfiles/studio-whisper-tunnel/` | Bazarr's SSH forward to the Studio's Whisper adapter |
| `docker/dockerfiles/bazarr/` | Patched Bazarr image (rejects Whisper HTTP errors) |
| `macos/clean-edit/`, `macos/install/install-clean-edit.sh`, `macos/ai/004-clean-edit-forwarding.conf` | Clean-edit API, its rerunnable installer and the `_musicedit` sshd drop-in (provisioned by `ai/provision-ai-forwarding.sh clean-edit`); the server side is `studio-clean-edit` in `docker/compose.ai.yml` |
| `docker/tdarr/` | The offload module and flow installer, the node-settings configurator and the update-lease script (the rest is the server's own Tdarr tooling) |
| `nixos/modules/ssh.nix`, `users.nix` | `studio-tunnel` restrictions and the Studio's admin key |

### On the Studio

| Item | Location | Remove |
|---|---|---|
| Admin setup | `/etc/ssh/sshd_config.d/000-studio-hardening.conf`, `/etc/resolver/home.arpa`, dotfiles, `~/.ssh` | Keep unless replacing |
| Shared OpenCode server | `dantebarbieri`'s `~/Library/LaunchAgents/com.danteb.opencode.plist`, `~/.opencode/bin/`, private OpenCode config, state and session DB | [Pairing, maintenance and removal](#shared-opencode-sessions) |
| Personal memory | `~/.memory/`, `~/.local/bin/memory-backup`, `~/Library/LaunchAgents/com.danteb.memory-backup.plist`, `~/.local/state/memory-backup.log` | [Removal](#personal-memory) |
| Whisper, Ollama | `com.danteb.studio-whisper`, `com.danteb.studio-ollama`; models in the worker home | `sudo launchctl bootout system/<label>`, delete the plist and worker data |
| Bazarr forwarding account | `_bazarr`, `/etc/ssh/sshd_config.d/002-bazarr-forwarding.conf`, `/etc/ssh/bazarr-forwarding-keys`, membership in `com.apple.access_ssh` | [Transport removal](ai/README.md#bazarr-transport-and-cutover) |
| Clean-edit API | `com.danteb.studio-clean-edit`, `/var/lib/studio-worker/clean-edit/`, `logs/clean-edit*.log`, HTDemucs weights in the worker's Hugging Face cache | [Removal](clean-edit/README.md#removal) |
| Clean-edit forwarding account | `_musicedit`, `/etc/ssh/sshd_config.d/004-clean-edit-forwarding.conf`, `/etc/ssh/clean-edit-forwarding-keys`, membership in `com.apple.access_ssh` | [Removal](clean-edit/README.md#removal) |
| Maintenance forwarding account | `_arrmaint`, `/etc/ssh/sshd_config.d/003-arr-maint-forwarding.conf`, `/etc/ssh/arr-maint-forwarding-keys`, membership in `com.apple.access_ssh` | [Transport removal](ai/README.md#ollama-transport) |
| Tailscale | `com.tailscale.tailscaled`, `/usr/local/bin/tailscaled`, state in `/Library/Tailscale/`; Homebrew `tailscale` | `sudo tailscale logout`, `sudo tailscaled uninstall-system-daemon`, `brew uninstall tailscale`, delete the machine in the admin console |
| wake | `/usr/local/bin/wake`, `com.danteb.wake-update` (`/Library/LaunchDaemons/com.danteb.wake-update.plist`), `/var/log/wake-update.log` | `curl -fsSL https://raw.githubusercontent.com/dantebarbieri/wake/main/install/install.sh \| sudo sh -s -- --uninstall` |
| wake-web (installed 2026-12-03) | `/usr/local/bin/wake-web`, `/usr/local/libexec/wake-web-run`, `/usr/local/libexec/wake-uptime-probe`, `com.danteb.wake-web`, `/var/log/wake-web/`, `/etc/wake-web/env` (BMC credentials), `/var/lib/wake-web/` (SSH key), `/usr/local/share/wake-web/` (tile pictures in `icons/`, a copy of the public key), account `_wakeweb`, its ACLs on Homebrew `ipmitool`, the Tailscale Serve config | `sudo bash macos/install/install-wake-web.sh --uninstall`, then the steps it prints; delete the BMC operator account and the key's lines on the targets |
| Tunnel and mounts | `com.danteb.studio-transfer`; mounts under `/private/var/lib/studio-worker/mounts/` | Unmount, `bootout`, delete the plist |
| Native Tdarr node (production TV encoder since 2026-11-22; auto-resumes) | `com.danteb.studio-tdarr` (plist in `/Library/LaunchDaemons`), the launcher and session script `/Library/PrivilegedHelperTools/com.danteb.studio-tdarr-{launcher,session}`, `/var/log/studio-tdarr`, worker `tdarr/` (node, `Custom/` modules and any `Custom.superseded.*` the installer moved aside), any `tdarr.previous-*` / `tdarr.failed-*` trees left by `install-tdarr-node-bundle.sh`, the launcher's Full Disk Access entry in System Settings | `sudo bash macos/install/install-tdarr-node.sh --stop` boots it out, disables it, waits up to a minute for the node, its encoders and any share probe to exit and lists whatever is left (exit 3). To remove it, delete those files (`Custom.superseded.*` is root-owned and needs `sudo`) and the launcher's Full Disk Access entry; optionally `sudo launchctl enable system/com.danteb.studio-tdarr` to clear the disabled flag. Old `tdarr.previous-*` / `tdarr.failed-*` trees can be deleted with `sudo rm -rf` once the running node is healthy |
| Isolated Tdarr lab (removed 2026-11-13) | `/Library/LaunchDaemons/com.danteb.tdarr-lab-node.plist`, `/Library/LaunchDaemons/com.danteb.tdarr-lab-mount-media.plist`, `/Library/LaunchDaemons/com.danteb.tdarr-lab-mount-cache.plist`; `/var/lib/studio-worker/tdarr-lab-SfSmBI8k`; `/var/log/tdarr-lab-SfSmBI8k` | Removed after explicit authorization. Preflight found regular files/directories only, no symlinks or special files; post-check confirmed all five targets absent |
| Worker account | `_studio`, `/var/lib/studio-worker`, `001-studio-worker.conf`, ACLs from `allow-worker-tools.sh` | Last: remove the ACLs (`ls -le`), `sudo dscl . -delete /Users/_studio`, delete the home and conf |
| Initial benchmark subtitles (keep) | `~/Services/ai-staging/benchmark-20261113/`, `baseline/`, `qwen/`, and `/var/lib/studio-worker/ai-tests/`; only `.srt`/`.ass` files remain in these initial test directories | Keep until a speech default is chosen |
| Same-input comparison evidence | `~/Services/ai-staging/comparison-20261113/`: re-extracted PCM, references, endpoint outputs/errors, source manifest, timings and runtime fingerprints | Keep private for review; do not overwrite previous outcomes |
| Telugu timing-repair rerun | `~/Services/ai-staging/telugu-repair-20261113-v2/`: new response, HTTP metadata and review metrics; previous adapter/worker backups in `/var/lib/studio-worker/ai-tests/telugu-repair-20261113/` | Keep private and separate from the initial failed request |
| Telugu faster-whisper route | Model in the worker's Hugging Face cache (`models--Systran--faster-whisper-large-v3`, 2.9 GiB); pre-route adapter code in `/var/lib/studio-worker/ai-tests/deploy-20261113-backup/`; trial outputs, plus a duplicate admin copy of the model in `hf/`, in `~/Services/ai-staging/telugu-faster-whisper-20261113/`; deployment staging in `~/Services/ai-staging/deploy-20261113/` | Restore the backup and `uv sync` to roll back. With approval, delete the trial's `hf/` and the deployment staging once results are recorded |

Deleted with Dante's approval on 2026-11-13: the admin's Hugging Face and uv
download caches, the worker's uv cache, the duplicate Tdarr download, staging
venv, benchmark audio, and duplicate scripts. Reusable scripts are in
`macos/install/`, `macos/checks/` and `macos/ai/`. The worker's
`ai-tests/models/asr` and `ai-tests/models/aligner` (6.1 GiB combined) and
`mlx-qwen3-asr` uv tool were also removed. This Qwen speech experiment is
separate from Ollama's **retained `qwen3:8b`** language model. The worker's
Whisper model, service environment and `mlx-whisper` tool are retained.

All 28 initial subtitle files retained their SHA-256 hashes through cleanup.
The later same-input comparison re-extracted audio into its separate private
directory above. An empty uv cache/lock directory may be recreated by uv and
is not a leftover model download.

### On the homeserver

| Item | Location | Remove |
|---|---|---|
| Samba and relays | `studio-media-share`, `studio-transfer-relay`, `studio-tdarr-relay`, started with the private overlay `/srv/docker/data/studio-transfer/compose.studio.yml` (holds the `samba.env` secret) | `docker rm -f` the three, remove their networks, delete `/srv/docker/data/studio-transfer` and the cache dir. A main-file `up --remove-orphans` also removes them |
| sshd | `/etc/ssh/sshd_config` is a root-owned copy shadowing the Nix symlink, plus a `studio-tunnel` Match block; backups in `/var/backups/studio-transfer/` | Restore the Nix symlink and reload sshd. Once `ssh.nix` with the same Match block is on `main`, a NixOS activation does this and keeps the tunnel; before that, activation drops the block (the tunnel fails closed) |
| Tunnel account | `studio-tunnel`, `/etc/ssh/studio-transfer-keys` | `userdel`, delete the file, drop it from `users.nix`/`ssh.nix` |
| Studio admin key | `~/.ssh/authorized_keys`, `users.nix` | Delete the line |
| Bazarr's Whisper link | `studio-whisper` container; key and pinned Studio host key in `/srv/docker/data/studio-whisper-tunnel`; Bazarr's `whisperai` endpoint and timeout | Restore the `whisperasr` service to `compose.ai.yml` from git (last present in `66fa2ee`), point Bazarr back at it, then [remove the transport](ai/README.md#bazarr-transport-and-cutover) |
| Mirror's clean-edit and Ollama links | `studio-clean-edit` container, key and pinned host key in `/srv/docker/data/studio-clean-edit-tunnel`; `spotify-playlist-sync` on `arr-ai` and `clean-edit` | [Removal](clean-edit/README.md#removal); unset `CANDIDATES_PLAYLIST` to stop using Ollama |
| Bazarr migration rollback/evidence | `/srv/docker/data/bazarr/config/studio-migration-20261113/`: pre-cutover config and SQLite backup, aggregate `smoke-result.json`; original image tagged `bazarr-before-studio:20261113` | Backups contain secrets; keep private. Endpoint rollback normally needs only the settings change, not database restoration |
| Tdarr | Active `Studio-Native` node and `homeserver-hevc-offload-v2` on the three TV libraries; disabled canary libraries; versioned worker modules in `Custom/`, dedicated API key, snapshots in `/srv/docker/data/tdarr/server/Tdarr/Custom/backups/` (mode 0600; may hold credentials) | Follow the guarded rollback runbook, stop the auto-resuming Mac daemon, then delete the node, canary libraries and flows in the UI and revoke the key |
| AdGuard | Two `home.arpa` rewrites | AdGuard UI, DNS rewrites |
| No-Face memory backup | `/data/backups/no-face-memory.git` (private) | [Removal](#personal-memory) |

## Open items

1. Cold-boot test, with FileVault off: check that Ollama, Whisper and
   `tailscaled` come back on their own, and decide whether to set up automatic
   login for the LaunchAgents. The unplanned 2026-11-14 power loss was the first
   real one (see [Headless](#headless-and-back-on-its-own-after-power-loss)).
2. Retired `WorkPC` and `DESKTOP-DD5K2PO` SSH keys: gone from the Studio and
   removed from `users.nix` in `effca18`. After it merges and the server
   rebuilds, check the server's `~/.ssh/authorized_keys` holds no copies.
3. Use `home.arpa` for future service integrations. Admin SSH migration is
   complete on the reachable hosts; the MacBook is intentionally unchanged.
4. Speech: Bazarr's cutover is complete
   ([details](ai/README.md#bazarr-transport-and-cutover)) and the server's
   `whisperasr` has been removed. English remains a proofread
   fallback; Japanese and Telugu still need audio-grounded review, not more
   overlap scoring.
5. Ollama: pick a first automation, or remove it.
6. Tdarr: the TV cutover is done (2026-11-22). Finish the
   [remaining operational checks](../docker/docs/TDARR-STUDIO.md#open-checks-before-cutover)
   and settle the Studio's worker count and x265 `pools`. Decide
   whether to secure the Studio's power (a UPS); an unplanned power loss stops
   the offload until the Studio is back.
   Homebrew upgrades of `ffmpeg`, `ollama` or `uv` create new Cellar
   directories without the worker's ACLs. Upgrade them in a planned window,
   then rerun `allow-worker-tools.sh` and restart the services
   ([README](README.md)). A new `ffmpeg` can also bring a new x265.
7. After the next NixOS activation, check the server's sshd file is the Nix
   symlink and reconcile the private transfer Compose overlay with
   `compose.studio.yml`. The Bazarr migration does not rebuild NixOS or
   change the Tdarr transfer setup.
