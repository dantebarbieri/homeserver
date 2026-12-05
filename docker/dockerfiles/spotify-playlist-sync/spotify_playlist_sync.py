"""Mirrors Spotify playlists into Plex playlists; plex-navidrome-sync then copies them to Navidrome.

SPOTIFY_PLAYLISTS lists "source=Plex name" pairs separated by ";". A source is a Spotify playlist
name, ID or link; names are looked up among the signed-in user's playlists (collaborative ones
included). Every INTERVAL seconds:
  - Spotify is read with the login of Lidarr's Spotify import list (Lidarr stays the only place to
    sign in). Spotify only returns the tracks of playlists the user owns or collaborates on.
  - Each song is found in the Plex library: a remembered match, then title, artist and duration,
    then ISRC (or, if MusicBrainz lacks it, title and artist) -> MusicBrainz recording -> the Lidarr
    album holding that recording's file.
  - The Plex playlist is set to the found songs in Spotify's order. It belongs to this mirror:
    edits made in Plex or Navidrome are overwritten, and songs removed in Spotify are removed.
  - With ADD_ALBUMS=1, a missing song's album is added to Lidarr (or monitored) and searched for;
    Lidarr downloads whole albums. The song joins the playlist once Plex has scanned it.
  - The Spotify playlists are also added to Lidarr's Spotify import list.
Songs that can't be added, or are still missing after PENDING_ALERT_HOURS, are alerted once via
ntfy. DRY=1 only logs; ONCE=1 runs once. A failed run is only alerted after FAIL_ALERT_CYCLES runs
in a row fail.
"""
import json, os, re, signal, sys, time, traceback, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
import xml.etree.ElementTree as ET

PLAYLISTS = os.environ.get("SPOTIFY_PLAYLISTS", "")
PLEX_URL = os.environ.get("PLEX_URL", "http://plex:32400")
PLEX_PREFS = os.environ.get("PLEX_PREFS", "/plex/Preferences.xml")
LIDARR_URL = os.environ.get("LIDARR_URL", "http://lidarr:8686").rstrip("/") + "/api/v1"
LIDARR_CONFIG = os.environ.get("LIDARR_CONFIG", "/lidarr/config.xml")
LIDARR_LIST = os.environ.get("LIDARR_IMPORT_LIST", "")     # ID; default: the first Spotify playlist list
RENEW_URL = os.environ.get("SPOTIFY_RENEW_URL", "https://spotify.lidarr.audio/renew")
NTFY_URL, NTFY_TOPIC = os.environ.get("NTFY_URL", ""), os.environ.get("NTFY_TOPIC", "")
STATE = os.environ.get("STATE_DIR", "/state")
INTERVAL = int(os.environ.get("INTERVAL", "1800"))
ADD_ALBUMS = os.environ.get("ADD_ALBUMS", "1") == "1"
PENDING_ALERT_HOURS = float(os.environ.get("PENDING_ALERT_HOURS", "48"))
DRY = os.environ.get("DRY") == "1"
ONCE = os.environ.get("ONCE") == "1"
FAIL_ALERT_CYCLES = int(os.environ.get("FAIL_ALERT_CYCLES", "2"))
CLIENT = "spotify-playlist-sync"
UA = f"homeserver-{CLIENT}/1.0 ( https://github.com/dantebarbieri/homeserver )"
DAY = 86400
DURATION_SLACK_MS = 5000
TYPE_ORDER = {"Album": 0, "EP": 1, "Single": 2}
PLEX_BATCH = 200


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), " ".join(str(x) for x in a), flush=True)


class HTTPError(RuntimeError):
    def __init__(self, code, host):
        super().__init__(f"HTTP {code} from {host}")
        self.code = code


class SpotifyAuthError(RuntimeError):
    pass


def http(method, url, params=None, headers=None, body=None, timeout=60, tries=3):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
    host = urllib.parse.urlsplit(url).hostname
    data = None if body is None else json.dumps(body).encode()
    hdrs = {"Accept": "application/json", "User-Agent": UA, **(headers or {})}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, hdrs, method=method),
                                        timeout=timeout) as r:
                raw = r.read()
            return json.loads(raw) if raw.strip() else None
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise HTTPError(e.code, host) from None
            wait = e.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 60) if wait.isdigit() else 2 ** (attempt + 1))
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == tries - 1:
                raise RuntimeError(f"request to {host} failed: {e}") from None
            time.sleep(2 ** (attempt + 1))


