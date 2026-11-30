# Vacation Planner

Shared PTO planner at **vacation.danteb.com**. You enter a balance and planned
vacations, and it forecasts the balance day by day with PwC's rules. It warns
when hours would be lost at the cap, when the balance would go negative or
below a reserve, and when planned time off is less than what accrues.

- `web/engine/`: the rules engine, as pure ES modules that run in the browser.
  [`CONTRACT.md`](web/engine/CONTRACT.md) describes the state, the forecast
  output, the warnings and the HTTP API.
- `docs/PTO-RULES.md`: each policy rule with its source, confidence and how
  the app models it. Unconfirmed values are editable settings.
- `web/`: the UI (static files, no build step).
- `server/server.py`: Python stdlib. It serves `web/` and stores the plan.
  It has no forecast logic.

## State and backups

One JSON document is shared by everyone who signs in. It is stored in
`${DATA}/vacation-planner/` (mounted at `/state`):

| Path | Contents |
|---|---|
| `state.json` | `{revision, savedAt, savedBy, state}` |
| `backups/rev-NNNNNNNN.json` | Previous revisions (the last 200) |
| `daily/YYYY-MM-DD.json` | The last save of each UTC day (the last 120 days) |

- **Writes:** every write goes to a temp file, is fsynced, then renamed into place.
- **Conflicts:** a save based on an old revision gets `409` with the current
  document, so two browsers can't overwrite each other.
- **Corruption:** a corrupt `state.json` is moved aside, and the newest valid
  backup is loaded instead.
- **Restoring:** stop the container, copy a backup over `state.json`, then start it.
- **Editors:** `savedBy` is Authelia's `Remote-User`.

The directory holds personal data. It is covered by the server's `${DATA}`
backups and is never committed.

## Deploy (on calcifer)

1. Pull the monorepo: `z /srv/homeserver && git pull`.
2. Create the state directory for the container's non-root user:
   `sudo install -d -o 65534 -g 65534 -m 700 /srv/docker/data/vacation-planner`
3. In Authelia's `configuration.yml`, add these rules **first** under
   `access_control.rules`:

   ```yaml
   - domain: vacation.danteb.com
     subject: [group:admins, group:vacation]
     policy: one_factor
   - domain: vacation.danteb.com
     policy: deny
   ```

   Then run `docker compose restart authelia` from `/srv/homeserver/docker`. Authelia
   doesn't reload `configuration.yml` on its own.
4. Create the planner account: `sudo /srv/homeserver/docker/scripts/authelia-add-user.sh vacation`.
   - The script prompts for the username, display name, email and password.
     The password is hidden and entered twice.
   - It hashes the password with Authelia's argon2id tooling inside the
     container.
   - It backs up `users_database.yml`, refuses an existing username, and
     adds the user to `vacation`.
   - It then restarts Authelia, and restores the backup if Authelia doesn't
     come back healthy.
5. Start the app: `z /srv/homeserver/docker && docker compose up -d vacation-planner`.
   After that, the nightly update rebuilds it.
6. Create the proxy host: `sh /srv/homeserver/vacation-planner/setup-proxy.sh`. First, the
   script checks Authelia's policies and stops if any check fails:
   - `admins` and `vacation` get one_factor.
   - Other users get deny.
   - `vacation` is denied on every other Authelia-protected host.

   It then creates `vacation.danteb.com` → `vacation-planner:8080` with the
   Authelia snippets and tests the nginx config.

Sign in only once with a password. The site has no 2FA, by design.

## Tests

```sh
node --test vacation-planner/web/engine/
cd vacation-planner/server && uv run --no-project python -m unittest
```
