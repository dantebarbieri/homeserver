# Plex playback

For music libraries, FLAC imports, and Plexamp on iPhone, Windows, and macOS,
see [Music setup](MUSIC.md).

## Upload contention and automatic protection

`media-upload-guard` polls Plex and Jellyfin every 5 seconds. While either has
a **remote video** session (including paused/buffering sessions), it caps
qBittorrent and Soulseek uploads to **128 KiB/s each**. NixOS offsite-backup jobs
also use **128 KiB/s per running job** during protection. That is about
**3.15 Mbps combined** with one backup running, plus protocol overhead.
It waits two minutes after the last remote video session disappears before
restoring prior application limits and releasing the backup limiter.

**Startup protection.** Plex lists a Direct Play session only after the client's
first timeline report — about 10 seconds after pressing Play in a December 2026
test, and plausibly much longer while it buffers under torrent upload. The guard
therefore also follows Plex's log (read-only `Logs` directory mount) and caps
within about a second when Plex records a `/video/` playback decision using
**WAN bandwidth**, including a remote quality change. That holds protection for
3 minutes, then the normal session check and grace period take over. Plex's
request log labels some LAN clients as WAN, so only the bandwidth-accounting
line (which honours *LAN Networks*) counts; music decisions are ignored. This
relies on Plex's **debug logging** staying enabled; without it, or if the log
is missing (logged once), the 5-second session check still works.
Downloads, torrent states, seeding rules, and qBittorrent's speed scheduler are
not changed. Both normal and alternative qBittorrent upload limits are capped,
so a scheduled speed-mode change cannot bypass protection. Existing lower caps
are preserved. Syncthing and other services/devices are not controlled.

**Remote music** (a Plex `Track` session not marked `lan`, or remote Jellyfin
audio) gets a much gentler cap: qBittorrent **2 MiB/s** (both normal and
alternative limits, lower existing limits kept) and Soulseek **512 KiB/s**, about
21 Mbps combined, with the same two-minute grace. Original FLAC needs only
~1 Mbps, but on 2026-12-15 uncapped seeding (~40 Mbps from the VPN namespace)
left Plexamp on cellular downloading a 1003 kbps FLAC at 0.94 Mbps, so it
buffered. Music does not hold back offsite backups and has no log-based startup
detection: the 5-second session check is quick enough for an audio buffer.
Remote video always wins and moves between the two caps without losing the
saved originals. Navidrome is not checked. Idle Jellyfin clients do not trigger
protection. Jellyfin video is
local for `192.168.50.0/24` and loopback addresses, including IPv4-mapped IPv6.
Other addresses, including LAN IPv6 and proxy addresses without a trusted real
client IP, conservatively trigger protection. Do not exempt Docker subnets:
that would also exempt remote viewers coming through NPM.

Original limits are journaled before changes to the persistent
`media-upload-guard-state` volume. They survive guard/container restarts; do not
delete the volume while caps are applied. Changes made manually while capped
are adopted on the next poll and capped if necessary; newer settings are not
overwritten with stale originals. If playback cannot be determined because an
API is unavailable, protection remains on rather than releasing bandwidth.
Application API failures are logged and retried independently every poll.
The guard must be running to restore limits; stopping it alone leaves caps set.

The guard shares `vpn-netns` to use qBittorrent's existing localhost API access;
it does not weaken Web UI authentication, mount the Docker socket, publish a
port, or change either VPN's routes. Plex's token and logs are read from read-only
mounts of its preferences file and `Logs` directory. Soulseek reads limits using the existing `SLSKD_API_KEY`;
updates use the existing `SLSKD_WEB_USERNAME` / `SLSKD_WEB_PASSWORD` to obtain a
short-lived administrator session for its YAML configuration API. The
`PATCH /options` overlay accepts listen settings only and silently ignores
transfer limits. The guard round-trips YAML to preserve unrelated settings,
comments and credentials, changes only `transfers.upload.speed_limit`, and
waits for the running application to confirm the new limit. Configuration
watching must remain enabled; no Soulseek restart is needed.
Jellyfin reuses `HOMEPAGE_VAR_JELLYFIN_KEY` with
`Authorization: MediaBrowser Token="..."`; legacy `X-Emby-Token` headers may be
disabled by the server. The namespace watcher recreates the guard when
`vpn-netns` is replaced. Only the guard mounts
its own read-only resolver file pointing to Docker's `127.0.0.11`: Gluetun's
shared resolver uses its localhost DNS server, which cannot resolve Compose
service names. Torrent/VPN DNS configuration is left unchanged.
It runs as `HOST_UID:HOST_GID`, matching Plex's file owner, with no Linux
capabilities and a read-only root filesystem.

