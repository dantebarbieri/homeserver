# Web game hosting

These are independent releases, not one cutover. An available DNS record or a
valid wildcard certificate does not mean either game is deployed.

| Public origin | Application | NPM route |
|---|---|---|
| `https://pandemic.danteb.com` | `dantebarbieri/pandemic-game` | Proxy to `pandemic` at `/` |
| `https://stratego.danteb.com` | `dantebarbieri/field-tactics-game`: **DS Field Tactics** and **Classic Stratego** | Proxy to `stratego` at `/` |
| `https://fivecrowns.danteb.com` | `dantebarbieri/five-crowns-game` (alias `five-crowns.danteb.com`) | Proxy to `fivecrowns` at `/` |
| `https://flip7.danteb.com` | `dantebarbieri/flip7-game` | Proxy to `flip7` at `/` |
| `https://rage.danteb.com` | `dantebarbieri/rage-game` | Proxy to `rage` at `/` |
| `https://field-tactics.danteb.com` | Alias, not a second application or service worker | 301 to the Stratego HTTPS origin, preserving path and query |

Like Sorry and Skyjo, the frontend belongs on `proxy` and its own game
network; only the frontend reaches the single room backend. Publish no host
ports. These are public friend-room games without Authelia. Optional sign-in,
matchmaking and ratings come from the shared accounts service
([ACCOUNTS.md](ACCOUNTS.md)); each backend joins `accounts_games` and keeps
its rooms in a named state volume, so a gated deploy (quiesce, then restart)
does not lose them. An ordinary player disconnect must still allow
reconnection to the retained seat.

Both games require a pair of source-pinned images. The WebSocket query
carries the seat credential, so NPM disables both access and error logging
for `/api/`. It sets `no-store` there, not on static assets.

Pandemic builds `docker/frontend.Dockerfile` and `docker/backend.Dockerfile`
from the same full `pandemic-game` commit in `games.lock.env`
([GAMES-DEPLOY.md](GAMES-DEPLOY.md)). NPM
forwards to `pandemic:80`; its nginx resolves `backend:8080` **at startup**,
so recreate the frontend after replacing the backend. The baked checks use
IPv4 HTTP `/` and TCP 8080; also require the end-to-end `/api/health` to say
`ok`. Its access logs strip queries, but nginx errors can still contain full
URLs, so frontend Docker log retention remains disabled to keep WebSocket
seat tokens out of stored logs.

Stratego builds `docker/frontend.Dockerfile` and `docker/backend.Dockerfile`
from the same full `field-tactics-game` commit in `games.lock.env`. NPM forwards to
`stratego:80`; nginx resolves `backend:8080` per request on the isolated
`stratego` bridge. The images check `/healthz` and `/api/health`, respectively;
the distroless backend bundles `/busybox` for its HTTP health check.
Its access-log format strips queries, but nginx errors can still include
WebSocket URLs, so frontend Docker log retention is disabled here too.
DS Field Tactics and Classic Stratego remain distinct game choices; the
`field-tactics.danteb.com` alias redirects to the canonical Stratego origin.

Five Crowns, Flip 7 and Rage build both Dockerfiles from one pinned commit and
listen on port 80. Seat credentials travel inside the socket, never in its
URL, so their frontend logs are kept. Hands in Five Crowns and Rage are secret: when
testing, check that neither a second player nor a spectator can see them.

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
3. Use the main Compose entry point from `/srv/homeserver/docker`. Pin the
   commit in `games.lock.env` and run `bash scripts/deploy-games.sh GAME`,
   which builds the pair and starts the backend, then the frontend. Check actual health and the API
   *through the frontend* before creating a public route. No wiki, database,
   whole-stack or NPM container restart is part of this operation. Do not
   inspect `.env`, expanded Compose or container environments.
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
variants. In Pandemic, both players and a spectator must see every player's
hand; there is no hand-privacy setting or local handover curtain. Check a
shared action and Undo, then refresh a player tab and confirm the same seat
and game revision return. Close that tab and reopen the invite on the same
device: it must offer **Rejoin as [name]** without opening a socket until
clicked. Rejoining in a second tab must leave the first showing **Open
somewhere else**, without a reconnect loop. Check that Leave forgets the
seat and host Back to lobby succeeds. Older cached PWAs need the app update
before the new two-tab handover behavior takes effect.

Verify the alias without following redirects:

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
