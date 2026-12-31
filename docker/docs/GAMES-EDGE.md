# games.danteb.com routing (`games-edge`)

Every web game and the shared accounts service live at `https://games.danteb.com`.
Nginx Proxy Manager (NPM) terminates HTTPS and passes the whole host to
`games-edge`, a Caddy container that routes by path. Its settings are in
[`docker/games-edge/Caddyfile`](../games-edge/Caddyfile).

| Path | Goes to |
|---|---|
| `/`, `/sw.js`, `/manifest.webmanifest`, `/accounts/...` | `accounts:8080`, path unchanged |
| `/<game>/...` | that game's frontend on port 80, without `/<game>` |
| `/<game>` | 308 to `/<game>/` |
| anything else | 404 |

On game routes Caddy also:

- removes the `__Host-acct_*` cookies from requests, and only those;
- sets `Cache-Control: no-store` on `/<game>/api/`;
- puts `/<game>` back into cookie paths and redirects, because game servers
  answer as if they were at the root (Skyjo's `refresh_token` cookie needs this);
- drops `Service-Worker-Allowed`, so a game's worker controls only its own path.

## Who the visitor is

NPM sends one `X-Forwarded-For` address, the real peer. Caddy believes it only
from NPM (`10.253.240.122`) and passes on that single address. Anything a
visitor puts in `X-Forwarded-For`, `X-Real-IP` or `Forwarded` is discarded.
Accounts trusts exactly NPM and Caddy (`ACCOUNTS_TRUSTED_PROXIES`).

| Service | Limits visitors by | Correct behind Caddy |
|---|---|---|
| Accounts | last untrusted `X-Forwarded-For` address | yes |
| Five Crowns, Rage | last public `X-Forwarded-For` address | yes |
| Flip 7 | `X-Real-IP` from its nginx | yes |
| Stratego | nginx `limit_req` and `limit_conn` | yes, over IPv4 only |
| Sorry, Pandemic | account, never address | not affected |
| Skyjo | `X-Real-IP` from its nginx | yes, from the single-origin release on. Before it, all visitors shared one limit and one room ban |

`games_edge` (`10.253.240.192/28`) joins Caddy to the game frontends. It is
IPv4 only on purpose: Stratego's nginx does not trust IPv6 proxies, so over the
dual-stack `proxy` network all its visitors would share one limit. Every
address is pinned. Caddy listens only on `10.253.240.124` in `accounts_proxy`,
which only NPM and Accounts share.

## Logs

Seat tokens and sign-in codes travel in query strings, and a shared replay's
or party's link (`/<game>/shared/<token>`, `/<game>/party/<token>`) has its token
in the path. Neither NPM nor Caddy logs any of them; anything after `/shared/`
or `/party/` is cut off. A recovery link's token
is after `#`, which browsers never send.

- **NPM** writes `/data/logs/games-origin_access.log` for all eleven hosts. The
  attack map (`attacks/`) reads it like NPM's other `*_access.log` files, and
  NPM rotates it with them. Nothing else reads those logs, and the offsite
  backup skips them. The lines have NPM's own layout, without the query string
  and the Referer's query. The address is the real peer.
- **Caddy** logs the path, status and client address, for errors too:
  `docker logs games-edge`.

What NPM does not log, and the attack map therefore cannot show:

- `/<game>/api/` and the old hosts' `/api/`. An expired seat answers 401 or 403,
  which would look like an attack. Skyjo and Sorry used to log these.
- Attacks visible only in a query string, such as `/?x=${jndi:...}`, or only
  after `/shared/` or `/party/`.
- Requests while Caddy itself is down. Visitors get the error page after 5
  seconds.

The formats are in [`nginx/games-log.conf`](../nginx/games-log.conf).
`setup-games-origin-proxy.sh` copies it to `/data/nginx/custom/http_top.conf`,
which NPM reads before its hosts. **Never remove that file while a host uses
it: NPM would not start, and every site would be down.** That is why it is a
copy, which a revert of this repository cannot take away. After changing the
formats, run the script with `--apply` again; `--check` reports an old copy.

## Old addresses

`skyjo`, `sorry`, `pandemic`, `stratego`, `fivecrowns`, `flip7`, `rage` and
`accounts.danteb.com` also go to Caddy. It redirects them to the same place
under the new path, keeping the query. `field-tactics` and `five-crowns` stay
NPM redirects, straight to the new path.

- The redirects are 301 with `no-store`. Browsers keep a plain 301 for good,
  which would break a rollback.
- `games.danteb.com` was itself a plain 301 to `accounts.danteb.com`, and
  browsers may still have it. So the old accounts home page redirects to
  `/?from=accounts`: the bare address would loop. That page then tells the
  browser to clear its cache for the site.
- Each old service worker URL (`/service-worker.js` on Pandemic and Stratego,
  `/sw.js` elsewhere; Sorry never had one) serves
  [`retired-worker.js`](../games-edge/retired-worker.js). It unregisters itself,
  sends each open page to its new address once, and deletes the old caches.
  Keep it for as long as the old addresses exist. It must never reload a page at
  its old address: the browser may show a stored copy, which registers the
  worker again, and so on for ever. Its list of addresses must match the
  Caddyfile's.
- Skyjo's and Sorry's old pages came without `Cache-Control`. A browser may
  reuse such a page, without asking, for a tenth of the age it had when stored.
  Until then Sorry can need a second visit, and Skyjo's home page can stay on
  the old copy in Safari. Sorry's redirect therefore clears the browser's cache.
  Don't add that to the others: with a worker, WebKit can hang.

## Changing it

Caddy's admin API is off, so a changed Caddyfile needs a new container. This
drops open game sockets for a moment; players reconnect by themselves.

```sh
docker compose up -d --no-deps --force-recreate games-edge
```

A new game needs an `import game` line, the next free `games_edge` address, and
an entry in `accounts/games.json`.

## Tests

`.github/workflows/games-edge-validate.yml` runs them all with the pinned image.

```sh
CADDY_BIN=/path/to/caddy uv run --no-project python -B -m unittest discover -s docker/tests -p 'test_games_edge.py'
uv run --no-project python -B -m unittest discover -s docker/tests -p 'test_games_origin_proxy.py'
```

`test_games_edge_browser.py` needs Playwright. `test_games_edge_docker.py` moves
and restores a real NPM, sends requests through it, Caddy and each game's pinned
`nginx.conf`, and gives NPM's log to the attack map's parser. It uses
production's container names and subnets, so never run it on Calcifer.