Offsite jobs call `rclone-stream-guard`, which adjusts each transfer's upload
limiter through a private, mode-700-directory Unix socket. It exposes no TCP
control port, stops no backup for normal playback transitions, and leaves
backup download bandwidth unlimited. The guard atomically publishes
`/run/media-upload-guard/streaming.json`; the wrapper checks it every five
seconds. Missing, invalid, or more-than-60-second-old status is explicitly logged
and keeps backups capped. A runtime-control failure stops the affected transfer
and follows the existing backup failure/ntfy path rather than silently running
uncapped. Existing backup schedules, targets and timeouts are unchanged; long
playback can therefore make a backup hit its existing timeout.

**Deploy the NixOS changes first** to install the backup wrapper and create
`/run/media-upload-guard`, owned by `danteb:users`. The Compose bind explicitly
refuses to create a root-owned substitute. New backup processes use the wrapper;
an already-running backup is not retrofitted or restarted. Until the container
is started and publishing fresh status, new backups conservatively stay capped.

Before starting the container, check current API limits and any existing restore
journal. On first use, the guard snapshots current settings, not historical ones.
**Do not remove emergency caps during active playback** just to establish that
baseline. With the guard stopped, preserve any existing journal and seed only
missing qBittorrent records in the state volume's `/state/limits.json`, using the
confirmed pre-emergency limits as `original` and the current emergency limit as
`applied`. For the November 2026 handoff, those records are:

```json
{
  "up_limit": {"original": 6291456, "applied": 131072},
  "alt_up_limit": {"original": 1572864, "applied": 131072}
}
```

These are records under `targets.qbittorrent`, not a complete state file. A new
journal also needs `last_active` set to the current Unix timestamp and the outer
`targets` object; retain other targets and never overwrite conflicting records.
Write atomically with mode 600 and the guard's UID/GID. Recheck that both current
limits are still 131072 before starting; if they changed, reconcile rather than
blindly applying these values. The saved originals then survive first startup
without an uncapped interval and restore after the normal idle grace period.

Always use the main Compose entry point. To inspect without changing application
settings, the saved state, or the backup status:

```bash
docker compose run --rm --no-deps media-upload-guard --once --dry-run
```

To disable protection and restore saved limits, stop the regular guard first,
then run a one-shot restore with the same state volume. Check for errors before
removing the service or volume:

```bash
docker compose stop media-upload-guard
docker compose run --rm --no-deps media-upload-guard --restore
```

For permanent removal, also revert the NixOS backup-wrapper integration:
otherwise a stopped guard's stale status deliberately keeps new backups capped.

When diagnosing buffering, compare **Mbps** (megabits/s) with **MB/s**
(megabytes/s): 5 MB/s is 40 Mbps. Plex's session `bandwidth` is in kbps;
qBittorrent's API rates/limits are bytes/s, but slskd's upload `speedLimit` is
KiB/s. A stream's current transfer rate is not a measurement of the remote
house's download capacity. Check the ISP's provisioned upload rate separately;
host interface counters include LAN traffic and do not establish WAN capacity.
Do not run a saturating speed test during playback.

