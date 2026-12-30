import json
import os
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "setup-web-game-proxy.sh"


class RoutingTest(unittest.TestCase):
    def setUp(self):
        routes = self.routes = {
            "proxy-hosts": [{"domain_names": ["sorry.danteb.com"], "certificate_id": 7}],
            "redirection-hosts": [],
            "dead-hosts": [],
        }

        class FakeNPM(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, body):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                if self.path == "/api/nginx/certificates/7":
                    self.reply({"domain_names": ["*.danteb.com"]})
                else:
                    self.reply(routes[self.path.removeprefix("/api/nginx/")])

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/tokens":
                    self.reply({"token": "test-token"})
                else:
                    rows = routes[self.path.removeprefix("/api/nginx/")]
                    body.update(enabled=True, id=len(rows) + 1, meta={"nginx_online": True})
                    rows.append(body)
                    self.reply({"id": body["id"]})

        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeNPM)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.env = dict(os.environ, GAME_PROXY_INNER="1", NPM_HOST="127.0.0.1",
                        NPM_PORT=str(server.server_port), NPM_EMAIL="fixture", NPM_PASSWORD="fixture")

    def route(self, game, mode="--apply", *, check=True):
        return subprocess.run(["sh", str(SCRIPT), game, "80", mode], env=self.env,
                              capture_output=True, text=True, check=check)

    def test_independent_create_and_repeat(self):
        self.route("stratego", "--check")
        self.assertEqual(len(self.routes["proxy-hosts"]), 1)
        self.route("pandemic")
        self.assertEqual(self.routes["redirection-hosts"], [])
        self.route("stratego")
        self.route("stratego")
        _, pandemic, stratego = self.routes["proxy-hosts"]
        self.assertEqual(pandemic["domain_names"], ["pandemic.danteb.com"])
        self.assertFalse(stratego["caching_enabled"])
        self.assertTrue(stratego["allow_websocket_upgrade"])
        redirect, = self.routes["redirection-hosts"]
        self.assertEqual(redirect["domain_names"], ["field-tactics.danteb.com"])
        self.assertEqual(redirect["forward_domain_name"], "stratego.danteb.com")
        self.assertTrue(redirect["preserve_path"])
        redirect["preserve_path"] = False
        self.assertNotEqual(self.route("stratego", check=False).returncode, 0)
        self.assertFalse(redirect["preserve_path"])

    def test_card_games(self):
        self.route("fivecrowns")
        self.route("flip7")
        self.route("flip7")
        self.route("rage")
        _, fivecrowns, flip7, rage = self.routes["proxy-hosts"]
        self.assertEqual(fivecrowns["domain_names"], ["fivecrowns.danteb.com"])
        self.assertEqual(flip7["forward_host"], "flip7")
        self.assertEqual(rage["domain_names"], ["rage.danteb.com"])
        self.assertEqual(rage["forward_host"], "rage")
        redirect, = self.routes["redirection-hosts"]
        self.assertEqual(redirect["domain_names"], ["five-crowns.danteb.com"])
        self.assertEqual(redirect["forward_domain_name"], "fivecrowns.danteb.com")

    def test_alias_collision_aborts_before_creating_canonical_host(self):
        self.routes["dead-hosts"].append({"domain_names": ["field-tactics.danteb.com"]})
        result = self.route("stratego", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("field-tactics.danteb.com", result.stderr)
        self.assertEqual(len(self.routes["proxy-hosts"]), 1)
        self.assertEqual(self.routes["redirection-hosts"], [])
