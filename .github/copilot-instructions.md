# Copilot Instructions — homeserver monorepo

## Overview

This is a monorepo for a NixOS-based homeserver running 50+ Docker containers. Domain: `danteb.com`. All services are reverse-proxied via Nginx Proxy Manager with Authelia SSO.

### Repository Layout

- `docker/` — Docker Compose orchestration (18 category files, 50+ services)
- `nixos/` — NixOS system configuration (flake; `configuration.nix` imports `modules/`; Home Manager in `home/`)
- `macos/` — Mac Studio (`No-Face`, with `ai-studio` as an alias) compute companion: isolated native speech/models and the active native Tdarr CPU encoder; Calcifer controls, validates and publishes (`docker/docs/TDARR-STUDIO.md`)
- `homepage/` — Homepage dashboard YAML config
- `mail-config/` — Portable email/contacts setup (aerc, khard, vdirsyncer)
- `recyclarr-configs/` — TRaSH Guides quality profiles for Sonarr/Radarr
- `vacation-planner/` — Shared PwC PTO forecast and vacation plan (`vacation.danteb.com`, Authelia one-factor), plus a Microsoft DTO tracker at `/microsoft/`
- `production-configs/` — Gitignored dir for production config copies (only `README.md` tracked)

The Mac Studio is set up by hand, not declaratively. Read `macos/DECISIONS.md` before changing it: it separates Dante's intents from agent-chosen implementations (which may be replaced with better solutions), and lists where every piece lives and how to remove it. Update it with any Studio change. Server cooling findings are in `docs/SERVER-COOLING.md`.

### Production Server

- Monorepo cloned at `/srv/homeserver`
- Docker data at `/srv/docker/data` (referenced as `${DATA}`)
- RAID storage at `/data` (referenced as `${RAID}`)
- Daily auto-update (04:00): pulls monorepo, then `cd docker && docker compose pull && build && up -d`

## Docker Compose (`docker/`)

### Architecture

`docker-compose.yml` is the main index file that uses the Compose `include:` directive to pull in category-specific compose files (`compose.*.yml`). Each category file is self-contained and can run independently with `docker compose -f compose.<category>.yml up -d`.

`compose.common.yml` is **never included** in `docker-compose.yml`. It provides base service templates (`common-service`, `hotio-service`, `linuxserver-service`, `gpu-service`) that other services reference via `extends:`. Think of it as an abstract base class file.

Hardware acceleration is split into two files (`hwaccel.transcoding.yml`, `hwaccel.ml.yml`) that provide device passthrough profiles consumed via `extends:`.

### Key environment variables

All services reference variables from `docker/.env` (not committed; see `docker/sample.env`):

- `${DATA}` — persistent service config/data (e.g., `/srv/docker/data`)
- `${RAID}` — bulk storage (media, torrents, photos)
- `${HOST_UID}` / `${HOST_GID}` / `${TZ}` — permissions and timezone
- `${TRAVEL_PLANNER_PATH}` — path to external project repo

### Networking patterns

- **`proxy` network** — shared by all services with a web UI behind NPM. IPv6 enabled.
- **Internal networks** — purpose-specific (e.g., `authelia`, `immich`, `starr`, `komics`). Web-facing services join both `proxy` + internal; pure backends join only internal.
- **VPN namespace** — `vpn-netns` → `gluetun` → `qbittorrent` share one network via `network_mode: "container:vpn-netns"`.
- **Game servers** — direct host port mapping, no networks.
- Each compose file that references `proxy` declares it in its own `networks:` section for standalone compatibility.
- **Subdomain naming** — default: use the container name as the subdomain (e.g., `radarr.danteb.com`), with NPM redirection hosts for common aliases (e.g., `torrent` → `qbittorrent`). Exception: use a shorter or canonical name when the concept/protocol matters more than the implementation (e.g., `git` not `forgejo`, `cloud` not `nextcloud`).

### Commands (run from `docker/`)

```bash
docker compose up -d                              # Start all
docker compose -f compose.<category>.yml up -d    # Start one category
docker compose up -d <service>                    # Start one service
docker compose pull && docker compose up -d       # Update all
docker compose config                             # Validate merged config
./scripts/deploy-update.sh <service-name>           # Zero-downtime deploy
```

### Adding a new service

1. Place it in the appropriate `compose.<category>.yml` (or create a new one and add to `include:` in `docker-compose.yml`).
2. Extend from `compose.common.yml` — choose `common-service`, `hotio-service`, `linuxserver-service`, or `gpu-service`.
3. Mount config to `${DATA}/<service-name>/config:/config`, bulk data under `${RAID}/shared/...`.
4. Web UI services → join `proxy` + a dedicated internal network. Pure backends → internal only.

### Secrets

Authelia secrets are Docker secrets (files under `${DATA}/authelia/secrets/`). Other services use environment variables from `.env`.

## NixOS (`nixos/`)

`flake.nix` (pinned by `flake.lock`, bumped daily by CI) builds `configuration.nix`, which imports one module per concern from `modules/`. Home Manager (`home/danteb.nix`) manages the user's zsh/Zim, git identity and SSH client config — never put secrets in Nix files; they go in untracked `~/.zprofile.local` / `~/.zshrc.local`. Key services:
- Docker daemon (IPv6, CDI, live-restore disabled for graceful shutdown; use `sudo safe-reboot` to wait for backups/maintenance)
- Auto-update timer (daily at 04:00, pulls this monorepo)
- OS auto-upgrade (daily at 04:30, `nixos-rebuild boot` of the committed lock)
- RAID/drive monitoring (smartd, mdadm-ntfy, health checks)
- SSH (key-only on port 28)

Rebuild: `sudo nixos-rebuild switch` (`git add` new files first; the flake only sees tracked files)

## Integration Points

- **NixOS → Docker**: enables daemon, daily auto-update pulls monorepo and restarts services
- **Homepage → Docker**: read-only `homepage-socket-proxy` (container list + stats) + API widgets for live status
- **NPM → Authelia**: SSO middleware via nginx snippets
- **Recyclarr → Starr**: container in `compose.starr.yml`, syncs quality profiles via API
- **Mail → NixOS**: vdirsyncer runs as NixOS systemd timer