def load_state():
    try:
        with open(os.path.join(STATE, "state.json")) as f:
            state = json.load(f)
    except FileNotFoundError:
        state = {}
    for key in ("found", "playlists", "isrc", "wanted"):
        state.setdefault(key, {})
    return state


def save_state(name, value):
    if DRY:
        return
    tmp = os.path.join(STATE, name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(value, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(STATE, name))


# --- matching (pure) ----------------------------------------------------------------------------

def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold().replace("&", " and ")
    return " ".join(re.sub(r"[\W_]+", " ", s).split())


def base(s):
    """A title without its version, featured artists or film credit: "Song (feat. X) - Remastered"
    and "Song - From \"Film\"" are both "song"."""
    stripped = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", " ", s or "")
    stripped = re.split(r"\s+[-\u2013\u2014]\s+", stripped)[0]
    return norm(stripped) or norm(s)


def index_library(library):
    idx = {}
    for path, t in library.items():
        idx.setdefault(base(t["title"]), []).append(path)
    return idx


def match_plex(track, library, idx):
    """The Plex path of a Spotify song by title, artist and duration (within 5 s); None if unsure."""
    want_artists = [norm(a) for a in track["artists"] if norm(a)]
    best, best_score = None, 0
    for path in idx.get(base(track["name"]), []):
        t = library[path]
        gap = abs(t["duration"] - track["duration"])
        if t["duration"] and gap > DURATION_SLACK_MS:
            continue
        have = norm(t["artist"])
        artist = any(a in have or (have and have in a) for a in want_artists)
        album = base(t["album"]) == base(track["album"])
        # A transliterated artist name can still match on album and a near-identical length.
        if not artist and not (album and t["duration"] and gap <= 2000):
            continue
        score = 4 * artist + 2 * album + (norm(t["title"]) == norm(track["name"]))
        if score > best_score:
            best, best_score = path, score
    return best


def release_groups(recordings, spotify_album):
    """MusicBrainz release groups holding the recordings, best first: official, not a compilation,
    named like the Spotify album, then albums before EPs before singles."""
    groups = {}
    for rec in recordings:
        for g in rec["groups"]:
            seen = groups.setdefault(g["id"], dict(g))
            seen["official"] = seen["official"] or g["official"]
    want = base(spotify_album)
    return sorted(groups.values(), key=lambda g: (
        not g["official"], "Compilation" in g["secondary"], base(g["title"]) != want,
        TYPE_ORDER.get(g["primary"], 3)))


def parse_pairs(spec):
    pairs = []
    for part in spec.split(";"):
        if part.strip():
            source, sep, target = part.partition("=")
            if not sep or not source.strip() or not target.strip():
                raise ValueError(f"SPOTIFY_PLAYLISTS entry {part.strip()!r} is not 'Spotify playlist=Plex name'")
            pairs.append((source.strip(), target.strip()))
    return pairs


def iso_ts(v):
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0.0


# --- clients ------------------------------------------------------------------------------------

def fields(resource):
    return {f["name"]: f.get("value") for f in resource.get("fields", [])}


class Lidarr:
    def __init__(self):
        key = ET.parse(LIDARR_CONFIG).findtext("ApiKey")
        if not key:
            raise RuntimeError(f"no ApiKey in {LIDARR_CONFIG}")
        self.headers = {"X-Api-Key": key}
        self._version = None

    def req(self, method, path, params=None, body=None):
        return http(method, LIDARR_URL + path, params, self.headers, body)

    def version(self):
        if self._version is None:
            self._version = self.req("GET", "/system/status")["version"]
        return self._version

    def import_list(self):
        for il in self.req("GET", "/importlist"):
            if (str(il["id"]) == LIDARR_LIST) if LIDARR_LIST else il["implementation"] == "SpotifyPlaylist":
                return il
        raise RuntimeError("Lidarr has no Spotify Playlists import list; add one and sign in to Spotify there")

    def save_import_list(self, il):
        self.req("PUT", f"/importlist/{il['id']}", {"forceSave": "true"}, il)

    def albums(self, rgid):
        return self.req("GET", "/album", {"foreignAlbumId": rgid}) or []

    def tracks(self, album_id):
        return self.req("GET", "/track", {"albumId": album_id}) or []

    def track_file(self, file_id):
        return self.req("GET", f"/trackfile/{file_id}")

    def lookup(self, rgid):
        return self.req("GET", "/album/lookup", {"term": f"lidarr:{rgid}"}) or []

    def artist(self, artist_id):
        return self.req("GET", f"/artist/{artist_id}")

    def add_album(self, album):
        # Lidarr marks albums added this way as manual and never prunes them on refresh, even when the
        # artist's metadata profile excludes their type (e.g. a soundtrack or single).
        return self.req("POST", "/album", body=album)

    def monitor(self, album_id):
        self.req("PUT", "/album/monitor", body={"albumIds": [album_id], "monitored": True})

    def search(self, album_id):
        self.req("POST", "/command", body={"name": "AlbumSearch", "albumIds": [album_id]})


class Spotify:
    API = "https://api.spotify.com/v1"
    ID = re.compile(r"([A-Za-z0-9]{22})(?:\?.*)?$")

    def __init__(self, lidarr):
        self.lidarr = lidarr
        self.token, self.expires = None, 0.0

    def _token(self, renew=False):
        if self.token and not renew and self.expires - time.time() > 300:
            return self.token
        il = self.lidarr.import_list()
        f = fields(il)
        if not renew and f.get("accessToken") and iso_ts(f.get("expires")) - time.time() > 300:
            self.token, self.expires = f["accessToken"], iso_ts(f["expires"])
            return self.token
        if not f.get("refreshToken"):
            raise SpotifyAuthError("Lidarr's Spotify import list isn't signed in")
        try:
            # The proxy only answers Lidarr's user agent.
            r = http("GET", RENEW_URL, {"refresh_token": f["refreshToken"]},
                     {"User-Agent": f"Lidarr/{self.lidarr.version()}"})
        except (HTTPError, RuntimeError) as e:
            raise SpotifyAuthError(f"Lidarr's Spotify login could not be renewed ({e})") from None
        if not r or not r.get("access_token"):
            raise SpotifyAuthError("Lidarr's Spotify login could not be renewed (no token returned)")
        expires = time.time() + int(r.get("expires_in", 3600))
        if r.get("refresh_token") and r["refresh_token"] != f["refreshToken"] and not DRY:
            # Spotify rotated the refresh token, which invalidates Lidarr's copy: save it there.
            values = {"refreshToken": r["refresh_token"], "accessToken": r["access_token"],
                      "expires": datetime.fromtimestamp(expires, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            for x in il["fields"]:
                x["value"] = values.get(x["name"], x.get("value"))
            self.lidarr.save_import_list(il)
        self.token, self.expires = r["access_token"], expires
        return self.token

    def get(self, url, params=None):
        if not url.startswith("http"):
            url = self.API + url
        for renew in (False, True):
            try:
                return http("GET", url, params, {"Authorization": f"Bearer {self._token(renew)}"})
            except HTTPError as e:
                if e.code != 401:
                    raise
        raise SpotifyAuthError("Spotify rejected Lidarr's login")

    def paged(self, path, params):
        page = self.get(path, params)
        while page:
            yield from page.get("items") or []
            page = self.get(page["next"]) if page.get("next") else None

    def resolve(self, source):
        m = self.ID.search(source)
        if m and (len(source) == 22 or "spotify" in source):
            return m.group(1)
        hits = [p["id"] for p in self.paged("/me/playlists", {"limit": 50})
                if p and norm(p.get("name")) == norm(source)]
        if len(hits) != 1:
            raise RuntimeError(f"{len(hits)} of the Spotify user's playlists are named {source!r}; "
                               "use its link or ID in SPOTIFY_PLAYLISTS")
        return hits[0]

    def tracks(self, pid):
        out = []
        for x in self.paged(f"/playlists/{pid}/items", {"limit": 50, "additional_types": "track"}):
            t = x.get("item") or x.get("track")     # "item" since Spotify's 2026 API changes
            if not t or t.get("type", "track") != "track" or t.get("is_local") or not t.get("id"):
                continue
            out.append({"id": t["id"], "name": t.get("name", ""),
                        "artists": [a.get("name", "") for a in t.get("artists") or []],
                        "album": (t.get("album") or {}).get("name", ""),
                        "duration": int(t.get("duration_ms") or 0),
                        "isrc": ((t.get("external_ids") or {}).get("isrc") or "").upper()})
        return out


class MusicBrainz:
    URL = "https://musicbrainz.org/ws/2/recording"

    def __init__(self):
        self.last = 0.0

    def query(self, q):
        for attempt in range(4):
            time.sleep(max(0.0, 1.1 - (time.monotonic() - self.last)))     # MusicBrainz allows 1 request/s
            self.last = time.monotonic()
            try:
                return http("GET", self.URL, {"query": q, "fmt": "json", "limit": 25}).get("recordings", [])
            except HTTPError as e:
                # 503 is MusicBrainz's rate-limit answer; it asks clients to back off and retry.
                if e.code != 503 or attempt == 3:
                    raise
                time.sleep(5 * 2 ** attempt)

    def recordings(self, isrc):
        return [self.shape(r) for r in self.query(f"isrc:{isrc}")
                if isrc in [i.upper() for i in r.get("isrcs") or []]]

    def by_name(self, t):
        """Recordings MusicBrainz lists without the song's ISRC: credited to one of its artists, no more
        than 5 s off in length, and the same title; failing that, the same base title at a known length."""
        def phrase(s):
            return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        artists = [norm(a) for a in t["artists"] if norm(a)]
        if not artists or not base(t["name"]):
            return []
        exact, loose = [], []
        for r in self.query(f"recording:{phrase(base(t['name']))} AND artist:{phrase(t['artists'][0])}"):
            credits = [norm(c.get("name") or (c.get("artist") or {}).get("name"))
                       for c in r.get("artist-credit") or [] if isinstance(c, dict)]
            gap = abs((r.get("length") or 0) - t["duration"]) if r.get("length") and t["duration"] else None
            if not any(c in artists for c in credits) or (gap is not None and gap > DURATION_SLACK_MS):
                continue
            if norm(r.get("title")) == norm(t["name"]):
                exact.append(self.shape(r))
            elif base(r.get("title")) == base(t["name"]) and gap is not None:
                loose.append(self.shape(r))
        return exact or loose

    @staticmethod
    def shape(rec):
        groups = []
        for rel in rec.get("releases", []):
            g = rel.get("release-group") or {}
            if g.get("id"):
                groups.append({"id": g["id"], "title": g.get("title", ""), "primary": g.get("primary-type", ""),
                               "secondary": g.get("secondary-types", []),
                               "official": rel.get("status") == "Official"})
        return {"id": rec["id"], "groups": groups}


class Plex:
    IDENT = "com.plexapp.plugins.library"

    def __init__(self):
        with open(PLEX_PREFS) as f:
            m = re.search(r'PlexOnlineToken="([^"]+)"', f.read())
        if not m:
            raise RuntimeError(f"PlexOnlineToken not found in {PLEX_PREFS}")
        self.headers = {"X-Plex-Token": m.group(1), "X-Plex-Client-Identifier": CLIENT, "X-Plex-Product": CLIENT}
        self.machine = None

    def req(self, method, path, params=None):
        return http(method, PLEX_URL + path, params, self.headers, timeout=300)

    def paged(self, path, params=None, page=1000):
        start = 0
        while True:
            mc = self.req("GET", path, {**(params or {}), "X-Plex-Container-Start": start,
                                        "X-Plex-Container-Size": page})["MediaContainer"]
            items = mc.get("Metadata", [])
            yield from items
            start += len(items)
            if len(items) < page or start >= mc.get("totalSize", sys.maxsize):
                return

    def tracks(self):
        out = {}
        for sec in self.req("GET", "/library/sections")["MediaContainer"].get("Directory", []):
            if sec.get("type") != "artist":
                continue
            for t in self.paged(f"/library/sections/{sec['key']}/all", {"type": 10}):
                try:
                    path = unicodedata.normalize("NFC", t["Media"][0]["Part"][0]["file"])
                except (KeyError, IndexError):
                    continue
                out[path] = {"key": str(t["ratingKey"]), "title": t.get("title", ""),
                             "artist": f"{t.get('originalTitle', '')} {t.get('grandparentTitle', '')}",
                             "album": t.get("parentTitle", ""), "duration": int(t.get("duration") or 0)}
        return out

    def playlists(self):
        mc = self.req("GET", "/playlists", {"playlistType": "audio"})["MediaContainer"]
        return {str(p["ratingKey"]): p["title"] for p in mc.get("Metadata", []) if not p.get("smart")}

    def items(self, pid):
        return [str(t["ratingKey"]) for t in self.paged(f"/playlists/{pid}/items")]

    def _uri(self, keys):
        if self.machine is None:
            self.machine = self.req("GET", "/")["MediaContainer"]["machineIdentifier"]
        return f"server://{self.machine}/{self.IDENT}/library/metadata/{','.join(keys)}"

    def _append(self, pid, keys):
        for i in range(0, len(keys), PLEX_BATCH):
            self.req("PUT", f"/playlists/{pid}/items", {"uri": self._uri(keys[i:i + PLEX_BATCH])})

    def set_playlist(self, pid, keys):
        self.req("DELETE", f"/playlists/{pid}/items")
        self._append(pid, keys)

    def create_playlist(self, name, keys):
        mc = self.req("POST", "/playlists", {"type": "audio", "title": name, "smart": 0,
                                             "uri": self._uri(keys[:PLEX_BATCH])})["MediaContainer"]
        pid = str(mc["Metadata"][0]["ratingKey"])
        self._append(pid, keys[PLEX_BATCH:])
        return pid


# --- run ----------------------------------------------------------------------------------------

def label(t):
    return f"{', '.join(t['artists'])} – {t['name']}"


class Resolver:
    def __init__(self, state, library, lidarr, mb):
        self.state, self.library, self.lidarr, self.mb = state, library, lidarr, mb
        self.idx = index_library(library)

    def recordings(self, t):
        """The song's MusicBrainz recordings: by ISRC, else by title and artist."""
        recs = self.cached(t["isrc"], lambda: self.mb.recordings(t["isrc"])) if t["isrc"] else []
        if not recs:
            key = f"name:{norm(t['artists'][0]) if t['artists'] else ''}|{norm(t['name'])}|{t['duration'] // 1000}"
            recs = self.cached(key, lambda: self.mb.by_name(t))
        return recs

    def cached(self, key, lookup):
        cached = self.state["isrc"].get(key)
        # Known recordings rarely change; an unknown song is retried daily in case it gets added.
        if cached and 0 <= time.time() - cached["at"] < (30 * DAY if cached["recordings"] else DAY):
            return cached["recordings"]
        recs = lookup()
        self.state["isrc"][key] = {"at": time.time(), "recordings": recs}
        return recs

    def in_lidarr(self, t):
        """[(album, its tracks of this recording)] for the song's albums already in Lidarr."""
        recs = self.recordings(t)
        rec_ids = {r["id"] for r in recs}
        hits = []
        for g in release_groups(recs, t["album"]):
            for album in self.lidarr.albums(g["id"]):
                hits.append((album, [x for x in self.lidarr.tracks(album["id"])
                                     if x.get("foreignRecordingId") in rec_ids]))
        return hits

    def find(self, t):
        """(the song's Plex path or None, what Lidarr has of it)."""
        cached = self.state["found"].get(t["id"])
        if cached in self.library:
            return cached, []
        path, hits = match_plex(t, self.library, self.idx), []
        if not path:
            hits = self.in_lidarr(t)
            files = [x["trackFileId"] for _, tracks in hits for x in tracks if x.get("trackFileId")]
            for file_id in files:
                p = unicodedata.normalize("NFC", self.lidarr.track_file(file_id)["path"])
                if p in self.library:
                    path = p
                    break
        if path:
            self.state["found"][t["id"]] = path
        return path, hits

    def fetch(self, t, hits):
        """Gets the song's album into Lidarr and searched for. Returns (status, detail)."""
        recs = self.recordings(t)
        if not recs:
            return "unresolved", ("not in MusicBrainz (" + (f"no ISRC {t['isrc']}, " if t["isrc"] else "")
                                  + "no title/artist match), so Lidarr can't download it")
        dry = "DRY " if DRY else ""
        holding = [album for album, tracks in hits if tracks]
        for album, tracks in hits:
            if any(x.get("trackFileId") for x in tracks):
                return "waiting", f"downloaded with '{album['title']}'; waiting for Plex to scan it"
        if holding:
            album = next((a for a in holding if not a.get("monitored")), holding[0])
            log(f"{dry}{'searching' if album.get('monitored') else 'monitoring and searching'} "
                f"Lidarr album '{album['title']}' for {label(t)}")
            if not DRY:
                if not album.get("monitored"):
                    self.lidarr.monitor(album["id"])
                self.lidarr.search(album["id"])
            return "pending", f"searching for '{album['title']}' in Lidarr"
        if hits:
            names = ", ".join(f"'{a['title']}'" for a, _ in hits)
            return "unresolved", f"{names} is in Lidarr, but the release it picked lacks this song"
        reasons = []
        for g in release_groups(recs, t["album"]):
            found = self.lidarr.lookup(g["id"])
            if not found:
                reasons.append(f"Lidarr's metadata has no '{g['title']}'")
                continue
            album = found[0]
            if album.get("artistId"):
                album["artist"] = self.lidarr.artist(album["artistId"])
            else:
                il = self.lidarr.import_list()
                album["artist"] = {**(album.get("artist") or {}), "monitored": True, "monitorNewItems": "none",
                                   "qualityProfileId": il["qualityProfileId"],
                                   "metadataProfileId": il["metadataProfileId"],
                                   "rootFolderPath": il["rootFolderPath"], "tags": [],
                                   "addOptions": {"monitor": "none", "searchForMissingAlbums": False}}
            album.update(monitored=True, addOptions={"searchForNewAlbum": True})
            log(f"{dry}adding Lidarr album '{album['title']}' ({album.get('albumType')}) by "
                f"{album['artist'].get('artistName')} for {label(t)}")
            if not DRY:
                self.lidarr.add_album(album)
            return "pending", f"added '{album['title']}' to Lidarr"
        return "unresolved", "; ".join(reasons) or "MusicBrainz lists no release for it"


def write_playlist(state, plex, name, keys):
    existing = plex.playlists()
    pid = state["playlists"].get(name)
    if pid not in existing:
        pid = next((k for k, title in existing.items() if title == name), None)
    dry = "DRY " if DRY else ""
    if pid is None:
        if not keys:
            log(f"playlist '{name}': none of its songs are in Plex yet")
            return
        log(f"{dry}playlist '{name}': creating with {len(keys)} tracks")
        if not DRY:
            state["playlists"][name] = plex.create_playlist(name, keys)
        return
    state["playlists"][name] = pid
    current = plex.items(pid)
    if current == keys:
        return
    if not keys and len(current) >= 5:
        raise RuntimeError(f"refusing to empty Plex playlist '{name}' ({len(current)} tracks): "
                           "none of the Spotify playlist's songs were found")
    log(f"{dry}playlist '{name}': {len(current)} -> {len(keys)} tracks")
    if not DRY:
        plex.set_playlist(pid, keys)


def ensure_import_list(lidarr, ids):
    il = lidarr.import_list()
    for f in il["fields"]:
        if f["name"] == "playlistIds":
            new = [i for i in ids if i not in (f.get("value") or [])]
            if new:
                log(f"{'DRY ' if DRY else ''}adding {', '.join(new)} to Lidarr import list '{il['name']}'")
                if not DRY:
                    f["value"] = list(f.get("value") or []) + new
                    lidarr.save_import_list(il)


def alert(state, now):
    """Alerts each song once: when it can't be added, or is still missing after PENDING_ALERT_HOURS."""
    due = [w for w in state["wanted"].values() if not w.get("alerted") and (
        w["status"] == "unresolved" or now - w["since"] > PENDING_ALERT_HOURS * 3600)]
    if not due:
        return
    lines = [f"{w['playlist']}: {w['name']} ({w['detail']})" for w in due[:15]]
    if len(due) > 15:
        lines.append(f"…and {len(due) - 15} more; see docker logs {CLIENT}")
    log("needs attention:\n  " + "\n  ".join(lines))
    if not DRY and ntfy(f"{len(due)} Spotify playlist songs aren't in the library", "\n".join(lines)):
        for w in due:
            w["alerted"] = True


def run(plex=None, lidarr=None, spotify=None, mb=None):
    state = load_state()
    save_state("state.json", state)     # fail early if state can't be saved
    lidarr = lidarr or Lidarr()
    spotify = spotify or Spotify(lidarr)
    plex, mb = plex or Plex(), mb or MusicBrainz()
    library = plex.tracks()
    resolver = Resolver(state, library, lidarr, mb)
    now, ids, wanted = time.time(), [], {}
    try:
        for source, name in parse_pairs(PLAYLISTS):
            pid = spotify.resolve(source)
            ids.append(pid)
            tracks = spotify.tracks(pid)
            keys, missing = [], []
            for t in tracks:
                path, hits = resolver.find(t)
                if not path:
                    missing.append((t, hits))
                elif library[path]["key"] not in keys:
                    keys.append(library[path]["key"])
            log(f"'{source}' -> '{name}': {len(tracks)} songs, {len(tracks) - len(missing)} in Plex, "
                f"{len(missing)} missing")
            write_playlist(state, plex, name, keys)
            for t, hits in missing:
                w = wanted.get(t["id"]) or state["wanted"].get(t["id"]) or {"since": now, "next": 0}
                w.update(name=label(t), playlist=name)
                if not ADD_ALBUMS:
                    w.update(status="unresolved", detail="not in Plex, and ADD_ALBUMS is off")
                elif now >= w["next"]:
                    status, detail = resolver.fetch(t, hits)
                    if status == "unresolved" and w.get("status") != "unresolved":
                        w["alerted"] = False
                    w.update(status=status, detail=detail, next=now + DAY)
                wanted[t["id"]] = w
        state["wanted"] = wanted
        ensure_import_list(lidarr, ids)
        alert(state, now)
    finally:
        save_state("state.json", state)


def healthcheck():
    if not PLAYLISTS:
        print("not configured: SPOTIFY_PLAYLISTS is empty")
        return 0
    try:
        with open(os.path.join(STATE, "last_ok.json")) as f:
            age = time.time() - json.load(f)["at"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print("unhealthy: no valid successful run:", e)
        return 1
    return 0 if 0 <= age < 2 * INTERVAL + 900 else 1


def ntfy(title, body):
    if not (NTFY_URL and NTFY_TOPIC):
        return False
    try:
        from ntfy_auth import start_outbox
        start_outbox(STATE, NTFY_URL, NTFY_TOPIC).submit(title, body, "default", "musical_note")
        return True
    except (OSError, ValueError) as e:
        log("WARNING: ntfy unavailable:", type(e).__name__)
        return False


def main():
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    if not PLAYLISTS:
        log("SPOTIFY_PLAYLISTS is empty; nothing to mirror (see docs/MUSIC.md)")
        signal.pause() if hasattr(signal, "pause") else time.sleep(sys.maxsize)
    parse_pairs(PLAYLISTS)
    os.makedirs(STATE, exist_ok=True)
    failures = 0
    while True:
        try:
            run()
            failures = 0
            save_state("last_ok.json", {"at": time.time()})
        except Exception as e:
            failures += 1
            auth = isinstance(e, SpotifyAuthError)
            log("ERROR:", e if auth else traceback.format_exc())
            msg = f"{type(e).__name__}: {e}"[:300]
            try:
                with open(os.path.join(STATE, "last_error.json")) as f:
                    last = json.load(f)
            except (OSError, ValueError):
                last = {}
            if failures >= FAIL_ALERT_CYCLES and not DRY and (
                    last.get("msg") != msg or time.time() - last.get("at", 0) > DAY):
                body = (f"{e}. Sign in again in Lidarr: Settings > Import Lists > Spotify Playlists > "
                        "Authenticate with Spotify. The Plex playlists are left as they are."
                        if auth else f"{failures} runs in a row failed ({type(e).__name__}); "
                                     f"see docker logs {CLIENT}.")
                if ntfy("Spotify playlist mirror failed", body):
                    save_state("last_error.json", {"msg": msg, "at": time.time()})
        if ONCE:
            return
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
