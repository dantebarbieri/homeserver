import importlib.util
from pathlib import Path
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

    def import_list(self):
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
        class Lid:
            def import_list(self):
                return {"fields": [{"name": "accessToken", "value": "old"}, {"name": "refreshToken", "value": "r"},
                                   {"name": "expires", "value": "2999-01-01T00:00:00Z"}]}

            def version(self):
                return "3.1"

        seen = []

        def http(method, url, params=None, headers=None, body=None, **kw):
            if "renew" in url:
                seen.append(("renew", headers["User-Agent"]))
                return {"access_token": "new", "expires_in": 3600}
            seen.append(headers["Authorization"])
            raise sync.HTTPError(401, "api.spotify.com")

        with patch.object(sync, "http", http):
            with self.assertRaises(sync.SpotifyAuthError):
                sync.Spotify(Lid()).get("/me/playlists")
        self.assertEqual(seen, ["Bearer old", ("renew", "Lidarr/3.1"), "Bearer new"])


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


class RunTests(unittest.TestCase):
    def test_mirror_order_and_wanted(self):
        class Plex(FakePlex):
            def tracks(self):
                return {"/m/a": L("One", key="10"), "/m/b": L("Two", key="20")}

        class Spot:
            def resolve(self, source):
                return "P" * 22

            def tracks(self, pid):
                return [S("Two", sid="s2"), S("One", sid="s1"), S("Two", sid="s2b"), S("Gone", sid="s3", isrc="")]

        plex = Plex()
        lidarr = FakeLidarr()
        lidarr.import_list = lambda: {"name": "Spotify", "fields": [{"name": "playlistIds", "value": []}]}
        saved = []
        lidarr.save_import_list = saved.append
        with tempfile.TemporaryDirectory() as d, \
                patch.multiple(sync, STATE=d, PLAYLISTS="Wedding DnA=Wedding Reception", NTFY_URL=""):
            sync.run(plex, lidarr, Spot(), FakeMB([]))
            state = sync.load_state()
        self.assertEqual(plex.lists["9"], ("Wedding Reception", ["20", "10"]))
        self.assertEqual(list(state["wanted"]), ["s3"])
        self.assertEqual(state["wanted"]["s3"]["status"], "unresolved")
        self.assertEqual(saved[0]["fields"][0]["value"], ["P" * 22])


if __name__ == "__main__":
    unittest.main()
