# Docker agent guidance

Shared instructions for work in `docker/`, in addition to the root `AGENTS.md`.

## Key Files

- `docker-compose.yml` — Main index. Uses `include:` to pull in category files. Defines `proxy` network and Authelia secrets. **Do not change `name: compose`** — it would orphan 13 named Docker volumes.
- `compose.common.yml` — Base service templates consumed via `extends:` (never included directly).
- `compose.*.yml` — Category files. Standalone `config` is safe for validation; never use standalone `up` on the server. Deploy through the main index to preserve shared networks and volumes.
- `hwaccel.transcoding.yml` / `hwaccel.ml.yml` — GPU passthrough profiles (nvenc, cuda, vaapi, etc.) consumed via `extends:`.
- `sample.env` — Template for `.env` (not committed). Documents all required variables. Follow the root `AGENTS.md` secrets rules and `docs/ENVIRONMENT.md`; never read or print `.env` or a container's environment.

## Service Templates (`compose.common.yml`)

All services should extend one of these:

| Template | What it adds |
|----------|-------------|
| `common-service` | `restart: unless-stopped`, JSON logging (10m/3 files) |
| `hotio-service` | + PUID/PGID/TZ for Hotio images |
| `linuxserver-service` | + PUID/PGID/TZ for LinuxServer.io images |
| `gpu-service` | `restart: unless-stopped`, `devices: ["nvidia.com/gpu=all"]` (no logging block; set `logging:` on the service) |

## Custom Dockerfiles (`dockerfiles/`)

- `dockerfiles/Dockerfile.it-tools` — Bump the fork's tag and digest together. Preserve the overlay's Discord timestamp page, external-tools entry and service-worker patch; the build must fail if an upstream change invalidates that patch.
- `dockerfiles/abrp-bridge/` — Sends the car's Bluelink battery level to A Better Routeplanner. Reads Hyundai's saved state only; never add forced refreshes on a schedule, which drain the car's 12 V battery. See `docs/ABRP.md`.
- `dockerfiles/spotify-playlist-sync/` — Mirrors Spotify playlists into Plex playlists (Navidrome via `plex-navidrome-sync`), reading Spotify with its own Spotify app login (`SPOTIFY_CLIENT_ID`, PKCE token in its state dir) and adding missing songs' albums to Lidarr (ISRC → MusicBrainz → Lidarr). Owns its Plex playlists. Also appends hand-picked Plex playlists, swaps explicit songs for clean edits from the Studio (`studio-clean-edit`, writes `Clean Edits/` in the music library), and fills a love-song candidates playlist with the Studio's Ollama. Networks `music-maintenance`, `clean-edit`, `arr-ai`. See `docs/MUSIC.md`.
- `dockerfiles/music-cover-fallback/` — Opt-in shared `cover.jpg` fallback for albums with no Lidarr or local art. Uses the `music-maintenance` network with Lidarr/Plex, not `proxy`; matches store releases conservatively and never writes audio tags. See `docs/MUSIC.md`.
- `dockerfiles/music-lyrics-fallback/` — Opt-in LRCLIB sidecars for Plex and Navidrome; exact artist/title/album and actual-duration checks, no audio writes or lyric replacement. Navidrome stays read-only; enhanced lyrics use Lyricsfile YAML alongside Plex-compatible LRC/TXT. See `docs/MUSIC.md`.
- `dockerfiles/homepage-inventory/` — Internal GET-only compact widget adapter: two fallback tiles or 2-4 application metrics from fixed SQLite queries, aggregate-only PostgreSQL views, local metrics and deployed capability catalogs. `scripts/setup-homepage-widgets.sh` provisions restricted roles and generated collector credentials. `snapotter-widget` uses the same image inside SnapOtter's namespace to reach loopback-only PostgreSQL; no database port is exposed. The Docker socket and SQLite mounts still make the main adapter trusted; see `homepage/README.md`.
- `dockerfiles/convertx/` — Extends upstream ConvertX: restores omitted optional packages (ImageMagick SVG coders, HEIC/AVIF encoders, LaTeX `soul`, Office metric fonts), adds ImageMagick JXL delegates and larger pixel-cache limits, and wraps `soffice` with a per-invocation profile so concurrent LibreOffice conversions don't collide
- `dockerfiles/Dockerfile.jellyfin` — Injects Finity theme CSS/JS into `index.html` via sed
- `dockerfiles/Dockerfile.qbittorrent` — Bundles the official stable VueTorrent assets into LinuxServer qBittorrent; `build --pull` updates both through the normal update job
- `dockerfiles/Dockerfile.sveltekit` — Multi-stage Node alpine build, parameterized via `ARG APP_NAME`; read the Dockerfile for the current base version
- `dockerfiles/bmc-monitor/` — Alpine with ipmitool, curl, jq + `bmc-ip-monitor.sh` polling script
- `dockerfiles/port-sync/` — curlimages/curl + `port-sync.sh` qBittorrent VPN port sync script
- `dockerfiles/minecraft-portal/` — Stdlib-Python server pages and Prism Launcher `.mrpack` builder for the Minecraft servers, configured in `servers.json`. Its `minecraft-portal-docker` socket proxy may only list containers (inspect leaks env secrets). See `docs/MINECRAFT.md`
- `dockerfiles/earth/`, `dockerfiles/cities/` — Self-updating itzg images (as `dockerfiles/matcha/`): `update.py resolve` picks the newest Earth Platform release / stable Paper + Multiverse at build time (compose `no_cache`), `update.py start` installs it, refuses downgrades and publishes it to `minecraft-portal-feed`. `dockerfiles/cities-arnis/` is the sha256-pinned Arnis CLI used by `minecraft-cities/auto-regenerate.sh` (NixOS timer `minecraft-cities-regenerate`). See `docs/MINECRAFT.md`
- `dockerfiles/vpn-netns-watcher/` — docker:cli + compose plugin + `vpn-netns-watcher.sh`; watches `vpn-netns` start events and force-recreates gluetun/qbittorrent/qbit-port-sync/qbit-manage when their network sandbox drifts from vpn-netns (e.g., after a `pause` image bump recreates vpn-netns and orphans the siblings on the destroyed netns)
- `dockerfiles/media-upload-guard/` — Caps qBittorrent/Soulseek uploads during remote Plex/Jellyfin video (strictly) and music (gently); publishes playback status for NixOS offsite-backup throttling. Shares `vpn-netns` and is included in its watcher. Deployment order and restore procedure: `docs/PLEX.md`.

