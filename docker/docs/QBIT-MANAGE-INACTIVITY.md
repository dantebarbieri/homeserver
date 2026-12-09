# qbit-manage inactivity-only cleanup policy

## Unattended operation and qBittorrent compatibility

qbit-manage runs unattended in **live mode** (dry-run disabled October 24,
2026). It was paused from early October
2026 while its stable release did not support qBittorrent 5.2.4. On October 24,
2026 the owner chose to keep qBittorrent on `:latest` for security updates and
have qbit-manage follow it by installing the newest `qbittorrent-api` on each
nightly build (see [Pinned implementation](#pinned-implementation)), so the
opt-in Compose profile was removed and `qbit-manage` was restored to
`vpn-netns-watcher`'s `SIBLING_SERVICES`.
Do not bypass the version check just to clear startup errors.

## What the current policy does

Every 30 minutes, the manager applies category/tag updates, no-hardlink tagging
for the media categories (`movies`, `tv`, `anime-movies`, `anime-tv`,
`indian-movies`, `indian-tv`, and `music`), and share-limit cleanup.
Unregistered-torrent removal is disabled (`QBT_REM_UNREGISTERED: false`): every
tracker in use is public, and that path bypasses the cleanup gates below.

The `noHL` cleanup group requires at least 14 days seeded and seven days
inactive, with no ratio requirement and no minimum seeder count
(`min_num_seeds: 0`). A seeder minimum was dropped because all trackers are
public and stopped torrents never announce, so they report 0 seeders and would
never qualify. Other torrents (hardlinked ones, which cost no extra disk) seed
indefinitely; qBittorrent has no global share limits and the Starr apps' "remove
completed downloads" therefore never fires, so this group is the only torrent
cleanup. Missing hardlinks are a storage signal, not proof that an item has been
imported successfully: a failed import also lacks hardlinks, so resolve stuck
imports within the 14-day window.

Music torrents are the exception to "hardlinked ones seed indefinitely": Lidarr
copies torrent imports instead of hardlinking them (see
[Tags, copies and seeding](MUSIC.md#tags-copies-and-seeding)), so a `music`
torrent is `noHL` from the moment it is imported and is removed by this group
like any other. That removal is also what frees the extra copy of the album.

The recycle bin retains removed data and saved `.torrent` metadata for 14 days;
after that they are permanently deleted. Some share-limit actions also resume
paused torrents.

Before going live, the dry-run tagged 8 `noHL` torrents. The first live runs
recycle the stopped, superseded anime packs (about 193 GB) whose series are in
the library from other releases.

## Pinned implementation

`compose.downloads.yml` builds `qbit-manage-inactivity:5.0.0-1` from the exact
upstream image below. It was bumped from 4.13.0 on October 24, 2026 because
4.13.0's bundled `qbittorrent-api` refused to run against qBittorrent 5.2.4, to
4.15.0 on November 23, 2026 to drop the `shareLimitsMode` backport, and to 5.0.0
on December 9, 2026. The patched validator and the tested runtime gates are
unchanged in 5.0.0.

5.0.0's breaking changes are all in the optional Web UI/API (off by default,
always-on login, no `/docs`). This container never enables it: no
`QBT_WEB_SERVER`, no published or proxied port, no `qbm_settings.yml`, and 4.x
already left it off in Docker. Enabling it later needs
`QBT_WEB_USERNAME`/`QBT_WEB_PASSWORD` (or the generated
`qbm_initial_password.txt`) per the upstream
[Upgrading to 5.0](https://github.com/StuffAnThings/qbit_manage/wiki/Security#upgrading-to-50)
guide. 5.0.0 also maps a legacy `share_limit_action: pause` to `Stop` with a
warning; this config does not set it.

qBittorrent stays on `:latest` for security updates. qbit_manage's only
compatibility gate is its bundled `qbittorrent-api`, so the Dockerfile installs
the newest `qbittorrent-api` from PyPI on every build (an `ADD` of the PyPI
metadata invalidates that layer when a release is published). The nightly
`docker compose build --pull` therefore follows qBittorrent automatically,
normally a few days after each qBittorrent release. During that lag qbit-manage
logs "only compatible with ... or lower" and skips its runs (no torrent
actions). If the newest library breaks the build, the previous image keeps running.
Bumping the qbit_manage pin itself (and the patch source hashes) stays manual.

Caveat: a newer `qbittorrent-api` only clears qbit_manage's version gate; it
cannot fix qbit_manage code that the new qBittorrent API breaks. qBittorrent
5.3.0 (Web API 2.15.3) made `shareLimitsMode` required on `setShareLimits`, and
4.14.0 failed every share-limit run with "Missing required parameters:
shareLimitsMode". A local backport covered it until 4.15.0 shipped the upstream
fix ([#1437](https://github.com/StuffAnThings/qbit_manage/pull/1437), commit
`5b15de5`). After qBittorrent updates, check the log for `ERROR` lines.
Current pin:

- Image: `ghcr.io/stuffanthings/qbit_manage:v5.0.0@sha256:42eb8c7071f753192c7fbc55e398228fc803a25ca70f810d3fae0db3e8896c51`
  (tag plus digest, so Dependabot reports version bumps rather than bare digests)
- Upstream version: `5.0.0`
- Source revision: `c38da4500cb1315d53d5440c5eded55d2150b56b`
- `qbittorrent-api`: newest PyPI release at build time (upstream 5.0.0 bundles
  2026.11.0)

The existing policy deliberately has no ratio cap and no maximum seeding time.
Cleanup eligibility requires both: at least 14 days seeded and at least seven
days inactive. The private configuration remains in
`${DATA}/qbit-manage/config/config.yml`; it is not copied into this image or repo.

## Narrow patch and safety

Upstream rejects positive `min_seeding_time` without a positive `max_ratio`, even
though its runtime inactivity-cleanup branch already checks the minimum seeding
time. The patch changes only that validator, permitting the exception only when:

```text
max_ratio == -1 AND max_seeding_time == -1 AND max_last_active > 0
```

No runtime cleanup, duration conversion, seed-count, tagging or deletion code is
changed by this patch. Other validation errors remain errors. In particular, zero/global ratios,
finite/global maximum seeding times and missing/nonpositive inactivity limits do
not qualify for the exception. Existing upstream inactivity rounding to minutes
is unchanged.

**Dry-run is disabled in Compose** (`QBT_DRY_RUN: false`); the derived image
still defaults to dry-run, so removing the Compose setting falls back to safe
previews. Keep the dry-run toggle in Compose rather than adding a
`commands.dry_run` override to the private configuration: upstream
configuration commands can override environment settings. To preview a change,
set `QBT_DRY_RUN: true` (or use the one-shot dry-run command below) first.

The build checks full SHA-256 hashes of upstream configuration, conversion and
runtime source before applying the single replacement. Any unexpected source or
already-applied patch fails the build. It then runs tests against those actual
image sources, without accessing `/config`, qBittorrent, credentials or media.
The base entrypoint and command are inherited unchanged.

## Torrent backup path

With `recyclebin.save_torrents: true`, `directory.torrents_dir` means
qBittorrent's **`.torrent` metadata backup directory**, not downloaded media.
Compose mounts the existing
`${DATA}/qbittorrent/config/qBittorrent/BT_backup` read-only at
`/qbittorrent/BT_backup`. Missing host directories fail deployment rather than
silently creating an empty backup location.

The private configuration must contain:

```yaml
directory:
  root_dir: /data/torrents/
  recycle_bin: /data/torrents/.RecycleBin
  torrents_dir: /qbittorrent/BT_backup
```

Preserve the rest of that mapping and configuration. No `remote_dir` translation
is needed because both applications already use `/data/torrents`. Keep torrent
backup saving enabled and the existing 14-day recycle retention.

## Category and no-hardlink mapping

`cat:` must list **every** qBittorrent category with its real save path
(qbit-manage assigns categories from save paths, and `cat_update_all: true`
re-checks every torrent). `nohardlinks:` keys must be real category names too.
The Starr apps use media-type categories, not app names, so the mapping is:

```yaml
cat:
  movies: /data/torrents/movies
  tv: /data/torrents/tv
  anime-movies: /data/torrents/anime/movies
  anime-tv: /data/torrents/anime/tv
  indian-movies: /data/torrents/indian/movies
  indian-tv: /data/torrents/indian/tv
  music: /data/torrents/music
  music-manual: /data/torrents/music-manual
  books: /data/torrents/ebooks
  roms: /data/torrents/roms
  prowlarr: /data/torrents/prowlarr
  zim: /data/openclaw-zim
nohardlinks:
- movies
- tv
- anime-movies
- anime-tv
- indian-movies
- indian-tv
- music
- music-manual
```

Each category's qBittorrent save path must be distinct, so `prowlarr` saves to
`prowlarr` rather than the `/data/torrents` root. Books, ROMs, Prowlarr manual
grabs, and ZIMs are never hardlinked into a library, so they stay out of
`nohardlinks` (they would always be tagged `noHL` and cleaned up). When adding
a category in qBittorrent, add it here as well.

Upstream validates share limits before directories: the old validator error
masked the missing backup path. It also adds default fields/directories even
during dry-run; dry-run protects torrent actions, not every configuration write.
Stop qbit-manage before editing its config, keep a private mode-600 backup,
fill only the blank `torrents_dir`, and recreate only that service using the main
Compose entry point. Never commit the private configuration.

Afterward verify a complete run without `ERROR`, `CRITICAL`, `Config Error` or
tracebacks. The application can print `Finished Run` and exit successfully even
when it caught a configuration failure. Avoid overlapping verification with the
scheduled run. For a genuine one-shot, override the inherited scheduling
environment for that exec only:

```bash
docker compose exec -T -e QBT_RUN=true -e QBT_DRY_RUN=true \
  qbit-manage python3 /app/qbit_manage.py --run --dry-run
```

`QBT_RUN=false` in the normal container environment overrides the CLI `--run`
flag; omitting the exec-time override starts another scheduler instead of exiting.
The command above leaves the service's normal schedule intact and previews
without applying anything.

## Local validation

With Docker available, build without starting any service:

```bash
docker build -t qbit-manage-inactivity:5.0.0-1 docker/dockerfiles/qbit-manage
docker compose --env-file docker/sample.env -f docker/compose.downloads.yml config --quiet
```

For source-level tests without a Docker daemon:

```bash
python3 -m venv docker/dockerfiles/qbit-manage/.venv
docker/dockerfiles/qbit-manage/.venv/bin/python -m pip install -r docker/dockerfiles/qbit-manage/requirements-test.txt
PYTHONDONTWRITEBYTECODE=1 docker/dockerfiles/qbit-manage/.venv/bin/python -m unittest discover -s docker/dockerfiles/qbit-manage/tests -v
```

Source-level tests download the three hash-verified files from the immutable
upstream revision into memory. Alternatively, set `QBIT_MANAGE_SOURCE_ROOT` to an
existing source checkout. Build-time tests use `/app` and require its source to
already be patched; they do not download source.

Tests invoke actual upstream configuration conversion, validation, cleanup
eligibility, eligible-item queuing and cleanup functions. Application startup/API
clients, logging, filesystem existence checks and torrent mutation methods are
isolated. They reproduce the original
failure, verify all three gates and dry-run nonmutation, preserve other invalid
configuration rejection, and detect patch/source drift.

## Maintenance, deployment and rollback

Build and review this image before any separately authorized deployment. Use the
main Compose project from `/srv/homeserver/docker`; never deploy the category file
as a separate project. Buildable local images must be excluded from registry pulls
(the host updater uses `docker compose pull --ignore-buildable`).

This patch does not auto-follow `latest`. On upgrade, deliberately update the base
digest, source revision/hashes and derived image tag together; inspect upstream
validation and all runtime gates, then rebuild and rerun the matrix. Remove the
patch when upstream supports the exact inactivity-only policy. Do not bypass a
hash failure by weakening the check.

Rollback means reverting the Compose image/build selection to the pinned upstream
base and setting `QBT_DRY_RUN: true`. That restores the known validation failure
rather than silently changing seeding/deletion policy. Reverting the validator patch
does not require undoing the correct torrent-backup path or read-only mount.

Sources:
- [Upstream validator](https://github.com/StuffAnThings/qbit_manage/blob/c38da4500cb1315d53d5440c5eded55d2150b56b/modules/config.py#L1065-L1085)
- [Runtime cleanup gates](https://github.com/StuffAnThings/qbit_manage/blob/c38da4500cb1315d53d5440c5eded55d2150b56b/modules/core/share_limits.py#L773-L873)
- [Upstream inactivity minimum-seeding-time fix](https://github.com/StuffAnThings/qbit_manage/pull/1319)
