import base64
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import zipfile

import yaml


ROOT = Path(__file__).resolve().parents[1]
PORTAL_DIR = ROOT / "dockerfiles" / "minecraft-portal"
spec = importlib.util.spec_from_file_location("minecraft_portal", PORTAL_DIR / "portal.py")
portal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portal)

PNG = b"\x89PNG\r\n\x1a\n" + b"icon"
GAME = "26.3"


def version(project, ident, loaders=("fabric",), games=(GAME,), deps=(), date="2026-12-01", kind="release"):
    return {
        "project_id": project, "id": ident, "name": f"{project} {ident}", "version_number": ident,
        "loaders": list(loaders), "game_versions": list(games), "date_published": date,
        "version_type": kind, "status": "listed", "dependencies": list(deps),
        "files": [{"filename": f"{project}-{ident}.jar", "primary": True, "size": 10,
                   "url": f"https://cdn.modrinth.com/data/{project}/versions/{ident}/{project}.jar",
                   "hashes": {"sha1": "1" * 40, "sha512": "5" * 128}}],
    }


def dep(project, kind="required", version_id=None):
    return {"project_id": project, "version_id": version_id, "dependency_type": kind}


class FakeModrinth:
    """Answers the Modrinth and Fabric Meta URLs the portal asks for."""

    def __init__(self, versions, projects=(), blobs=None):
        self.versions = versions  # project id or slug -> list of versions
        self.projects = {p["id"]: p for p in projects}
        self.blobs = blobs or {}
        self.calls = []

    def json(self, url, ttl=3600):
        self.calls.append(url)
        if url.startswith(portal.FABRIC_META):
            return [{"loader": {"version": "0.18.1", "stable": True}}]
        path, _, query = url[len(portal.MODRINTH):].partition("?")
        parts = [urllib.parse.unquote(p) for p in path.split("/")]
        if parts[0] == "projects":
            ids = json.loads(urllib.parse.parse_qs(query)["ids"][0])
            found = [p for p in self.projects.values() if p["id"] in ids or p["slug"] in ids]
            return found
        if parts[0] == "project" and parts[2] == "version":
            if parts[1] not in self.versions:
                raise urllib.error.HTTPError(url, 404, "Not found", {}, None)
            return self.versions[parts[1]]
        if parts[0] == "version":
            return next(v for vs in self.versions.values() for v in vs if v["id"] == parts[1])
        raise AssertionError(url)

    def bytes(self, url, limit):
        return self.blobs[url]


def project(ident, slug, client_side="required"):
    return {"id": ident, "slug": slug, "title": slug.title(), "project_type": "mod",
            "icon_url": f"https://cdn.modrinth.com/data/{ident}/icon.png",
            "description": f"{slug} summary", "client_side": client_side}


def read_nbt(data):
    """A small reader for the uncompressed compound servers_dat writes."""
    stream = io.BytesIO(data)

    def string():
        (length,) = struct.unpack(">H", stream.read(2))
        return stream.read(length).decode()

    def payload(tag):
        if tag == 1:
            return stream.read(1)[0]
        if tag == 8:
            return string()
        if tag == 9:
            kind = stream.read(1)[0]
            (count,) = struct.unpack(">i", stream.read(4))
            return [payload(kind) for _ in range(count)]
        if tag == 10:
            out = {}
            while (child := stream.read(1)[0]) != 0:
                key = string()
                out[key] = payload(child)
            return out
        raise AssertionError(tag)

    assert stream.read(1)[0] == 10
    string()
    value = payload(10)
    assert stream.read() == b""
    return value


