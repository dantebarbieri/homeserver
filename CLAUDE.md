# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Workflow Rules

- **Commit-and-push before suggesting a pull.** Whenever you tell the user to pull changes on the server (or try something that requires the latest code), you **must** commit and push first. Never say "pull and try" without having already pushed the commits.

## What This Is

A monorepo for homeserver infrastructure (domain: `danteb.com`). The server runs NixOS with 50+ Docker containers, an NVIDIA RTX 2070 SUPER for transcoding/ML, ~66TB RAID6 XFS storage, and ntfy-based alerting. All services are reverse-proxied via Nginx Proxy Manager, with Authelia SSO for services that lack built-in auth. Dual-stack IPv4/IPv6 with Spectrum ISP, ASUS GT-BE98 Pro router, and Cloudflare DNS (DNS-only, no proxy).

**DNS**: `*.danteb.com` is a wildcard CNAME pointing to `danteb.com`, which has A + AAAA records updated by ddclient. New subdomains need only an NPM proxy host — no Cloudflare changes required.

### Repository Layout

| Directory | Purpose |
|-----------|---------|
| `docker/` | Docker Compose orchestration — 18 category files, 50+ services |
| `nixos/` | NixOS system configuration — flake (`flake.nix` + `flake.lock`), `configuration.nix` importing `modules/`, Home Manager in `home/` |
| `macos/` | Mac Studio (`No-Face`, `192.168.50.80`; `ai-studio` remains an alias) compute companion — isolated native speech/models and the active native Tdarr CPU encoder; Calcifer controls, validates and publishes (`docker/docs/TDARR-STUDIO.md`) |
| `homepage/` | Homepage dashboard YAML config |
| `mail-config/` | Portable email/contacts setup (aerc, khard, vdirsyncer) — also used on macOS |
| `recyclarr-configs/` | TRaSH Guides quality profiles for Sonarr/Radarr |
| `vacation-planner/` | Shared PwC PTO forecast and vacation plan (`vacation.danteb.com`, Authelia one-factor), plus a Microsoft DTO tracker at `/microsoft/` with trips linkable across both plans — browser rules engines in `web/engine/`, stdlib JSON-state server in `server/` |
| `production-configs/` | Gitignored dir for production config copies (only `README.md` tracked) |

The Mac Studio is set up by hand, not declaratively. Read `macos/DECISIONS.md` before changing it: it separates Dante's intents from agent-chosen implementations (which may be replaced with better solutions), and lists where every piece lives and how to remove it. Update it with any Studio change. Server cooling findings are in `docs/SERVER-COOLING.md`.

### Production Server Paths

- **Server IP**: `192.168.50.100` (IPv4), `2603:8080:1e00:1c97:9e6b:ff:fe45:2bc2` (IPv6 GUA)
- **Network**: `bond0` (active-backup) — `enp66s0f0` + `enp66s0f1`, MAC pinned to `enp66s0f1`
- **Monorepo clone**: `/srv/homeserver` (owned by root, pulled by systemd timer)
- **Docker data**: `/srv/docker/data` (persistent service configs)
- **Backward-compat symlink**: `/srv/docker/compose` → `/srv/homeserver/docker`
- **Bulk storage**: `/data` (RAID6 mount, referenced as `${RAID}`)
- **BMC (IPMI)**: `192.168.50.50` (ASRock Rack, dedicated IPMI port) — reverse-proxied at `https://ipmi.danteb.com` via NPM with Authelia SSO (admins-only, two-factor). BMC bonding must be **disabled** in BMC web UI (Settings → Network → Network Bond Configuration) or the host cannot reach the BMC. The BMC uses HTTPS (self-signed) with `proxy_ssl_verify off` in NPM.
- **Modem and router**: `https://modem.danteb.com` and `https://router.danteb.com` are public NPM hosts with the same admins-only two-factor gate. Unlike IPMI, both **require upstream TLS verification**. Use [the device trust runbook](docker/docs/DEVICE-ADMIN.md); never copy IPMI's verification exception. Keep the Authelia bridge outside `192.168.100.0/24`.

### Router (ASUS GT-BE98 Pro)

**WARNING: Assume any router settings change triggers a reboot.** The ASUS GT-BE98 Pro reboots on many configuration changes (including DHCP DNS settings), causing a brief network outage for all LAN devices. Always warn the user before recommending router changes and suggest making them during a low-usage window. Never assert a router change is safe unless there is confirmed evidence it does not reboot.

