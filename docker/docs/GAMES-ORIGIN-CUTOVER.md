# Moving the games to games.danteb.com

One switch for Accounts, all seven games and the proxy. The new builds do not
work at the old addresses, nor the old builds at the new one, so the games are
down from step 6 to step 8. Routing is explained in [GAMES-EDGE.md](GAMES-EDGE.md).

**Do not merge the homeserver change before step 5.** Calcifer pulls `main`
every night and would start half of it.

What does not move: passkeys, unfinished local games, settings, unsent local
results, seats in online games and alert sign-ups. Accounts, history, ratings
and friends are kept.

## Before the day

1. Merge the single-origin releases of `game-accounts` and all seven games. On
   the homeserver branch, set their full commits:
   - Accounts in `compose.websites.yml`: build context, `revision` label and
     `image: game-accounts:<first 8>`;
   - every `*_REF` in `games.lock.env`;
   - `ACCOUNTS_ENGINE_BUILD_SKYJO`, equal to `SKYJO_REF`, and any other engine
     build that changed.

   Rebase on `main`. `docker/scripts/check-games-origin-pins.sh origin/main` and every CI
   job must pass. The script only checks that every pin differs from `main`, so
   confirm that each new commit really contains the move. Use merged commits, not
   ones from a pull request. `ACCOUNTS_PUBLIC_URL` is already
   `https://games.danteb.com` for Accounts and every game server
   (`x-game-accounts-env`). It is the token issuer, so all must agree.

   Then look for migrations newer than 6 in `game-accounts`' `server/migrations`.
   If there are any, the rollback's `DELETE` must name them too.
2. Add the new sign-in callbacks beside the old ones at Google and Discord:
   `https://games.danteb.com/accounts/oauth/callback/google` (and `/discord`).
   A GitHub OAuth app has one callback; change it in step 8.
3. Build in advance on Calcifer. This changes nothing that is running:

   ```sh
   git clone -b feat/games-single-origin https://github.com/dantebarbieri/homeserver.git ~/games-origin/homeserver
   z ~/games-origin/homeserver/docker
   ln -s /srv/homeserver/docker/.env .env
   docker compose pull games-edge
   docker compose build accounts
   bash scripts/deploy-games.sh --build-only
   bash scripts/setup-games-origin-proxy.sh --check     # every host: before
   ```

   If a commit changes afterwards, pull and build again.
4. Tell players when it happens, and that they need to finish online games.

## The switch

Use one `tmux` session on Calcifer throughout: it holds the lock that keeps
other deploys out. Avoid 02:45 to 05:45, when backups and updates run.

### 1. Pause deploys

```sh
sudo systemctl stop docker-compose-update.timer
systemctl is-active docker-compose-update.service    # must say inactive
exec 9</run/lock/homeserver-compose.lock
flock -n -x 9 && echo locked                          # stop if it does not say locked
export HOMESERVER_COMPOSE_LOCK_HELD=1
z /srv/homeserver/docker
git status --short                                    # must be empty
git rev-parse HEAD | tee ~/games-origin/old-revision
```

Tell other sessions not to deploy games. `dcu` and `docker compose up` do not
take the lock.

### 2. Let games finish

```sh
for g in pandemic stratego sorry skyjo fivecrowns flip7 rage; do
  docker exec accounts accounts-admin games accepting-new $g off
  [ $g = stratego ] || docker exec ${g}_server game-admin drain on
done
for g in pandemic stratego sorry skyjo fivecrowns flip7 rage; do
  echo "$g: $(docker exec $g netstat -tn | grep -c ':8080 .*ESTABLISHED')"
done
```

The second loop counts open game connections. Repeat it until they are all 0,
or until you decide to stop waiting. Stratego cannot refuse new games. To call
it off, run the first loop with `on` and `drain off`, then do step 9.

### 3. Back up

