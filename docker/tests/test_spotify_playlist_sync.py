import importlib.util
from pathlib import Path
import re
import tempfile
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).parents[1] / "dockerfiles" / "spotify-playlist-sync"
spec = importlib.util.spec_from_file_location("spotify_playlist_sync", ROOT / "spotify_playlist_sync.py")
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


def S(name, artists=("A",), album="Alb", duration=200000, isrc="USX1", sid="s1"):
    return {"id": sid, "name": name, "artists": list(artists), "album": album, "duration": duration, "isrc": isrc}


def L(title, artist="A", album="Alb", duration=200000, key="1"):
    return {"key": key, "title": title, "artist": artist, "album": album, "duration": duration}


def G(gid, title="Alb", primary="Album", secondary=(), official=True):
    return {"id": gid, "title": title, "primary": primary, "secondary": list(secondary), "official": official}


class MatchTests(unittest.TestCase):
    def test_base_drops_versions_and_film_credits(self):
        self.assertEqual(sync.base('Kesariya (From "Brahmastra") - Remastered'), "kesariya")
        self.assertEqual(sync.base("Song [feat. X]"), "song")
        self.assertEqual(sync.base("Rock & Roll"), "rock and roll")
        self.assertEqual(sync.base("(Intro)"), "intro")

    def match(self, track, *lib):
        library = {f"/m/{i}": t for i, t in enumerate(lib)}
        return sync.match_plex(track, library, sync.index_library(library))

    def test_needs_close_duration_and_artist(self):
        self.assertEqual(self.match(S("Song (feat. B)", ("Café", "B")), L("Song", "Cafe")), "/m/0")
        self.assertIsNone(self.match(S("Song"), L("Song", duration=210000)))
        self.assertIsNone(self.match(S("Song"), L("Song", "Other", album="Else")))

    def test_album_and_exact_length_stand_in_for_artist(self):
        self.assertEqual(self.match(S("Song", ("अरिजीत",)), L("Song", "Arijit", duration=201000)), "/m/0")
        self.assertIsNone(self.match(S("Song", ("अरिजीत",)), L("Song", "Arijit", duration=203000)))

    def test_prefers_same_album(self):
        self.assertEqual(self.match(S("Song"), L("Song", album="Hits"), L("Song")), "/m/1")

    def test_release_groups_ranking(self):
        recs = [{"id": "r", "groups": [
            G("single", primary="Single"), G("comp", secondary=["Compilation"]),
            G("bootleg", official=False), G("other", title="Other"), G("album"), G("single")]}]
        self.assertEqual([g["id"] for g in sync.release_groups(recs, "Alb")],
                         ["album", "single", "other", "comp", "bootleg"])

    def test_parse_pairs(self):
        self.assertEqual(sync.parse_pairs(" Wedding DnA = Wedding Reception ;; x=y"),
                         [("Wedding DnA", "Wedding Reception"), ("x", "y")])
        for bad in ("Wedding DnA", "=x", "x="):
            with self.assertRaises(ValueError):
                sync.parse_pairs(bad)


class FakePlex:
    def __init__(self, playlists=None):
        self.lists = dict(playlists or {})
        self.calls = []

    def playlists(self):
        return {pid: title for pid, (title, _) in self.lists.items()}

    def items(self, pid):
        return list(self.lists[pid][1])

    def set_playlist(self, pid, keys):
        self.calls.append(("set", pid, keys))
        self.lists[pid] = (self.lists[pid][0], list(keys))

    def create_playlist(self, name, keys):
        self.calls.append(("create", name, keys))
        self.lists["9"] = (name, list(keys))
        return "9"


class PlaylistTests(unittest.TestCase):
    def test_creates_then_only_writes_changes(self):
        plex, state = FakePlex({"5": ("Other", ["1"])}), {"playlists": {}}
        sync.write_playlist(state, plex, "Reception", [])
        self.assertEqual(plex.calls, [])
        sync.write_playlist(state, plex, "Reception", ["1", "2"])
        sync.write_playlist(state, plex, "Reception", ["1", "2"])
        sync.write_playlist(state, plex, "Reception", ["2", "1"])
        self.assertEqual(plex.calls, [("create", "Reception", ["1", "2"]), ("set", "9", ["2", "1"])])
        self.assertEqual(state["playlists"], {"Reception": "9"})

    def test_finds_by_title_and_refuses_to_empty(self):
        plex, state = FakePlex({"5": ("Reception", list("12345"))}), {"playlists": {"Reception": "gone"}}
        with self.assertRaises(RuntimeError):
            sync.write_playlist(state, plex, "Reception", [])
        self.assertEqual(state["playlists"], {"Reception": "5"})
        self.assertEqual(plex.calls, [])