CONFIG = {
    "title": "Test servers",
    "index_hosts": ["minecraft.example"],
    "servers": [
        {"id": "matcha", "name": "Matcha", "tagline": "Tea", "hosts": ["matcha.example"],
         "address": "matcha.example", "internal": "matcha", "port": 25565,
         "source": {"type": "matcha-feed", "path": "matcha.json"}, "description": "Survival.",
         "memory": {"base": 4, "heavy": 6}, "addons": "*", "exclude": ["shulkerboxtooltip"],
         "recommended": ["sodium", "lithium"], "shaders": "*"},
        {"id": "cities", "name": "Cities", "tagline": "Towns", "hosts": ["cities.example"],
         "address": "cities.example", "internal": "cities", "port": 25565,
         "source": {"type": "vanilla", "feed": "cities.json", "addon_loader": "fabric"},
         "description": "Cities.", "addons": ["sodium", "zoomify", "ok-zoomer"], "shaders": ["photon"]},
        {"id": "earth", "name": "Earth", "tagline": "World", "hosts": ["mc.example"],
         "address": "mc.example", "internal": "earth", "port": 25565,
         "source": {"type": "mrpack", "path": "earth.mrpack"},
         "description": "Earth.", "addons": ["sodium", "lithium"], "shaders": []},
    ],
    "groups": ["Performance", "Quality of life"],
    "addons": {
        "sodium": {"name": "Sodium", "group": "Performance", "summary": "Fast"},
        "lithium": {"name": "Lithium", "group": "Performance", "summary": "Logic"},
        "fabric-api": {"name": "Fabric API", "group": "Performance", "summary": "API"},
        "zoomify": {"name": "Zoomify", "group": "Quality of life", "summary": "Zoom", "exclusive": "zoom"},
        "ok-zoomer": {"name": "Ok Zoomer", "group": "Quality of life", "summary": "Zoom", "exclusive": "zoom"},
        "shulkerboxtooltip": {"name": "SBT", "group": "Quality of life", "summary": "Boxes"},
        "iris": {"name": "Iris", "group": "Performance", "summary": "Shaders"},
        "distanthorizons": {"name": "Distant Horizons", "group": "Performance", "summary": "Far"},
    },
    "shaders": {"photon": {"name": "Photon", "summary": "Pretty"}, "bsl": {"name": "BSL", "summary": "Classic"}},
    "presets": {"performance": ["sodium", "lithium", "shulkerboxtooltip"]},
}

RELEASE = {
    "minecraft": GAME, "fabric_loader": "0.18.1", "datapack": "1.12.10+dp",
    "resource_pack": {"filename": "matcha-rp.zip"},
    "artifacts": [
        {"project": "API", "version": "0.168", "file": version("API", "a")["files"][0]},
        {"project": "SHULK", "version": "1.0", "file": version("SHULK", "s")["files"][0]},
        {"project": "SRV", "version": "2.0", "file": version("SRV", "x")["files"][0]},
        {"project": "MATCHA", "version": "1.12.10+dp",
         "file": {**version("MATCHA", "dp")["files"][0], "filename": "matcha-dp.zip"}},
        {"project": "MATCHA", "version": "1.12.10+rp",
         "file": {**version("MATCHA", "rp")["files"][0], "filename": "matcha-rp.zip"}},
    ],
}