```sh
sudo systemctl start postgres-backup.service && echo ok     # returns when finished
d=$(date +%F); b=/data/automated-backups/games-origin-$d
sudo mkdir -m 700 $b
sudo sh -c "cp -p /data/automated-backups/postgres/daily/accounts_postgres-$d.sql.gz \
  /data/automated-backups/postgres/daily/skyjo_postgres-$d.sql.gz \
  /data/automated-backups/game-state/daily/*_server-$d.tar.gz $b/"
sudo sh -c "ls -l $b; gzip -t $b/*.gz" && echo readable
```

There must be nine files: two databases and seven games. The separate folder
keeps them from the seven-day cleanup.

### 4. Keep the running images

```sh
for i in pandemic field-tactics sorry skyjo five-crowns flip7 rage; do
  docker tag $i-server:live $i-server:pre-origin
  docker tag $i-frontend:live $i-frontend:pre-origin
done
docker image ls | grep -c pre-origin        # 14
docker inspect --format '{{.Config.Image}}' accounts | tee ~/games-origin/old-accounts-image
```

### 5. Merge and pull

Mark the homeserver PR ready and merge it, then:

```sh
git pull --ff-only https://github.com/dantebarbieri/homeserver.git main
sh scripts/check-games-origin-pins.sh "$(cat ~/games-origin/old-revision)" && echo pins ok
```

### 6. Start the new versions

The games are down from here.

```sh
docker compose build accounts
docker compose up -d --no-deps --wait games-edge accounts
bash scripts/deploy-games.sh
```

`deploy-games.sh` stops at the first failure and puts that game back on its old
images. Fix it and run it again, or roll back.

### 7. Switch the addresses

```sh
sh scripts/setup-games-origin-proxy.sh --check
sh scripts/setup-games-origin-proxy.sh --apply
```

It checks that Caddy reaches Accounts and every game, saves the eleven hosts'
settings to `~/games-origin/npm-before.json`, installs the log format and tests
it with `nginx -t`, and only then changes the hosts. Keep the saved file: it is
the rollback. If it stops part-way, run `--apply` again or use `--rollback`.
Do not restart NPM until `--check` passes.

### 8. Check

Set the GitHub OAuth app's callback to
`https://games.danteb.com/accounts/oauth/callback/github`. Then:

```sh
o=https://games.danteb.com
curl -fsS $o/accounts/v1/ready                          # the old /v1/ready is a 404
for g in skyjo sorry pandemic stratego fivecrowns flip7 rage; do
  docker exec ${g}_server printenv ACCOUNTS_PUBLIC_URL                         # $o, seven times
done
for g in skyjo sorry pandemic stratego fivecrowns flip7 rage; do
  curl -sS -o /dev/null -w "%{http_code} " $o/$g/                              # 200
  curl -sS -o /dev/null -w "%{http_code} %{redirect_url}\n" "https://$g.danteb.com/x?a=1"   # 301 $o/$g/x?a=1
done
for h in field-tactics five-crowns accounts; do
  curl -sS -o /dev/null -w "%{http_code} %{redirect_url}\n" "https://$h.danteb.com/x?a=1"
done
docker exec accounts accounts-admin recovery-link <your account UUID>
```

The recovery link signs in as you, once, within 7 days. Open it yourself. Run
this command, and later the ones for other accounts, only in your own terminal:
never in an agent session, a script that logs, or a pipe to `tee`.

- Add a passkey with the link, sign out, and sign in with it.
- Check history, friends and an old replay.
- Open a replay link shared before the move, at its old address. It must open
  under `/<game>/shared/`, and `docker logs games-edge` must end that path at
  `/shared/`.
- Play one online game on two devices, one of them on mobile data. Refresh one
  and rejoin.
- Open a game that was installed from its old address. It must move by itself.
- Open `https://games.danteb.com` in a browser that used it before.
- `docker logs --since 10m games-edge` must show the phone's public address as
  `client_ip`, and no `?`.
