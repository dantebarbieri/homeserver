# Vacation Planner

Two time-off plans at **vacation.danteb.com**, behind one sign-in:

- `/`: Anjali's PwC PTO forecast (below).
- `/microsoft/`: Dante's Microsoft DTO tracker (see
  [Microsoft DTO tracker](#microsoft-dto-tracker)).

Each plan is stored separately. A trip you take together can be added to both
plans at once and kept in step (see [Linked trips](#linked-trips)).

## PwC PTO forecast

You enter a balance and planned vacations, and it forecasts the balance day by
day with PwC's rules. It warns
when hours would be lost at the cap, when the balance would go negative or
below a reserve, and when planned time off is less than what accrues.

Full forecast runs through the end of the year after next, or 31 days after
the last vacation if later. It moves forward automatically: in 2026 it reaches
December 2028, and in 2027 it reaches December 2029.

Key dates shows when PTO first reaches the cap and when it first runs out.
“Reaches 0” includes a day that ends below zero, even if the balance never
lands on exactly zero. It appears only once you've entered a starting balance.

Years beyond the saved holiday calendar use clearly marked estimates, not
confirmed PwC dates. Check them against the firm's calendar before relying on
the PTO totals. Editing or deleting a future holiday preserves the other dates;
saved calendar corrections are not replaced on reload.

Year by year totals each calendar year: hours taken and planned (from every
vacation you've entered, even before your latest balance), and the hours
earned (including any lost at the cap), lost at the cap and the year-end
balance from the forecast. Balances
before your latest recorded balance aren't known, so those years show
vacations only.

Holidays and shutdowns in Key dates are grouped into breaks, including adjoining
non-workdays, so you can see opportunities to travel without using PTO.
Holidays also appear on the forecast chart and in its daily readout. Template
and estimated dates are marked as unverified; both views use the same calendar
as the vacation PTO calculation.

On phones, tap the question-mark helpers for explanations and use the chart's
day buttons for precise balance inspection. Editors autosave without leaving
the plan. The calendar icon embeds the
[public-domain PwC text logo](https://commons.wikimedia.org/wiki/File:PwC_Company_Logo.svg);
the planner is unofficial and is not endorsed by PwC.

Only workdays cost PTO: weekends and the plan's holidays and shutdown days are
free unless you set an hour override for that day. PwC's calendar doesn't
include Christmas Eve, so the year-end shutdown is December 26–31.

## Microsoft DTO tracker

Microsoft US salaried employees have had Discretionary Time Off since
January 16, 2023: no accrual, no balance, and no recommended amount. People
tend to take too little, so this page keeps the record. Enter past and planned
trips, and it keeps a running total for each year against what the pre-DTO
vacation policy would have given you: 15 days, one more week after 6, 12 and
(inferred) 18 years of service, and 2 personal days. Your hire date (default
2022-08-01) sets the tiers: 136 h (17 days) a year through 2027, 176 h from
2029.

"Time off overview" shows how much of that is left to take this year, counting
taken, booked and tentative trips, and how much to plan before December 31. It
also shows the last 12 months. The running-total chart's old-policy line
starts each year at the vacation you'd have carried over: unused hours roll
over up to a year's accrual, and time off beyond the balance isn't carried as
debt, since DTO covered it. Trips from past years are folded under their
year; open one to review or edit it. "Year by year" compares every year since you
were hired, and "If the old policy still applied" shows the vacation balance
you would have carried. Edit the hire date and tiers on the Policy page. Every rule,
with its source and confidence, is in
[`docs/MICROSOFT-DTO.md`](docs/MICROSOFT-DTO.md).

Holidays follow Microsoft's US calendar, including Christmas Eve and the day
after Thanksgiving, and not Juneteenth. Years without saved dates use estimates
marked as unverified. Copy the real dates from holidays.microsoft.com on the
Policy page. Weekends and holidays inside a trip count 0 hours.

The calendar icon embeds the four-square Microsoft logo, and the page uses
Microsoft's Fluent colors and Segoe UI, with light display headings as on
Microsoft's sites. It is unofficial and not endorsed by
Microsoft.

## Linked trips

In a trip's editor on either plan, tick **Also on Anjali's PwC plan** or **Also on
Dante's Microsoft plan**. The browser then adds the same trip to the other
plan with a shared `linkId`. If that plan already has an unlinked trip with
the same dates, it links to that one instead. Linked trips show a **Linked** tag.

- Editing the name, dates, status or kind of a linked trip asks whether to
  change the other copy too. Hours, day overrides and notes stay with each person.
- Deleting a linked trip, or unticking the box, asks whether to delete the
  other copy too. Choosing Cancel keeps it, unlinked.
- If the other plan can't be saved, your plan is still saved and the page says
  so.

## Files

- `web/engine/`: the rules engines, as pure ES modules that run in the browser.
  [`CONTRACT.md`](web/engine/CONTRACT.md) describes the PwC state, the forecast
  output, the warnings and the HTTP API; [`DTO.md`](web/engine/DTO.md)
  describes the Microsoft tracker's.
- `docs/PTO-RULES.md` and `docs/MICROSOFT-DTO.md`: each policy rule with its
  source, confidence and how the app models it. Unconfirmed values are
  editable settings.
- `web/`: the PwC UI (static files, no build step); `web/microsoft/` is the
  Microsoft page, and `web/link.mjs` links trips across plans.
- `server/server.py`: Python stdlib. It serves `web/` and stores both plans.
  It has no forecast logic.

## Install on your phone

On iPhone, open the site in Safari or Chrome and choose **Share > Add to Home
Screen**. On Android or desktop, use the browser's **Install app** or **Add to
Home Screen** option. The installed planner opens in its own window with the
calendar icon; you may need to sign in again on first launch.

Each plan installs separately: add `/` for the PwC planner and `/microsoft/`
for the Microsoft tracker. Each has its own name and icon.

iOS fetches the home-screen icon without the browser's sign-in cookie, so the
icon files (`apple-touch-icon.png`, `icon.svg`, `icon-192.png` and
`icon-512.png`, under `/` and `/microsoft/`) are the only paths served without
sign-in. A shortcut added while they were behind Authelia keeps its blank
icon; remove it and add it again.

The app remains online-only. Authelia still protects the plan, the page and the
manifest, and the PWA does not cache PTO data, authenticated pages or login
responses for offline use.

## State and backups

Each plan is one JSON document, shared by everyone who signs in. Both are
stored in `${DATA}/vacation-planner/` (mounted at `/state`): the PwC plan at
the top level, and the Microsoft plan in `microsoft/` with the same layout.
The server creates `microsoft/` on first use.

| Path | Contents |
|---|---|
| `state.json` | `{revision, savedAt, savedBy, state}` |
| `backups/rev-NNNNNNNN.json` | Previous revisions (the last 200) |
| `daily/YYYY-MM-DD.json` | The last save of each UTC day (the last 120 days) |
| `microsoft/…` | The same three, for the Microsoft plan |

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
     adds the user to `vacation`, preserving the existing YAML indentation.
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
   Authelia snippets, leaving only both plans' icon files public, and tests the
   nginx config. Rerunning it upgrades a host made by an earlier version (the
   sign-in-only route, or the one with only the PwC icons public). If NPM
   rejects the update, the script restores the previous route. It refuses to
   change any other existing host.

Sign in only once with a password. The site has no 2FA, by design.

## Tests

```sh
node --test vacation-planner/web/*.test.mjs vacation-planner/web/engine/*.test.mjs
uv run --no-project python -B -m unittest discover -s vacation-planner/server
bash docker/tests/test-vacation-deploy.sh
```

The deployment regression checks use synthetic accounts and a mock Docker
command; they require Linux, `script` (util-linux), and `jq`. GitHub Actions
runs these checks and builds the image for planner changes.
