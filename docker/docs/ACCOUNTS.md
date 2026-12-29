# Shared game accounts (`accounts.danteb.com`)

[`game-accounts`](https://github.com/dantebarbieri/game-accounts) runs the
shared sign-in, profiles, friends, matchmaking and ratings for the web games.
Its README (at the pinned commit in `compose.websites.yml`) documents every
setting and admin command.

| Piece | Where |
|---|---|
| `accounts` | public API/site on `:8080` (network `accounts_proxy`, alias `accounts`); internal game API on `10.253.240.130:8081` (network `accounts_games`, alias `accounts-internal`) |
| `accounts_postgres` | Postgres 17, network `accounts_db`, volume `accounts-pgdata`; dumped nightly by `postgres-backup` |
| Game registry | [`docker/accounts/games.json`](../accounts/games.json) |
| Secrets | `${DATA}/accounts/secrets/` (created by `scripts/accounts-secrets.sh`) |

Only NPM joins `accounts_proxy` (fixed `10.253.240.122`, the single
`ACCOUNTS_TRUSTED_PROXIES` entry). Game backends join `accounts_games`,
which is `internal: true`; the internal API binds only to that address, so it
is unreachable from NPM or the internet. Accounts has its own owner/passkey
checks, so the NPM host has no Authelia.

Accounts are enabled for every web game. Skyjo needed extra steps; see
[Enabling Skyjo](#enabling-skyjo).

## Games portal

`https://accounts.danteb.com/` is the games portal: a tile for every game in
`games.json`, games in progress and recent history. `games.danteb.com` is the
address to give people; it is an NPM 301 redirect here, created by
`scripts/setup-games-portal-redirect.sh --check|--apply`. It is not a second
proxy host because the session cookie and passkeys belong to the accounts host.

## Secrets

`scripts/accounts-secrets.sh init` (re-runnable; never overwrites) creates, in
`${DATA}/accounts/secrets/`:

| File | Purpose | Owner/mode |
|---|---|---|
| `signing_key.pem` | Ed25519 token signing key (`ACCOUNTS_SIGNING_KID`, default `k1`) | 10001, 0400 |
| `rotate_key` | 32-byte key for rotating stored secrets | 10001, 0400 |
| `vapid_private.pem`, `vapid_public` | Web Push (P-256) | 10001, 0400 / 0444 |
| `<game>_accounts_credential` | per-game 256-bit credential, bind-mounted into that game's backend | `<game uid>`:10001, 0440 |
| `oauth/<provider>_client_id`, `oauth/<provider>_client_secret` | OAuth apps (`accounts-secrets.sh oauth PROVIDER`) | 10001, 0400 |

`fix-perms` re-applies the owners and modes. `ACCOUNTS_DB_PASSWORD` is in
`.env` like the other database passwords.

## OAuth sign-in

A provider is enabled only when both its files exist and are non-empty. Create
the apps with these callback URLs:

| Provider | Callback |
|---|---|
| Discord | `https://accounts.danteb.com/oauth/callback/discord` |
| GitHub | `https://accounts.danteb.com/oauth/callback/github` |
| Google | `https://accounts.danteb.com/oauth/callback/google` |

Then on Calcifer (prompts for the client ID and secret; nothing is echoed):

```sh
z /srv/homeserver/docker
bash scripts/accounts-secrets.sh oauth github     # and discord, google
docker restart accounts
```

The files land in `${DATA}/accounts/secrets/oauth/<provider>_client_id` and
`_client_secret`; `fix-perms` re-applies their owner and mode if you place
them some other way.

## First-time setup

Done once, under the compose lock:

```sh
z /srv/homeserver/docker
bash scripts/accounts-secrets.sh init
docker compose build accounts
docker compose up -d accounts_postgres accounts
docker network connect --ip 10.253.240.122 compose_accounts_proxy nginxproxymanager  # until NPM is next recreated
sh scripts/setup-accounts-proxy.sh --check && sh scripts/setup-accounts-proxy.sh --apply
bash scripts/deploy-games.sh            # docs/GAMES-DEPLOY.md
```

Then load each game's bots and calibration:

```sh
bash scripts/accounts-seed.sh
```

To make yourself the owner, sign in once, find your account UUID on the
profile page, then `docker exec accounts accounts-admin grant-owner <uuid>`.

## Seeding bots and calibration

`scripts/accounts-seed.sh [game...]` fetches each game's `bots.json` and
calibration pool from its pinned commit and runs `accounts-admin bots sync`
and `calibration import` inside `accounts`. Calibration imports must match
`ACCOUNTS_ENGINE_BUILD_<GAME>`/`ACCOUNTS_RULES_VERSION_<GAME>`; Skyjo's file is
first restamped by the live Skyjo image to its commit.

## Enabling Skyjo

Done on 2026-12-10 at Skyjo 689512d (restore test passed). Kept as the
runbook for redoing it, e.g. after a restore. Gated on the Skyjo restore test
(design §14) and its legacy-sync release. In order:

1. Run Skyjo's restore test (`scripts/restore-test.sh` in the skyjo repo)
   against the latest `skyjo_postgres` dump; it must pass.
2. Import the legacy users. `accounts-admin` needs both databases and the full
   accounts runtime (a bare one-off container fails), so briefly join
   `accounts` to Skyjo's network and pass the URL on stdin, never in argv:

   ```sh
   docker network connect compose_skyjo accounts
   docker exec skyjo_server printenv DATABASE_URL | docker exec -i accounts sh -c \
     'read -r SKYJO_DATABASE_URL; export SKYJO_DATABASE_URL; exec accounts-admin legacy import-skyjo --database-url-env SKYJO_DATABASE_URL --restore-verified'
   docker network disconnect compose_skyjo accounts
   ```

   Done on 2026-12-10 (1 user imported). Re-running is idempotent.

3. In `compose.websites.yml`, uncomment the accounts block in `skyjo_server`;
   in `games.lock.env` set `SKYJO_ACCOUNTS=1` (bakes
   `VITE_ACCOUNTS_URL=https://accounts.danteb.com` into the frontend). Commit,
   pull, then `docker compose up -d --no-deps skyjo_server` and
   `bash scripts/deploy-games.sh skyjo`.
4. Run Skyjo's legacy sync once now (`bash scripts/skyjo-legacy-sync.sh`; it
   pages `/internal/v1/legacy/skyjo/map` with Skyjo's credential), then
   `scripts/accounts-seed.sh skyjo`. From then on the NixOS
   `skyjo-legacy-sync` timer reruns it hourly as users claim their accounts;
   it does nothing while `SKYJO_ACCOUNTS=0`. A mapping conflict exits 1 and
   alerts through ntfy.

## Checks

```sh
curl -fsS https://accounts.danteb.com/v1/ready
docker exec accounts accounts-admin sync-games   # re-reads games.json
```

## Game history and activity

Since game-accounts `b476350` (migration `0004_history`, additive), Accounts
keeps a private per-account activity feed and an automatic game history for
saved accounts at `https://accounts.danteb.com/history`. Games report through
`PUT /internal/v1/history/{local_ref}` (game-accounts crate 0.2.0) and serve
participant-only replays at `<game>/replay/<local_ref>`. The contract, rollout
and open follow-ups (tracked as `follow-up` issues in each repository) are in
game-accounts `docs/history.md`.

Deploy order: Accounts first (`docker compose build accounts && docker compose
up -d accounts`), then each game with `scripts/deploy-games.sh <game>`. Games
pinned before the history release keep working and get metadata-free history
from their rated matches. To roll back Accounts, rebuild the previous pin; the
new tables are simply unused.