- The attack map must still see the games. From mobile data, open
  `https://games.danteb.com/.env?x=1`, then on Calcifer:

  ```sh
  docker exec nginxproxymanager tail -n 3 /data/logs/games-origin_access.log   # /.env, no ?x=1
  ```

  It shows on `attacks.danteb.com` as a suspicious request from the phone.

Once your new passkey sign-in works, make your account the owner. No saved
account was one before. This needs a saved, active account:

```sh
docker exec accounts accounts-admin grant-owner <your account UUID>
docker exec accounts_postgres psql -U accounts -d accounts -tAc \
  "SELECT count(*), bool_and(id = '<your account UUID>') FROM accounts WHERE is_owner"   # 1|t
```

The administration page opens for anyone, so test an owner-only request.
Confirm your passkey again on the account page, and within five minutes run
this in that tab's browser console. It only reads:

```js
(await fetch("/accounts/admin/stale", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).status
// 200. In a private window, or more than five minutes later, it must not be 200.
```

`accounts-admin` has no command to undo this. If it went to the wrong account:

```sh
docker exec accounts_postgres psql -U accounts -d accounts -c \
  "UPDATE accounts SET is_owner = false WHERE id = '<wrong account UUID>'"
```

Only then create the other accounts' recovery links and send each one privately.

### 9. Resume

```sh
exec 9<&-; unset HOMESERVER_COMPOSE_LOCK_HELD
sudo systemctl start docker-compose-update.timer
```

If 04:00 passed meanwhile, the update starts at once. Move any Uptime Kuma
monitors of the old addresses.

## Rolling back

Works at any point after step 4. Keep or retake the lock and keep the timer
stopped (step 1), but leave `~/games-origin/old-revision` as it is.

```sh
z /srv/homeserver/docker
sh scripts/setup-games-origin-proxy.sh --rollback     # before pulling: the revert removes the script
```

It restores the hosts first, then removes the log format they no longer use.

Skip that command if step 7 never ran. Revert the homeserver merge on GitHub
and merge the revert. Then:

```sh
git pull --ff-only https://github.com/dantebarbieri/homeserver.git main
git diff --stat "$(cat ~/games-origin/old-revision)" -- games.lock.env accounts compose.websites.yml   # empty
for i in pandemic field-tactics sorry skyjo five-crowns flip7 rage; do
  docker tag $i-server:pre-origin $i-server:live
  docker tag $i-frontend:pre-origin $i-frontend:live
done
docker stop accounts
docker exec accounts_postgres psql -U accounts -d accounts -c \
  'DELETE FROM _sqlx_migrations WHERE version = 6;'
docker compose up -d --no-deps --wait accounts
for g in pandemic stratego sorry skyjo fivecrowns flip7 rage; do
  docker compose up -d --no-deps --no-build --force-recreate --wait ${g}_server &&
  docker compose up -d --no-deps --no-build --force-recreate --wait $g
  docker exec accounts accounts-admin games accepting-new $g on
done
docker rm -f games-edge
```

The `DELETE` is needed because the previous Accounts refuses to start when it
finds a migration it does not know. It must run after the new release stops and
before the old one starts. It says `DELETE 0` if the new release never ran. It
removes only the record: the migration's changes are additive and stay, and
deploying the new release again reapplies it safely.

Set GitHub's callback back, check a sign-in and a game at the old addresses,
and do step 9.

- Old passkeys work again at `accounts.danteb.com`. Ones made at
  `games.danteb.com` do not, so an account created after the switch with only a
  passkey cannot sign in until the move is retried.
- Do not restore the databases: their changes are additive, and restoring loses
  everything since step 3. Restore a single game's archive only if its old
  server refuses the newer state.
- Old installed apps set themselves up again on the next visit.

## Afterwards

Once a rollback is no longer wanted: delete the `pre-origin` tags,
`~/games-origin` and the step 3 folder. Remove
`setup-accounts-proxy.sh`, `setup-web-game-proxy.sh`,
`setup-games-portal-redirect.sh`, `check-games-origin-pins.sh`, their tests and
the workflow's `release-pins` job. Take the game frontends off `proxy`.