def earth_mrpack(release=90):
    index = {
        "formatVersion": 1, "game": "minecraft", "versionId": f"combined-{release}", "name": "Earth Platform",
        "dependencies": {"minecraft": "1.21.1", "neoforge": "21.1.200"},
        "files": [
            {"path": "mods/sodium.jar", "hashes": {"sha1": "a", "sha512": "b"},
             "env": {"client": "required", "server": "unsupported"},
             "downloads": ["https://cdn.modrinth.com/data/SODIUM/versions/1/sodium.jar"], "fileSize": 1},
            {"path": "mods/earth.jar", "hashes": {"sha1": "a", "sha512": "b"},
             "env": {"client": "required", "server": "required"},
             "downloads": ["https://github.com/pirut/earth.jar"], "fileSize": 1},
            {"path": "mods/server-only.jar", "hashes": {"sha1": "a", "sha512": "b"},
             "env": {"client": "unsupported", "server": "required"},
             "downloads": ["https://cdn.modrinth.com/data/SRVONLY/versions/1/s.jar"], "fileSize": 1},
            {"path": "shaderpacks/photon.zip", "hashes": {"sha1": "a", "sha512": "b"},
             "downloads": ["https://cdn.modrinth.com/data/PHOTON/versions/1/photon.zip"], "fileSize": 1},
        ],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("modrinth.index.json", json.dumps(index))
        archive.writestr("overrides/mods/bundled.jar", b"jar")
        archive.writestr("overrides/config/earth.toml", b"x=1")
        archive.writestr("overrides/servers.dat", b"theirs")
        archive.writestr("client-overrides/options.txt", b"fov:1")
        archive.writestr("server-overrides/server.properties", b"secret")
        archive.writestr("../evil.txt", b"no")
    return buffer.getvalue()


class PortalTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.feed, self.cache = root / "feed", root / "cache"
        self.feed.mkdir()
        (self.feed / "matcha.json").write_text(json.dumps(RELEASE))
        (self.feed / "cities.json").write_text(json.dumps({"minecraft": GAME, "paper_build": 273}))
        (self.feed / "earth.mrpack").write_bytes(earth_mrpack())
        self.fetch = FakeModrinth(
            versions={
                "sodium": [version("SODIUM", "s2", date="2026-12-02"), version("SODIUM", "s1"),
                           version("SODIUM", "sn", loaders=("neoforge",), games=("1.21.1",))],
                "lithium": [version("LITH", "l1", deps=[dep("API")]),
                            version("LITH", "ln", loaders=("neoforge",), games=("1.21.1",))],
                "zoomify": [version("ZOOM", "z1")],
                "ok-zoomer": [version("OKZ", "o1")],
                "iris": [version("IRIS", "i1", deps=[dep("SODIUM", version_id="s1")])],
                "API": [version("API", "a")],
                "fabric-api": [version("API", "a")],
                "SODIUM": [version("SODIUM", "s2", date="2026-12-02"), version("SODIUM", "s1")],
                "photon": [version("PHOTON", "p1", loaders=("iris",), games=("26.1",))],
                "bsl": [version("BSL", "b1", loaders=("iris",), games=("26.1",))],
            },
            projects=[project("API", "fabric-api"), project("SHULK", "easy-shulker-boxes"),
                      project("SRV", "server-thing", client_side="unsupported"), project("SODIUM", "sodium")],
        )
        self.status = {
            "description": {"text": "Hi ", "extra": [{"text": "there", "color": "green"}]},
            "version": {"name": GAME, "protocol": 800},
            "players": {"online": 1, "max": 8, "sample": [{"name": "DanteVB"}, {"name": "<b>bad</b>"}]},
            "favicon": "data:image/png;base64," + base64.b64encode(PNG).decode(),
        }
        self.containers = {}
        self.portal = portal.Portal(
            CONFIG, fetch=self.fetch, cache=self.cache, feed=self.feed,
            ping=lambda host, port: self.status,
            query=lambda host, port: ({"plugins": "Paper on Bukkit 26.3: Multiverse 5; ViaVersion 5"},
                                      ["DanteVB", "Friend"]),
            docker=lambda name: self.containers.get(name))
        self.server = self.portal.servers

    def pack(self, server, addons=(), shaders=()):
        name, data = self.portal.build(self.server[server], list(addons), list(shaders))
        archive = zipfile.ZipFile(io.BytesIO(data))
        return name, archive, json.loads(archive.read("modrinth.index.json"))


class ProtocolTests(unittest.TestCase):
    def test_varints_round_trip_including_negative_protocol(self):
        for value in (0, 1, 127, 128, 25565, 2**31 - 1, -1):
            data = io.BytesIO(portal.write_varint(value))
            self.assertEqual(portal.read_varint(data.read), value)
        self.assertEqual(portal.write_varint(-1), b"\xff\xff\xff\xff\x0f")

    def test_full_stat_reads_values_and_players(self):
        data = (b"\x00" + b"\x00\x00\x00\x01" + b"splitnum\x00\x80\x00"
                + b"hostname\x00A MOTD\x00plugins\x00Paper: A 1; B 2\x00numplayers\x002\x00\x00"
                + b"\x01player_\x00\x00" + b"Alex\x00Steve\x00\x00")
        stat, players = portal.parse_full_stat(data)
        self.assertEqual(stat["plugins"], "Paper: A 1; B 2")
        self.assertEqual(stat["numplayers"], "2")
        self.assertEqual(players, ["Alex", "Steve"])
        self.assertEqual(portal.parse_plugins(stat["plugins"]), ("Paper", ["A 1", "B 2"]))
        self.assertEqual(portal.parse_plugins("Fabric"), ("Fabric", []))

    def test_motd_renders_legacy_codes_and_components_safely(self):
        html = portal.motd_html("§a§lMatcha§r <x>\nline")
        self.assertIn('<span style="color:#55FF55;font-weight:700">Matcha</span>', html)
        self.assertIn("&lt;x&gt;<br>line", html)
        component = {"text": "", "extra": [{"text": "Hi", "color": "#123456", "italic": True},
                                           {"text": "bad", "color": "red;background:url(x)"}]}
        html = portal.motd_html(component)
        self.assertIn('<span style="color:#123456;font-style:italic">Hi</span>', html)
        self.assertIn("bad", html)
        self.assertNotIn("url(", html)
        self.assertEqual(portal.motd_text(component), "Hibad")

    def test_servers_dat_has_one_entry_that_accepts_the_resource_pack(self):
        data = portal.servers_dat([{"name": "Matcha", "ip": "matcha.danteb.com", "icon": "aWNvbg=="}])
        self.assertEqual(read_nbt(data), {"servers": [
            {"name": "Matcha", "ip": "matcha.danteb.com", "icon": "aWNvbg==", "acceptTextures": 1}]})
        plain = read_nbt(portal.servers_dat([{"name": "A", "ip": "b", "icon": None}]))
        self.assertNotIn("icon", plain["servers"][0])

    def test_shipped_config_loads(self):
        config = portal.load_config(PORTAL_DIR / "servers.json")
        sources = {s["id"]: s["source"] for s in config["servers"]}
        self.assertEqual(sources["earth"], {"type": "mrpack", "path": "earth.mrpack"})
        self.assertEqual(sources["cities"]["feed"], "cities.json")


class BaseTests(PortalTestCase):
    def test_matcha_feed_keeps_client_jars_and_lists_server_only_mods(self):
        base = self.portal.base(self.server["matcha"])
        self.assertEqual([f["path"] for f in base["files"]],
                         ["mods/API-a.jar", "mods/SHULK-s.jar"])
        self.assertEqual(base["projects"], {"API", "SHULK"})
        self.assertEqual([m["name"] for m in base["server_mods"]], ["Server-Thing"])
        self.assertEqual(base["dependencies"], {"minecraft": GAME, "fabric-loader": "0.18.1"})
        self.assertIs(self.portal.base(self.server["matcha"]), base)

    def test_matcha_without_a_published_release_explains_itself(self):
        (self.feed / "matcha.json").unlink()
        with self.assertRaisesRegex(portal.PortalError, "hasn't published"):
            self.portal.base(self.server["matcha"])

    def test_optional_server_mods_stay_out_of_the_pack_and_pin_the_add_on(self):
        dh = version("DH", "dh-srv")
        self.fetch.versions["distanthorizons"] = [version("DH", "dh-new", date="2026-12-09"), dh]
        self.fetch.projects["DH"] = project("DH", "distanthorizons", client_side="optional")
        release = {**RELEASE, "client_optional": ["DH"], "artifacts": RELEASE["artifacts"] + [
            {"project": "DH", "id": "dh-srv", "version": "dh-srv", "file": dh["files"][0]}]}
        (self.feed / "matcha.json").write_text(json.dumps(release))
        matcha = self.server["matcha"]
        base = self.portal.base(matcha)
        self.assertEqual(base["projects"], {"API", "SHULK"})
        self.assertEqual([m["name"] for m in base["supported"]], ["Distanthorizons"])
        option = next(a for a in self.portal.addon_options(matcha)["addons"] if a["id"] == "distanthorizons")
        self.assertEqual((option["version"], option["server"], option["included"]), ("dh-srv", True, False))
        versions, _ = self.portal.resolve(matcha, base, ["distanthorizons"])
        self.assertEqual([v["id"] for v in versions], ["dh-srv"])

    def test_earth_mrpack_base_reads_the_index_and_bundled_mods(self):
        base = self.portal.base(self.server["earth"])
        self.assertEqual(base["loader"], "neoforge")
        self.assertEqual(base["minecraft"], "1.21.1")
        self.assertEqual({f["path"] for f in base["files"]},
                         {"mods/sodium.jar", "mods/earth.jar", "shaderpacks/photon.zip"})
        self.assertEqual(base["projects"], {"SODIUM", "PHOTON"})
        names = [m["name"] for m in base["mods"]]
        self.assertIn("Sodium", names)
        self.assertIn("bundled.jar", names)
        self.assertEqual(base["extras"], [{"label": "Shaderpacks", "value": "photon.zip"}])
        self.assertEqual(len(list(self.cache.glob("mrpack-*.mrpack"))), 1)

    def test_servers_publish_new_releases_to_the_feed(self):
        self.assertEqual(self.portal.base(self.server["cities"])["minecraft"], GAME)
        earth = self.portal.base(self.server["earth"])
        (old,) = self.cache.glob("mrpack-*.mrpack")
        (self.feed / "cities.json").write_text(json.dumps({"minecraft": "26.4", "paper_build": 2}))
        (self.feed / "earth.mrpack").write_bytes(earth_mrpack(release=91))
        self.assertEqual(self.portal.base(self.server["cities"])["minecraft"], "26.4")
        newer = self.portal.base(self.server["earth"])
        self.assertIsNot(newer, earth)
        self.assertEqual(newer["version"], "combined-91")
        # A build that started before the update can still read the old pack for a while.
        self.assertTrue(old.exists())
        os.utime(old, (0, 0))
        (self.feed / "earth.mrpack").write_bytes(earth_mrpack(release=92))
        self.portal.base(self.server["earth"])
        self.assertFalse(old.exists())

    def test_a_missing_or_corrupt_published_pack_explains_itself(self):
        (self.feed / "earth.mrpack").unlink()
        with self.assertRaisesRegex(portal.PortalError, "hasn't published"):
            self.portal.base(self.server["earth"])
        (self.feed / "earth.mrpack").write_bytes(b"not a zip")
        with self.assertRaises(portal.PortalError):
            self.portal.base(self.server["earth"])


class AddonTests(PortalTestCase):
    def test_options_mark_included_and_unavailable_and_trim_presets(self):
        options = self.portal.addon_options(self.server["matcha"])
        by_id = {a["id"]: a for a in options["addons"]}
        self.assertNotIn("shulkerboxtooltip", by_id)
        self.assertTrue(by_id["fabric-api"]["included"])
        self.assertTrue(by_id["sodium"]["available"])
        self.assertEqual(by_id["sodium"]["version"], "s2")
        self.assertEqual(options["presets"]["recommended"], ["sodium", "lithium"])
        self.assertEqual(options["presets"]["performance"], ["sodium", "lithium"])
        shader = options["shaders"][0]
        self.assertTrue(shader["available"])
        self.assertTrue(shader["untagged"])

    def test_earth_add_ons_use_neoforge_and_skip_what_the_pack_has(self):
        options = self.portal.addon_options(self.server["earth"])
        by_id = {a["id"]: a for a in options["addons"]}
        self.assertTrue(by_id["sodium"]["included"])
        self.assertEqual(by_id["lithium"]["version"], "ln")

    def test_parse_choice_validates_against_the_server_allow_list(self):
        matcha, cities = self.server["matcha"], self.server["cities"]
        self.assertEqual(self.portal.parse_choice(cities, "zoomify,sodium,,sodium", "photon"),
                         (["sodium", "zoomify"], ["photon"]))
        self.assertEqual(self.portal.parse_choice(matcha, "", "photon,bsl,photon")[1], ["photon", "bsl"])
        for addons, shader, message in (("lithium", "", "Unknown add-ons"),
                                        ("zoomify,ok-zoomer", "", "only one zoom"),
                                        ("sodium", "photon,bsl", "Unknown shaders: bsl")):
            with self.subTest(addons=addons), self.assertRaisesRegex(portal.PortalError, message):
                self.portal.parse_choice(cities, addons, shader)
        with self.assertRaisesRegex(portal.PortalError, "Unknown add-ons"):
            self.portal.parse_choice(matcha, "shulkerboxtooltip", "")

    def test_resolve_adds_dependencies_once_and_skips_the_base(self):
        base = self.portal.base(self.server["matcha"])
        versions, shaders = self.portal.resolve(self.server["matcha"], base, ["lithium", "sodium"], ["photon"])
        # Lithium's Fabric API is already in the pack; Iris pins Sodium s1, but Sodium s2 was picked first.
        self.assertEqual([v["id"] for v in versions], ["l1", "s2", "i1"])
        self.assertEqual([s["id"] for s in shaders], ["p1"])
        # Iris only comes along with a shader.
        versions, shaders = self.portal.resolve(self.server["matcha"], base, ["sodium"])
        self.assertEqual(([v["id"] for v in versions], shaders), (["s2"], []))

    def test_resolve_follows_pinned_dependencies_and_rejects_incompatibilities(self):
        base = self.portal.base(self.server["cities"])
        versions, _ = self.portal.resolve(self.server["cities"], base, [], ["photon"])
        self.assertEqual([v["id"] for v in versions], ["i1", "s1"])
        self.fetch.versions["zoomify"] = [version("ZOOM", "z2", deps=[dep("SODIUM", "incompatible")])]
        with self.assertRaisesRegex(portal.PortalError, "doesn't work"):
            self.portal.resolve(self.server["cities"], base, ["zoomify", "sodium"])

    def test_missing_build_names_the_add_on(self):
        base = self.portal.base(self.server["cities"])
        self.fetch.versions["sodium"] = [version("SODIUM", "old", games=("1.20",))]
        with self.assertRaisesRegex(portal.PortalError, "Sodium has no fabric build for Minecraft 26.3"):
            self.portal.resolve(self.server["cities"], base, ["sodium"])

    def test_shader_preview_prefers_the_featured_modrinth_image(self):
        gallery = [{"url": "https://cdn.modrinth.com/a.png", "featured": False, "ordering": 0, "title": "A"},
                   {"url": "https://evil.example/b.png", "featured": True, "ordering": 0},
                   {"url": "https://cdn.modrinth.com/c.png", "featured": True, "ordering": 5, "title": "C"}]
        self.assertEqual(portal.preview({"gallery": gallery}), {"url": "https://cdn.modrinth.com/c.png", "title": "C"})
        self.assertIsNone(portal.preview({"gallery": gallery[1:2]}))


class BuildTests(PortalTestCase):
    def test_vanilla_pack_with_add_ons_gets_fabric_icon_server_and_shader(self):
        name, archive, index = self.pack("cities", ["sodium"], ["photon"])
        self.assertEqual(name, "Cities.mrpack")
        self.assertEqual(index["dependencies"], {"minecraft": GAME, "fabric-loader": "0.18.1"})
        self.assertEqual([f["path"] for f in index["files"]],
                         ["mods/SODIUM-s2.jar", "mods/IRIS-i1.jar", "shaderpacks/PHOTON-p1.jar"])
        self.assertTrue(all(f["env"] == {"client": "required", "server": "unsupported"} for f in index["files"]))
        self.assertEqual(index["versionId"], GAME + "+custom")
        self.assertIn("Extras: Sodium, Photon", index["summary"])
        self.assertEqual(archive.read("icon.png"), PNG)
        self.assertEqual(archive.read("overrides/config/iris.properties"),
                         b"enableShaders=true\nshaderPack=PHOTON-p1.jar\n")
        servers = read_nbt(archive.read("overrides/servers.dat"))["servers"]
        self.assertEqual(servers[0]["ip"], "cities.example")
        self.assertEqual(base64.b64decode(servers[0]["icon"]), PNG)

    def test_plain_vanilla_pack_stays_vanilla(self):
        _, archive, index = self.pack("cities")
        self.assertEqual(index["dependencies"], {"minecraft": GAME})
        self.assertEqual(index["files"], [])
        self.assertNotIn("overrides/config/iris.properties", archive.namelist())

    def test_earth_pack_keeps_its_overrides_but_uses_our_server_list(self):
        _, archive, index = self.pack("earth", ["lithium"])
        names = set(archive.namelist())
        self.assertIn("mods/LITH-ln.jar", [f["path"] for f in index["files"]])
        self.assertNotIn("mods/server-only.jar", [f["path"] for f in index["files"]])
        self.assertEqual(index["dependencies"], {"minecraft": "1.21.1", "neoforge": "21.1.200"})
        self.assertTrue({"overrides/mods/bundled.jar", "overrides/config/earth.toml",
                         "client-overrides/options.txt"} <= names)
        self.assertFalse(names & {"server-overrides/server.properties", "../evil.txt"})
        self.assertEqual(read_nbt(archive.read("overrides/servers.dat"))["servers"][0]["name"], "Earth")

    def test_several_shaders_ship_and_the_first_starts_on(self):
        _, archive, index = self.pack("matcha", [], ["bsl", "photon"])
        paths = [f["path"] for f in index["files"]]
        self.assertEqual([p for p in paths if p.startswith("shaderpacks/")],
                         ["shaderpacks/BSL-b1.jar", "shaderpacks/PHOTON-p1.jar"])
        self.assertEqual(archive.read("overrides/config/iris.properties"),
                         b"enableShaders=true\nshaderPack=BSL-b1.jar\n")

    def test_icon_falls_back_to_the_configured_file(self):
        self.portal.ping = lambda host, port: (_ for _ in ()).throw(OSError("down"))
        path = Path(self.tmp.name) / "cities.png"
        path.write_bytes(b"fallback")
        self.assertIsNone(self.portal.icon(self.server["cities"]))
        self.server["cities"]["icon"] = str(path)
        self.assertEqual(self.portal.icon(self.server["cities"]), b"fallback")

    def test_icon_survives_the_server_going_offline(self):
        self.portal.status(self.server["cities"])
        self.portal.ping = lambda host, port: (_ for _ in ()).throw(OSError("down"))
        self.assertFalse(self.portal.status(self.server["cities"], max_age=0)["online"])
        self.assertEqual(self.portal.icon(self.server["cities"]), PNG)


class StatusTests(PortalTestCase):
    def test_status_merges_ping_and_query_and_drops_unsafe_names(self):
        status = self.portal.public_status(self.server["cities"])
        self.assertTrue(status["online"])
        self.assertNotIn("favicon", status)
        self.assertEqual(status["players"], {"online": 1, "max": 8, "list": ["DanteVB", "Friend"]})
        self.assertEqual(status["plugins"], ["Multiverse 5", "ViaVersion 5"])
        self.assertIn("color:#55FF55", status["motd_html"])
        self.assertEqual(status["state"], "online")

    def test_a_silent_server_is_told_apart_by_its_container(self):
        def down(host, port):
            raise ConnectionRefusedError("refused")
        self.portal.ping = down
        cities = self.server["cities"]
        cases = {
            ("running", "starting"): "starting",
            ("restarting", None): "starting",
            ("running", "healthy"): "unreachable",
            ("running", "unhealthy"): "unreachable",
            ("exited", None): "offline",
            ("missing", None): "offline",
            None: "offline",
        }
        for info, expected in cases.items():
            with self.subTest(info=info):
                self.containers[cities["internal"]] = info
                status = self.portal.status(cities, max_age=0)
                self.assertFalse(status["online"])
                self.assertEqual(status["state"], expected)
        self.portal.docker = lambda name: (_ for _ in ()).throw(OSError("proxy down"))
        self.assertEqual(self.portal.status(cities, max_age=0)["state"], "offline")
        self.containers[cities["internal"]] = ("running", "healthy")
        self.portal.docker = lambda name: self.containers.get(name)
        status = self.portal.status(cities, max_age=0)
        self.assertIn('class="ping unreachable"', portal.ping_bars(status))
        self.assertIn("<strong>Unreachable</strong>", portal.ping_bars(status))
        self.assertIn("Can&#x27;t connect to server", portal.ping_bars({"state": "offline"}))
        self.assertEqual(portal.player_count(status), "Running, but not answering")

    def test_docker_states_reads_only_the_container_list(self):
        requests = []

        class FakeDocker(portal.BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                name = json.loads(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)["filters"][0])
                body = json.dumps([
                    {"Names": ["/minecraft-cities-server-old"], "State": "exited", "Status": "Exited (0)"},
                    {"Names": ["/minecraft-cities-server"], "State": "running",
                     "Status": "Up 5 seconds (health: starting)"},
                ] if name["name"] == ["^/minecraft-cities-server$"] else []).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        httpd = portal.ThreadingHTTPServer(("127.0.0.1", 0), FakeDocker)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        docker = portal.DockerStates(f"tcp://127.0.0.1:{httpd.server_port}")
        self.assertEqual(docker("minecraft-cities-server"), ("running", "starting"))
        self.assertEqual(docker("matcha-minecraft-server"), ("missing", None))
        self.assertTrue(all(urllib.parse.urlsplit(p).path == "/containers/json" for p in requests))
        self.assertIsNone(portal.DockerStates("")("minecraft-cities-server"))

    def test_worlds_come_from_cities_json(self):
        server = dict(self.server["cities"], worlds=str(ROOT / "minecraft-cities" / "cities.json"))
        worlds = {w["command"]: w for w in self.portal.worlds(server)}
        self.assertTrue(worlds["/austin"]["first"])
        self.assertIn({"command": "/capitol", "label": "Texas Capitol"}, worlds["/austin"]["places"])


class HttpTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        handler = type("TestHandler", (portal.Handler,), {"portal": self.portal})
        self.httpd = portal.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def get(self, path, host="localhost"):
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request("GET", path, headers={"Host": host})
        response = connection.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()

    def test_host_picks_the_server_page_and_other_hosts_get_the_index(self):
        status, kind, body = self.get("/", host="cities.example:443")
        self.assertEqual((status, kind), (200, "text/html; charset=utf-8"))
        self.assertIn(b"<h1>Cities</h1>", body)
        self.assertIn(b'id="pack-form"', body)
        _, _, body = self.get("/", host="minecraft.example")
        self.assertIn(b'data-server="matcha"', body)
        self.assertIn(b'data-server="earth"', body)
        icon = re.search(rb'<link rel="icon" href="([^"?]+)', body).group(1).decode()
        self.assertEqual(self.get(icon)[:2], (200, "image/svg+xml"))

    def test_api_icon_and_pack_routes(self):
        status, _, body = self.get("/api/cities/status")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["online"])
        self.assertEqual(self.get("/cities/icon.png")[2], PNG)
        status, kind, body = self.get("/cities/pack.mrpack?addons=sodium")
        self.assertEqual((status, kind), (200, "application/x-modrinth-modpack+zip"))
        self.assertIn("modrinth.index.json", zipfile.ZipFile(io.BytesIO(body)).namelist())
        self.assertEqual(self.get("/cities/pack.mrpack?addons=nope")[0], 400)
        (self.feed / "matcha.json").unlink()
        self.assertEqual(self.get("/matcha/pack.mrpack")[0], 502)
        self.assertEqual(self.get("/api/matcha/addons")[0], 503)
        self.assertIn(b"published its release yet", self.get("/matcha")[2])

    def test_static_files_are_limited_to_known_types(self):
        self.assertEqual(self.get("/static/portal.js")[0], 200)
        self.assertEqual(self.get("/static/monocraft.woff2")[:2], (200, "font/woff2"))
        for path in ("/static/../portal.py", "/static/%2e%2e/portal.py", "/static/missing.css", "/nope"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)