class FakeLidarr:
    def __init__(self, albums=None, tracks=None, lookups=None):
        self._albums, self._tracks, self._lookups = albums or {}, tracks or {}, lookups or {}
        self.calls = []

    def albums(self, rgid):
        return self._albums.get(rgid, [])

    def tracks(self, album_id):
        return self._tracks.get(album_id, [])

    def track_file(self, file_id):
        return {"path": f"/m/{file_id}"}

    def lookup(self, rgid):
        return [dict(a) for a in self._lookups.get(rgid, [])]

    def artist(self, artist_id):
        return {"id": artist_id, "artistName": "Known"}

    def artist_defaults(self):
        return {"qualityProfileId": 5, "metadataProfileId": 1, "rootFolderPath": "/data/media/music"}

    def add_album(self, album):
        self.calls.append(("add", album))

    def monitor(self, album_id):
        self.calls.append(("monitor", album_id))

    def search(self, album_id):
        self.calls.append(("search", album_id))


class FakeMB:
    def __init__(self, recordings, by_name=()):
        self.recs, self.named = recordings, list(by_name)

    def recordings(self, isrc):
        return self.recs

    def by_name(self, t):
        return self.named


REC = [{"id": "rec", "groups": [G("rg-single", primary="Single"), G("rg-album")]}]


class FetchTests(unittest.TestCase):
    def resolver(self, lidarr, library=None, recs=REC):
        state = {"found": {}, "isrc": {}}
        return sync.Resolver(state, library or {}, lidarr, FakeMB(recs))

    def test_finds_through_lidarr_file(self):
        lidarr = FakeLidarr({"rg-album": [{"id": 7, "title": "Alb"}]},
                            {7: [{"foreignRecordingId": "rec", "trackFileId": 3}]})
        r = self.resolver(lidarr, {"/m/3": L("Totally Different")})
        self.assertEqual(r.find(S("Song"))[0], "/m/3")
        self.assertEqual(r.state["found"], {"s1": "/m/3"})

    def test_adds_best_album_with_new_artist(self):
        lidarr = FakeLidarr(lookups={"rg-album": [{"title": "Alb", "artistId": 0, "artist": {"foreignArtistId": "fa"}}]})
        r = self.resolver(lidarr)
        status, _ = r.fetch(S("Song"), r.in_lidarr(S("Song")))
        self.assertEqual(status, "pending")
        (kind, album), = lidarr.calls
        self.assertEqual(kind, "add")
        self.assertEqual(album["addOptions"], {"searchForNewAlbum": True})
        self.assertEqual(album["artist"]["foreignArtistId"], "fa")
        self.assertEqual(album["artist"]["addOptions"]["monitor"], "none")
        self.assertEqual(album["artist"]["qualityProfileId"], 5)

    def test_existing_artist_uses_its_resource(self):
        lidarr = FakeLidarr(lookups={"rg-album": [{"title": "Alb", "artistId": 4}]})
        r = self.resolver(lidarr)
        r.fetch(S("Song"), [])
        self.assertEqual(lidarr.calls[0][1]["artist"], {"id": 4, "artistName": "Known"})

    def test_monitors_unmonitored_album(self):
        lidarr = FakeLidarr({"rg-single": [{"id": 7, "title": "Alb", "monitored": False}]},
                            {7: [{"foreignRecordingId": "rec", "trackFileId": 0}]})
        r = self.resolver(lidarr)
        self.assertEqual(r.fetch(S("Song"), r.in_lidarr(S("Song")))[0], "pending")
        self.assertEqual(lidarr.calls, [("monitor", 7), ("search", 7)])

    def test_waiting_for_plex_and_unresolved(self):
        lidarr = FakeLidarr({"rg-album": [{"id": 7, "title": "Alb"}]},
                            {7: [{"foreignRecordingId": "rec", "trackFileId": 3}]})
        r = self.resolver(lidarr)
        self.assertEqual(r.fetch(S("Song"), r.in_lidarr(S("Song")))[0], "waiting")
        self.assertEqual(r.fetch(S("Song", isrc=""), [])[0], "unresolved")
        self.assertEqual(self.resolver(FakeLidarr(), recs=[]).fetch(S("Song"), [])[0], "unresolved")
        lidarr = FakeLidarr({"rg-album": [{"id": 7, "title": "Alb"}]}, {7: []})
        r = self.resolver(lidarr)
        self.assertEqual(r.fetch(S("Song"), r.in_lidarr(S("Song")))[0], "unresolved")
        self.assertEqual(lidarr.calls, [])

    def test_falls_back_to_name_when_isrc_unknown(self):
        lidarr = FakeLidarr(lookups={"rg-album": [{"title": "Alb", "artistId": 4}]})
        r = sync.Resolver({"found": {}, "isrc": {}}, {}, lidarr, FakeMB([], by_name=REC))
        self.assertEqual(r.fetch(S("Song"), r.in_lidarr(S("Song")))[0], "pending")
        self.assertEqual(lidarr.calls[0][0], "add")
        self.assertEqual(r.state["isrc"]["USX1"]["recordings"], [])


