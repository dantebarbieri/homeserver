# Homepage Widget API Keys

Step-by-step instructions for obtaining every `HOMEPAGE_VAR_*` token in
`docker/sample.env`. Each key feeds into a Homepage
[service widget](https://gethomepage.dev/widgets/services/) so the dashboard can
display live stats.

The compact version/uptime inventory uses no application credentials. Expanded
aggregate widgets use **automatically generated internal credentials**, not
administrator API tokens: `HOMEPAGE_WIDGET_DB_PASSWORD` for aggregate-only
PostgreSQL views and `HOMEPAGE_SEARXNG_METRICS_PASSWORD` for existing local engine
metrics. Run `bash docker/scripts/setup-homepage-widgets.sh` after building the
collector; it fills the server's `.env` and preserves existing values. These
credentials are passed only to collectors, never to Homepage. Existing native/API
widget credentials below are unchanged. The adapter uses `DOCKER_GID` for socket access;
see [Container inventory](README.md#container-inventory) for its trust boundary
and the distinction between an app version and image/build identity.
The Aurral, Storyteller, BookBridge, Vaultwarden, and ntfy aggregate routes use
read-only database mounts, not account/admin tokens. Their counts are
instance-wide; see [Read-only application statistics](README.md#read-only-application-statistics)
for exact semantics, PostgreSQL roles, local metrics and the sensitive-data trust boundary.

> **Tip:** After obtaining a key, paste it into your `.env` file next to the
> matching variable and restart Homepage (`docker compose up -d homepage`).

---

## Plex — `HOMEPAGE_VAR_PLEX_TOKEN`

The Plex token is tied to your account, not a settings page.

1. Sign in to [Plex Web](https://app.plex.tv) and open any media item.
2. Click **⋮ → Get Info → View XML**.
3. In the URL bar, copy the `X-Plex-Token=…` query parameter value.

Alternatively, inspect any Plex web request's headers in your browser DevTools
and look for `X-Plex-Token`.

📖 [Plex support article](https://support.plex.tv/articles/204059436-finding-an-authentication-token-x-plex-token/)

---

## Jellyfin — `HOMEPAGE_VAR_JELLYFIN_KEY`

1. Open Jellyfin (e.g. `https://jellyfin.danteb.com`).
2. Go to **Administration → Dashboard → API Keys** (under *Advanced*).
3. Click **+** to create a new key, name it `homepage`.
4. Copy the generated key.

Jellyfin 12 / 10.12 and newer requires `version: 2` in the widget. The old
`/emby/...` routes return 404; the existing API key does not need replacing.

---

## Navidrome — `HOMEPAGE_VAR_NAVIDROME_USER` / `_TOKEN` / `_SALT`

The widget uses Subsonic token auth: `token = md5(password + salt)`.

1. Create a regular (non-admin) Navidrome user, e.g. `homepage`.
2. Pick a random salt and compute the token on the server:
   `salt=$(openssl rand -hex 8); printf '%s' "<password>$salt" | md5sum`
3. Set `HOMEPAGE_VAR_NAVIDROME_USER=homepage`, the md5 as `_TOKEN`, and the
   salt as `_SALT`, then `docker compose up -d homepage`.

---

## Suwayomi - `HOMEPAGE_VAR_SUWAYOMI_USER` / `HOMEPAGE_VAR_SUWAYOMI_PASS`

Keep Suwayomi's **UI_LOGIN** mode. Set these variables to the UI account whose
library and reading progress should appear on Homepage, not the Postgres
credentials. The same variables are passed to Homepage and `suwayomi-widget`.
After changing them, recreate both services from the main Compose entry point:
`docker compose up -d homepage suwayomi-widget`.

Homepage's built-in Suwayomi widget sends Basic Auth, which UI_LOGIN does not
accept for GraphQL. The local adapter logs in through Suwayomi's GraphQL API,
keeps its bearer token only in memory, and logs in again once if it expires.
Homepage's `customapi` widget reads the four library chapter counts from its
authenticated, read-only `/stats` endpoint. Failures remain visible as errors,
not zero counts. Its health check verifies the authenticated upstream query.

The adapter has no published ports or NPM host and is not on `proxy`. Only
Homepage shares its internal `homepage-widgets` network; the adapter also joins
`suwayomi` to reach the server. Do not disable Suwayomi authentication or expose
the adapter publicly to make the widget work.

---

## Seerr — `HOMEPAGE_VAR_SEERR_KEY`

1. Open Seerr (e.g. `https://seerr.danteb.com`).
2. Go to **Settings**.
3. The **API Key** is displayed at the top of the General Settings page.
4. Copy the key.

---

## Immich — `HOMEPAGE_VAR_IMMICH_KEY`

1. Open Immich (e.g. `https://immich.danteb.com`).
2. Click your user avatar → **Account Settings**.
3. Scroll to **API Keys** and click **New API Key**.
4. Name it `homepage` and click **Create**.
5. Copy the key (it is only shown once).

---

## Komga — `HOMEPAGE_VAR_KOMGA_USER` / `HOMEPAGE_VAR_KOMGA_PASS`

Komga uses basic authentication rather than an API key.

1. Set `HOMEPAGE_VAR_KOMGA_USER` to your Komga username.
2. Set `HOMEPAGE_VAR_KOMGA_PASS` to your Komga password.

If you prefer a dedicated account, create a new user in
**Settings → Users** with read-only access.

---

## Audiobookshelf — `HOMEPAGE_VAR_AUDIOBOOKSHELF_KEY`

1. Open Audiobookshelf (e.g. `https://audiobookshelf.danteb.com`) as an admin.
2. Go to **Settings → API Keys** and click **Add API Key**.
3. Name it `homepage`, leave expiry empty, and pick a user with access to the
   Audiobooks library.
4. Copy the key (it is only shown once).

---

## Radarr — `HOMEPAGE_VAR_RADARR_KEY`

1. Open Radarr (e.g. `https://radarr.danteb.com`).
2. Go to **Settings → General**.
3. Under *Security*, find the **API Key** field.
4. Copy the key.

---

## Sonarr — `HOMEPAGE_VAR_SONARR_KEY`

1. Open Sonarr (e.g. `https://sonarr.danteb.com`).
2. Go to **Settings → General**.
3. Under *Security*, find the **API Key** field.
4. Copy the key.

---

## Lidarr - `HOMEPAGE_VAR_LIDARR_KEY`

1. Open Lidarr (`https://lidarr.danteb.com`).
2. Go to **Settings > General > Security** and copy the **API Key**.
3. Set `HOMEPAGE_VAR_LIDARR_KEY` in the server's `docker/.env`.
4. Recreate Homepage from the main Compose entry point:
   `docker compose up -d homepage`.

The widget uses `http://lidarr:8686` on the shared proxy network. Keep Lidarr's
authentication enabled; the widget authenticates with the API key.

See [Music setup](../docker/docs/MUSIC.md) for the FLAC library and Plexamp.

---

## slskd - `HOMEPAGE_VAR_SLSKD_KEY`

No separate variable: `compose.dashboards.yml` passes slskd's primary API key
(`SLSKD_API_KEY` in `docker/.env`, 16-255 characters, e.g.
`openssl rand -base64 48`) through as `HOMEPAGE_VAR_SLSKD_KEY`. Set it, then
recreate slskd and Homepage: `docker compose up -d slskd homepage`. The widget
uses `http://slskd:5030` (the `slskd` alias on `slskd-netns`).

---

## Bazarr — `HOMEPAGE_VAR_BAZARR_KEY`

1. Open Bazarr (e.g. `https://bazarr.danteb.com`).
2. Go to **Settings → General**.
3. The **API Key** is shown under the *Security* section.
4. Copy the key.

---

## Prowlarr — `HOMEPAGE_VAR_PROWLARR_KEY`

1. Open Prowlarr (e.g. `https://prowlarr.danteb.com`).
2. Go to **Settings → General**.
3. Under *Security*, find the **API Key** field.
4. Copy the key.

---

## RomM — `HOMEPAGE_VAR_ROMM_KEY`

RomM 5.5.0+ requires auth for `/api/stats` (unauthenticated calls return 401).

1. Open RomM (e.g. `https://romm.danteb.com`) as an admin.
2. Open your **Profile → Client API Tokens** and create a token with only the `roms.read` scope.
3. Copy the token (starts with `rmm_`).

---

## SABnzbd — `HOMEPAGE_VAR_SABNZBD_KEY`

1. Open SABnzbd (e.g. `https://sabnzbd.danteb.com`).
2. Go to **Config → General** (the gear icon).
3. Under *SABnzbd Web Server*, find the **API Key** field.
4. Copy the key.

---

## Nginx Proxy Manager — `HOMEPAGE_VAR_NPM_USER` / `HOMEPAGE_VAR_NPM_PASS`

NPM authenticates via username/password, not a token.

1. Set `HOMEPAGE_VAR_NPM_USER` to your NPM admin email.
2. Set `HOMEPAGE_VAR_NPM_PASS` to the corresponding password.

If you prefer a dedicated account, create a new user in NPM's
**Users** tab with a limited role.

---

## Tdarr — `HOMEPAGE_VAR_TDARR_KEY`

Tdarr requires an API key when authentication is enabled.

1. Open Tdarr (e.g. `https://tdarr.danteb.com`).
2. Go to **Settings** (gear icon).
3. Under *Authentication*, find or generate the **API Key**.
4. Copy the key.

> **Note:** This is the same value as `TDARR_API_KEY` in `docker/sample.env`.
> You can reuse it, but Homepage needs its own `HOMEPAGE_VAR_TDARR_KEY` variable
> so the key is passed through to the container's environment.

---

## qBittorrent — `HOMEPAGE_VAR_QBIT_USER` / `HOMEPAGE_VAR_QBIT_PASS`

qBittorrent authenticates via username/password.

1. Set `HOMEPAGE_VAR_QBIT_USER` to your qBittorrent Web UI username
   (default: `admin`).
2. Set `HOMEPAGE_VAR_QBIT_PASS` to the corresponding password.

> **Tip:** If Homepage has been IP-banned from too many failed login attempts,
> restart the qBittorrent container to clear the ban:
> `docker compose restart qbittorrent-app`

---

## Nextcloud — `HOMEPAGE_VAR_NEXTCLOUD_USER` / `HOMEPAGE_VAR_NEXTCLOUD_PASS`

Nextcloud uses admin credentials to access the serverinfo API.

**Recommended: Use an app password** (avoids special character escaping issues in `.env`):

1. Log in to Nextcloud as admin.
2. Go to **Settings** → **Security** → **Devices & sessions**.
3. Enter a name (e.g., `homepage`) and click **Create new app password**.
4. Set `HOMEPAGE_VAR_NEXTCLOUD_USER` to your admin username.
5. Set `HOMEPAGE_VAR_NEXTCLOUD_PASS` to the generated app password.

Alternatively, set `HOMEPAGE_VAR_NEXTCLOUD_PASS` to the admin account password directly. If the password contains special characters (`$`, `#`, `!`, `\`, backticks), wrap the value in single quotes in `.env` to prevent Docker Compose from interpreting them.

> **Note:** The serverinfo API (`/ocs/v2.php/apps/serverinfo/api/v1/info`)
> requires admin privileges. A non-admin user will not work.

---

## AdGuard Home — `HOMEPAGE_VAR_ADGUARD_USERNAME` / `HOMEPAGE_VAR_ADGUARD_PASSWORD`

AdGuard Home authenticates via the admin credentials created during initial setup.

1. Set `HOMEPAGE_VAR_ADGUARD_USERNAME` to the admin username chosen during setup.
2. Set `HOMEPAGE_VAR_ADGUARD_PASSWORD` to the corresponding password.

📖 [AdGuard Home Wiki](https://github.com/AdguardTeam/AdGuardHome/wiki)

---

## Uptime Kuma — `HOMEPAGE_VAR_KUMA_SLUG`

Uptime Kuma's Homepage widget reads data from a **status page**, not an API key.

1. Open Uptime Kuma (e.g. `https://uptime.danteb.com`).
2. Go to **Status Pages** (sidebar).
3. Create a status page (e.g., "homeserver") and add your monitors.
4. The slug is the last segment of the status page URL:
   `https://uptime.danteb.com/status/<slug>`.
5. Set `HOMEPAGE_VAR_KUMA_SLUG` to that slug value (e.g., `homeserver`).

---

## Grafana — `HOMEPAGE_VAR_GRAFANA_USER` / `HOMEPAGE_VAR_GRAFANA_PASS`

Grafana's Homepage widget uses the built-in admin credentials (same as login).

1. Set `HOMEPAGE_VAR_GRAFANA_USER` to your Grafana admin username (default: `admin`).
2. Set `HOMEPAGE_VAR_GRAFANA_PASS` to your Grafana admin password (the value you set in `GRAFANA_ADMIN_PASSWORD`).

---

## Quick Reference

| Variable | Service | Type |
|---|---|---|
| `HOMEPAGE_VAR_PLEX_TOKEN` | Plex | Account token |
| `HOMEPAGE_VAR_JELLYFIN_KEY` | Jellyfin | API key |
| `HOMEPAGE_VAR_SUWAYOMI_USER` | Suwayomi | UI_LOGIN username |
| `HOMEPAGE_VAR_SUWAYOMI_PASS` | Suwayomi | UI_LOGIN password |
| `HOMEPAGE_VAR_SEERR_KEY` | Seerr | API key |
| `HOMEPAGE_VAR_IMMICH_KEY` | Immich | API key |
| `HOMEPAGE_VAR_KOMGA_USER` | Komga | Username |
| `HOMEPAGE_VAR_KOMGA_PASS` | Komga | Password |
| `HOMEPAGE_VAR_AUDIOBOOKSHELF_KEY` | Audiobookshelf | API key |
| `HOMEPAGE_VAR_RADARR_KEY` | Radarr | API key |
| `HOMEPAGE_VAR_SONARR_KEY` | Sonarr | API key |
| `HOMEPAGE_VAR_BAZARR_KEY` | Bazarr | API key |
| `HOMEPAGE_VAR_PROWLARR_KEY` | Prowlarr | API key |
| `HOMEPAGE_VAR_ROMM_KEY` | RomM | Client API token (`roms.read`) |
| `HOMEPAGE_VAR_SABNZBD_KEY` | SABnzbd | API key |
| `HOMEPAGE_VAR_NPM_USER` | Nginx Proxy Manager | Email |
| `HOMEPAGE_VAR_NPM_PASS` | Nginx Proxy Manager | Password |
| `HOMEPAGE_VAR_TDARR_KEY` | Tdarr | API key |
| `HOMEPAGE_VAR_QBIT_USER` | qBittorrent | Username |
| `HOMEPAGE_VAR_QBIT_PASS` | qBittorrent | Password |
| `HOMEPAGE_VAR_NEXTCLOUD_USER` | Nextcloud | Username (admin) |
| `HOMEPAGE_VAR_NEXTCLOUD_PASS` | Nextcloud | Password / app password |
| `HOMEPAGE_VAR_ADGUARD_USERNAME` | AdGuard Home | Username |
| `HOMEPAGE_VAR_ADGUARD_PASSWORD` | AdGuard Home | Password |
| `HOMEPAGE_VAR_KUMA_SLUG` | Uptime Kuma | Status page slug |
| `HOMEPAGE_VAR_GRAFANA_USER` | Grafana | Username (admin) |
| `HOMEPAGE_VAR_GRAFANA_PASS` | Grafana | Password |
| `HOMEPAGE_VAR_FORGEJO_KEY` | Forgejo | Read-only API token |
| `HOMEPAGE_VAR_SYNCTHING_KEY` | Syncthing | GUI API key (full control) |

---

## Forgejo - `HOMEPAGE_VAR_FORGEJO_KEY`

1. Open `https://git.danteb.com` and go to **Settings > Applications**.
2. Generate a token named `homepage` with **read-only** access to
   `repository`, `issue`, and `notification` (`read:repository`, `read:issue`,
   and `read:notification`).
3. Put the token in `HOMEPAGE_VAR_FORGEJO_KEY` in the server's `docker/.env`.
4. Recreate Homepage with `docker compose up -d homepage` from the main
   Compose entry point.

Homepage's [Gitea widget](https://gethomepage.dev/widgets/services/gitea/)
uses Forgejo's compatible `/api/v1` endpoints on `http://forgejo:3000`.
Counts reflect the token account's visibility and notifications; they are not
necessarily instance-wide totals. An administrator token is not required.

---

## Syncthing - `HOMEPAGE_VAR_SYNCTHING_KEY`

1. Open `https://syncthing.danteb.com`.
2. Go to **Actions > Settings > General** and copy the **API Key**.
3. Set `HOMEPAGE_VAR_SYNCTHING_KEY` in the server's `docker/.env`.
4. Recreate Homepage with `docker compose up -d homepage` from the main
   Compose entry point.

The `customapi` widget sends the key in the `X-API-Key` header to
`http://syncthing:8384/rest/db/completion`. This
[documented endpoint](https://docs.syncthing.net/rest/db-completion-get.html)
aggregates all folders on the **local server** when no folder or device is
specified. Synced is a percentage from 0 to 100, Items includes files and
directories, and Pending/Remaining show items/bytes the server still needs.
This does not measure completion on every remote device.

Syncthing's API key grants full API control, even though this widget only sends
GET requests. Keep it secret, keep GUI authentication enabled, and do not expose
a new port or bypass NPM authentication. If GUI HTTPS is enabled internally,
use the matching HTTPS URL and a certificate trusted by Homepage rather than
disabling certificate verification.

---

## MirkLurk Wiki - no credentials

The `customapi` widget reads MediaWiki's public, read-only
[`siteinfo` statistics](https://www.mediawiki.org/wiki/API:Siteinfo) through
`http://mirklurk:80/api.php` once a minute. It displays content articles,
uploaded files, edits, and active users (MediaWiki's recent-activity window,
not currently online users). Article counts differ from total pages, which
also include redirects, talk pages, and other namespaces. MediaWiki may cache
these statistics.

No API key, bot password, database credentials, adapter, or extra network is
needed. The icon references the wiki's existing approved branding asset.
