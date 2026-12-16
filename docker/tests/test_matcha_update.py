import importlib.util
import json
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("matcha_update", ROOT / "dockerfiles" / "matcha" / "update.py")
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


def version(project, identity, number, loader, games=("26.3",), dependencies=()):
    return {
        "project_id": project, "id": identity, "version_number": number,
        "loaders": [loader], "game_versions": list(games),
        "date_published": "2026-12-02T00:00:00Z", "version_type": "release",
        "dependencies": list(dependencies),
        "files": [{
            "filename": identity + ".zip", "primary": True,
            "url": "https://cdn.modrinth.com/" + identity, "size": 1,
            "hashes": {"sha1": "abc"},
        }],
    }


def required(project, identity=None):
    return {"project_id": project, "version_id": identity, "dependency_type": "required"}


class ResolverTests(unittest.TestCase):
    def setUp(self):
        resource = version(update.MATCHA, "rp", "1.12.10+rp", "minecraft")
        datapack = version(
            update.MATCHA, "dp", "1.12.10+dp", "datapack",
            dependencies=[required(update.MATCHA, "rp")],
        )
        self.api = {
            "project/" + update.MATCHA + "/version": [datapack, resource],
            "version/rp": resource,
            "project/easy-shulker-boxes/version": [
                version("shulkers", "shulkers-id", "26.3.4", "fabric", dependencies=[required("api")])
            ],
            "project/bundle-upgrade/version": [
                version("bundles", "bundles-id", "26.3.4", "fabric", dependencies=[required("api")])
            ],
            "project/api/version": [version("api", "api-id", "0.168.0", "fabric")],
            "project/distanthorizons/version": [version("dh", "dh-id", "3.4.0", "fabric")],
            "project/jade/version": [
                version("jade", "jade-id", "26.3.5", "fabric", dependencies=[required("api")])
            ],
            "project/lithium/version": [
                version("lith", "lith-id", "0.20.0", "fabric", dependencies=[required("api")])
            ],
            "project/ferrite-core/version": [version("ferrite", "ferrite-id", "8.2.0", "fabric")],
        }
        self.urls = {
            "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json": {
                "versions": [
                    {"id": "26.4", "type": "release", "releaseTime": "2026-12-20", "url": "game26.4"},
                    {"id": "26.3", "type": "release", "releaseTime": "2026-09-15", "url": "game26.3"},
                ]
            },
            "game26.3": {"javaVersion": {"majorVersion": 25}},
            "game26.4": {"javaVersion": {"majorVersion": 25}},
            "https://meta.fabricmc.net/v2/versions/loader/26.3": [
                {"loader": {"stable": False, "version": "0.21-beta"}},
                {"loader": {"stable": True, "version": "0.20.1"}},
            ],
        }

    def get(self, url):
        return self.api[url.removeprefix(update.API)] if url.startswith(update.API) else self.urls[url]

    def test_pair_is_exact_and_shared_required_dependencies_are_pinned_once(self):
        result = update.resolve(25, self.get)
        env = update.release_environment(result)
        self.assertEqual(result["minecraft"], "26.3")
        self.assertEqual(result["fabric_loader"], "0.20.1")
        self.assertEqual(env["RESOURCE_PACK"], "https://cdn.modrinth.com/rp")
        self.assertEqual(env["RESOURCE_PACK_SHA1"], "abc")
        self.assertEqual(env["MODRINTH_PROJECTS"].splitlines().count("api:api-id"), 1)
        self.assertIn("datapack:" + update.MATCHA + ":dp", env["MODRINTH_PROJECTS"])
        self.assertEqual(env["MODRINTH_DOWNLOAD_DEPENDENCIES"], "none")

    def test_new_minecraft_waits_until_all_mods_have_stable_compatible_builds(self):
        newer = version(
            update.MATCHA, "new-dp", "1.13+dp", "datapack", games=("26.4",),
            dependencies=[required(update.MATCHA, "new-rp")],
        )
        self.api["project/" + update.MATCHA + "/version"].insert(0, newer)
        result = update.resolve(25, self.get)
        self.assertEqual(result["minecraft"], "26.3")
        self.assertIn("easy-shulker-boxes", result["held_back"][0])

    def test_minecraft_advances_when_the_complete_set_is_available(self):
        for versions in self.api.values():
            if isinstance(versions, list):
                for item in versions:
                    item["game_versions"].append("26.4")
        self.api["version/rp"]["game_versions"].append("26.4")
        self.urls["https://meta.fabricmc.net/v2/versions/loader/26.4"] = [
            {"loader": {"stable": True, "version": "0.20.2"}}
        ]
        result = update.resolve(25, self.get)
        self.assertEqual(result["minecraft"], "26.4")
        self.assertEqual(result["fabric_loader"], "0.20.2")

    def test_mismatched_resource_pack_stops_resolution(self):
        self.api["version/rp"]["version_number"] = "1.12.9+rp"
        with self.assertRaisesRegex(RuntimeError, "matching pair"):
            update.resolve(25, self.get)

    def test_exact_required_dependency_must_also_be_stable_and_compatible(self):
        self.api["project/easy-shulker-boxes/version"][0]["dependencies"] = [required("api", "bad-api")]
        self.api["version/bad-api"] = version("api", "bad-api", "1-beta", "fabric")
        self.api["version/bad-api"]["version_type"] = "beta"
        with self.assertRaisesRegex(RuntimeError, "No complete stable"):
            update.resolve(25, self.get)

    def test_upstream_error_is_not_treated_as_an_absent_update(self):
        def unavailable(url):
            raise OSError("API unavailable")
        with self.assertRaisesRegex(OSError, "API unavailable"):
            update.resolve(25, unavailable)

    def test_missing_matcha_project_is_an_upstream_hold_but_other_404s_fail(self):
        def missing(path):
            def get(url):
                if url == update.API + path:
                    raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
                return self.get(url)
            return get
        with self.assertRaises(update.UpstreamHold):
            update.resolve(25, missing("project/" + update.MATCHA + "/version"))
        with self.assertRaises(urllib.error.HTTPError) as caught:
            update.resolve(25, missing("project/easy-shulker-boxes/version"))
        self.assertNotIsInstance(caught.exception, update.UpstreamHold)

    def test_optional_server_mods_share_dependencies_and_are_marked_client_optional(self):
        result = update.resolve(25, self.get)
        projects = update.release_environment(result)["MODRINTH_PROJECTS"].splitlines()
        self.assertEqual(result["client_optional"], ["dh", "jade", "lith", "ferrite"])
        self.assertIn("dh:dh-id", projects)
        self.assertEqual(projects.count("api:api-id"), 1)
        self.assertEqual(result["optional_skipped"], [])

    def test_optional_server_mods_never_hold_back_an_update(self):
        for key, versions in self.api.items():
            if isinstance(versions, list) and key != "project/jade/version":
                for item in versions:
                    item["game_versions"].append("26.4")
        self.api["version/rp"]["game_versions"].append("26.4")
        self.urls["https://meta.fabricmc.net/v2/versions/loader/26.4"] = [
            {"loader": {"stable": True, "version": "0.20.2"}}
        ]
        self.api["project/lithium/version"][0]["dependencies"] = [required("api", "old-api")]
        self.api["version/old-api"] = version("api", "old-api", "0.167.0", "fabric", games=("26.3", "26.4"))
        result = update.resolve(25, self.get)
        self.assertEqual(result["minecraft"], "26.4")
        self.assertEqual(result["client_optional"], ["dh", "ferrite"])
        self.assertEqual([s.split(":")[0] for s in result["optional_skipped"]], ["jade", "lithium"])
        self.assertIn("api:api-id", update.release_environment(result)["MODRINTH_PROJECTS"].splitlines())


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.world = self.data / "world"
        self.world.mkdir()
        (self.world / "level.dat").write_bytes(b"old-world")
        (self.world / "players").mkdir()
        (self.world / "players" / "player.dat").write_bytes(b"inventory")
        (self.data / "server.properties").write_text("level-name=world\n")
        self.old = {
            "minecraft": "26.3", "minecraft_release_time": "2026-09-15",
            "datapack": "1.12.9+dp", "datapack_published": "2026-10-31",
            "held_back": [],
        }
        self.new = {**self.old, "datapack": "1.12.10+dp", "datapack_published": "2026-12-02"}
        self.marker = self.data / ".matcha-release.json"
        self.marker.write_text(json.dumps(self.old))
        patcher = patch.object(update.shutil, "disk_usage", return_value=SimpleNamespace(free=10**15))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_update_backs_up_world_player_data_settings_and_previous_release_without_resetting(self):
        previous_archive = self.data / update.BACKUPS / "old-world"
        previous_archive.mkdir(parents=True)
        (previous_archive / "level.dat").write_bytes(b"older")
        update.prepare(self.data, self.new)
        archives = list((self.data / update.BACKUPS / "automatic").glob("*.tar"))
        self.assertEqual(len(archives), 1)
        with tarfile.open(archives[0]) as archive:
            self.assertEqual(archive.extractfile("world/players/player.dat").read(), b"inventory")
            self.assertEqual(archive.extractfile("world/level.dat").read(), b"old-world")
            self.assertIn("server.properties", archive.getnames())
            self.assertEqual(json.load(archive.extractfile(".matcha-release.json")), self.old)
            self.assertFalse(any(n.startswith(update.BACKUPS) for n in archive.getnames()))
        self.assertEqual((self.world / "level.dat").read_bytes(), b"old-world")
        self.assertEqual(json.loads(self.marker.read_text()), self.new)
        self.assertTrue(archives[0].with_suffix(".tar.sha256").exists())

    def test_unchanged_release_does_not_accumulate_backups(self):
        update.prepare(self.data, {**self.old, "optional_skipped": ["jade: no stable Fabric build"]})
        self.assertFalse((self.data / update.BACKUPS).exists())
        self.assertEqual((self.world / "level.dat").read_bytes(), b"old-world")

    def test_failed_backup_does_not_advance_the_release_marker(self):
        with patch.object(update.tarfile, "open", side_effect=OSError("disk error")):
            with self.assertRaisesRegex(OSError, "disk error"):
                update.prepare(self.data, self.new)
        self.assertEqual(json.loads(self.marker.read_text()), self.old)
        self.assertEqual((self.world / "level.dat").read_bytes(), b"old-world")

    def test_low_disk_space_blocks_update(self):
        with patch.object(update.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(RuntimeError, "disk space"):
                update.prepare(self.data, self.new)
        self.assertEqual(json.loads(self.marker.read_text()), self.old)

    def test_downgrades_are_refused_even_on_the_same_minecraft_version(self):
        self.marker.write_text(json.dumps(self.new))
        with self.assertRaisesRegex(RuntimeError, "Matcha downgrade"):
            update.prepare(self.data, self.old)

    def test_first_start_without_a_world_does_not_reset_or_invent_one(self):
        with tempfile.TemporaryDirectory() as empty:
            data = Path(empty)
            update.prepare(data, self.new)
            self.assertFalse((data / "world").exists())
            self.assertFalse((data / update.BACKUPS).exists())
            self.assertEqual(json.loads((data / ".matcha-release.json").read_text()), self.new)


class OfflineStartTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.release = {"minecraft": "26.3", "projects": ["datapack:M:dp", "mod:v"], "held_back": []}
        (self.data / ".matcha-release.json").write_text(json.dumps({**self.release, "held_back": ["x"]}))
        (self.data / "mods").mkdir()
        (self.data / "mods" / "mod.jar").write_bytes(b"jar")
        (self.data / ".modrinth-manifest.json").write_text(json.dumps(
            {"files": ["mods/mod.jar"], "projects": ["mod:v", "datapack:M:dp"]}))

    def test_matching_complete_install_starts_offline(self):
        update.installed_offline(self.data, self.release)

    def test_missing_file_or_other_release_holds(self):
        with self.assertRaises(update.UpstreamHold):
            update.installed_offline(self.data, {**self.release, "minecraft": "26.4"})
        (self.data / "mods" / "mod.jar").unlink()
        with self.assertRaises(update.UpstreamHold):
            update.installed_offline(self.data, self.release)

    def test_only_a_404_counts_as_unlisted(self):
        def raising(error):
            def get(url):
                raise error
            return get
        not_found = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        self.assertFalse(update.matcha_listed(raising(not_found)))
        self.assertTrue(update.matcha_listed(raising(OSError("down"))))
        self.assertTrue(update.matcha_listed(raising(urllib.error.HTTPError("u", 503, "x", {}, None))))
        self.assertTrue(update.matcha_listed(lambda url: {}))


class PublishTests(unittest.TestCase):
    def test_publishes_the_release_only_into_a_mounted_feed(self):
        release = {"minecraft": "26.3", "artifacts": []}
        with tempfile.TemporaryDirectory() as temp:
            feed = Path(temp)
            update.publish(feed / "missing", release)
            self.assertFalse((feed / "missing").exists())
            update.publish(feed, release)
            self.assertEqual(json.loads((feed / "matcha.json").read_text()), release)
            with patch.object(update, "atomic_json", side_effect=OSError("read-only")):
                update.publish(feed, {"minecraft": "27.1"})
            self.assertEqual(json.loads((feed / "matcha.json").read_text()), release)


class DistantHorizonsTests(unittest.TestCase):
    def test_caps_only_the_lod_thread_count(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            update.tune_distant_horizons(data)  # first start: DH hasn't written its config yet
            (data / "config").mkdir()
            config = data / "config" / "DistantHorizons.toml"
            config.write_text("[common.multiThreading]\n\tnumberOfThreads = 16\n\tthreadPriority = 5\n")
            update.tune_distant_horizons(data)
            self.assertEqual(config.read_text(),
                             "[common.multiThreading]\n\tnumberOfThreads = 4\n\tthreadPriority = 5\n")


if __name__ == "__main__":
    unittest.main()
