"""Mirrors Spotify playlists into Plex playlists; plex-navidrome-sync then copies them to Navidrome.

SPOTIFY_PLAYLISTS lists "source=Plex name" pairs separated by ";". A source is a Spotify playlist
name, ID or link; names are looked up among the signed-in user's playlists (collaborative ones
included). Every INTERVAL seconds:
  - Spotify is read with the mirror's own Spotify app (SPOTIFY_CLIENT_ID): a PKCE refresh token
    from spotify_login.py, kept and rotated in STATE/spotify-token.json. Without SPOTIFY_CLIENT_ID,
    the login of Lidarr's Spotify import list is used through Lidarr's token relay instead.
    Spotify only returns the tracks of playlists the user owns or collaborates on.
  - Each song is found in the Plex library: a remembered match, then title, artist and duration,
    then ISRC (or, if MusicBrainz lacks it, title and artist) -> MusicBrainz recording -> the Lidarr
    album holding that recording's file.
  - The Plex playlist is set to the found songs in Spotify's order. It belongs to this mirror:
    edits made in Plex or Navidrome are overwritten, and songs removed in Spotify are removed.
  - With ADD_ALBUMS=1, a missing song's album is added to Lidarr (or monitored) and searched for;
    Lidarr downloads whole albums. The song joins the playlist once Plex has scanned it.
    New artists get LIDARR_QUALITY_PROFILE, LIDARR_METADATA_PROFILE and LIDARR_ROOT_FOLDER.
  - Without SPOTIFY_CLIENT_ID, the Spotify playlists are also added to Lidarr's Spotify import list.
Songs that can't be added, or are still missing after PENDING_ALERT_HOURS, are alerted once via
ntfy. DRY=1 only logs; ONCE=1 runs once. A failed run is only alerted after FAIL_ALERT_CYCLES runs
in a row fail.

Optional extras:
  - PLEX_EXTRAS ("mirrored playlist=Plex playlist" pairs) appends a hand-curated Plex playlist's
    songs after the Spotify ones.
  - CLEAN_PLAYLISTS (";"-separated mirrored playlist names) swaps explicit songs for clean
    versions: a clean or radio edit already in the library, else a copy with CLEAN_WORDS muted by
    the Studio's clean-edit API (CLEAN_EDIT_URL), saved under CLEAN_FOLDER in the music library.
  - CANDIDATES_PLAYLIST fills a Plex playlist with every library love song (the Studio's Ollama at
    OLLAMA_URL classifies each one once) that isn't in CANDIDATES_EXCLUDE playlists. Songs removed
    from it in Plex stay out.
"""
import hashlib, json, os, re, signal, sys, time, traceback, unicodedata
import urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from http.client import HTTPException as BadResponse
import xml.etree.ElementTree as ET

PLAYLISTS = os.environ.get("SPOTIFY_PLAYLISTS", "")
PLEX_URL = os.environ.get("PLEX_URL", "http://plex:32400")
PLEX_PREFS = os.environ.get("PLEX_PREFS", "/plex/Preferences.xml")
LIDARR_URL = os.environ.get("LIDARR_URL", "http://lidarr:8686").rstrip("/") + "/api/v1"
LIDARR_CONFIG = os.environ.get("LIDARR_CONFIG", "/lidarr/config.xml")
LIDARR_LIST = os.environ.get("LIDARR_IMPORT_LIST", "")     # ID; default: the first Spotify playlist list
RENEW_URL = os.environ.get("SPOTIFY_RENEW_URL", "https://spotify.lidarr.audio/renew")
# The mirror's own Spotify app (PKCE, no secret); its login lives in STATE/TOKEN_FILE (spotify_login.py).
# Unset: the Lidarr import list's login is used through Lidarr's token proxy instead.
SPOTIFY_CLIENT_ID = os.environ.get("SPOTIFY_CLIENT_ID", "").strip()
TOKEN_URL = "https://accounts.spotify.com/api/token"
TOKEN_FILE = "spotify-token.json"
# Settings for artists the mirror adds to Lidarr: profile names, and a root folder path (default: the first).
QUALITY_PROFILE = os.environ.get("LIDARR_QUALITY_PROFILE", "Lossless Preferred")
METADATA_PROFILE = os.environ.get("LIDARR_METADATA_PROFILE", "Standard")
ROOT_FOLDER = os.environ.get("LIDARR_ROOT_FOLDER", "")
NTFY_URL, NTFY_TOPIC = os.environ.get("NTFY_URL", ""), os.environ.get("NTFY_TOPIC", "")
STATE = os.environ.get("STATE_DIR", "/state")
INTERVAL = int(os.environ.get("INTERVAL", "1800"))
ADD_ALBUMS = os.environ.get("ADD_ALBUMS", "1") == "1"
PENDING_ALERT_HOURS = float(os.environ.get("PENDING_ALERT_HOURS", "48"))
DRY = os.environ.get("DRY") == "1"
ONCE = os.environ.get("ONCE") == "1"
FAIL_ALERT_CYCLES = int(os.environ.get("FAIL_ALERT_CYCLES", "2"))
PLEX_EXTRAS = os.environ.get("PLEX_EXTRAS", "")
PLEX_MUSIC = os.environ.get("PLEX_MUSIC_ROOT", "/data/media/music").rstrip("/")
MUSIC_DIR = os.environ.get("MUSIC_DIR", "/music").rstrip("/")
CLEAN_PLAYLISTS = {n.strip() for n in os.environ.get("CLEAN_PLAYLISTS", "").split(";") if n.strip()}
CLEAN_EDIT_URL = os.environ.get("CLEAN_EDIT_URL", "").rstrip("/")
CLEAN_WORDS = os.environ.get("CLEAN_WORDS", (
    "fuck* motherfuck* shit* bullshit* bitch* nigga* nigger* cunt* cock cocks dick dicks pussy pussies "
    "asshole* tits titties whore* hoe hoes slut* goddamn*")).replace(",", " ").split()
