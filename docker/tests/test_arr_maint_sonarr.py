import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).parents[1] / "dockerfiles" / "arr-maint"
spec = importlib.util.spec_from_file_location("arr_maint", ROOT / "arr_maint.py")
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
with patch.dict(sys.modules, {"arr_maint": engine}):
    spec = importlib.util.spec_from_file_location("sonarr_rules", ROOT / "sonarr.py")
    sonarr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sonarr)

DOWNLOAD = "B44A289819657A5F4EBB669A196E984500997244"
GRAB = "[Almighty] Re:Zero kara Hajimeru Isekai Seikatsu S4 [BD 1920x1080 x264 FLAC][Multi Subs]"
BLURAY = {"quality": {"id": 7, "name": "Bluray-1080p"}}


def numbered_wrong(n):
    return {"path": f"/data/torrents/anime/tv/Season 4/[Almighty] ReZero S4 - {n:02d} [BD].mkv",
            "series": {"id": 149}, "episodes": [{"id": 900 + n, "seasonNumber": 1, "episodeNumber": n}],
            "quality": {"quality": {"id": 3}},
            "rejections": [{"reason": f"Episode 1x{n:02d} was not found in the grabbed release: {GRAB}"}]}


class SeasonPackTests(unittest.TestCase):
    def setUp(self):
        self.rows = [{"downloadId": DOWNLOAD, "seriesId": 149, "episodeId": 24112 + n, "quality": BLURAY,
                      "languages": [{"id": 8}], "episode": {"seasonNumber": 4, "episodeNumber": n}}
                     for n in (1, 2, 3)]
        self.cands = [numbered_wrong(n) for n in (1, 2, 3)]
        self.files = {}
        self.app = sonarr.App()
        self.app.wait = Mock()
        self.app.api = Mock(side_effect=self.api)

    def api(self, path, method="GET", body=None):
        if path.startswith("/manualimport?"):
            return self.cands
        if path == "/command":
            self.command = body
            self.files = {f["episodeIds"][0]: 7000 + f["episodeIds"][0] for f in body["files"]}
            return {"id": 1}
        if path.startswith("/episode/"):
            eid = int(path.rsplit("/", 1)[1])
            return {"episodeFileId": self.files.get(eid, 100 + eid)}
        raise AssertionError(path)

    def test_imports_each_file_into_the_same_numbered_episode_of_the_grabbed_season(self):
        with patch.object(sonarr, "DRY", False):
            done, problem = self.app.fix_import(self.rows, torrent=True)
        self.assertIsNone(problem)
        self.assertIn("season 4", done)
        self.assertEqual(self.command["importMode"], "copy")
        self.assertEqual([(f["path"][-12:], f["episodeIds"], f["quality"]) for f in self.command["files"]],
                         [(c["path"][-12:], [24112 + n], BLURAY) for n, c in zip((1, 2, 3), self.cands)])

    def test_refuses_when_file_numbers_differ_from_the_queued_episodes(self):
        self.cands[2] = numbered_wrong(4)
        self.assertIsNone(sonarr.App.season_pack(self.rows, self.cands))

    def test_refuses_duplicate_numbers_or_non_numbering_rejections(self):
        dup = [numbered_wrong(1), numbered_wrong(1), numbered_wrong(3)]
        self.assertIsNone(sonarr.App.season_pack(self.rows, dup))
        self.cands[0]["rejections"].append({"reason": "Not an upgrade for existing episode file(s)"})
        self.assertIsNone(sonarr.App.season_pack(self.rows, self.cands))

    def test_refuses_queue_spanning_two_seasons(self):
        self.rows[2]["episode"] = {"seasonNumber": 5, "episodeNumber": 3}
        self.assertIsNone(sonarr.App.season_pack(self.rows, self.cands))


class UnreadableFileTests(unittest.TestCase):
    def test_reports_unreadable_file_as_likely_corrupt_without_blocklisting(self):
        app = sonarr.App()
        app.api = Mock(return_value=[{"path": "/x.mkv", "rejections": [
            {"reason": "Unable to determine if file is a sample"}]}])
        app.remove = Mock()
        done, problem = app.fix_import([{"downloadId": "d", "seriesId": 181, "episodeId": 1}], torrent=False)
        self.assertIsNone(done)
        self.assertIn("likely corrupt", problem)
        app.remove.assert_not_called()


if __name__ == "__main__":
    unittest.main()
