from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.parse
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_update", ROOT / "dockerfiles" / name / "update.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


earth = load("earth")
cities = load("cities")
NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
MOJANG = {"versions": [
    {"id": "26.5-snapshot-1", "type": "snapshot", "url": "m/snap", "releaseTime": "2026-12-09T00:00:00Z"},
    {"id": "26.4", "type": "release", "url": "m/26.4", "releaseTime": "2026-12-08T00:00:00Z"},
    {"id": "26.3", "type": "release", "url": "m/26.3", "releaseTime": "2026-10-01T00:00:00Z"},
    {"id": "1.21.1", "type": "release", "url": "m/1.21.1", "releaseTime": "2024-08-08T00:00:00Z"},
]}


def github_release(number, published, suffix="", prerelease=False):
    tag = f"combined-{number}{suffix}"
    name = f"earth-platform-neoforge-combined-{number}.mrpack"
    return {"tag_name": tag, "draft": False, "prerelease": prerelease, "published_at": published,
            "assets": [{"name": name, "size": 3, "digest": "sha256:" + "ab" * 32,
                        "browser_download_url": f"https://github.com/pirut/earth-platform/releases/download/{tag}/{name}"}]}


def pack(game="1.21.1"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("modrinth.index.json", json.dumps(
            {"dependencies": {"minecraft": game, "neoforge": "21.1.259"}}))
    return buffer.getvalue()


class EarthUpdateTests(unittest.TestCase):
    def test_takes_the_newest_settled_combined_release(self):
        releases = [
            github_release(92, "2026-12-08T20:15:00Z"),         # too new
            github_release(91, "2026-12-06T15:00:00Z"),
            github_release(93, "2026-12-01T00:00:00Z", prerelease=True),
            github_release(94, "2026-12-01T00:00:00Z", suffix="-mc1.20.1"),
            github_release(89, "2026-11-01T00:00:00Z"),          # lacks the teleport fix
        ]
        release = earth.resolve(NOW, get_json=lambda url: releases)
        self.assertEqual((release["release"], release["tag"]), (91, "combined-91"))
        self.assertEqual(release["sha256"], "ab" * 32)

    def test_refuses_when_nothing_is_old_enough(self):
        releases = [github_release(92, "2026-12-08T20:15:00Z"), github_release(89, "2026-01-01T00:00:00Z")]
        with self.assertRaises(RuntimeError):
            earth.resolve(NOW, get_json=lambda url: releases)

    def test_pack_must_match_its_checksum_and_the_images_java(self):
        data = pack()
        release = {"tag": "combined-91", "file": "x.mrpack", "size": len(data),
                   "sha256": hashlib.sha256(data).hexdigest()}
        responses = {"https://piston-meta.mojang.com/mc/game/version_manifest_v2.json": MOJANG,
                     "m/1.21.1": {"javaVersion": {"majorVersion": 21}}}
        checked = earth.check_pack(data, release, 21, get_json=responses.__getitem__)
        self.assertEqual((checked["minecraft"], checked["neoforge"]), ("1.21.1", "21.1.259"))
        with self.assertRaisesRegex(RuntimeError, "Java 21"):
            earth.check_pack(data, release, 17, get_json=responses.__getitem__)
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            earth.check_pack(data, {**release, "sha256": "0" * 64}, 21, get_json=responses.__getitem__)

    def test_start_refuses_a_downgrade_and_publishes_the_pack(self):
        with tempfile.TemporaryDirectory() as root:
            data, feed = Path(root) / "data", Path(root) / "feed"
            data.mkdir()
            feed.mkdir()
            earth.prepare(data, {"release": 91, "tag": "combined-91"})
            with self.assertRaisesRegex(RuntimeError, "Refusing"):
                earth.prepare(data, {"release": 90, "tag": "combined-90"})
            source = Path(root) / "x.mrpack"
            source.write_bytes(b"pack")
            earth.publish(feed, source)
            self.assertEqual((feed / "earth.mrpack").read_bytes(), b"pack")


def builds(*channels):
    return [{"id": 300 - i, "channel": channel,
             "downloads": {"server:default": {"name": f"paper-{300 - i}.jar", "checksums": {"sha256": "c" * 64}}}}
            for i, channel in enumerate(channels)]


def plugin_versions(*entries):
    return [{"project_id": project, "id": identity, "version_number": identity, "version_type": kind,
             "game_versions": list(games), "loaders": ["paper"]} for project, identity, kind, games in entries]


class CitiesUpdateTests(unittest.TestCase):
    def fake(self, paper_builds, multiverse, viaversion):
        responses = {
            cities.PAPER: {"versions": {"26.4": ["26.4", "26.4-rc-1"], "26.3": ["26.3"]}},
            cities.MOJANG: MOJANG,
            "m/26.4": {"javaVersion": {"majorVersion": 25}},
            "m/26.3": {"javaVersion": {"majorVersion": 25}},
        }
        for name, found in paper_builds.items():
            responses[f"{cities.PAPER}/versions/{name}/builds"] = found
            responses[f"{cities.PAPER}/versions/{name}"] = {"version": {"java": {"version": {"minimum": 25}}}}

        def get(url):
            if url.startswith(cities.MODRINTH):
                parsed = urllib.parse.urlparse(url)
                game = json.loads(urllib.parse.parse_qs(parsed.query)["game_versions"][0])[0]
                found = multiverse if "multiverse-core" in parsed.path else viaversion
                return [v for v in found if game in v["game_versions"]]
            return responses[url]
        return get

    def test_holds_back_versions_without_a_stable_paper_build_or_multiverse(self):
        multiverse = plugin_versions(("MV", "mv-pre", "beta", ["26.4"]), ("MV", "mv-582", "release", ["26.3"]))
        viaversion = plugin_versions(("VIA", "via-beta", "beta", ["26.3", "26.4"]),
                                     ("VIA", "via-old", "alpha", ["26.3"]))
        get = self.fake({"26.4": builds("ALPHA"), "26.3": builds("BETA", "STABLE", "STABLE")},
                        multiverse, viaversion)
        release = cities.resolve(25, get_json=get)
        self.assertEqual((release["minecraft"], release["paper_build"]), ("26.3", 299))
        self.assertEqual(release["plugins"], [
            {"project": "MV", "id": "mv-582", "version": "mv-582", "type": "release"},
            {"project": "VIA", "id": "via-beta", "version": "via-beta", "type": "beta"}])
        self.assertEqual(cities.release_environment(release)["MODRINTH_PROJECTS"], "MV:mv-582\nVIA:via-beta")

        # Paper goes stable, but Multiverse only has a pre-release for 26.4.
        get = self.fake({"26.4": builds("STABLE"), "26.3": builds("STABLE")}, multiverse, viaversion)
        self.assertEqual(cities.resolve(25, get_json=get)["minecraft"], "26.3")

        multiverse.append(plugin_versions(("MV", "mv-590", "release", ["26.4"]))[0])
        release = cities.resolve(25, get_json=get)
        self.assertEqual(release["minecraft"], "26.4")
        self.assertEqual(release["minecraft_release_time"], "2026-12-08T00:00:00Z")
        with self.assertRaisesRegex(RuntimeError, "No Minecraft release"):
            cities.resolve(21, get_json=get)

    def test_viaversion_is_optional(self):
        get = self.fake({"26.4": builds("ALPHA"), "26.3": builds("STABLE")},
                        plugin_versions(("MV", "mv", "release", ["26.3"])), [])
        self.assertEqual([p["project"] for p in cities.resolve(25, get_json=get)["plugins"]], ["MV"])

    def test_dh_support_artifact_must_hold_one_jar(self):
        def artifact(*names):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                for name in names:
                    archive.writestr(name, b"jar")
            return buffer.getvalue()

        self.assertEqual(cities.dh_support(artifact("build/libs/DistantHorizonsSupport-0.16.0-SNAPSHOT.jar")),
                         ("DistantHorizonsSupport-0.16.0-SNAPSHOT.jar", b"jar"))
        with self.assertRaises(RuntimeError):
            cities.dh_support(artifact("a/DistantHorizonsSupport-1.jar", "b/DistantHorizonsSupport-2.jar"))

    def test_start_refuses_a_downgrade_and_replaces_old_dh_support_jars(self):
        with tempfile.TemporaryDirectory() as root:
            home, data = Path(root) / "home", Path(root) / "data"
            (home / "plugins").mkdir(parents=True)
            (data / "plugins").mkdir(parents=True)
            (home / "plugins" / "DistantHorizonsSupport-0.17.jar").write_bytes(b"new")
            (data / "plugins" / "DistantHorizonsSupport-0.16.0-SNAPSHOT.jar").write_bytes(b"old")
            (data / "plugins" / "multiverse-core-5.8.2.jar").write_bytes(b"mv")
            newer = {"minecraft": "26.4", "minecraft_release_time": "2026-12-08T00:00:00Z"}
            cities.prepare(data, newer)
            with self.assertRaisesRegex(RuntimeError, "Refusing"):
                cities.prepare(data, {"minecraft": "26.3", "minecraft_release_time": "2026-10-01T00:00:00Z"})
            with patch.object(cities.os, "chown", create=True) as chown:
                cities.install_dh_support(home, data, 1000, 1000)
            chown.assert_called_once_with(data / "plugins" / "DistantHorizonsSupport-0.17.jar", 1000, 1000)
            self.assertEqual(sorted(p.name for p in (data / "plugins").iterdir()),
                             ["DistantHorizonsSupport-0.17.jar", "multiverse-core-5.8.2.jar"])


if __name__ == "__main__":
    unittest.main()
