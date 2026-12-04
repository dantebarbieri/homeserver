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
        self.assertEqual(env["TYPE"], "PAPER")
        self.assertEqual(env["MODE"], "creative")
        self.assertIs(env["ENABLE_WHITELIST"], True)
        self.assertIn("./minecraft-cities:/cities:ro", SERVICE["volumes"])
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
        self.assertEqual(set(aliases), set(CONFIG["worlds"]) | {"cities"})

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


if __name__ == "__main__":
    unittest.main()