| Setting Change | Reboots? |
|----------------|----------|
| LAN → DHCP Server → DNS Server | **Yes** |
| Firewall → General → IPv6 Firewall inbound rules | No on firmware 3.0.0.6.102_39442: Apply only restarted the firewall and the sites stayed up (2026-12-09). Earlier firmware rebooted, so check again after a firmware update. |
| WAN → Virtual Server / Port Forwarding (IPv4) | No; edits save on the dialog's OK and only restart the firewall |
| LAN → DHCP Server → Manual Assignment (adding a reservation) | Wi-Fi restarted when Jiji's reservation was applied (2026-11-28). A full router reboot was not confirmed. |

### External Projects (not in this repo)

Some Docker Compose services build from repos outside this monorepo. Their paths are configured via environment variables in `.env` (see `docker/sample.env`):
- `${TRAVEL_PLANNER_PATH}` — SvelteKit travel planning app (`compose.websites.yml`)

The web games (Pandemic, Stratego, Sorry, Skyjo) and the shared accounts service build straight from their GitHub repositories at commits pinned in `docker/games.lock.env` (games) and `compose.websites.yml` (accounts). `docker/scripts/deploy-games.sh` builds and promotes the games through drain/quiesce/check-compat gates, keeping `:prev` for rollback; see `docker/docs/GAMES-DEPLOY.md` and `docker/docs/ACCOUNTS.md`.

## Docker Compose (`docker/`)

### Architecture

`docker-compose.yml` is the main index — it uses the Compose `include:` directive to pull in category files (`compose.*.yml`). Each category file is self-contained and can run independently: `docker compose -f compose.<category>.yml up -d`.

`compose.common.yml` is **never included** — it provides base service templates (`common-service`, `hotio-service`, `linuxserver-service`, `gpu-service`) consumed via `extends:`. Similarly, `hwaccel.transcoding.yml` and `hwaccel.ml.yml` provide GPU passthrough profiles via `extends:`.

### Category Files

| File | Services |
|------|----------|
| `compose.ai.yml` | studio-whisper, studio-ollama (profile `arr-ai`), studio-clean-edit |
| `compose.core.yml` | nginxproxymanager, ddclient, endlessh, bmc-ip-monitor |
| `compose.auth.yml` | authelia, postgres, redis |
| `compose.dashboards.yml` | homepage, homepage-socket-proxy, dashdot |
| `compose.downloads.yml` | vpn-netns, gluetun, qbittorrent, slskd-netns, gluetun-slskd, slskd, sabnzbd, flaresolverr, qbit-manage |
| `compose.gaming.yml` | minecraft (Earth), matcha-minecraft, minecraft-cities, minecraft-portal, minecraft-portal-docker, hytale, satisfactory |
| `compose.git.yml` | forgejo, postgres |
| `compose.immich.yml` | immich-server, immich-machine-learning, redis, postgres |
| `compose.matrix.yml` | synapse, element, coturn, livekit, lk-jwt-service, postgres |
| `compose.media.yml` | plex, jellyfin, navidrome, plex-navidrome-sync, spotify-playlist-sync, music-cover-fallback, anime-relations, komga, komf, suwayomi, calibre-web, audiobookshelf, storyteller, bookbridge, librofm-downloader, postgres |
| `compose.nextcloud.yml` | nextcloud, nextcloud_cron, postgres, redis |
| `compose.romm.yml` | romm, mariadb |
| `compose.searxng.yml` | searxng, redis (valkey) |
| `compose.starr.yml` | radarr, radarr-maint, sonarr, sonarr-maint, lidarr, lidarr-maint, bazarr, prowlarr, seerr, aurral, soularr, soularr-fallback, tdarr, recyclarr |
| `compose.utilities.yml` | vaultwarden, syncthing, ntfy, adguardhome, it-tools, code-server, convertx, snapotter, stirling-pdf, changedetection-io, sockpuppetbrowser |
| `compose.websites.yml` | travel-planner, vacation-planner, skyjo, skyjo_server, skyjo_postgres, sorry, sorry_server, pandemic, pandemic_server, stratego, stratego_server, accounts, accounts_postgres |

### Networking Patterns