class SpotifyAuthTests(unittest.TestCase):
    def test_renews_once_then_gives_up(self):
        saved = []

        class Lid:
            def import_list(self):
                return {"fields": [{"name": "accessToken", "value": "old"}, {"name": "refreshToken", "value": "r"},
                                   {"name": "expires", "value": "2999-01-01T00:00:00Z"}]}

            def version(self):
                return "3.1"

            save_import_list = saved.append

        seen, busters = [], set()

        def http(method, url, params=None, headers=None, body=None, **kw):
            if "renew" in url:
                seen.append(("renew", headers["User-Agent"]))
                busters.add(params["_"])
                return {"access_token": "new", "expires_in": 3600}
            seen.append(headers["Authorization"])
            raise sync.HTTPError(401, "api.spotify.com")

        with patch.object(sync, "http", http), patch.object(sync, "DRY", False):
            with self.assertRaises(sync.SpotifyAuthError):
                sync.Spotify(Lid()).get("/me/playlists")
            sync.Spotify(Lid())._token(renew=True)
        self.assertEqual(seen[:3], ["Bearer old", ("renew", "Lidarr/3.1"), "Bearer new"])
        # Each renewal bypasses Cloudflare's cache, and Lidarr gets the live token with its refresh token kept.
        self.assertEqual(len(busters), 2)
        values = {x["name"]: x["value"] for x in saved[0]["fields"]}
        self.assertEqual((values["accessToken"], values["refreshToken"]), ("new", "r"))

    def test_proxy_outage_is_not_a_sign_in_problem(self):
        class Lid:
            def import_list(self):
                return {"fields": [{"name": "refreshToken", "value": "r"}]}

            def version(self):
                return "3.1"

        for err, kind in ((sync.HTTPError(521, "spotify.lidarr.audio"), sync.SpotifyUnavailable),
                          (sync.HTTPError(404, "spotify.lidarr.audio"), sync.SpotifyUnavailable),
                          (RuntimeError("request to spotify.lidarr.audio failed: timeout"), sync.SpotifyUnavailable),
                          (sync.HTTPError(400, "spotify.lidarr.audio"), sync.SpotifyAuthError)):
            with patch.object(sync, "http", side_effect=err), self.assertRaises(kind):
                sync.Spotify(Lid())._token()

    def test_own_app_renews_directly_and_keeps_rotated_token(self):
        calls = []

        def http(method, url, params=None, headers=None, body=None, form=None, **kw):
            calls.append(form)
            return {"access_token": f"a{len(calls)}", "refresh_token": f"r{len(calls)}", "expires_in": 3600}

        with tempfile.TemporaryDirectory() as d, patch.object(sync, "STATE", d), \
                patch.object(sync, "SPOTIFY_CLIENT_ID", "cid"), patch.object(sync, "DRY", True), \
                patch.object(sync, "http", http):
            path = Path(d) / sync.TOKEN_FILE
            with self.assertRaises(sync.SpotifyAuthError):
                sync.Spotify(None)._token()
            path.write_text('{"refresh_token": "r0"}')
            self.assertEqual(sync.Spotify(None)._token(), "a1")
            # Lidarr is never asked, the rotated token is saved even when DRY, and a fresh token is reused.
            self.assertEqual(calls[0], {"grant_type": "refresh_token", "client_id": "cid", "refresh_token": "r0"})
            self.assertEqual(sync.Spotify(None)._token(), "a1")
            self.assertEqual(sync.Spotify(None)._token(renew=True), "a2")
            self.assertEqual(calls[1]["refresh_token"], "r1")
            self.assertEqual(sync.json.loads(path.read_text())["refresh_token"], "r2")
            for err, kind in ((sync.HTTPError(400, "accounts.spotify.com"), sync.SpotifyAuthError),
                              (sync.HTTPError(503, "accounts.spotify.com"), sync.SpotifyUnavailable),
                              (RuntimeError("request to accounts.spotify.com failed"), sync.SpotifyUnavailable)):
                with patch.object(sync, "http", side_effect=err), self.assertRaises(kind):
                    sync.Spotify(None)._token(renew=True)
            self.assertEqual(sync.json.loads(path.read_text())["refresh_token"], "r2")


