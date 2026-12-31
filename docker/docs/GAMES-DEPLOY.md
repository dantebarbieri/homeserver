# Web game deploys

Pandemic, Stratego, Sorry, Skyjo, Five Crowns, Flip 7 and Rage are deployed by
`scripts/deploy-games.sh`, never by Compose: their services use
`image: <name>:live` with `pull_policy: never`, so the nightly
`pull`/`build`/`up` leaves them alone. Each game's source commit is pinned in
[`games.lock.env`](../games.lock.env); changing a pin is the only way a game's
code changes.

| Game | Repository | Images | State |
|---|---|---|---|
| Pandemic | `pandemic-game` | `pandemic-server`, `pandemic-frontend` (+ `pandemic-replay-check`) | volume `pandemic-state` at `/data` (uid 65534) |
| Stratego | `field-tactics-game` | `field-tactics-server`, `field-tactics-frontend` | volume `stratego-state` at `/var/lib/field-tactics` (uid 65532) |
| Sorry | `sorry-game` | `sorry-server`, `sorry-frontend` | volume `sorry-state` at `/data` |
| Five Crowns | `five-crowns-game` | `five-crowns-server`, `five-crowns-frontend` | volume `fivecrowns-state` at `/data` (uid 65534) |
| Flip 7 | `flip7-game` | `flip7-server`, `flip7-frontend` | volume `flip7-state` at `/data` (uid 65534) |
| Rage | `rage-game` | `rage-server`, `rage-frontend` | volume `rage-state` at `/data` (uid 65534) |
| Skyjo | `skyjo` | `skyjo-server` (root `Dockerfile`), `skyjo-frontend` (`dockerfiles/skyjo-frontend`) | Postgres `skyjo_postgres` + volume `skyjo-data` |

Skyjo's server image is its root `Dockerfile`, which ships `game-admin`,
`skyjo-calibrate` and the calibration files; the frontend image copies that
image's static build into nginx with the repository's `docker/nginx.conf`
(its own `docker/frontend.Dockerfile` does not build).

## What a deploy does

The nightly `docker-compose-update` unit runs
`scripts/deploy-games.sh --nightly` after its `up -d`, holding the compose
lock. For each game (design §13.1):

1. Build `:candidate` images from the pinned commit (`docker build --pull`
   from the GitHub URL). If both match `:live`, nothing else happens.
2. `accounts-admin games accepting-new GAME off` (skipped if accounts is down).
3. `game-admin drain on` in the live backend (not Stratego).
4. Candidate `game-admin check-compat` and `export-replays` against the live
   state (read-only); Pandemic also runs the replay bundle through its
   frontend `replay-check` target. Skyjo's run on the `skyjo` network with
   the live `DATABASE_URL` in a 0600 env file that is never printed.
5. Quiesce: Pandemic `quiesce 120`, Sorry/Skyjo/Five Crowns/Flip 7/Rage `quiesce --ttl 120`,
   Stratego `quiesce --ttl 60`; then `check-compat` again.
6. `:live` becomes `:prev`, `:candidate` becomes `:live` for **both** images,
   the backend is recreated and must turn healthy, then the frontend
   (nginx resolves the backend at startup) is recreated and must too.
7. On a failed health check both images go back to `:prev` and are
   recreated. `accepting-new on` always runs at the end.

A failure before step 6 runs `release` and `drain off` and leaves the live
images alone. Exit 2 from `game-admin` (admin listener unreachable) and 126/127
(an older image without `game-admin`) only warn: both are expected on a first
deploy. With `--nightly` the other games still run and the unit fails at the
end, so ntfy reports it.

Gaps: Stratego has no `check-compat`, `export-replays` or `drain` yet, so it
only quiesces.

## Deploying by hand

```sh
z /srv/homeserver/docker
bash scripts/deploy-games.sh sorry            # one game; takes the compose lock
bash scripts/deploy-games.sh                  # all of them, stops at the first failure
bash scripts/deploy-games.sh --build-only     # build the candidates, change nothing running
```

To ship a new game release: bump its `*_REF` in `games.lock.env` to a full
commit SHA on the game's `main`, update the matching `ACCOUNTS_ENGINE_BUILD_*`
in `compose.websites.yml` if its calibration's engine build changed, commit,
and either wait for the nightly or pull and run the script.

To roll back by hand, retag and recreate the pair:

```sh
docker tag sorry-server:prev sorry-server:live
docker tag sorry-frontend:prev sorry-frontend:live
docker compose up -d --no-deps --no-build --force-recreate sorry_server
docker compose up -d --no-deps --no-build --force-recreate sorry
```

then pin the previous commit in `games.lock.env`, or the next nightly promotes
the newer one again.

## Backups

`postgres-backup` (03:00) dumps `accounts_postgres` and `skyjo_postgres` with
the other databases and archives each game's state directory to
`/data/automated-backups/game-state/` (SQLite files via `.backup`). The
accounts secrets live in `${DATA}/accounts/secrets`, which the daily offsite
sync covers with the rest of `/srv/docker/data`.
