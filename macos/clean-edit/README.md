# Studio clean-edit API

Makes family-friendly edits of Wedding Reception songs for the server's
[Spotify playlist mirror](../../docker/docs/MUSIC.md#spotify-playlist-mirror-spotify-playlist-sync).
It mutes only the listed words. Everything else in the song stays as it is.

How a song is edited:

1. HTDemucs (pinned `adefossez/HTDemucs` weights) splits the song into vocals
   and instrumental.
2. Whisper large-v3 (the same pinned MLX snapshot the Whisper API uses) finds
   word timestamps in the vocals.
3. Each listed word, plus 0.12 s on either side, is replaced with the
   instrumental, using 30 ms fades. The beat keeps going and only the voice
   drops out.

The output is a FLAC. It keeps the song's descriptive tags but drops its
MusicBrainz IDs, so Plex files it as a separate "Clean Edits" album instead of
merging it with the original.

## Pieces

| Piece | Where |
|---|---|
| API (`clean_edit.py`), worker (`clean_worker.py`), locked env | `/var/lib/studio-worker/clean-edit/` (owner `_studio`) |
| LaunchDaemon `com.danteb.studio-clean-edit` | `/Library/LaunchDaemons/`, listens on `127.0.0.1:9100` only |
| Logs | `/var/lib/studio-worker/logs/clean-edit*.log` |
| Forwarding account `_musicedit` | `/etc/ssh/clean-edit-forwarding-keys`, `/etc/ssh/sshd_config.d/004-clean-edit-forwarding.conf` |
| Server tunnel `studio-clean-edit` | `docker/compose.ai.yml`, key in `${DATA}/studio-clean-edit-tunnel/` |

The API handles one job at a time and gives each job up to 20 minutes. It runs
offline (`HF_HUB_OFFLINE=1`): the installer fetches and checks the weights
first. Only the mirror shares the `clean-edit` Docker network with the tunnel.

## API

`POST /clean` takes the raw audio as the request body (at most 512 MiB). Options
go in the `X-Clean-Options` header as JSON:

```json
{"words": ["fuck*", "shit"], "album": "Clean Edits", "album_artist": "Various Artists",
 "title_suffix": " (Clean Edit)", "track": 3}
```

`words` is required. A trailing `*` matches any word that starts with the
given text.

Responses:

- `200` returns the FLAC. `204` means nothing needed muting. Both carry an
  `X-Clean-Report` header: `{"words": n, "device": ..., "muted": [...], "seconds": ...}`.
- `503` means another job is running. The mirror retries on its next run.

`GET /status` is the health check.

## Setup

On the Studio, from a trusted checkout:

```sh
git -C ~/src/homeserver pull
sudo bash ~/src/homeserver/macos/install/install-clean-edit.sh
```

On the server, create the tunnel key and reuse the Studio host key that the
Ollama tunnel already pins:

```sh
sudo install -d -o danteb -m 700 /srv/docker/data/studio-clean-edit-tunnel
umask 077
ssh-keygen -t ed25519 -N '' -C clean-edit@homeserver -f /srv/docker/data/studio-clean-edit-tunnel/id_ed25519
cp /srv/docker/data/studio-ollama-tunnel/known_hosts /srv/docker/data/studio-clean-edit-tunnel/
```

Copy only `id_ed25519.pub` to the Studio. Then, on the Studio:

```sh
sudo /bin/bash ~/src/homeserver/macos/ai/provision-ai-forwarding.sh clean-edit /path/to/id_ed25519.pub
```

Start `studio-clean-edit` and the mirror on the server, then run a dry run as
described in [MUSIC.md](../../docker/docs/MUSIC.md#spotify-playlist-mirror-spotify-playlist-sync).

To update, pull and rerun the installer. Rerunning replaces the code and
restarts the daemon.

## Removal

1. Unset `CLEAN_PLAYLISTS` on the mirror, then stop and remove `studio-clean-edit`.
2. Delete `${DATA}/studio-clean-edit-tunnel`.
3. On the Studio:
   - Run `sudo launchctl bootout system/com.danteb.studio-clean-edit`.
   - Delete its plist, `/var/lib/studio-worker/clean-edit` and its logs.
   - Delete the two `_musicedit` SSH files, remove `_musicedit` from
     `com.apple.access_ssh`, then delete the account.
   - Validate sshd before you close your admin session.

The pinned HTDemucs weights in `_studio`'s Hugging Face cache can go as well.
Whisper's snapshot is shared with the Whisper API, so keep it.

The edits already made stay in the music library under `Clean Edits/`.

## Tests

```sh
uv run --no-project --with numpy python -m unittest test_clean_worker
```