- **`proxy` network** — shared by all services with a web UI behind Nginx Proxy Manager. IPv6 enabled, defined in `docker-compose.yml`. Each category file redeclares it for standalone compatibility. Do not put non-web services on this network.
- **`ddns` network** — IPv6-enabled network for ddclient DDNS operations (defined in `compose.core.yml`).
- **Internal networks** — purpose-specific (e.g., `authelia`, `immich`, `starr`, `komics`). Web-facing services join both `proxy` + internal; pure backends (DBs, caches) join only internal.
- **VPN namespace** — `vpn-netns` (pause container) → `gluetun` → `qbittorrent` share one network via `network_mode: "container:vpn-netns"`. The pause container joins `proxy` with alias `qbittorrent`. `slskd-netns` → `gluetun-slskd` → `slskd` is a second, identical stack (ProtonVPN forwards one port per tunnel).
- **Game servers** — direct host port mapping, no networks defined.
- **Endlessh** — dedicated dual-stack `endlessh` network preserves source IPs for both families. An IPv4-only bridge makes Docker's IPv6 proxy hide clients behind its gateway, breaking source attribution.
- Cross-stack communication uses shared internal networks (e.g., `flaresolverr`) rather than putting non-proxied services on `proxy`.

### Subdomain Naming Convention

The default rule is: **use the container/service name as the subdomain** (e.g., `radarr.danteb.com`, `sonarr.danteb.com`, `authelia.danteb.com`). Then add NPM **redirection hosts** for common alternative names people might type (e.g., `torrent.danteb.com` → `qbittorrent.danteb.com`).

**Exceptions** — some services use a shorter or more meaningful subdomain instead of the container name:

| Subdomain | Container | Why |
|-----------|-----------|-----|
| `calibre` | calibre-web | The library matters, not the frontend app |
| `cloud` | nextcloud | Canonical name in Nextcloud docs |
| `code` | code-server | Short canonical name |
| `git` | forgejo | The hosting concept matters, not the Gitea fork |
| `immich` | immich_server | Project name, not the `_server` suffix |
| `ipmi` | (BMC at 192.168.50.50) | Describes the protocol/interface |
| `kosync` | bookbridge (port 5758) | KOReader sync protocol endpoint; dashboard stays at `bookbridge` |
| `matrix` | synapse | Matrix is the protocol, Synapse is the implementation |
| `tools` | it-tools | Short canonical name |
| `travel` | travel-planner | Shortened |
| `uptime` | uptime-kuma | The concept matters, not the tool |
| `vacation` | vacation-planner | Shortened |
| `wake` | wake-web (native NixOS service, not a container) | The action matters, not the web frontend |

The guiding principle: prefer the **concept, protocol, or canonical project name** over the specific container/implementation name when they differ meaningfully. If someone swaps the underlying app (e.g., Forgejo → Gitea → GitLab), the subdomain should still make sense.

### Environment Variables (from `.env`, not committed)

- `${DATA}` — persistent service config/data (e.g., `/srv/docker/data`)
- `${RAID}` — bulk storage (media, torrents, photos)
- `${HOST_UID}` / `${HOST_GID}` / `${TZ}` — permissions and timezone
- Authelia secrets use Docker secrets (files under `${DATA}/authelia/secrets/`)

### Custom Dockerfiles