class ComposeTests(unittest.TestCase):
    def setUp(self):
        with (ROOT / "compose.gaming.yml").open(encoding="utf-8") as stream:
            self.compose = yaml.safe_load(stream)
        self.services = self.compose["services"]

    def test_portal_is_hardened_and_reaches_the_servers(self):
        service = self.services["minecraft-portal"]
        self.assertEqual(service["user"], "65534:65534")
        self.assertIs(service["read_only"], True)
        self.assertIs(service["init"], True)
        self.assertEqual(service["cap_drop"], ["ALL"])
        self.assertIn("no-new-privileges:true", service["security_opt"])
        self.assertEqual(service["networks"], ["proxy", "minecraft", "minecraft-portal-docker"])
        self.assertNotIn("ports", service)
        self.assertIn("minecraft-portal-feed:/feed:ro", service["volumes"])
        for name in ("minecraft-server", "matcha-minecraft-server", "minecraft-cities-server"):
            self.assertEqual(self.services[name]["networks"], ["minecraft"])
        self.assertIn("minecraft-portal-feed:/portal", self.services["matcha-minecraft-server"]["volumes"])
        subnet = self.compose["networks"]["minecraft"]["ipam"]["config"][0]["subnet"]
        self.assertEqual(subnet, "10.253.240.64/28")

    def test_portal_docker_proxy_only_lists_containers_for_the_portal(self):
        proxy = self.services["minecraft-portal-docker"]
        self.assertEqual(self.services["minecraft-portal"]["environment"]["DOCKER_HOST"],
                         "tcp://minecraft-portal-docker:2375")
        allowed = [arg for arg in proxy["command"] if arg.startswith("-allow")]
        self.assertEqual(allowed, ["-allowfrom=minecraft-portal",
                                   r"-allowGET=(/v[0-9]+\.[0-9]+)?/containers/json", "-allowhealthcheck"])
        self.assertIn("/var/run/docker.sock:/var/run/docker.sock:ro", proxy["volumes"])
        self.assertEqual(proxy["networks"], ["minecraft-portal-docker"])
        self.assertIs(self.compose["networks"]["minecraft-portal-docker"]["internal"], True)

    def test_portal_reads_the_servers_releases_from_the_feed(self):
        self.assertNotIn("EARTH_MODPACK", self.services["minecraft-portal"]["environment"])
        for name in ("minecraft-server", "minecraft-cities-server"):
            self.assertIn("minecraft-portal-feed:/portal", self.services[name]["volumes"])

    def test_config_targets_the_compose_service_names(self):
        config = portal.load_config(PORTAL_DIR / "servers.json")
        for server in config["servers"]:
            self.assertIn(server["internal"], self.services)
            # The container lookup goes by container name.
            self.assertEqual(self.services[server["internal"]]["container_name"], server["internal"])


if __name__ == "__main__":
    unittest.main()
