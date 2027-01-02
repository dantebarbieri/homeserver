# Trip Picks

Private, self-hosted activity voting at `https://picks.danteb.com`. Phones open
Cards; larger screens open My list. Both views have the same five ratings.
Swipes left and right always give a 2 and a 4 respectively. Later leaves the
score blank. A blank and a neutral 3 are distinct. The list supports search,
review by score, and changing or clearing a vote. Flags are independent of scores.

**Family** shows the scores and flags of active travelers visiting each destination.
Only the signed-in profile receives its notes. A match requires at least two active
participants for that destination, all at 4 or 5 and nobody marked “Can't do”.
Averages exclude missing responses. **+ Idea** shares an activity with those
travelers. Open Family again or refresh for new votes.

## Separate itineraries

The server creates `destination_travelers(city, person)` on startup. A destination
with no rows is shared by all travelers. To restrict a destination, insert rows
for every participating `people.id` using the exact `activities.city` in one
transaction. Include the organizer if appropriate. Membership survives link
replacement; new profiles only see shared destinations by default. Removing the
last row makes a destination shared again. Keep these settings in the private
database. Back it up before changing membership.

The server filters activities, photos and votes, and limits rating changes to
participants. Earlier answers from exempt travelers stay stored and do not count.
When any destination is restricted, ideas must use an existing visible destination
so a misspelled name cannot accidentally become a shared destination. Reload any
already-open tabs after a change to pick up the new lists and progress totals.

## Personal access

Open the private organizer launcher in a browser. In Family, choose **Add
traveler**, enter a unique name, and copy or share that person's link privately.
It grants access as that person on any device. Keep the link for signing back
in. Replace a lost link or disable a profile in the same dialog. Both operations
revoke the previous link and all of its sessions. Disabled profiles retain their
data and stay out of comparisons. The organizer can issue a replacement link,
so trust the organizer and server administrator with your data.

The URL fragment is exchanged for a 180-day Secure, HttpOnly, host-only cookie.
Only digests of random links and cookies are stored. NPM terminates TLS; the
app handles authentication itself. The landing page, static interface and health
check are public. Keep the workbook, photos, access links, database and backups
outside Git and the Docker build context. No external images or analytics are
loaded by browsers.

## Provisioning

The runtime source of truth is `/srv/docker/data/picks/trip.sqlite`. The initial
import is a snapshot; subsequent curation and votes live on the server. Preserve
the private state directory on upgrades. Use SQLite's online backup API or stop
the service before copying the database. Back up `photos.json` and `*.webp` with
it. A workbook alone cannot restore the curated catalog or new votes.

For a **new** trip, use a private directory outside the checkout. From `trip-picks/`:

```sh
uv run --no-project --with openpyxl python import_trip.py \
  /private/path/trip.sqlite /private/path/organizer.html \
  --workbook /private/path/ratings.xlsx --owner 'Organizer' --title 'Our trip'
```

The importer reads the 17-column destination sheets by activity ID, including
hidden destinations. It resolves `HYPERLINK` formulas, verifies the `_export`
ID references when present, and imports Ideas and the owner's answers. It refuses
to overwrite a database. To invalidate the organizer link and sessions, use
`--rotate-owner` with the existing database and a fresh private launcher path
instead of the workbook options. Do this against the latest state, with the app
stopped. Keep the launcher on the organizer's device, outside the service mount.

Supply `photos.json` as an object keyed by activity ID with `caption` and
`credit` (a source URL) and a corresponding `ID.webp` for each photo. `{}`
works for an unillustrated catalog. Transfer this directory and the database
privately to `${DATA}/picks`, owned by `${HOST_UID}:${HOST_GID}`, mode 0700.

Deploy through the main Compose index, under the normal Compose lock:

```sh
z /srv/homeserver/docker
docker compose config --quiet
flock -w 120 /run/lock/homeserver-compose.lock docker compose up -d --build --no-deps --wait picks
sh ../trip-picks/setup-proxy.sh --check
sh ../trip-picks/setup-proxy.sh --apply
```

The proxy helper checks the sign-in gate, reuses the wildcard certificate and
refuses to overwrite an existing route with different settings. No host ports
or new secrets in Compose are needed.

Tests from `trip-picks/`:

```sh
uv run --no-project --with-requirements requirements.txt --with openpyxl python -B -m unittest
node --check web/app.js
```