CLEAN_FOLDER = os.environ.get("CLEAN_FOLDER", "Clean Edits")
CLEAN_ALBUM = os.environ.get("CLEAN_ALBUM", "Clean Edits")
CLEAN_BUDGET = int(os.environ.get("CLEAN_BUDGET", "1200"))      # seconds of clean-edit jobs per run
CLEAN_RETRY_HOURS = float(os.environ.get("CLEAN_RETRY_HOURS", "6"))
CANDIDATES_PLAYLIST = os.environ.get("CANDIDATES_PLAYLIST", "")
CANDIDATES_EXCLUDE = [n.strip() for n in os.environ.get("CANDIDATES_EXCLUDE", "").split(";") if n.strip()]
CANDIDATES_BUDGET = int(os.environ.get("CANDIDATES_BUDGET", "600"))  # seconds of classifying per run
OLLAMA_URL = os.environ.get("OLLAMA_URL", "").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b-q4_K_M")
# Rule-built Plex playlists (listed albums, included playlists, title patterns); "" disables.
LIBRARY_PLAYLISTS = os.environ.get("LIBRARY_PLAYLISTS", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                     "library_playlists.json"))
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


class SpotifyUnavailable(RuntimeError):
    """Lidarr's Spotify token service is down: nothing to sign in again, just wait."""


