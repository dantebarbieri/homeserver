"""The real chain in Docker: NPM's settings, the games-edge service exactly as
Compose runs it, and each game's own nginx.conf from its pinned commit.

Shows which client address every game ends up with. Creates the fixed subnets of
production, so it runs only when asked (GAMES_EDGE_DOCKER=1), never on Calcifer.
"""
import ipaddress
import json
import os
import re
import subprocess
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

DOCKER = Path(__file__).resolve().parents[1]
PROJECT = "games-edge-test"
CLIENT = "203.0.113.7"
SPOOF = {"X-Forwarded-For": "198.51.100.1", "X-Real-IP": "198.51.100.2", "Forwarded": "for=198.51.100.3"}
REPOS = {"skyjo": "skyjo", "sorry": "sorry-game", "pandemic": "pandemic-game", "stratego": "field-tactics-game",
         "fivecrowns": "five-crowns-game", "flip7": "flip7-game", "rage": "rage-game"}
ECHO = """
import http.server, json
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
http.server.ThreadingHTTPServer(("", 8080), H).serve_forever()
"""
# The parts of NPM's nginx.conf and host template that affect the client address.
NPM = """
set_real_ip_from 10.0.0.0/8; set_real_ip_from 172.16.0.0/12; set_real_ip_from 192.168.0.0/16;
real_ip_header X-Real-IP; real_ip_recursive on;
server {
  listen 80 default_server; resolver 127.0.0.11;
  set $forward_scheme http; set $server games-edge; set $port 8080;
  access_log /dev/stdout; error_log /dev/stderr warn;
%s
}
"""


def docker(*args, check=True):
    result = subprocess.run(["docker", *args], capture_output=True, text=True)
    if check and result.returncode:
        raise AssertionError(f"docker {' '.join(args)}\n{result.stdout}{result.stderr}")
    return result.stdout


