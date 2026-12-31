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
2. Sign-in providers: **not applicable**. Production has no OAuth provider, so
   there are no callbacks to change here, in step 8 or in a rollback. If one is
   added first, use the new callbacks in [ACCOUNTS.md](ACCOUNTS.md#oauth-sign-in).
3. Build in advance on Calcifer. This changes nothing that is running:

   ```sh
   git clone -b feat/games-single-origin https://github.com/dantebarbieri/homeserver.git ~/games-origin/homeserver
   cd ~/games-origin/homeserver/docker
   ln -s /srv/homeserver/docker/.env .env
   docker compose pull games-edge
   docker compose build accounts
   bash scripts/deploy-games.sh --build-only
   bash scripts/setup-games-origin-proxy.sh --check     # every host: before
   ```

   If a commit changes afterwards, pull and build again.
4. Optional, but the only full cure for stored copies of Skyjo and Sorry, whose
   pages have no `Cache-Control` ([why](GAMES-EDGE.md#old-addresses)). In NPM,
   add `expires -1;` to the Advanced field of `skyjo.danteb.com` and
   `sorry.danteb.com`. Then `curl -sI` must show `Cache-Control: no-cache` on
   both. Do it ahead of the switch by at least a tenth of the page's age, going
   by its `Last-Modified`. The switch replaces the field.
5. Tell players when it happens, and that they need to finish online games.

## The switch

Nothing here needs root, only the `docker` group. Each command block may run in
its own shell or SSH command. Start every one with these three lines; the last
stops it if the lock was lost:

```sh
cd /srv/homeserver/docker
export HOMESERVER_COMPOSE_LOCK_HELD=1     # makes deploy-games.sh use the held lock
~/games-origin/homeserver/docker/scripts/hold-compose-lock.sh status || exit 1
```

Hold the lock only between about 04:30 and 02:45. The nightly MirkLurk jobs at
03:15 and 04:15 give up after 30 seconds without it and send an alert. The
databases are backed up at 03:00 and everything is updated at 04:00.

A command that may outlast an SSH connection can run in the background:
`setsid nohup bash scripts/deploy-games.sh >~/games-origin/deploy.log 2>&1 </dev/null &`.

### 1. Pause deploys

```sh
~/games-origin/homeserver/docker/scripts/hold-compose-lock.sh hold     # stop unless it says locked
cd /srv/homeserver/docker
git status --short                                    # must be empty
git rev-parse HEAD | tee ~/games-origin/old-revision
```

The lock belongs to a background process and lasts until step 9, at most 12
hours. `docker-compose-update.timer` can stay on: if it fires at 04:00, the
update waits for the lock and starts when it is released. Skyjo's hourly sync
skips its turn.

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
bash ~/games-origin/homeserver/docker/scripts/backup-games.sh ~/games-origin/backup-$(date +%F-%H%M)
```

It must end with `readable:` and list nine files as `ok`: two databases and
seven games. It uses the nightly backup's methods with the volumes mounted
read-only, then unpacks every file and checks each SQLite database. The folder
is private to you, holds player data and is not copied offsite.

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
(umask 077; docker exec accounts accounts-admin recovery-link <your account UUID> >~/games-origin/recovery-link)
```

The recovery link signs in as you, once, within 7 days. It is in a private file
so that no agent session or log shows it. Read it in your own terminal with
`ssh calcifer cat games-origin/recovery-link`, open it, then delete the file.
Handle the other accounts' links the same way.

These checks need you and your devices. The switch does not have to wait for
them, but the owner step and the other links do.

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
~/games-origin/homeserver/docker/scripts/hold-compose-lock.sh release
```

If 04:00 passed meanwhile, the waiting update starts at once and pulls `main`.
Never release the lock half-way: `main` must match what is running. Move any Uptime Kuma
monitors of the old addresses.

## Rolling back

Works at any point after step 4. Keep or retake the lock (step 1) until the
revert is merged and running, but leave `~/games-origin/old-revision` as it is.

```sh
cd /srv/homeserver/docker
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

No game needs the like. Skyjo's migration 010 only forgets old room bans, and
the previous Skyjo ignores migrations it does not know. In the others the saved
games keep their format; the one new table, `replay_shares`, is ignored.

Check a sign-in and a game at the old addresses,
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
`~/games-origin`, which includes the step 3 backup. Remove
`setup-accounts-proxy.sh`, `setup-web-game-proxy.sh`,
`setup-games-portal-redirect.sh`, `check-games-origin-pins.sh`,
`backup-games.sh`, their tests and
the workflow's `release-pins` job. Take the game frontends off `proxy`.