cAdvisor reports the same VPN namespace for `vpn-netns`, Gluetun, qBittorrent,
and their sidecars. Do not sum those series or add `tun0` to `eth0`; that counts
the same traffic repeatedly. A host-network container such as Coturn also sees
host interfaces; its `bond0` figure is **not** Coturn's own upload usage.
Database-to-application traffic is usually internal, not internet upload.
Check Plex's `Player.relayed`, `Session.location`, transcode speed and hardware
encoding too. If buffering continues with background uploads capped, investigate
the remote Wi-Fi/ISP path and client quality rather than assuming seeding was
the only cause. Router QoS/SQM can manage contention across all devices, but
ASUS settings changes may reboot the router; schedule those separately.

## Seerr library availability

Seerr connects internally to `http://plex:32400`: set its Plex hostname to
`plex`, port to `32400`, and SSL off for this Docker-network connection.
Keep the public web-app URL at `https://plex.danteb.com`. Do not select a
`plex.direct` address encoding a container IP: that address becomes stale when
Docker assigns Plex a different IP, causing availability sync timeouts.

Save through Seerr's settings UI or `POST /api/v1/settings/plex`, preserving its
existing Plex token and enabled libraries. The API accepts `ip`, `port`,
`useSsl`, and `webAppUrl`; do not send read-only response fields. With CSRF
protection enabled, first GET the settings and retain the returned cookies,
then send the `XSRF-TOKEN` value as `X-XSRF-TOKEN` with the write. Do not disable
CSRF protection. Verify the same machine identifier and an authenticated
`POST /api/v1/settings/plex/library/sync`; enabled library selections are preserved.
Keep a private backup of the settings before changes; never commit its credentials.

## Bazarr library refreshes

Bazarr connects internally to `http://plex:32400` using manual/API-key
authentication. Its saved OAuth connection had an obsolete public IP and a
token rejected by Plex; changing the URL alone was not sufficient.

The owner authorized using the existing working Plex server token already used
by Homepage. Store it through Bazarr's `POST /api/plex/apikey` endpoint (or its
settings UI), not as a tracked value. Configure `plex.ip=plex`, `plex.port=32400`,
`plex.ssl=false` and `plex.disable_auto_migration=true`; this prevents a later
startup from migrating the working internal connection back to OAuth discovery.
Keep the selected movie/TV libraries and subtitle-refresh options unchanged.
If that Plex token is revoked or replaced, update both consumers.

Before changing authentication, keep a private backup of
`${DATA}/bazarr/config/config/config.yaml`. The maintenance backup is
`production-configs/bazarr-plex-2026-10-07.yaml` on the server (mode 600,
gitignored). Never commit it: it contains application credentials.

Verify both Bazarr's `POST /api/plex/test-connection` and an authenticated
`GET /library/sections` on Plex. The public `/identity` response alone does not
establish that a token can access libraries. Confirm the machine identifier and
selected library IDs still match the intended server.

## LAN bandwidth classification

Set **Settings > Network > Show Advanced > LAN Networks** to
`192.168.50.0/24`. Plex stores this as `LanNetworksBandwidth` in
`${DATA}/plex/config/Library/Application Support/Plex Media Server/Preferences.xml`,
so it survives container recreation. Use Plex's settings UI or authenticated
`PUT /:/prefs?LanNetworksBandwidth=192.168.50.0%2F24` API rather than editing the
XML while Plex is running.

The `plexinc/pms-docker` image does **not** implement `LAN_NETWORKS`. Setting that
environment variable does not update the preference. Do not substitute
`ALLOWED_NETWORKS`: that configures authentication bypass, not bandwidth.

LAN clients connect directly to the server's published port 32400. Do not add
the Docker proxy subnet to LAN Networks: NPM connections share the proxy's
source address, so that would exempt remote streams from upload limits.
Likewise, an SSH tunnel to `127.0.0.1:32400` can reach Plex through Docker's
bridge address and be subject to remote limits. For LAN playback diagnostics,
forward to `192.168.50.100:32400` and verify the source classification in Plex's
log.

## Apple TV, Dolby Vision and quality limits