@unittest.skipUnless(os.environ.get("GAMES_EDGE_DOCKER") == "1", "needs GAMES_EDGE_DOCKER=1")
class ChainTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.dir.cleanup)
        cls.addClassCleanup(cls.remove)
        temp = Path(cls.dir.name)
        temp.chmod(0o755)
        (temp / ".env").touch()
        env = {**os.environ, "TRAVEL_PLANNER_PATH": str(temp), "RECIPE_APP_PATH": str(temp),
               "ACCOUNTS_DB_PASSWORD": "unused", "SKYJO_DB_PASSWORD": "unused"}
        compose = (DOCKER / "compose.websites.yml").read_text()
        # The main index defines these; the category file alone is not valid without them.
        secrets = set(re.findall(r"^      - (MIRKLURK_\w+)$", compose, re.M))
        (temp / "secrets.yml").write_text(json.dumps({"secrets": {name: {"file": str(temp / ".env")} for name in secrets}}))
        subprocess.run(["docker", "compose", "-p", PROJECT, "--env-file", DOCKER / "sample.env",
                        "-f", DOCKER / "compose.websites.yml", "-f", temp / "secrets.yml",
                        "up", "-d", "--no-deps", "--wait", "games-edge"], env=env, check=True)
        docker("network", "create", "--subnet", "203.0.113.0/24", f"{PROJECT}-internet")
        docker("network", "create", f"{PROJECT}-backend")
        (temp / "echo.py").write_text(ECHO)
        script = (DOCKER / "scripts/setup-games-origin-proxy.sh").read_text()
        (temp / "npm.conf").write_text(NPM % re.search(r"edge_config='(.*?)'", script, re.S)[1])

        def run(name, image, *args, command=()):
            docker("run", "-d", "--name", f"{PROJECT}-{name}", *args, image, *command)

        run("echo", "python:3.13-alpine", "--network", f"{PROJECT}-backend", "--network-alias", "backend",
            "-v", f"{temp}/echo.py:/echo.py:ro", command=("python", "-u", "/echo.py"))
        docker("network", "connect", "--ip", "10.253.240.123", "--alias", "accounts",
               f"{PROJECT}_accounts_proxy", f"{PROJECT}-echo")
        pins = dict(re.findall(r"^(\w+)_REF=(\w+)", (DOCKER / "games.lock.env").read_text(), re.M))
        for game, repo in REPOS.items():
            url = f"https://raw.githubusercontent.com/dantebarbieri/{repo}/{pins[game.upper()]}/docker/nginx.conf"
            with urllib.request.urlopen(url, timeout=30) as response:
                (temp / f"{game}.conf").write_bytes(response.read())
            address = re.search(rf"\n  {game}:\n.*?games_edge:\n\s+ipv4_address: (\S+)", compose, re.S)[1]
            run(game, "nginx:alpine", "--network", f"{PROJECT}-backend", "-v", f"{temp}/{game}.conf:/etc/nginx/conf.d/default.conf:ro")
            docker("network", "connect", "--ip", address, "--alias", game, f"{PROJECT}_games_edge", f"{PROJECT}-{game}")
        run("npm", "nginx:alpine", "--network", f"{PROJECT}-internet", "--ip", "203.0.113.2",
            "-v", f"{temp}/npm.conf:/etc/nginx/conf.d/default.conf:ro")
        docker("network", "connect", "--ip", "10.253.240.122", f"{PROJECT}_accounts_proxy", f"{PROJECT}-npm")
        run("client", "curlimages/curl:latest", "--network", f"{PROJECT}-internet", "--ip", CLIENT, command=("sleep", "600"))
        for _ in range(30):
            if all(cls.ask(f"/{game}/api/ready", check=False) for game in REPOS):
                return
            time.sleep(1)
        raise AssertionError(docker("ps", "-a"))

    @classmethod
    def remove(cls):
        names = docker("ps", "-aq", "--filter", f"name={PROJECT}-").split()
        names += docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}").split()
        if names:
            docker("rm", "-f", "-v", *set(names))
        for network in docker("network", "ls", "--format", "{{.Name}}").split():
            if network.startswith(PROJECT):
                docker("network", "rm", network, check=False)

    @classmethod
    def ask(cls, path, check=True):
        headers = [arg for item in SPOOF.items() for arg in ("-H", "%s: %s" % item)]
        body = docker("exec", f"{PROJECT}-client", "curl", "-fsS", "-m", "5", *headers, "-H", "Host: games.danteb.com",
                      "-H", "Cookie: __Host-acct_s=1; a=2", f"http://203.0.113.2{path}", check=check)
        return json.loads(body) if body else None

    def test_every_game_sees_the_visitor(self):
        def last_public(chain):
            return next(a for a in reversed(chain) if not any(
                ipaddress.ip_address(a) in ipaddress.ip_network(n) for n in ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]))

        for game in REPOS:
            with self.subTest(game=game):
                seen = self.ask(f"/{game}/api/rooms?token=SECRET")
                self.assertEqual(seen["path"], "/api/rooms?token=SECRET")
                headers = seen["headers"]
                self.assertEqual(headers["cookie"], "a=2")
                chain = [a.strip() for a in headers["x-forwarded-for"].split(",")]
                self.assertNotIn("198.51.100", str(headers))
                # Five Crowns and Rage read this one.
                self.assertEqual(last_public(chain), CLIENT)
                self.assertEqual(chain[0], CLIENT)
                # nginx's own $remote_addr: Stratego limits by it, Flip 7 reads the header.
                if game in ("stratego", "flip7", "rage"):
                    self.assertEqual(headers["x-real-ip"], CLIENT)

    def test_accounts_sees_the_visitor(self):
        self.assertEqual(self.ask("/accounts/v1/ready")["headers"]["x-forwarded-for"], CLIENT)

    def test_no_log_has_the_token(self):
        self.ask("/pandemic/api/rooms/A/ws?token=SECRET")
        for name in [f"{PROJECT}-npm", "games-edge"]:
            logs = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
            self.assertNotIn("SECRET", logs.stdout + logs.stderr)
        self.assertIn("/pandemic/api/rooms/A/ws", docker("logs", "games-edge"))

    def test_edge_is_reachable_only_through_npms_network(self):
        docker("exec", f"{PROJECT}-npm", "curl", "-fsS", "-m", "5", "http://10.253.240.124:8080/healthz")
        for address in ["10.253.240.194", "10.253.240.124"]:
            result = subprocess.run(["docker", "exec", f"{PROJECT}-skyjo", "curl", "-fsS", "-m", "3",
                                     f"http://{address}:8080/healthz"], capture_output=True)
            self.assertNotEqual(result.returncode, 0, address)


if __name__ == "__main__":
    unittest.main()