def http(method, url, params=None, headers=None, body=None, timeout=60, tries=3, form=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
    host = urllib.parse.urlsplit(url).hostname
    data = None if body is None else json.dumps(body).encode()
    hdrs = {"Accept": "application/json", "User-Agent": UA, **(headers or {})}
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    elif data is not None:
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
        except (OSError, BadResponse) as e:   # URLError, timeouts, and a tunnel dropping the connection
            if attempt == tries - 1:
                raise RuntimeError(f"request to {host} failed: {e!r}") from None
            time.sleep(2 ** (attempt + 1))


def load_state():
    try:
        with open(os.path.join(STATE, "state.json")) as f:
            state = json.load(f)
    except FileNotFoundError:
        state = {}
    for key in ("found", "playlists", "isrc", "wanted", "clean"):
        state.setdefault(key, {})
    state.setdefault("candidates", {})
    for key in ("written", "rejected"):
        state["candidates"].setdefault(key, {})
    return state


def save_state(name, value):
    if DRY:
        return
    tmp = os.path.join(STATE, name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(value, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(STATE, name))


def save_private(path, value):
    """Writes JSON only the owner can read, even with DRY: Spotify rotates refresh tokens, so an
    unsaved renewal would lose the login."""
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(value, f)
    os.replace(tmp, path)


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


def parse_pairs(spec, var="SPOTIFY_PLAYLISTS"):
    pairs = []
    for part in spec.split(";"):
        if part.strip():
            source, sep, target = part.partition("=")
            if not sep or not source.strip() or not target.strip():
                raise ValueError(f"{var} entry {part.strip()!r} is not 'source=Plex playlist'")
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
        self._version = self._defaults = None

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

    def artist_defaults(self):
        if self._defaults is None:
            def pick(path, want, key):
                for x in self.req("GET", path) or []:
                    if not want or x.get(key) == want:
                        return x
                raise RuntimeError(f"Lidarr has no {path[1:]} {want!r}")
            self._defaults = {"qualityProfileId": pick("/qualityprofile", QUALITY_PROFILE, "name")["id"],
                              "metadataProfileId": pick("/metadataprofile", METADATA_PROFILE, "name")["id"],
                              "rootFolderPath": pick("/rootfolder", ROOT_FOLDER, "path")["path"]}
        return self._defaults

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
        if SPOTIFY_CLIENT_ID:
            return self._own_token(renew)
        il = self.lidarr.import_list()
        f = fields(il)
        if not renew and f.get("accessToken") and iso_ts(f.get("expires")) - time.time() > 300:
            self.token, self.expires = f["accessToken"], iso_ts(f["expires"])
            return self.token
        if not f.get("refreshToken"):
            raise SpotifyAuthError("Lidarr's Spotify import list isn't signed in")
        try:
            # The proxy only answers Lidarr's user agent. Cloudflare caches its GET responses for
            # longer than the token lives, so a unique parameter is needed to get a live token.
            r = http("GET", RENEW_URL, {"refresh_token": f["refreshToken"], "_": time.time_ns()},
                     {"User-Agent": f"Lidarr/{self.lidarr.version()}"})
        except HTTPError as e:
            # The proxy answers 404 and 5xx while it is failing; only a refused token means signing in again.
            if e.code in (400, 401, 403):
                raise SpotifyAuthError(f"Lidarr's Spotify login could not be renewed ({e})") from None
            log(f"Spotify token renewal failed: {e}")
            raise SpotifyUnavailable("Lidarr's Spotify token service (spotify.lidarr.audio) is down") from None
        except RuntimeError as e:
            log(f"Spotify token renewal failed: {e}")
            raise SpotifyUnavailable("Lidarr's Spotify token service (spotify.lidarr.audio) is down") from None
        if not r or not r.get("access_token"):
            raise SpotifyAuthError("Lidarr's Spotify login could not be renewed (no token returned)")
        expires = time.time() + int(r.get("expires_in", 3600))
        if not DRY:
            # Save the token in Lidarr: a rotated refresh token invalidates Lidarr's copy, and Lidarr's
            # own renewals get the stale cached token, so its import list needs ours.
            values = {"refreshToken": r.get("refresh_token") or f["refreshToken"], "accessToken": r["access_token"],
                      "expires": datetime.fromtimestamp(expires, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            for x in il["fields"]:
                x["value"] = values.get(x["name"], x.get("value"))
            self.lidarr.save_import_list(il)
        self.token, self.expires = r["access_token"], expires
        return self.token

    def _own_token(self, renew):
        path = os.path.join(STATE, TOKEN_FILE)
        try:
            with open(path) as f:
                saved = json.load(f)
        except FileNotFoundError:
            saved = {}
        except ValueError:
            raise SpotifyAuthError(f"{TOKEN_FILE} is unreadable") from None
        if not saved.get("refresh_token"):
            raise SpotifyAuthError("the mirror isn't signed in to Spotify")
        if not renew and saved.get("access_token") and saved.get("expires", 0) - time.time() > 300:
            self.token, self.expires = saved["access_token"], saved["expires"]
            return self.token
        try:
            r = http("POST", TOKEN_URL, form={"grant_type": "refresh_token", "client_id": SPOTIFY_CLIENT_ID,
                                              "refresh_token": saved["refresh_token"]})
        except HTTPError as e:
            if e.code in (400, 401, 403):     # invalid_grant: revoked, or signed in to another app
                raise SpotifyAuthError(f"Spotify refused the mirror's login ({e})") from None
            log(f"Spotify token renewal failed: {e}")
            raise SpotifyUnavailable("Spotify's sign-in service (accounts.spotify.com) is down") from None
        except RuntimeError as e:
            log(f"Spotify token renewal failed: {e}")
            raise SpotifyUnavailable("Spotify's sign-in service (accounts.spotify.com) is down") from None
        if not r or not r.get("access_token"):
            raise SpotifyAuthError("Spotify returned no token for the mirror's login")
        expires = time.time() + int(r.get("expires_in", 3600))
        save_private(path, {"refresh_token": r.get("refresh_token") or saved["refresh_token"],
                            "access_token": r["access_token"], "expires": expires})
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
                        "duration": int(t.get("duration_ms") or 0), "explicit": bool(t.get("explicit")),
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

    def scan(self, path):
        """Asks Plex to scan one folder of its music library."""
        for sec in self.req("GET", "/library/sections")["MediaContainer"].get("Directory", []):
            roots = [loc.get("path", "").rstrip("/") for loc in sec.get("Location", [])]
            if sec.get("type") == "artist" and any(path.startswith(r + "/") for r in roots if r):
                self.req("GET", f"/library/sections/{sec['key']}/refresh", {"path": path})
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


# --- clean edits --------------------------------------------------------------------------------

CLEAN_MARK = re.compile(r"\b(clean|radio edit|radio version|edited|censored)\b", re.I)
CENSORED = re.compile(r"[a-z]+\*+[a-z]*")       # "f**k", "sh*t": a word already bleeped in lyrics
TOKEN = re.compile(r"[A-Za-z*]+")
TIMESTAMP = re.compile(r"\[[^\]]*\]")
LYRICS_EXT = (".lrc", ".txt")
SIDECAR_EXT = (".lrc", ".txt", ".yaml", ".yml")
MAX_LYRICS = 256 * 1024
SCAN_POLLS, SCAN_POLL_SECONDS = 8, 15


def clean_dir():
    return f"{PLEX_MUSIC}/{CLEAN_FOLDER}"


def is_clean_edit(path):
    return path.startswith(clean_dir() + "/")


def local(path):
    """The container path of a Plex library path; None outside the music library."""
    return MUSIC_DIR + path[len(PLEX_MUSIC):] if path.startswith(PLEX_MUSIC + "/") else None


def listed(token, words=None):
    token = token.lower()
    if CENSORED.fullmatch(token):
        return True
    return any(token == w or (w.endswith("*") and token.startswith(w[:-1]))
               for w in (x.lower() for x in words or CLEAN_WORDS))


def swears(text, words=None):
    return sum(listed(t, words) for t in TOKEN.findall(text or ""))


def censor(text, words=None):
    """Lyrics with each listed word bleeped to its first letter: "fucking" -> "f******"."""
    return TOKEN.sub(lambda m: m.group() if CENSORED.fullmatch(m.group().lower()) or not listed(m.group(), words)
                     else m.group()[0] + "*" * (len(m.group()) - 1), text)


def sidecars(audio, exts):
    """Files beside a local audio file with its name and one of exts, as music-lyrics-fallback names them."""
    folder, name = os.path.split(audio)
    stem = os.path.splitext(name)[0].casefold()
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return sorted(os.path.join(folder, n) for n in names
                  if os.path.splitext(n)[0].casefold() == stem and os.path.splitext(n)[1].casefold() in exts)


def lyrics(path):
    """A library song's lyrics from its .lrc or .txt sidecar, without timestamps; None without one."""
    audio = local(path)
    for f in sidecars(audio, LYRICS_EXT) if audio else []:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                text = fh.read(MAX_LYRICS)
        except OSError:
            continue
        text = "\n".join(x for x in (TIMESTAMP.sub("", line).strip() for line in text.splitlines()) if x)
        if text:
            return text
    return None


def same_artist(a, b):
    x, y = set(norm(a).split()), set(norm(b).split())
    return bool(x and y) and 2 * len(x & y) >= min(len(x), len(y))


def official_clean(path, library, idx):
    """A clean or radio edit of the song by the same artist elsewhere in the library."""
    t = library[path]
    for p in idx.get(base(t["title"]), []):
        o = library[p]
        if p != path and same_artist(o["artist"], t["artist"]) and (
                CLEAN_MARK.search(o["title"]) or CLEAN_MARK.search(o["album"])):
            return p
    return None


def write_atomic(dest, data):
    tmp = os.path.join(os.path.dirname(dest), "." + os.path.basename(dest) + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, dest)


class CleanEditAPI:
    """The Studio's clean-edit API (macos/clean-edit), reached through the studio-clean-edit tunnel."""

    def __init__(self, url):
        self.url = url

    def clean(self, audio, options):
        """(FLAC bytes, or None when no listed word was heard; the job report)."""
        with open(audio, "rb") as f:
            data = f.read()
        req = urllib.request.Request(self.url + "/clean", data, {
            "Content-Type": "application/octet-stream", "User-Agent": UA,
            "X-Clean-Options": json.dumps(options, ensure_ascii=True)}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=25 * 60) as r:
                report = json.loads(r.headers.get("X-Clean-Report") or "{}")
                return (r.read() if r.status == 200 else None), report
        except urllib.error.HTTPError as e:
            raise HTTPError(e.code, "the clean-edit API") from None
        except (OSError, BadResponse) as e:
            raise RuntimeError(f"the clean-edit API is unreachable ({e!r})") from None
        except ValueError:
            raise RuntimeError("the clean-edit API sent an unreadable report") from None


class Cleaner:
    """Swaps a playlist's explicit songs for clean versions, making them on the Studio when needed."""

    def __init__(self, state, plex, library, api=None):
        self.state, self.plex, self.library = state["clean"], plex, library
        self.api = api or (CleanEditAPI(CLEAN_EDIT_URL) if CLEAN_EDIT_URL else None)
        self.idx = index_library({p: t for p, t in library.items() if not is_clean_edit(p)})
        self.words = hashlib.sha1(" ".join(sorted(CLEAN_WORDS)).encode()).hexdigest()[:8]
        self.deadline = time.monotonic() + CLEAN_BUDGET
        self.stopped = False

    def stamp(self, path):
        st = os.stat(local(path))
        return f"{st.st_size}:{int(st.st_mtime)}:{self.words}"

    def choose(self, path, explicit):
        """(the path to play, or a job to make a clean edit). explicit is None for non-Spotify songs."""
        t = self.library[path]
        if is_clean_edit(path) or CLEAN_MARK.search(t["title"]) or CLEAN_MARK.search(t["album"]):
            return path, None
        text = lyrics(path)
        hits = swears(text)
        # A song from outside Spotify without lyrics can't be judged, so the Studio listens to it.
        if not (explicit or hits or (explicit is None and text is None)):
            return path, None
        official = official_clean(path, self.library, self.idx)
        if official:
            return official, None
        try:
            stamp = self.stamp(path)
        except (OSError, TypeError):
            return path, None     # outside the mounted music library
        e = self.state.get(path)
        if e and e.get("stamp") == stamp:
            if e["status"] == "edit" and os.path.exists(local(e["file"])):
                return (e["file"] if e["file"] in self.library else path), None
            if e["status"] == "none" or (e["status"] == "failed" and time.time() < e["retry"]):
                return path, None
        return path, {"path": path, "stamp": stamp, "lyrics": hits, "explicit": bool(explicit)}

    def substitute(self, paths, explicit):
        jobs = [job for _, job in (self.choose(p, explicit.get(p)) for p in paths) if job]
        made = self.make(jobs)
        unscanned = [e["file"] for e in self.state.values()
                     if e.get("status") == "edit" and e["file"] not in self.library and os.path.exists(local(e["file"]))]
        if unscanned and not DRY:
            log(f"asking Plex to scan {len(unscanned)} clean edits ({made} new)")
            self.plex.scan(clean_dir())
            # Wait for new edits so they play from this run; older unscanned ones are left to Plex.
            fresh = dict(self.library)
            for _ in range(SCAN_POLLS if made else 0):
                time.sleep(SCAN_POLL_SECONDS)
                fresh = self.plex.tracks()
                if all(f in fresh for f in unscanned):
                    break
            if made:
                self.library.clear()
                self.library.update(fresh)
        self.censor_lyrics()
        return [self.choose(p, explicit.get(p))[0] for p in paths]

    def make(self, jobs):
        made = 0
        for job in jobs:
            t = self.library[job["path"]]
            name = f"{t['artist'].strip()} – {t['title']}"
            if not self.api or self.stopped:
                return made
            if time.monotonic() > self.deadline:
                log(f"clean-edit time is up for this run; {name} and others wait for the next one")
                return made
            if DRY:
                log(f"DRY would make a clean edit of {name}")
                continue
            log(f"making a clean edit of {name}")
            try:
                data, report = self.api.clean(local(job["path"]), {
                    "words": CLEAN_WORDS, "album": CLEAN_ALBUM, "album_artist": "Various Artists",
                    "title_suffix": " (Clean Edit)"})
            except HTTPError as e:
                if e.code == 503:
                    log("the clean-edit API is busy; trying again next run")
                    self.stopped = True
                    return made
                self.fail(job, name, str(e))
                continue
            except (RuntimeError, OSError) as e:
                self.fail(job, name, str(e))
                self.stopped = True
                return made
            muted = len(report.get("muted") or [])
            entry = {"stamp": job["stamp"], "name": name, "at": time.time(), "muted": muted,
                     "lyrics": job["lyrics"], "explicit": job["explicit"], "status": "none"}
            if data:
                try:
                    entry.update(status="edit", file=self.save(job["path"], data))
                except OSError as e:
                    self.fail(job, name, f"couldn't save the edit: {e}")
                    continue
                made += 1
            if job["lyrics"] > muted:
                entry["note"] = (f"muted {muted} of the {job['lyrics']} listed words in its lyrics; "
                                 "listen to the clean edit")
            elif job["explicit"] and not muted:
                entry["note"] = "Spotify marks it explicit, but no listed word was heard; give it a listen"
            log(f"{name}: muted {muted} words" + (f" ({entry['note']})" if entry.get("note") else ""))
            self.state[job["path"]] = entry
        return made

    def fail(self, job, name, error):
        old = self.state.get(job["path"]) or {}
        fails = old.get("fails", 0) + 1 if old.get("status") == "failed" else 1
        log(f"WARNING: clean edit of {name} failed: {error}")
        self.state[job["path"]] = {
            "stamp": job["stamp"], "name": name, "status": "failed", "fails": fails, "error": error[:200],
            "retry": time.time() + CLEAN_RETRY_HOURS * 3600, "alerted": old.get("alerted", False),
            **({"note": f"no clean edit yet ({error[:120]})"} if fails >= 2 else {})}

    def save(self, path, data):
        """Stores a clean edit in CLEAN_FOLDER, with its source's lyrics bleeped. Returns its Plex path."""
        source = local(path)
        rel = source[len(MUSIC_DIR) + 1:]
        stem = os.path.splitext(os.path.basename(rel))[0]
        tag = hashlib.sha1(path.encode()).hexdigest()[:6]
        name = re.sub(r"[/\\\x00-\x1f]", "_", f"{rel.split('/')[0]} - {stem}")[:180] + f" ({tag})"
        folder = os.path.join(MUSIC_DIR, CLEAN_FOLDER)
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, name + ".flac")
        write_atomic(dest, data)
        for src in sidecars(source, LYRICS_EXT)[:1]:
            with open(src, encoding="utf-8", errors="replace") as f:
                write_atomic(os.path.join(folder, name + os.path.splitext(src)[1].lower()),
                             censor(f.read(MAX_LYRICS)).encode())
        return PLEX_MUSIC + dest[len(MUSIC_DIR):]

    def censor_lyrics(self):
        """Bleeps lyrics that appear beside clean edits later (music-lyrics-fallback fetches them)."""
        for e in self.state.values():
            if e.get("status") != "edit" or DRY:
                continue
            for f in sidecars(local(e["file"]), SIDECAR_EXT):
                try:
                    with open(f, encoding="utf-8") as fh:
                        text = fh.read()
                except (OSError, UnicodeDecodeError):
                    continue
                if censor(text) != text:
                    log(f"bleeping {os.path.basename(f)}")
                    write_atomic(f, censor(text).encode())

    def alert(self):
        due = [e for e in self.state.values() if e.get("note") and not e.get("alerted")]
        if not due:
            return
        lines = [f"{e['name']}: {e['note']}" for e in due[:15]]
        log("clean edits need attention:\n  " + "\n  ".join(lines))
        if not DRY and ntfy(f"{len(due)} clean edits need a listen", "\n".join(lines)):
            for e in due:
                e["alerted"] = True


# --- love-song candidates -----------------------------------------------------------------------

LOVE_CATEGORIES = ("romantic", "longing", "heartbreak", "not_love")
LOVE = ("romantic", "longing")
LOVE_VERSION = "love-v1"
LOVE_RECHECK = 7 * DAY        # how soon a song classified without lyrics is retried once it has them
LOVE_SYSTEM = (
    "You sort songs for a couple browsing their music library for wedding reception songs. Pick one "
    "category. romantic: celebrates being in love, devotion, a partner, marriage or dancing with a "
    "loved one. longing: a crush, wanting or missing someone, hoping for love. heartbreak: a breakup, "
    "cheating, unrequited or lost love. not_love: anything else, including songs about family, "
    "friends, parties, places or faith. Songs may be in any language; judge the meaning. Without "
    "lyrics, judge only well-known songs or plain titles, and otherwise answer not_love.")


class Ollama:
    def __init__(self, url, model):
        self.url, self.model = url, model

    def classify(self, t, text):
        song = f"Title: {t['title']}\nArtist: {t['artist'].strip()}\nAlbum: {t['album']}\n"
        song += f"Lyrics:\n{text[:1500]}" if text else "Lyrics: unknown"
        r = http("POST", self.url + "/api/chat", body={
            "model": self.model, "stream": False, "think": False, "keep_alive": "1m",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 32},
            "format": {"type": "object", "additionalProperties": False, "required": ["category"],
                       "properties": {"category": {"type": "string", "enum": list(LOVE_CATEGORIES)}}},
            "messages": [{"role": "system", "content": LOVE_SYSTEM}, {"role": "user", "content": song}],
        }, headers={"Host": "127.0.0.1:11434"}, timeout=120, tries=2)     # the tunnel keeps Ollama's Host check
        if not r or r.get("done") is not True:
            raise ValueError("incomplete model answer")
        category = json.loads(r["message"]["content"]).get("category")
        if category not in LOVE_CATEGORIES:
            raise ValueError(f"unexpected category {category!r}")
        return category


def load_love():
    try:
        with open(os.path.join(STATE, "love.json")) as f:
            cache = json.load(f)
    except (FileNotFoundError, ValueError):
        cache = {}
    version = f"{LOVE_VERSION}|{OLLAMA_MODEL}"
    return cache if cache.get("version") == version else {"version": version, "songs": {}}


def classify_library(cache, library, model, now):
    """Classifies unclassified songs until CANDIDATES_BUDGET runs out. Returns how many were done."""
    songs, deadline, done, bad = cache["songs"], time.monotonic() + CANDIDATES_BUDGET, 0, 0
    for path, t in library.items():
        known = songs.get(path)
        if is_clean_edit(path) or (known and (known[1] or now - known[2] < LOVE_RECHECK)):
            continue
        text = lyrics(path)
        if known and not text:
            known[2] = now
            continue
        if time.monotonic() > deadline:
            break
        try:
            songs[path] = [model.classify(t, text), bool(text), now]
            done += 1
        except (ValueError, KeyError, TypeError) as e:
            bad += 1
            log(f"WARNING: couldn't classify {t['title']}: {e}")
            if bad >= 5:
                break
        except (HTTPError, RuntimeError) as e:
            log(f"WARNING: Ollama unavailable ({e}); candidates use the songs classified so far")
            break
    return done


def playlist_pid(state, existing, name):
    pid = state["playlists"].get(name)
    return pid if pid in existing else next((k for k, title in existing.items() if title == name), None)


def update_candidates(state, plex, library, used, model=None):
    """Fills CANDIDATES_PLAYLIST with the library's love songs that aren't playing elsewhere. A song
    removed from it in Plex (or Navidrome) is remembered and left out until it's added back."""
    name, now, c = CANDIDATES_PLAYLIST, time.time(), state["candidates"]
    model = model or (Ollama(OLLAMA_URL, OLLAMA_MODEL) if OLLAMA_URL else None)
    existing = plex.playlists()
    by_key = {t["key"]: p for p, t in library.items()}
    excluded = set(used)
    for other in CANDIDATES_EXCLUDE:
        pid = playlist_pid(state, existing, other)
        if pid:
            excluded.update(by_key[k] for k in plex.items(pid) if k in by_key)
    excluded.update(src for src, e in state["clean"].items() if e.get("file") in excluded)
    pid = playlist_pid(state, existing, name)
    if pid:
        current = set(plex.items(pid))
        for path, key in c["written"].items():
            if key not in current and library.get(path, {}).get("key") == key and path not in excluded:
                if path not in c["rejected"]:
                    log(f"'{name}': {library[path]['title']} was removed; leaving it out")
                c["rejected"].setdefault(path, now)
        for path in list(c["rejected"]):
            if library.get(path, {}).get("key") in current:
                del c["rejected"][path]
    cache = load_love()
    try:
        done = classify_library(cache, library, model, now) if model else 0
    finally:
        save_state("love.json", cache)
    songs = cache["songs"]
    chosen = sorted((p for p in library if (songs.get(p) or [None])[0] in LOVE and not is_clean_edit(p)
                     and p not in excluded and p not in c["rejected"]),
                    key=lambda p: (norm(library[p]["artist"]), norm(library[p]["album"]), norm(library[p]["title"])))
    classified = sum(p in songs for p in library if not is_clean_edit(p))
    log(f"'{name}': {len(chosen)} love songs; {classified} of {len(library)} songs classified "
        f"({done} this run), {len(c['rejected'])} removed by you")
    if not chosen and not songs:
        log(f"'{name}': no songs classified yet; leaving the playlist alone")
        return
    if not DRY:
        c["written"] = {}       # a write that fails halfway mustn't look like songs you removed
    write_playlist(state, plex, name, [library[p]["key"] for p in chosen])
    if not DRY:
        c["written"] = {p: library[p]["key"] for p in chosen}


def playlist_paths(plex, library, name):
    """The library paths of a hand-made Plex playlist's songs, in its order."""
    pid = next((k for k, title in plex.playlists().items() if title == name), None) if name else None
    if pid is None:
        return []
    by_key = {t["key"]: p for p, t in library.items()}
    return [by_key[k] for k in plex.items(pid) if k in by_key]


# --- run ----------------------------------------------------------------------------------------

def label(t):
    return f"{', '.join(t['artists'])} – {t['name']}"


class Resolver:
    def __init__(self, state, library, lidarr, mb):
        self.state, self.library, self.lidarr, self.mb = state, library, lidarr, mb
        # A clean edit only ever stands in for its source song.
        self.idx = index_library({p: t for p, t in library.items() if not is_clean_edit(p)})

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
                album["artist"] = {**(album.get("artist") or {}), "monitored": True, "monitorNewItems": "none",
                                   **self.lidarr.artist_defaults(), "tags": [],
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


def load_library_playlists():
    if not LIBRARY_PLAYLISTS:
        return {}
    with open(LIBRARY_PLAYLISTS) as f:
        specs = json.load(f)
    for name, spec in specs.items():
        if spec.get("match"):
            spec["match_re"] = re.compile(spec["match"], re.I)
        if spec.get("exclude_match"):
            spec["exclude_re"] = re.compile(spec["exclude_match"], re.I)
        for inc in spec.get("include", []):
            if inc not in specs:
                raise ValueError(f"{LIBRARY_PLAYLISTS}: '{name}' includes unknown playlist '{inc}'")
    return specs


def listed_song(t, wants):
    return any(norm(w.get("artist", "")) in norm(t["artist"]) and norm(w["title"]) in norm(t["title"]) for w in wants)


def library_playlist_paths(specs, name, library, seen=()):
    """Library songs of a rule playlist: its listed albums in order (whole, or only the songs whose
    title holds "title"), then its included playlists, then every song whose title or album matches."""
    spec, paths = specs[name], []
    by_album = {}
    for path in sorted(library):
        if not is_clean_edit(path):
            by_album.setdefault(norm(library[path]["album"]), []).append(path)
    for want in spec.get("albums", []):
        artist, title = norm(want["artist"]), norm(want.get("title", ""))
        for path in by_album.get(norm(want["album"]), []):
            t = library[path]
            if artist in norm(t["artist"]) and title in norm(t["title"]):
                paths.append(path)
    for inc in spec.get("include", []):
        if inc not in seen:
            paths += library_playlist_paths(specs, inc, library, (*seen, name))
    if spec.get("match_re"):
        rx = spec["match_re"]
        # A matching album counts only with 5+ songs, so a Christmas single's B-side stays out.
        albums = {a: ps for a, ps in by_album.items() if len(ps) >= 5} if spec.get("match_albums", True) else {}
        paths += [p for p in sorted(library, key=lambda p: (library[p]["artist"].strip().casefold(), p))
                  if not is_clean_edit(p) and (rx.search(library[p]["title"]) or (
                      rx.search(library[p]["album"]) and p in albums.get(norm(library[p]["album"]), ())))]
    skip = {norm(t) for t in spec.get("exclude_titles", [])}
    paths = [p for p in paths if norm(library[p]["title"]) not in skip]
    if spec.get("exclude_re"):
        paths = [p for p in paths if not spec["exclude_re"].search(library[p]["title"])
                 or listed_song(library[p], spec.get("keep", []))]
    paths = [p for p in paths if not listed_song(library[p], spec.get("exclude", []))]
    return list(dict.fromkeys(paths))


def update_library_playlists(state, plex, library):
    specs = load_library_playlists()
    for name in specs:
        paths = library_playlist_paths(specs, name, library)
        log(f"library playlist '{name}': {len(paths)} songs")
        write_playlist(state, plex, name, list(dict.fromkeys(library[p]["key"] for p in paths)))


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


def run(plex=None, lidarr=None, spotify=None, mb=None, clean_api=None, ollama=None):
    state = load_state()
    save_state("state.json", state)     # fail early if state can't be saved
    lidarr = lidarr or Lidarr()
    spotify = spotify or Spotify(lidarr)
    plex, mb = plex or Plex(), mb or MusicBrainz()
    library = plex.tracks()
    resolver = Resolver(state, library, lidarr, mb)
    cleaner = Cleaner(state, plex, library, clean_api) if CLEAN_PLAYLISTS else None
    extras = dict(parse_pairs(PLEX_EXTRAS, "PLEX_EXTRAS"))
    now, ids, wanted, used, spotify_error = time.time(), [], {}, set(), None
    try:
        try:
            for source, name in parse_pairs(PLAYLISTS):
                pid = spotify.resolve(source)
                ids.append(pid)
                tracks = spotify.tracks(pid)
                paths, explicit, missing = [], {}, []
                for t in tracks:
                    path, hits = resolver.find(t)
                    if not path:
                        missing.append((t, hits))
                        continue
                    if path not in paths:
                        paths.append(path)
                    explicit[path] = explicit.get(path, False) or t.get("explicit", False)
                log(f"'{source}' -> '{name}': {len(tracks)} songs, {len(tracks) - len(missing)} in Plex, "
                    f"{len(missing)} missing")
                if extras.get(name):
                    extra = [p for p in playlist_paths(plex, library, extras[name]) if p not in paths]
                    log(f"'{extras[name]}' adds {len(extra)} songs to '{name}'")
                    paths += extra
                used.update(paths)
                if cleaner and name in CLEAN_PLAYLISTS:
                    paths = cleaner.substitute(paths, explicit)
                write_playlist(state, plex, name, list(dict.fromkeys(library[p]["key"] for p in paths)))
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
            if not SPOTIFY_CLIENT_ID:     # Lidarr's list is only kept in step while sharing its login
                ensure_import_list(lidarr, ids)
            alert(state, now)
            if cleaner:
                cleaner.alert()
        except (SpotifyAuthError, SpotifyUnavailable) as e:
            if not CANDIDATES_PLAYLIST:
                raise
            spotify_error = e
            # Candidates don't need Spotify; keep what the mirrored playlists already play out of them.
            for _, name in parse_pairs(PLAYLISTS):
                used.update(playlist_paths(plex, library, name))
        if CANDIDATES_PLAYLIST:
            update_candidates(state, plex, library, used, ollama)
        update_library_playlists(state, plex, library)
        if spotify_error:
            raise spotify_error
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
    parse_pairs(PLEX_EXTRAS, "PLEX_EXTRAS")
    load_library_playlists()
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
            log("ERROR:", e if isinstance(e, (SpotifyAuthError, SpotifyUnavailable)) else traceback.format_exc())
            msg = f"{type(e).__name__}: {e}"[:300]
            try:
                with open(os.path.join(STATE, "last_error.json")) as f:
                    last = json.load(f)
            except (OSError, ValueError):
                last = {}
            if failures >= FAIL_ALERT_CYCLES and not DRY and (
                    last.get("msg") != msg or time.time() - last.get("at", 0) > DAY):
                body = (f"{e}. Sign in again: " + (
                            "run spotify_login.py and copy its token to the server (docs/MUSIC.md)."
                            if SPOTIFY_CLIENT_ID else "Lidarr: Settings > Import Lists > Spotify Playlists > "
                                                      "Authenticate with Spotify.")
                        + " The Plex playlists are left as they are."
                        if auth else f"{e}, so the Plex playlists are left as they are. Nothing to do: it "
                                     "retries every run." if isinstance(e, SpotifyUnavailable)
                        else f"{failures} runs in a row failed ({type(e).__name__}); "
                             f"see docker logs {CLIENT}.")
                if ntfy("Spotify playlist mirror failed", body):
                    save_state("last_error.json", {"msg": msg, "at": time.time()})
        if ONCE:
            return
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