## Shell Scripts (`scripts/`)

All use `set -euo pipefail` (bash) or `set -eu` (POSIX sh).

- `scripts/deploy-update.sh <service>` — Pull, rebuild, zero-downtime restart
- `scripts/setup-vpn-watcher.sh` — One-time setup, copies vpn-watcher.sh to `${DATA}` path
- `scripts/vpn-watcher.sh` — Long-running Docker event monitor (POSIX sh, debounced restarts)
- `scripts/reorder-episodes.py <order.json>` — Renumbers a show's files into the custom order in `scripts/episode-orders/` (see `docs/KIM-POSSIBLE.md`)
- `scripts/pin-episode-metadata.py <order.json>` — Pins Plex/Jellyfin episode metadata for that custom order
- `scripts/setup-prowlarr-definitions.sh [--dry-run]` — Derives the custom Prowlarr definitions from upstream via `prowlarr/*.awk`; run daily by the update unit (see `docs/PROWLARR.md`)

## Service-Specific Docs (`docs/`)

- `docs/KIM-POSSIBLE.md` — Pinned custom episode order, kept outside Sonarr
- `docs/PROWLARR.md` — Custom Internet Archive and anime-only Nyaa definitions
- `docs/SABNZBD.md` — Forwarded-header trust and external access behind NPM
- `docs/MATRIX.md` — Synapse, Element, Coturn, PostgreSQL setup
- `docs/MATRIX-RTC.md` — LiveKit voice/video call integration
- `docs/NEXTCLOUD.md` — PostgreSQL, Redis, cron, reverse proxy config
- `docs/TDARR.md` — HEVC compression, library setup, Sonarr/Radarr integration
- `docs/TDARR-STUDIO.md` — Offloading TV HEVC encoding to the Mac Studio: encoder benchmark, handoff design, free-tier limits, cutover and rollback
- `docs/GAMES-EDGE.md` — Path routing for `games.danteb.com` (Caddy behind NPM), client addresses, old-address redirects
- `docs/AUDIOBOOKS.md` — Audiobookshelf, Storyteller readalouds, BookBridge (KOReader progress sync), libro.fm downloader

## Conventions

- Volume mounts: config at `${DATA}/<service>/config:/config`, bulk data under `${RAID}/shared/...`
- External project paths use env vars (`${TRAVEL_PLANNER_PATH}`), not relative paths
- Secrets: Authelia uses Docker secrets (files in `${DATA}/authelia/secrets/`). Everything else uses `.env` variables.
- Use `docker compose` (not `docker-compose`)
- **Environment variables** — always use YAML dictionary format (`KEY: value`), not list-of-strings format (`- KEY=value`).
- **`extends` + `build` requires explicit `image:`** — The templates in `compose.common.yml` use `image: alpine` as a placeholder. When a service has both `extends:` and `build:`, Docker Compose tags the built image with the inherited `image:` name. If multiple services extend the same template and build, they all get tagged `alpine` and the last build overwrites the others. **Always set an explicit `image:` name** (e.g., `image: skyjo-frontend`) on any service that uses both `extends:` and `build:`.
- **Script containers need `init: true`** — A bare python/sh/node/Go process running as PID 1 ignores SIGTERM unless it installs its own handler, so every stop waits out the timeout: 10 s per container on each update recreate, and the daemon's 180 s `default-stop-timeout` on reboot (16 containers held the 2026-11-29 reboot for 3 minutes). Add `init: true` to custom script/app services unless the process traps SIGTERM itself. Never put it on s6-overlay images (hotio, LinuxServer) or in `compose.common.yml`: s6 must be PID 1.

## IPv6

Docker's daemon has `ipv6 = true` with `fixed-cidr-v6 = "fd00::/80"` (ULA) and `ip6tables = true` (NAT masquerade). This means containers use internal ULA addresses but can reach the internet over IPv6 via NAT to the host's public GUA — identical to how Docker handles IPv4.

- The `proxy` network has `enable_ipv6: true` — services on it can accept inbound IPv6 (via port mapping) and make outbound IPv6 connections.
- The `ddns` network (in `compose.core.yml`) also has `enable_ipv6: true` — used by ddclient for IPv6 address detection.
- Endlessh has its own dual-stack network with explicit pools (the default IPv4 pools are exhausted). Keep it IPv6-enabled: otherwise Docker's IPv6-to-IPv4 proxy hides the client's address in its logs.
- Compose's auto-created `compose_default` network does **not** have IPv6. Services that need IPv6 must be on an explicitly IPv6-enabled network.
- When adding a new service that needs IPv6 connectivity, either put it on an existing IPv6-enabled network or create a new one with `enable_ipv6: true`.