- `dockerfiles/convertx/` — extends upstream ConvertX with the optional packages, ImageMagick tweaks, and LibreOffice wrapper its conversions need
- `dockerfiles/Dockerfile.jellyfin` — patches Jellyfin's `index.html` to inject the Finity theme
- `dockerfiles/Dockerfile.sockpuppetbrowser` — refreshes Google Chrome stable and Debian packages on each nightly build, since the upstream image lags Chrome security releases
- `dockerfiles/flaresolverr/` — FlareSolverr with Debian's Chromium swapped for Chrome for Testing stable plus its matching chromedriver on each nightly build (`install-chrome.py`; fails if the versions differ)
- `dockerfiles/Dockerfile.it-tools` — serves sharevb's IT-Tools fork (~480 tools: timezone, calendar, Markdown, GPT-token and more; pinned by digest) from a current `nginx-unprivileged:stable-alpine` on port 80, since the fork's own image freezes nginx between its releases; bump the tag and digest together. `dockerfiles/it-tools-overlay/` adds the Discord timestamp generator (`/discord-timestamp.html`, self-contained, listed under Datetime through the fork's `external-tools.json`) and patches `sw.js` so the service worker doesn't answer that page with the SPA; the build fails if a fork bump changes the line the patch targets
- `dockerfiles/Dockerfile.sveltekit` — generic multi-stage SvelteKit build, parameterized via `ARG APP_NAME`
- `dockerfiles/arr-maint/` — queue auto-fixers for Lidarr, Radarr and Sonarr: one image, a shared engine plus per-app rules, selected by `APP`
- `dockerfiles/bazarr/` — patches Bazarr's Whisper provider to reject HTTP errors instead of saving them as subtitles; the build fails if the patch no longer fits
- `dockerfiles/studio-whisper-tunnel/` — SSH forward that gives Bazarr (and only Bazarr) the Mac Studio's loopback Whisper API at `http://studio-whisper:9000`; setup in `macos/ai/README.md`
- `dockerfiles/soularr-fallback/` — track-level Soulseek search + Lidarr ManualImport for releases Soularr couldn't get
- `dockerfiles/plex-navidrome-sync/` — two-way Plex ↔ Navidrome sync of ratings, hearts, play counts and playlists
- `dockerfiles/spotify-playlist-sync/` — mirrors Spotify playlists (Wedding DnA → Wedding Reception) into Plex with its own Spotify app login, adding missing albums to Lidarr; also appends hand-picked songs, swaps in clean edits muted on the Mac Studio (`macos/clean-edit/`), and builds a love-song candidates playlist with the Studio's Ollama
- `dockerfiles/music-cover-fallback/` — opt-in daily shared `cover.jpg` fallback from Cover Art Archive, Apple Music and Deezer; never edits audio tags or replaces existing art
- `dockerfiles/bmc-monitor/` — BMC IP monitor (ipmitool + NPM API updater)
- `dockerfiles/port-sync/` — qBittorrent VPN port sync (gluetun forwarded port → qBit API)
- `dockerfiles/minecraft-portal/` — public status pages and Prism Launcher `.mrpack` builder for the Minecraft servers (`minecraft`/`mc`/`matcha`/`cities.danteb.com`); container states come from a list-only socket proxy. See `docker/docs/MINECRAFT.md`
- `dockerfiles/earth/`, `dockerfiles/cities/` — itzg images that pick the newest Earth Platform release / stable Paper with Multiverse at each nightly build (`no_cache`), like `dockerfiles/matcha/`, and publish it to the portal. `dockerfiles/cities-arnis/` runs Arnis for `minecraft-cities/auto-regenerate.sh`, which regenerates the Cities worlds after a Minecraft upgrade

### Adding a New Service

1. Place in appropriate `compose.<category>.yml` (or create a new one and add to `include:` in `docker-compose.yml`).
2. Extend from `compose.common.yml` — choose `common-service`, `hotio-service`, `linuxserver-service`, or `gpu-service`.
3. Mount config to `${DATA}/<service>/config:/config`, bulk data under `${RAID}/shared/...`.
4. Web UI services → join `proxy` + a dedicated internal network. Pure backends → internal only. No-comms services → no networks.
5. **Authelia SSO** — **Default stance: protect everything that doesn't protect itself.** Add Authelia (NPM forward auth) to any service with **no built-in auth** (e.g., Dashdot, OpenClaw, Prometheus) or **weak/untrustworthy auth** (e.g., BMC/IPMI). Services with solid built-in authentication (e.g., Grafana, Vaultwarden, Nextcloud, Open WebUI) handle their own security — do not double up. A few intentionally public services (e.g., IT-Tools) skip Authelia by design.
6. If the service exposes ports externally, add the port to **three places**: `networking.firewall` in `nixos/modules/networking.nix`, router IPv4 port forwarding, and router IPv6 firewall inbound rules.
7. **NPM proxy host** — create the proxy host in NPM. Use the container/service name as the subdomain by default; use a shorter/canonical name if it fits the exceptions in [Subdomain Naming Convention](#subdomain-naming-convention). Add **redirection hosts** (301) for common alternative names (e.g., `chat.danteb.com` → `openwebui.danteb.com`). Enable **WebSockets** for services that stream (chat UIs, real-time dashboards). Enable **Block Common Exploits** for standard web apps but skip it for API proxies where it may interfere with large POST bodies.
8. Update `homepage/` — add the service to `services.yaml` (follow the pattern in `homepage/CLAUDE.md`), add widget API key env vars to `docker/sample.env` **and** the `environment:` block in `docker/compose.dashboards.yml` (Homepage only sees env vars explicitly passed through — `.env` alone is not enough), and document key retrieval in `homepage/WIDGET_API_KEYS.md`.

### Commands

**WARNING: Never use `docker compose -f compose.<category>.yml up -d` on the server.** Running a category file standalone creates a separate Docker network (e.g., `docker_proxy` instead of `compose_proxy`), which breaks inter-container networking and causes 502 errors in NPM. Always use the main `docker-compose.yml` entry point so all services share the correct networks.

```bash
docker compose up -d                              # Start all
docker compose up -d <service>                    # Start one service
docker compose pull && docker compose up -d       # Update all
docker compose config                             # Validate merged config
./scripts/deploy-update.sh <service-name>            # Zero-downtime service deploy
```

`docker compose -f compose.<category>.yml config` is safe for **validation only** (it doesn't create containers or networks).

### Shell Convenience Functions

Defined in `nixos/docker-functions.zsh` and available system-wide on the server via ZSH:

| Function | Usage | Purpose |
|----------|-------|---------|
| `dci <svc>` | `dci bazarr` | Show image info (repo, tag, digest, created) |
| `dce <svc> <cmd...>` | `dce postgres psql -U myuser mydb` | Exec command in running container |
| `dcs <svc>` | `dcs bazarr` | Interactive shell (tries bash, then sh) |
| `dcl [-s <time>] <svcs...>` | `dcl -s 30m bazarr studio-whisper` | Follow logs with optional --since |
| `dcr [svcs...]` | `dcr bazarr studio-whisper` | Restart/recreate services |
| `dcu` | `dcu` | Quick update: git pull, pull/build/up, light prune (a failed image build only holds back that service; never touches the `mirklurk-release` wiki frontend) |
| `dcupdate` | `dcupdate` | Full update: git pull+push, pull/build, then down/up (skips the teardown if an image fails to build), heavy prune that keeps retained wiki images |

## NixOS (`nixos/`)

`nixos/flake.nix` builds the homeserver (hostname: `calcifer`, IP: `192.168.50.100/24`; flake attribute `homeserver`, also exported as `calcifer`) from `configuration.nix`, which imports one module per concern from `nixos/modules/`. `flake.lock` pins nixpkgs and Home Manager; a daily GitHub Actions job (`nixos-flake-update.yml`) bumps it after evaluation and tests pass. See `nixos/CLAUDE.md` for where things go.

Key system services managed by NixOS:
- **ZSH + zimfw** — default shell with plugin manager, Docker convenience functions in `nixos/docker-functions.zsh`, and nix helper functions — all sourced via `interactiveShellInit`
- **Home Manager** — integrated NixOS module; `nixos/home/danteb.nix` owns `danteb`'s `.zshrc`, `.zimrc`, git identity and `~/.ssh/config`. It is public and lands in the Nix store: secrets go in untracked `~/.zprofile.local` / `~/.zshrc.local`, never in Nix files
- **Docker daemon** — IPv6 (ip6tables NAT), CDI, live-restore disabled for graceful shutdown; use `sudo safe-reboot` to wait for backups/maintenance (supports `--check`, `--status`, `--cancel`, and sudo-free `--needed` to see whether installed updates need a reboot)
- **Firewall** — explicitly opened ports for HTTP/HTTPS, Plex, Coturn, LiveKit, game servers
- **Auto-update timer** — daily at 04:00, pulls monorepo from GitHub (`/srv/homeserver`), then `cd docker && docker compose pull && build && up -d`
- **OS auto-upgrade** — daily at 04:30, `nixos-rebuild boot` of the committed flake lock (staged for next boot)
- **RAID/drive monitoring** — `smartd`, `mdadm-ntfy`, 6-hourly health checks, weekly Sunday parity scrub — all alert via ntfy
- **SSH** — key-only on port 28

Rebuild: `sudo nixos-rebuild switch` (`git add` new files first — the flake only sees tracked files)

**Shell preference:** The server uses `zoxide` — always use `z` instead of `cd` when suggesting commands (e.g., `z /srv/homeserver`, not `cd /srv/homeserver`).

## Homepage Dashboard (`homepage/`)

YAML-based config for the [Homepage](https://gethomepage.dev/) dashboard. `services.yaml` defines all services with Docker container status monitoring, health checks via `siteMonitor`, and service-specific API widgets. `bookmarks.yaml` has external links and local management UIs (router, IPMI). See `WIDGET_API_KEYS.md` for obtaining API tokens.

When changing service URLs, IPs, or removing/renaming services, update the corresponding entries in `homepage/services.yaml` and `homepage/bookmarks.yaml` to keep the dashboard in sync.

## Mail Config (`mail-config/`)

Portable email/contacts setup: aerc (terminal email), khard (address book), vdirsyncer (CardDAV sync). Run `setup.sh` to install — it detects platform (macOS/Linux), symlinks configs, and bootstraps credential templates. Credentials use `pass` on Linux/WSL, Keychain on macOS.

This is now an optional legacy setup. The homeserver no longer installs its
mail/calendar packages or runs `vdirsyncer-sync`; existing data and credentials
are preserved. Do not recreate the NixOS integration without an explicit request.

## Recyclarr (`recyclarr-configs/`)

TRaSH Guides quality profiles synced to Sonarr/Radarr. See `recyclarr-configs/CLAUDE.md` for full details. Key points:
- 30 quality profiles per app (five exact + five upper-bound resolutions, each with standard/Anime/Anime Dub variants)
- YAML anchors deduplicate custom format profile lists
- Generic language CFs excluded from anime; Dub profiles require a local English-audio format with regression-checked score thresholds
- `secrets.yml` is gitignored — managed on server directly

```bash
# On the server: Recyclarr 9 runs as a server (daily sync at midnight) and the CLI runs through it
docker exec recyclarr recyclarr sync --preview
docker exec recyclarr recyclarr sync
```

## Production Config Copies (`production-configs/`)

Copy production configs here for local debugging — all contents except `README.md` are gitignored. See `production-configs/README.md` for details on what to copy and where it lives on the server.

Common sources: ddclient (dynamic DNS), Nginx Proxy Manager (reverse proxy, TLS certs, Authelia SSO snippets). **These contain secrets — never commit them.**

## Integration Points

- **NixOS → Docker**: NixOS enables the Docker daemon and runs the daily auto-update timer that pulls this monorepo and restarts services
- **Homepage → Docker**: container status/stats through `homepage-socket-proxy` (read-only broker allowing only container list and stats; Homepage has no socket mount); service API widgets for live stats
- **NPM → Authelia**: nginx snippets in NPM config provide SSO middleware (see `production-configs/` for reference copies)
- **NPM → Coturn**: Let's Encrypt certs from NPM are passed to Matrix's Coturn for RTC
- **Recyclarr → Starr**: runs as a container in `compose.starr.yml`, syncs quality profiles to Radarr/Sonarr via their APIs
- **Mail config**: optional portable templates remain in `mail-config/`; the former NixOS sync timer and server packages have been retired.
- **ddclient → Cloudflare**: updates A (IPv4) and AAAA (IPv6) DNS records for `danteb.com` every 5 minutes. Requires an IPv6-enabled Docker network (`ddns`) so it can detect the host's public GUA via NAT.
- **NPM → wake-web**: `wake.danteb.com` (Authelia admins, two-factor) proxies to the native `wake-web` NixOS service at `10.253.240.49:8787`. NPM reaches it over its dedicated `br-wake-web` bridge, the only interface the host firewall opens 8787 on; wake-web needs host networking for Wake-on-LAN. The tailnet-only fallback on No-Face is covered in `docker/docs/WAKE-WEB.md`.
- **NPM → BMC (IPMI)**: reverse-proxies `ipmi.danteb.com` to the ASRock Rack BMC at `https://192.168.50.50` with Authelia SSO (admins group, two-factor). Requires `proxy_ssl_verify off` (self-signed cert) and BMC bonding disabled (otherwise host→BMC traffic is blocked by NCSI sideband). The `bmc-ip-monitor` container auto-updates the proxy host if the BMC's DHCP IP changes.
- **Router → Server (IPv6)**: Unlike IPv4 port forwarding, IPv6 uses firewall allow-rules on the ASUS router (Firewall > IPv6 Firewall) specifying the server's GUA and permitted ports
