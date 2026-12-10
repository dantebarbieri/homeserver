import importlib.util
import json
import struct
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("cities", ROOT / "minecraft-cities" / "cities.py")
cities = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cities)
CONFIG = cities.load_config()
with (ROOT / "compose.gaming.yml").open(encoding="utf-8") as compose_file:
    SERVICE = yaml.safe_load(compose_file)["services"]["minecraft-cities-server"]


class CitiesConfigTests(unittest.TestCase):
    def test_each_world_has_its_own_map_id_block_and_valid_areas(self):
        blocks = [w["map_id_block"] for w in CONFIG["worlds"].values()]
        self.assertEqual(len(blocks), len(set(blocks)))
        self.assertNotIn(0, blocks)  # Arnis' own range, where unshifted maps would collide
        self.assertIn(CONFIG["first_spawn"], CONFIG["worlds"])
        for world in CONFIG["worlds"].values():
            for area in world["areas"]:
                south, west, north, east = area["bbox"]
                self.assertLess(south, north)
                self.assertLess(west, east)

    def test_server_mounts_cities_and_writable_commands(self):
        env = SERVICE["environment"]
        self.assertEqual(SERVICE["image"], "homeserver-cities:local")
        self.assertEqual(SERVICE["build"], {"context": "./dockerfiles/cities", "no_cache": True})
        # The image sets the type, version and plugins.
        self.assertFalse({"TYPE", "VERSION", "MODRINTH_PROJECTS"} & set(env))
        self.assertEqual(env["MODE"], "creative")
        self.assertIs(env["ENABLE_WHITELIST"], True)
        self.assertIn("./minecraft-cities:/cities:ro", SERVICE["volumes"])
        self.assertIn("minecraft-portal-feed:/portal", SERVICE["volumes"])
        # Bukkit rewrites commands.yml on start, so install-worlds.sh writes it into /data.
        self.assertFalse(any(v.endswith("/commands.yml:ro") for v in SERVICE["volumes"]))


class MapIdTests(unittest.TestCase):
    def test_only_arnis_range_moves(self):
        base = cities.map_id_base({"map_id_block": 3})
        self.assertEqual(cities.shift_id(1_000_000, base), 4_000_000)
        self.assertEqual(cities.shift_id(1_000_041, base), 4_000_041)
        self.assertEqual(cities.shift_id(4_000_041, base), 4_000_041)
        self.assertEqual(cities.shift_id(7, base), 7)

    def test_patch_int_tags_rewrites_every_map_id(self):
        tag = cities.MAP_ID_TAG
        data = b"x" + tag + struct.pack(">i", 1_000_002) + b"y" + tag + struct.pack(">i", 5)
        out, seen = cities.patch_int_tags(data, tag, lambda i: i + 10)
        self.assertEqual(seen, [1_000_012, 15])
        self.assertIn(tag + struct.pack(">i", 1_000_012), out)
        self.assertIn(tag + struct.pack(">i", 15), out)


class ServerSetupTests(unittest.TestCase):
    def test_aliases_teleport_without_the_safety_check(self):
        text = cities.commands_yml(CONFIG)
        aliases = yaml.safe_load(text)["aliases"]
        self.assertEqual(aliases["austin"], ["mvtp austin --unsafe"])
        self.assertEqual(aliases["cities"], ["mv list"])
        self.assertEqual(aliases["places"], ["help places $1"])
        self.assertEqual(set(aliases), set(CONFIG["worlds"]) | {"cities", "places"})

    def test_server_commands_border_every_area_and_spawn_new_players_home(self):
        with tempfile.TemporaryDirectory() as saves:
            world = Path(saves) / "capetown"
            world.mkdir()
            areas = [
                {"min_x": -100, "min_z": -50, "max_x": 99, "max_z": 49},
                {"min_x": 300, "min_z": 400, "max_x": 399, "max_z": 499},
            ]
            (world / "arnis_one_world.json").write_text(json.dumps({"areas": areas}))
            cmds = cities.server_commands(CONFIG, Path(saves), ["capetown"])
        dim = "execute in minecraft:capetown run"
        self.assertEqual(cmds[0], "mv import capetown normal")
        self.assertIn("mv modify capetown set alias Cape_Town", cmds)
        self.assertIn("mv modify capetown set gamemode creative", cmds)
        self.assertIn(f"{dim} worldborder center 150.0 225.0", cmds)
        self.assertIn(f"{dim} worldborder set {550 + 64}", cmds)
        # Austin isn't installed in this run or present in saves, so first spawn is untouched.
        self.assertFalse(any(c.startswith("mv config first-spawn") for c in cmds))