An error saying both "no direct play video profile" and "no conversion audio
and video encoders" is not proof that the NVIDIA encoders are broken. Check the
movie's streams, the client's augmented tvOS profile, and the complete
`Streaming Resource` decision in `Plex Media Server.log`. Hardware availability
can be checked independently:

```bash
bash /srv/homeserver/docker/scripts/check-plex-hwaccel.sh
```

Dolby Vision **Profile 5** has no HDR10-compatible base layer. Do not strip its
metadata or treat it as ordinary HDR10; that can produce incorrect colors.
The native Apple TV playback path may reject MKV while accepting a correctly
signaled Dolby Vision MP4. A lossless remux must preserve the Dolby Vision
configuration and RPU data, the original audio, and valid HEVC parameter sets.
For Profile 5, verify the resulting `dvh1` MP4 still reports
`DOVIProfile=5`/`dv_profile=5`; a plain `hvc1` remux can lose Dolby Vision
container signaling with the bundled FFmpeg.

Some MKVs contain HEVC parameter sets only inside the video packets, leaving
an empty configuration record. With such a source,
`-bsf:v hevc_mp4toannexb,extract_extradata` reconstructs the configuration for
MP4 without re-encoding. Probe and decode the result before publishing it;
changing the extension or container tag alone is not sufficient.

A lossless remux does **not** reduce bandwidth. Plex can estimate required
bandwidth substantially above the file's average bitrate, and a client-supplied
20 Mbps quality limit still applies on the LAN. If that limit requires video
conversion, a Profile 5 source can still fail even when its direct-play
decision says OK.

For clients that need a lower-bitrate version, retain the original and create
a separate SDR compatibility copy using a Dolby-Vision-aware tone mapper.
The existing Jellyfin FFmpeg supports
`tonemap_cuda=tonemap=bt2390:format=yuv420p:apply_dovi=1`; follow it with
`scale_cuda=1920:1080:format=yuv420p` for a 1080p H.264 MP4 fallback. Tag the
output as BT.709, retain supported audio and subtitles, and constrain bitrate
to fit the client's actual limit. Do not label this copy as Dolby Vision.

When converting subtitles to MP4 `mov_text`, long gaps between forced cues can
overflow the muxer's microsecond timestamps. Rescale both timestamps and
durations, not just the declared timebase:

```text
-bsf:s 'setts=pts=PTS*TB/TB_OUT:dts=DTS*TB/TB_OUT:duration=DURATION*TB/TB_OUT:time_base=1/1000'
```

The bundled FFmpeg ignores `-enc_time_base` for subtitles. Compare extracted
forced cues with the original, including their timing, before publishing.

Write conversions outside the library, verify their duration, color metadata,
audio and seekability, and publish only completed files. Rescan just the movie
folder. Keep the original and compatible copies grouped under the same Plex
movie so watch history is retained and Plex can automatically choose a playable
version.

For Radarr-managed movies, put alternate copies under
`<movie folder>/Plex Versions/<version label>/` and retain the movie name in
each filename. Radarr excludes this directory from imports; sibling movie
files can instead be imported and change its tracked original. Verify both
Plex's version registration and Radarr's original-file association after a
targeted rescan. The [Tdarr compatibility flow](TDARR-DV5.md) uses this layout.

Validate the **general** playback decision, not just `directPlayDecisionCode`,
using the client's profile, subtitle selection and quality limit. Confirm both
automatic version selection and seeking around the resume point; an
unrestricted-quality test alone does not cover a capped Apple TV.

## Custom episode orders

Kim Possible's files are deliberately numbered in a custom chronology that no
upstream order offers, and TVDB's later DVD-order rewrite made Plex (with
`tvdbDvd` ordering) and Jellyfin put the wrong titles on correctly ordered
files. `scripts/pin-episode-metadata.py` pins and locks titles, summaries, air
dates and thumbnails from an order file in `scripts/episode-orders/`; see
[Kim Possible](KIM-POSSIBLE.md) for the order, the reorder tool, and when to
re-run them.
