import subprocess
import unittest
from pathlib import Path

import test_web_game_proxy

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "setup-games-portal-redirect.sh"


class PortalRedirectTest(unittest.TestCase):
    def setUp(self):
        test_web_game_proxy.RoutingTest.setUp(self)
        self.env["PORTAL_REDIRECT_INNER"] = "1"
        self.routes["proxy-hosts"][0]["domain_names"] = ["accounts.danteb.com"]

    def run_script(self, mode="--apply"):
        return subprocess.run(["sh", str(SCRIPT), mode], env=self.env, capture_output=True, text=True)

    def test_check_create_and_repeat(self):
        self.assertEqual(self.run_script("--check").returncode, 0)
        self.assertEqual(self.routes["redirection-hosts"], [])
        for _ in range(2):
            result = self.run_script()
            self.assertEqual(result.returncode, 0, result.stderr)
        redirect, = self.routes["redirection-hosts"]
        self.assertEqual(redirect["domain_names"], ["games.danteb.com"])
        self.assertEqual(redirect["forward_domain_name"], "accounts.danteb.com")

    def test_refuses_existing_routes(self):
        self.routes["dead-hosts"].append({"domain_names": ["games.danteb.com"]})
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.routes["redirection-hosts"], [])
        self.routes["dead-hosts"].clear()
        self.run_script()
        self.routes["redirection-hosts"][0]["forward_domain_name"] = "other.danteb.com"
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.routes["redirection-hosts"][0]["forward_domain_name"], "other.danteb.com")