class MusicBrainzTests(unittest.TestCase):
    def test_retries_rate_limit(self):
        answers = [sync.HTTPError(503, "musicbrainz.org"),
                   {"recordings": [{"id": "r1", "isrcs": ["X1"], "releases": []}]}]

        def http(*a, **kw):
            r = answers.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        with patch.object(sync, "http", http), patch.object(sync.time, "sleep"):
            sync.MusicBrainz().recordings("X1")
        self.assertEqual(answers, [])

    def test_other_errors_are_not_retried(self):
        calls = []

        def http(*a, **kw):
            calls.append(1)
            raise sync.HTTPError(400, "musicbrainz.org")

        with patch.object(sync, "http", http), patch.object(sync.time, "sleep"):
            with self.assertRaises(sync.HTTPError):
                sync.MusicBrainz().recordings("X1")
        self.assertEqual(len(calls), 1)

    def test_by_name_needs_artist_length_and_version(self):
        def R(title, artist="Jack & Jack", length=211000):
            return {"id": title + artist, "title": title, "length": length,
                    "artist-credit": [{"name": artist}], "releases": []}

        found = [R("Day Dreaming"), R("Day Dreaming", "Someone Else"), R("Day Dreaming", length=240000),
                 R("Day Dreaming (Acoustic Version)"), R("Day Dreaming (Live)", length=None)]
        queries = []

        def query(q):
            queries.append(q)
            return found

        mb = sync.MusicBrainz()
        with patch.object(mb, "query", query):
            got = mb.by_name(S('Day Dreaming', ("Jack & Jack",), duration=212000))
            loose = mb.by_name(S('Day Dreaming - Radio Edit', ("Jack & Jack",), duration=212000))
        self.assertEqual([r["id"] for r in got], ["Day DreamingJack & Jack"])
        self.assertEqual([r["id"] for r in loose], ["Day DreamingJack & Jack", "Day Dreaming (Acoustic Version)Jack & Jack"])
        self.assertEqual(queries[0], 'recording:"day dreaming" AND artist:"Jack & Jack"')


class CleanWordTests(unittest.TestCase):
    def test_counts_and_bleeps_listed_words(self):
        text = "[00:01.00]Fuckin' shit, a f**k up\n[00:02.00]Shitake cocktail with a cock and Dickens"
        self.assertEqual(sync.swears(text, ["fuck*", "shit", "cock"]), 4)
        self.assertEqual(sync.censor(text, ["fuck*", "shit", "cock"]),
                         "[00:01.00]F*****' s***, a f**k up\n[00:02.00]Shitake cocktail with a c*** and Dickens")


class FakeStudio:
    def __init__(self, muted=1, data=b"FLAC"):
        self.muted, self.data, self.calls = muted, data, []

    def clean(self, audio, options):
        self.calls.append(audio)
        return (self.data if self.muted else None), {"muted": [{"word": "fuck"}] * self.muted}


class CleanerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        root = Path(self.dir.name)
        (root / "A" / "Alb").mkdir(parents=True)
        for name, words in (("01 - Bad", "fuck this\nfuck that"), ("02 - Fine", "love you"), ("03 - Plain", None)):
            (root / "A" / "Alb" / f"{name}.flac").write_bytes(b"audio")
            if words:
                (root / "A" / "Alb" / f"{name}.lrc").write_text(words)
        patcher = patch.multiple(sync, MUSIC_DIR=self.dir.name, PLEX_MUSIC="/data/media/music",
                                 CLEAN_FOLDER="Clean Edits", SCAN_POLL_SECONDS=0, DRY=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = root
        self.library = {"/data/media/music/A/Alb/01 - Bad.flac": L("Bad", key="1"),
                        "/data/media/music/A/Alb/02 - Fine.flac": L("Fine", key="2"),
                        "/data/media/music/A/Alb/03 - Plain.flac": L("Plain", key="3")}

    def plex(self):
        test = self

        class Plex:
            scanned = []

            def scan(self, path):
                self.scanned.append(path)

            def tracks(self):
                found = dict(test.library)
                for f in (test.root / "Clean Edits").glob("*.flac"):
                    found["/data/media/music/Clean Edits/" + f.name] = L("Bad (Clean Edit)", key="9")
                return found
        return Plex()

    def test_makes_and_substitutes_clean_edit(self):
        state, studio, plex = {"clean": {}}, FakeStudio(muted=1), self.plex()
        paths = list(self.library)
        cleaner = sync.Cleaner(state, plex, self.library, studio)
        out = cleaner.substitute(paths, {p: False for p in paths})
        self.assertEqual(len(studio.calls), 1)             # only the song whose lyrics swear
        edit = out[0]
        self.assertTrue(edit.startswith("/data/media/music/Clean Edits/A - 01 - Bad ("))
        self.assertEqual(out[1:], paths[1:])
        self.assertEqual(plex.scanned, ["/data/media/music/Clean Edits"])
        lrc = next((self.root / "Clean Edits").glob("*.lrc")).read_text()
        self.assertEqual(lrc, "f*** this\nf*** that")
        self.assertIn("muted 1 of the 2", state["clean"][paths[0]]["note"])
        # The next run reuses the edit without calling the Studio again.
        again = sync.Cleaner(state, plex, plex.tracks(), studio).substitute(paths, {p: False for p in paths})
        self.assertEqual((again, len(studio.calls)), (out, 1))

    def test_explicit_without_lyrics_and_official_clean(self):
        state, studio = {"clean": {}}, FakeStudio(muted=0)
        self.library["/data/media/music/A/Single/01 - Plain (Radio Edit).flac"] = L("Plain (Radio Edit)", key="4")
        bad, plain = "/data/media/music/A/Alb/01 - Bad.flac", "/data/media/music/A/Alb/03 - Plain.flac"
        cleaner = sync.Cleaner(state, self.plex(), self.library, studio)
        out = cleaner.substitute([plain, bad], {plain: True, bad: True})
        self.assertEqual(out, ["/data/media/music/A/Single/01 - Plain (Radio Edit).flac", bad])
        self.assertEqual(state["clean"][bad]["status"], "none")
        # A non-Spotify song without lyrics is sent to the Studio; a non-explicit one with clean lyrics isn't.
        del self.library["/data/media/music/A/Single/01 - Plain (Radio Edit).flac"]
        sync.Cleaner(state, self.plex(), self.library, studio).substitute(
            [plain, "/data/media/music/A/Alb/02 - Fine.flac"], {})
        self.assertEqual(studio.calls[-1], str(self.root / "A" / "Alb" / "03 - Plain.flac"))
        self.assertEqual(len(studio.calls), 2)


class FakeModel:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def classify(self, t, text):
        self.calls.append(t["title"])
        return self.answers[t["title"]]


class CandidateTests(unittest.TestCase):
    def test_love_songs_excluding_used_and_removed(self):
        library = {f"/m/{n}": L(n, key=k) for n, k in
                   (("Perfect", "1"), ("Party", "2"), ("Missing You", "3"), ("Used", "4"), ("Picked", "5"))}
        answers = {"Perfect": "romantic", "Party": "not_love", "Missing You": "longing",
                   "Used": "romantic", "Picked": "romantic"}
        plex = FakePlex({"7": ("Picks", ["5"])})
        with tempfile.TemporaryDirectory() as d, patch.multiple(
                sync, STATE=d, CANDIDATES_PLAYLIST="Candidates", CANDIDATES_EXCLUDE=["Picks"]):
            state = sync.load_state()
            model = FakeModel(answers)
            sync.update_candidates(state, plex, library, {"/m/Used"}, model)
            self.assertEqual(plex.lists["9"], ("Candidates", ["3", "1"]))
            plex.lists["9"] = ("Candidates", ["3"])              # removed in Plexamp
            sync.update_candidates(state, plex, library, {"/m/Used"}, model)
            self.assertEqual(plex.lists["9"][1], ["3"])
            self.assertEqual(len(model.calls), 5)               # classified once
            plex.lists["9"] = ("Candidates", ["3", "1"])         # added back
            sync.update_candidates(state, plex, library, {"/m/Used"}, model)
            self.assertEqual(state["candidates"]["rejected"], {})

    def test_failed_write_is_not_read_as_removals(self):
        library = {f"/m/{n}": L(n, key=k) for n, k in (("Perfect", "1"), ("Lover", "2"), ("Darling", "3"))}
        model = FakeModel({"Perfect": "romantic", "Lover": "romantic", "Darling": "romantic"})
        plex = FakePlex({"9": ("Candidates", ["1", "2"])})
        with tempfile.TemporaryDirectory() as d, patch.multiple(sync, STATE=d, CANDIDATES_PLAYLIST="Candidates"):
            state = sync.load_state()
            state["candidates"]["written"] = {"/m/Perfect": "1", "/m/Lover": "2"}

            def broken(pid, keys):          # Plex clears the playlist, then the adds fail
                plex.lists[pid] = ("Candidates", [])
                raise RuntimeError("Plex went away")
            with patch.object(plex, "set_playlist", broken):     # Darling is new, so the playlist changes
                with self.assertRaises(RuntimeError):
                    sync.update_candidates(state, plex, library, set(), model)
            sync.update_candidates(state, plex, library, set(), model)
            self.assertEqual(state["candidates"]["rejected"], {})
            self.assertEqual(plex.lists["9"][1], ["3", "2", "1"])


class TransportTests(unittest.TestCase):
    def test_dropped_tunnel_connection_is_a_clean_failure(self):
        import http.client
        with patch.object(sync.urllib.request, "urlopen", side_effect=http.client.RemoteDisconnected("closed")), \
                patch.object(sync.time, "sleep"):
            with self.assertRaises(RuntimeError):
                sync.http("POST", "http://studio-ollama:11434/api/chat", body={}, tries=2)


class RunTests(unittest.TestCase):
    def test_mirror_order_and_wanted(self):
        class Plex(FakePlex):
            def tracks(self):
                return {"/m/a": L("One", key="10"), "/m/b": L("Two", key="20"), "/m/c": L("Three", key="30")}

        class Spot:
            def resolve(self, source):
                return "P" * 22

            def tracks(self, pid):
                return [S("Two", sid="s2"), S("One", sid="s1"), S("Two", sid="s2b"), S("Gone", sid="s3", isrc="")]

        plex = Plex({"5": ("Picks", ["30", "10"])})
        lidarr = FakeLidarr()
        lidarr.import_list = lambda: {"name": "Spotify", "fields": [{"name": "playlistIds", "value": []}]}
        saved = []
        lidarr.save_import_list = saved.append
        with tempfile.TemporaryDirectory() as d, \
                patch.multiple(sync, STATE=d, PLAYLISTS="Wedding DnA=Wedding Reception", NTFY_URL="",
                               PLEX_EXTRAS="Wedding Reception=Picks", SPOTIFY_CLIENT_ID=""):
            sync.run(plex, lidarr, Spot(), FakeMB([]))
            state = sync.load_state()
        self.assertEqual(plex.lists["9"], ("Wedding Reception", ["20", "10", "30"]))
        self.assertEqual(list(state["wanted"]), ["s3"])
        self.assertEqual(state["wanted"]["s3"]["status"], "unresolved")
        self.assertEqual(saved[0]["fields"][0]["value"], ["P" * 22])
        # With its own Spotify app, the mirror leaves Lidarr's (disabled) Spotify import list alone.
        lidarr.import_list = None
        with tempfile.TemporaryDirectory() as d, \
                patch.multiple(sync, STATE=d, PLAYLISTS="Wedding DnA=Wedding Reception", NTFY_URL="",
                               PLEX_EXTRAS="", SPOTIFY_CLIENT_ID="cid"):
            sync.run(Plex({}), lidarr, Spot(), FakeMB([]))
        self.assertEqual(len(saved), 1)

    def test_candidates_update_while_spotify_is_down(self):
        library = {"/m/a": L("Perfect", key="1"), "/m/b": L("Lover", key="2")}

        class Plex(FakePlex):
            def tracks(self):
                return library

        class Spot:
            def resolve(self, source):
                raise sync.SpotifyUnavailable("down")

        plex = Plex({"5": ("Wedding Reception", ["2"])})
        with tempfile.TemporaryDirectory() as d, \
                patch.multiple(sync, STATE=d, PLAYLISTS="Wedding DnA=Wedding Reception", NTFY_URL="",
                               CANDIDATES_PLAYLIST="Candidates", CANDIDATES_EXCLUDE=[]):
            with self.assertRaises(sync.SpotifyUnavailable):
                sync.run(plex, FakeLidarr(), Spot(), FakeMB([]),
                         ollama=FakeModel({"Perfect": "romantic", "Lover": "romantic"}))
        self.assertEqual(plex.lists["5"], ("Wedding Reception", ["2"]))
        self.assertEqual(plex.lists["9"], ("Candidates", ["1"]))       # Lover is already playing


SHIPPED = [
    ("Dean Martin", "A Winter Romance", "Baby It's Cold Outside", False),
    ("Dean Martin", "A Winter Romance", "Winter Wonderland", True),
    ("Seth MacFarlane", "Holiday for Swing!", "Baby, It’s Cold Outside", True),
    ("The Ronettes Various Artists", "A Christmas Gift for You From Phil Spector", "Sleigh Ride", True),
    ("Paul McCartney", "McCartney II", "Wonderful Christmastime", True),
    ("Mariah Carey", "Merry Christmas", "Jesus Born on This Day", False),
    ("Mariah Carey", "Merry Christmas", "Hark! The Herald Angels Sing/Gloria (In Excelsis Deo)", False),
    ("Mariah Carey", "Merry Christmas", "All I Want for Christmas Is You", True),
    ("Andy Williams", "The Andy Williams Christmas Album", "The First Noël", False),
    ("Andy Williams", "The Andy Williams Christmas Album", "Silent Night, Holy Night", True),
    ("Michael Bublé", "Christmas", "Silent Night", True),
    ("Michael Bublé", "Christmas", "Ave Maria", False),
    ("Mariah Carey", "Merry Christmas", "Silent Night", False),
    ("Elvis Presley", "Elvis’ Christmas Album", "(There'll Be) Peace in the Valley (For Me)", False),
    ("Elvis Presley", "Elvis’ Christmas Album", "Blue Christmas", True),
    ("Band Aid", "Do They Know It’s Christmas?", 'Do They Know It’s Christmas? (12" mix)', False),
    ("Band Aid", "Do They Know It’s Christmas?", "Do They Know It’s Christmas?", True),
    ("Ella Fitzgerald", "Ella Wishes You a Swinging Christmas", "White Christmas (alternative take)", False),
    ("Vince Guaraldi", "“A Charlie Brown Christmas” Featuring the Famous Peanuts Characters: Original Soundtrack",
     "Skating (original stereo mix)", True),
    ("Vince Guaraldi", "“A Charlie Brown Christmas” Featuring the Famous Peanuts Characters: Original Soundtrack",
     "Skating (#3, takes 4-6 / September 17, 1965)", False),
    ("Elvis Presley", "Elvis’ Christmas Album", "Blue Christmas [live 27 June 1968]", False),
]


class LibraryPlaylistTests(unittest.TestCase):
    def test_albums_includes_and_patterns(self):
        lib = {
            "/data/media/music/W/LC/01.flac": L("Last Christmas", "Wham!", "Last Christmas", key="1"),
            "/data/media/music/W/LC/02.flac": L("Everything She Wants", "Wham!", "Last Christmas", key="2"),
            "/data/media/music/D/WR/01.flac": L("Baby, It's Cold Outside", "Dean Martin", "A Winter Romance", key="3"),
            "/data/media/music/X/Y/01.flac": L("Santa Baby", "Someone", "Other", key="4"),
            "/data/media/music/X/Y/02.flac": L("Santa Monica", "Someone", "Other", key="5"),
            "/data/media/music/Clean Edits/x.flac": L("Christmas Song", "Z", "Clean Edits", key="6"),
        }
        specs = {
            "Classics": {"albums": [{"artist": "Dean Martin", "album": "A Winter Romance"},
                                    {"artist": "Wham!", "album": "Last Christmas", "title": "Last Christmas"}]},
            "All": {"include": ["Classics"], "match": r"\b(christmas|santa( claus|'s| baby))\b"},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            import json
            json.dump(specs, f)
            f.flush()
            with patch.object(sync, "LIBRARY_PLAYLISTS", f.name):
                loaded = sync.load_library_playlists()
        keys = lambda name: [lib[p]["key"] for p in sync.library_playlist_paths(loaded, name, lib)]
        self.assertEqual(keys("Classics"), ["3", "1"])
        self.assertEqual(keys("All"), ["3", "1", "4"])

    def test_excludes_drop_songs_but_keep_albums_listed(self):
        lib = {
            "/data/media/music/D/WR/01.flac": L("Baby, It’s Cold Outside", "Dean Martin", "A Winter Romance", key="1"),
            "/data/media/music/D/WR/02.flac": L("Let It Snow!", "Dean Martin", "A Winter Romance", key="2"),
            "/data/media/music/E/C/01.flac": L("O Holy Night", "Elvis Presley", "Christmas", key="3"),
            "/data/media/music/E/C/02.flac": L("Blue Christmas", "Elvis Presley", "Christmas", key="4"),
            "/data/media/music/E/W/01.flac": L("Baby, It's Cold Outside", "Ella Fitzgerald", "W", key="5"),
        }
        specs = {"All": {"albums": [{"artist": "Dean Martin", "album": "A Winter Romance"},
                                    {"artist": "Elvis", "album": "Christmas"},
                                    {"artist": "Ella", "album": "W"}],
                         "exclude_match": r"\b(holy night|christ\b)",
                         "exclude": [{"artist": "Dean Martin", "title": "Baby, It's Cold Outside"}]}}
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            import json
            json.dump(specs, f)
            f.flush()
            with patch.object(sync, "LIBRARY_PLAYLISTS", f.name):
                loaded = sync.load_library_playlists()
        self.assertEqual([lib[p]["key"] for p in sync.library_playlist_paths(loaded, "All", lib)], ["2", "4", "5"])

    def test_match_albums_off_matches_titles_only(self):
        lib = {f"/data/media/music/E/G/{i}.flac": L(title, "Elmo", "A Christmas Album", key=str(i))
               for i, title in enumerate(["Jingle Bells", "Filler", "Filler 2", "Filler 3", "Filler 4"])}
        for flag, want in ((True, 5), (False, 1)):
            specs = {"All": {"match_re": re.compile("christmas|jingle", re.I), "match_albums": flag}}
            self.assertEqual(len(sync.library_playlist_paths(specs, "All", lib)), want)

    def test_shipped_christmas_playlist_rules(self):
        specs = sync.load_library_playlists()
        lib = {f"/data/media/music/x/{i}.flac": L(title, artist, album, key=str(i)) for i, (artist, album, title, _) in enumerate(SHIPPED)}
        got = {lib[p]["key"] for p in sync.library_playlist_paths(specs, "Christmas", lib)}
        for i, (artist, _, title, keep) in enumerate(SHIPPED):
            self.assertEqual(str(i) in got, keep, f"{artist} - {title}")
        duets = sync.library_playlist_paths(specs, "Baby, It's Cold Outside", lib)
        self.assertEqual([lib[p]["artist"] for p in duets], ["Seth MacFarlane"])


if __name__ == "__main__":
    unittest.main()
