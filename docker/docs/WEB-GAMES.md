# Pandemic and Stratego hosting

These are independent releases, not one cutover. An available DNS record or a
valid wildcard certificate does not mean either game is deployed.

| Public origin | Application | NPM route |
|---|---|---|
| `https://pandemic.danteb.com` | `dantebarbieri/pandemic-game` | Proxy to `pandemic` at `/` |
| `https://stratego.danteb.com` | `dantebarbieri/field-tactics-game`: **DS Field Tactics** and **Classic Stratego** | Proxy to `stratego` at `/` |
| `https://field-tactics.danteb.com` | Alias, not a second application or service worker | 301 to the Stratego HTTPS origin, preserving path and query |

Like Sorry and Skyjo, the frontend belongs on `proxy` and its own game
network; only the frontend reaches the single room backend. Publish no host
ports. These are intentionally public, accountless friend-room games; no
Authelia, accounts database, public matchmaking or ratings. A backend restart
loses its in-memory rooms. Reconnecting a client to the same running backend
is **not** persistence across a restart.

Both games require a pair of source-pinned images. The WebSocket query
carries the seat credential, so NPM disables both access and error logging
for `/api/`. It sets `no-store` there, not on static assets.

Pandemic builds `docker/frontend.Dockerfile` and `docker/backend.Dockerfile`
from the same full `pandemic-game` commit in `compose.websites.yml`. NPM
forwards to `pandemic:80`; its nginx resolves `backend:8080` **at startup**,
so recreate the frontend after replacing the backend. The baked checks use
IPv4 HTTP `/` and TCP 8080; also require the end-to-end `/api/health` to say
`ok`. This release uses nginx's stock access log, so frontend Docker log
retention is disabled to keep WebSocket seat tokens out of stored logs.

## In-memory room update hold

Both Pandemic services use the `pandemic-release` Compose profile and
`pull_policy: never`. Default nightly pull/build/up operations (including
their per-service fallback lists) exclude the pair, preserving the running
release and its rooms. Keep this profile out of `COMPOSE_PROFILES`; do not
enable all profiles for routine updates. Explicitly naming a service also
bypasses the profile, so manual updates must follow the same release gate.
Base-image patches wait for a controlled release too, even if the app source
SHA is unchanged. The Docker restart policy is unchanged; this is an updater
hold, not protection against host failure or a daemon restart.

Before **any** planned Pandemic backend restart, including a rebuild,
rollback or maintenance operation, establish that there are no active
**or reconnectable** rooms using authoritative aggregate-only evidence.
The current `60b0a45` release's `/api/health` returns only `ok`; it does not
report room occupancy. Zero connected sockets alone does not establish that
there are no rooms. If occupancy cannot be established or any rooms remain,
keep the backend running and obtain an explicit maintenance decision before
proceeding. Never inspect room credentials or assume silence is approval to
discard games. A source/image rollback cannot recover lost rooms.

Applying this profile to an already-running pair is a source-only change:
do not run `up`, `restart` or `down` to activate the hold. Confirm that default
`docker compose config --services` excludes both names and that the running
container IDs, start times and images are unchanged. Keep both source pins
at the last accepted release until the next tested immutable release is ready.

## Release and routing

1. Get the game owner's tested, **published** release and verify the full
   source SHA (both Dockerfiles) or pullable frontend/backend image digests.
   Do not add a branch, floating tag, speculative image or required new `.env`
   variable to the nightly Compose project. Keep the two pins for a game
   together; record both pins and the homeserver revision before replacing them.
2. Coordinate Calcifer's `/srv/homeserver` baseline and lock with other host
   work. Check local changes and the **whole** fast-forward range against
   running bind mounts (directory mounts count). Use the established
   `/run/lock/homeserver-compose.lock` non-blocking, recheck the expected old
   revision and fast-forward only to the reviewed SHA. Avoid the `:45` backup
   check and the 04:00 updater. If a revision, mount or route conflicts, stop;
   never reset the shared checkout. Verify each new private subnet against
   Docker IPAM and host routes: the automatic IPv4 pools are exhausted.
3. Use the main Compose entry point from `/srv/homeserver/docker`. For an
   existing backend, satisfy the room/maintenance gate above **before** any
   restart. Build or pull only this game's pair; start the backend, then the frontend, using
   named services with `up -d --no-deps`. Check actual health and the API
   *through the frontend* before creating a public route. No wiki, database,
   whole-stack or NPM container restart is part of this operation. Do not
   inspect `.env`, expanded Compose or container environments.
   For Pandemic, explicit `pandemic_server` and `pandemic` targets enable
   those profiled services. Do not use an untargeted
   `docker compose --profile pandemic-release up` for a release: it also
   selects unrelated default services.
4. `sh scripts/setup-web-game-proxy.sh GAME FRONTEND_PORT --check` checks the
   NPM host types, settings and the wildcard certificate in use by Sorry.
   After the backend and frontend are ready, run with `--apply` under the lock.
   It creates only absent routes, logs their NPM IDs and refuses conflicts.
   WebSockets are enabled, NPM caching is off, and the frontend owns the root
   service worker, manifest, HTML and asset cache policies. The existing NPM
   monitor authenticates in place. No per-host DNS record or new certificate
   is normally needed.

## Public acceptance and rollback

Test from the public origin over verified HTTPS, not only a container address.
Check the manifest JSON, icons, root scope and JavaScript service worker;
confirm HTML, manifest and worker revalidate, fingerprinted assets keep their
release's cache policy, and API responses and WS upgrades are not cached.
Register the worker, reload, and check offline local play in a fresh browser
profile. Report physical-phone installation separately if actually exercised.
Use **two independent clients** with a disposable room: create, follow the
invite, observe a shared move, disconnect one client and rejoin its seat. Do
not log invite secrets or reconnect credentials. Repeat for both Stratego
variants. Verify the alias without following redirects:

```sh
curl -sS -D - -o /dev/null 'https://field-tactics.danteb.com/online?code=PROBE'
# 301, Location: https://stratego.danteb.com/online?code=PROBE
```

For a failed first launch, remove/disable **only** the NPM entries created for
that game (check the recorded IDs and exact domains) and stop/remove only its
containers. Revert that game's Compose addition with a new commit so the
nightly updater cannot bring it back. For an update, restore the previous
paired source/image pins with a revert and recreate only that pair. Do not use
`compose down`, delete unrelated networks, roll back the host checkout or
restore the NPM database. Neither rollback restores in-memory rooms.
