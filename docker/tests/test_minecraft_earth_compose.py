from pathlib import Path
import json
import re
import tomllib
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
with (ROOT / "compose.gaming.yml").open(encoding="utf-8") as compose_file:
    GAMING = yaml.safe_load(compose_file)
SERVICES = GAMING["services"]
MINECRAFT = ("minecraft-server", "matcha-minecraft-server", "minecraft-cities-server")


class EarthMinecraftServerTests(unittest.TestCase):
    def test_server_installs_a_release_with_the_return_teleport_fix(self):
        env = SERVICES["minecraft-server"]["environment"]
        self.assertEqual(SERVICES["minecraft-server"]["image"], "itzg/minecraft-server:java21")
        self.assertEqual(env["TYPE"], "MODRINTH")
        match = re.fullmatch(
            r"https://github\.com/pirut/earth-platform/releases/download/"
            r"combined-(\d+)/earth-platform-neoforge-combined-(\d+)\.mrpack",
            env["MODRINTH_MODPACK"],
        )
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), match.group(2))
        # combined-89 and earlier leave terrain unloaded after a quick return teleport.
        self.assertGreaterEqual(int(match.group(1)), 90)

    def test_earth_world_is_creative_private_and_bounded(self):
        service = SERVICES["minecraft-server"]
        env = service["environment"]
        self.assertEqual(env["LEVEL_TYPE"], "earthplatform:earth")
        self.assertEqual(env["MODE"], "creative")
        self.assertIs(env["ENABLE_WHITELIST"], True)
        self.assertEqual(env["WHITELIST"], "DanteVB")
        self.assertEqual(env["MAX_PLAYERS"], 4)
        self.assertEqual(env["MEMORY"], "6G")
        self.assertEqual(service["mem_limit"], "10g")
        self.assertEqual(service["memswap_limit"], "10g")
        self.assertEqual(service["ports"], ["36677:25565/tcp", "36677:25565/udp"])
        self.assertEqual(
            service["volumes"],
            ["minecraft-earth-server:/data", "./minecraft-earth:/config:ro"],
        )

    def test_old_hardcore_world_is_left_unmounted(self):
        self.assertNotIn("minecraft-server", GAMING["volumes"])
        self.assertIn("minecraft-earth-server", GAMING["volumes"])
        for name in MINECRAFT:
            self.assertNotIn("minecraft-server:/data", SERVICES[name]["volumes"])

    def test_minecraft_servers_keep_separate_worlds_and_ports(self):
        worlds = [
            next(v for v in SERVICES[name]["volumes"] if v.endswith(":/data"))
            for name in MINECRAFT
        ]
        ports = [SERVICES[name]["ports"][0].split(":")[0] for name in MINECRAFT]
        self.assertEqual(len(set(worlds)), len(MINECRAFT))
        self.assertEqual(ports, ["36677", "36678", "36676"])
        self.assertEqual(SERVICES["matcha-minecraft-server"]["environment"]["TYPE"], "FABRIC")

    def test_portal_packs_join_on_the_published_ports(self):
        with (ROOT / "dockerfiles" / "minecraft-portal" / "servers.json").open(encoding="utf-8") as file:
            servers = json.load(file)["servers"]
        for server in servers:
            with self.subTest(server=server["id"]):
                published = SERVICES[server["internal"]]["ports"][0].split(":")[0]
                self.assertEqual(str(server["public_port"]), published)

    def test_new_worlds_start_in_austin_on_the_bte_projection(self):
        with (ROOT / "minecraft-earth" / "earthplatform-common.toml").open("rb") as config:
            settings = tomllib.load(config)
        self.assertEqual(
            settings,
            {
                "defaultHome": "30.2672,-97.7431",
                "defaultProjection": "bte-dymaxion-v1",
                "anyoneCanTravel": True,
            },
        )


if __name__ == "__main__":
    unittest.main()