def nbt(kind: int, value) -> bytes:
    """Encode an NBT payload; compounds are dicts of name -> (kind, value), lists are (item kind, values)."""
    if kind in cities.SCALARS:
        return struct.pack(cities.SCALARS[kind], value)
    if kind == 12:
        return struct.pack(f">i{len(value)}q", len(value), *value)
    if kind == 8:
        raw = value.encode()
        return struct.pack(">H", len(raw)) + raw
    if kind == 9:
        item, values = value
        return struct.pack(">bi", item, len(values)) + b"".join(nbt(item, v) for v in values)
    out = b""
    for name, (child, v) in value.items():
        out += bytes([child]) + nbt(8, name) + nbt(child, v)
    return out + b"\0"


def block_states(palette: list[str], data: list[int] | None = None) -> dict:
    states = {"palette": (9, (10, [{"Name": (8, n)} for n in palette]))}
    if data is not None:
        states["data"] = (12, data)
    return states


class PlaceTests(unittest.TestCase):
    def world(self, saves: Path) -> Path:
        """One area, 32x32 blocks from 0,0, over latitude 0..1 and longitude 0..1."""
        world = saves / "capetown"
        (world / "region").mkdir(parents=True)
        area = {"min_x": 0, "min_z": 0, "max_x": 31, "max_z": 31, "min_lat": 0, "max_lat": 1, "min_lon": 0, "max_lon": 1}
        (world / "arnis_one_world.json").write_text(json.dumps({"areas": [area]}))
        # Chunk 0,0: solid stone section at Y -2 (blocks -32..-17), and above it a section
        # (Y -1, blocks -16..-1) holding stone only at y -12 in column x 5, z 3.
        index = 4 * 256 + 3 * 16 + 5
        data = [0] * 256
        data[index // 16] = 1 << (index % 16 * 4)
        sections = [
            {"Y": (1, -2), "block_states": (10, block_states(["minecraft:stone"]))},
            {"Y": (1, -1), "block_states": (10, block_states(["minecraft:air", "minecraft:stone"], data))},
            {"Y": (1, 0), "block_states": (10, block_states(["minecraft:air"]))},
        ]
        chunk = b"\x0a" + nbt(8, "") + nbt(10, {"sections": (9, (10, sections))})
        chunks = [(0, cities.COMPRESSION_ZLIB, chunk)] + [None] * 1023
        cities.write_region(world / "region" / "r.0.0.mca", chunks, bytes(cities.SECTOR))
        return world

    def test_place_stands_on_the_highest_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            saves = Path(tmp)
            world = self.world(saves)
            self.assertEqual(cities.surface_y(world, 5, 3), -11)
            self.assertEqual(cities.surface_y(world, 6, 3), -16)
            # Latitude grows north, block z grows south.
            self.assertEqual(cities.block_xz(world, 1 - 3.5 / 32, 5.5 / 32), (5, 3))
            self.assertIsNone(cities.block_xz(world, 2, 0.5))
            dest = cities.place_destination(saves, "capetown", {"at": [1 - 3.5 / 32, 5.5 / 32], "facing": "east"})
            self.assertEqual(dest, "e:capetown:5.5,-11,3.5:0:-90")

    def test_private_places_join_the_shortcuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            saves = Path(tmp)
            self.world(saves)
            private = saves / "places.json"
            private.write_text(json.dumps({"capetown": {"home": {"at": [1 - 3.5 / 32, 5.5 / 32], "label": "Home"}}}))
            config = {"worlds": {"capetown": {"alias": "Cape Town", "places": {"far": {"at": [5, 5]}}}},
                      "first_spawn": "capetown"}
            aliases = yaml.safe_load(cities.commands_yml(config, saves, private))["aliases"]
            # A place brings everyone online along.
            self.assertEqual(aliases["home"], ["mvtp @a e:capetown:5.5,-11,3.5:0:180 --unsafe"])
            self.assertNotIn("far", aliases)  # outside every area
            topic = yaml.safe_load(cities.help_yml(config, saves, private))["general-topics"]["places"]
            self.assertEqual(topic["fullText"].splitlines()[1:], ["&6Cape Town: &e/capetown", "  &e/home &fHome"])
            private.write_text(json.dumps({"capetown": {"capetown": {"at": [0.5, 0.5]}}}))
            with self.assertRaises(SystemExit):
                cities.commands_yml(config, saves, private)


if __name__ == "__main__":
    unittest.main()
