"""The real chain in Docker: Nginx Proxy Manager itself, moved from the old
hosts by setup-games-origin-proxy.sh; the games-edge service exactly as Compose
runs it; and each game's own nginx.conf from its pinned commit.

Shows which client address every game and the attack map's parser end up with.
Uses production's container names and subnets, so it runs only when asked
(GAMES_EDGE_DOCKER=1), never on Calcifer.
"""
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

DOCKER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DOCKER.parent / "attacks"))
from events import parse_npm  # noqa: E402

PROJECT = "games-edge-test"
# What Calcifer ran on 2026-12-31 (2.17.1).
NPM_IMAGE = "jc21/nginx-proxy-manager@sha256:d2af7b6fd844a03d20a4db93d0ec78391d66a87d71682ea84865bbb2493ad7de"
# A public range, because the parser ignores private and documentation ones.
# It exists only inside this test's network.
INTERNET, NPM_ADDRESS, CLIENT = "93.184.215.0/24", "93.184.215.2", "93.184.215.7"
LOG = "/data/logs/games-origin_access.log"
SPOOF = {"X-Forwarded-For": "198.51.100.1", "X-Real-IP": "198.51.100.2", "Forwarded": "for=198.51.100.3"}
REPOS = {"skyjo": "skyjo", "sorry": "sorry-game", "pandemic": "pandemic-game", "stratego": "field-tactics-game",
         "fivecrowns": "five-crowns-game", "flip7": "flip7-game", "rage": "rage-game"}
ALIASES = {"games": "accounts", "field-tactics": "stratego", "five-crowns": "fivecrowns"}
LOGIN = {"identity": "test@example.com", "secret": "only-for-this-test"}
ECHO = """
import http.server, json
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
http.server.ThreadingHTTPServer(("", 8080), H).serve_forever()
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
        docker("network", "create", "--subnet", INTERNET, f"{PROJECT}-internet")
        docker("network", "create", f"{PROJECT}-backend")
        (temp / "echo.py").write_text(ECHO)

        def run(name, image, *args, command=()):
            docker("run", "-d", "--name", name, "--label", f"test={PROJECT}", *args, image, *command)

        run(f"{PROJECT}-echo", "python:3.13-alpine", "--network", f"{PROJECT}-backend", "--network-alias", "backend",
            "-v", f"{temp}/echo.py:/echo.py:ro", command=("python", "-u", "/echo.py"))
        docker("network", "connect", "--ip", "10.253.240.123", "--alias", "accounts",
               f"{PROJECT}_accounts_proxy", f"{PROJECT}-echo")
        pins = dict(re.findall(r"^(\w+)_REF=(\w+)", (DOCKER / "games.lock.env").read_text(), re.M))
        for game, repo in REPOS.items():
            url = f"https://raw.githubusercontent.com/dantebarbieri/{repo}/{pins[game.upper()]}/docker/nginx.conf"
            with urllib.request.urlopen(url, timeout=30) as response:
                (temp / f"{game}.conf").write_bytes(response.read())
            address = re.search(rf"\n  {game}:\n.*?games_edge:\n\s+ipv4_address: (\S+)", compose, re.S)[1]
            run(f"{PROJECT}-{game}", "nginx:alpine", "--network", f"{PROJECT}-backend",
                "-v", f"{temp}/{game}.conf:/etc/nginx/conf.d/default.conf:ro")
            docker("network", "connect", "--ip", address, "--alias", game, f"{PROJECT}_games_edge", f"{PROJECT}-{game}")
        run(f"{PROJECT}-client", "curlimages/curl:latest", "--network", f"{PROJECT}-internet", "--ip", CLIENT,
            command=("sleep", "1800"))

        run("nginxproxymanager", NPM_IMAGE, "--network", f"{PROJECT}-internet", "--ip", NPM_ADDRESS,
            "-e", f"INITIAL_ADMIN_EMAIL={LOGIN['identity']}", "-e", f"INITIAL_ADMIN_PASSWORD={LOGIN['secret']}",
            "-e", "IP_RANGES_FETCH_ENABLED=false", "-p", "127.0.0.1:8181:81", "-v", "/data", "-v", "/etc/letsencrypt",
            "-v", f"{DOCKER}/nginx:/data/custom:ro")
        docker("network", "connect", "--ip", "10.253.240.122", f"{PROJECT}_accounts_proxy", "nginxproxymanager")
        docker("network", "connect", f"{PROJECT}-backend", "nginxproxymanager")
        run("bmc-ip-monitor", "alpine:3", "--network", f"{PROJECT}-backend", "-e", "NPM_HOST=nginxproxymanager",
            "-e", "NPM_PORT=81", "-e", f"NPM_EMAIL={LOGIN['identity']}", "-e", f"NPM_PASSWORD={LOGIN['secret']}",
            command=("sleep", "1800"))
        docker("exec", "bmc-ip-monitor", "apk", "add", "-q", "--no-cache", "curl", "jq")
        cls.create_old_hosts(temp)
        docker("exec", "nginxproxymanager", "sh", "-c", "mkdir -p /data/nginx/custom && "
               "echo 'include /data/custom/server_proxy.conf;' > /data/nginx/custom/server_proxy.conf")  # as on Calcifer
        cls.before = cls.configs()
        cls.state = temp / "npm-before.json"
        cls.output = cls.script("--check") + cls.script("--apply") + cls.script("--check")

    @classmethod
    def script(cls, mode):
        result = subprocess.run(["sh", DOCKER / "scripts/setup-games-origin-proxy.sh", mode, cls.state],
                                capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr + docker("exec", "nginxproxymanager", "nginx", "-T")[-6000:])
        return result.stdout

    @classmethod
    def create_old_hosts(cls, temp):
        def api(path, body, token=None):
            request = urllib.request.Request(
                f"http://127.0.0.1:8181/api/{path}", json.dumps(body).encode(),
                {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)

        for attempt in range(90):
            try:
                token = api("tokens", LOGIN)["token"]
                break
            except (OSError, ValueError, KeyError):
                time.sleep(1)
        else:
            raise AssertionError(docker("logs", "--tail", "60", "nginxproxymanager"))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=*.danteb.com",
                        "-keyout", temp / "key.pem", "-out", temp / "cert.pem"], check=True, capture_output=True)
        certificate = api("nginx/certificates", {"provider": "other", "nice_name": "wildcard"}, token)["id"]
        subprocess.run(["curl", "-fsS", "-o", "/dev/null", "-H", f"Authorization: Bearer {token}", "-F",
                        f"certificate=@{temp}/cert.pem", "-F", f"certificate_key=@{temp}/key.pem",
                        f"http://127.0.0.1:8181/api/nginx/certificates/{certificate}/upload"], check=True)
        common = {"certificate_id": certificate, "ssl_forced": True, "hsts_enabled": True, "hsts_subdomains": False,
                  "http2_support": True, "block_exploits": True, "meta": {}}
        for name in [*REPOS, "accounts", "cloud"]:
            api("nginx/proxy-hosts", {
                **common, "domain_names": [f"{name}.danteb.com"], "forward_scheme": "http",
                "forward_host": "sorry-game" if name == "sorry" else name, "forward_port": 8080 if name == "accounts" else 80,
                "caching_enabled": False, "allow_websocket_upgrade": True, "access_list_id": 0, "locations": [],
                "advanced_config": f"# {name}\nclient_max_body_size 5m;"}, token)
        for name, target in ALIASES.items():
            api("nginx/redirection-hosts", {
                **common, "domain_names": [f"{name}.danteb.com"], "forward_scheme": "https", "forward_http_code": 301,
                "forward_domain_name": f"{target}.danteb.com", "preserve_path": True, "advanced_config": ""}, token)

    @classmethod
    def configs(cls):
        """Each site's generated nginx settings, without the IDs a new row changes."""
        files = docker("exec", "nginxproxymanager", "sh", "-c",
                       "cat /data/nginx/proxy_host/*.conf /data/nginx/redirection_host/*.conf")
        sites = re.split(r"(?m)^# -+\n# ([\w.-]+)\n# -+\n", files)
        return {name: re.sub(r"-host-\d+_", "-host-N_", body).strip() for name, body in zip(sites[1::2], sites[2::2])}

    @classmethod
    def remove(cls):
        names = docker("ps", "-aq", "--filter", f"label=test={PROJECT}").split()
        names += docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}").split()
        if names:
            docker("rm", "-f", "-v", *set(names))
        for network in docker("network", "ls", "--format", "{{.Name}}").split():
            if network.startswith(PROJECT):
                docker("network", "rm", network, check=False)

    @classmethod
    def curl(cls, url, *args, container=f"{PROJECT}-client", address=NPM_ADDRESS):
        host = url.split("/")[2]
        headers = [arg for item in SPOOF.items() for arg in ("-H", "%s: %s" % item)]
        return docker("exec", container, "curl", "-ksS", "-m", "5", *headers, *args,
                      "--resolve", f"{host}:443:{address}", "--resolve", f"{host}:80:{address}", url)

    def ask(self, path):
        return json.loads(self.curl(f"https://games.danteb.com{path}", "-f", "-H", "Cookie: __Host-acct_s=1; a=2"))

    def logged(self, *requests):
        """The lines NPM adds for these (URL, curl arguments) requests."""
        read = lambda: docker("exec", "nginxproxymanager", "sh", "-c", f"cat {LOG} 2>/dev/null || true").splitlines()
        before = len(read())
        for url, *args in requests:
            self.curl(url, "-o", "/dev/null", *args)
        time.sleep(0.5)
        return read()[before:]

    def test_script_reports(self):
        self.assertEqual(self.output.count(": before"), 11)
        self.assertEqual(self.output.count(": switched"), 11)
        self.assertIn("log format: absent", self.output)
        self.assertIn("log format: installed", self.output)

    def test_every_game_sees_the_visitor(self):
        def last_public(chain):
            return next(a for a in reversed(chain) if ipaddress.ip_address(a).is_global)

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

    def test_attack_map_reads_every_host(self):
        targets = {"games": ["/.env", "/skyjo/.env", "/accounts/.env"],
                   **{name: ["/.env"] for name in [*REPOS, "accounts", "field-tactics", "five-crowns"]}}
        for name, paths in targets.items():
            for scheme in ["https", "http"]:
                for path in paths:
                    host = f"{name}.danteb.com"
                    with self.subTest(host=host, scheme=scheme, path=path):
                        line, = self.logged([f"{scheme}://{host}{path}?token=SECRET", "-A", "probe/1",
                                             "-e", f"https://{host}/from?token=SECRET"])
                        self.assertNotIn("SECRET", line)
                        self.assertNotIn("?", line)
                        self.assertTrue(line.endswith(f'"probe/1" "https://{host}/from"'), line)
                        item = parse_npm(line)
                        self.assertIsNotNone(item, line)
                        self.assertEqual((item["ip"], item["host"], item["path"], item["userAgent"]),
                                         (CLIENT, host, path, "probe/1"))
                        self.assertEqual(item["port"], 443 if scheme == "https" else 80)
                        self.assertEqual("throttle" in item, name in ("field-tactics", "five-crowns"))

    def test_http_still_redirects_to_https(self):
        redirect = ("-o", "/dev/null", "-w", "%{http_code} %{redirect_url}")
        self.assertEqual(self.curl("http://games.danteb.com/skyjo/?a=1", *redirect), "301 https://games.danteb.com/skyjo/?a=1")
        self.assertEqual(self.curl("http://skyjo.danteb.com/x?a=1", *redirect), "301 https://skyjo.danteb.com/x?a=1")
        self.assertEqual(self.curl("https://skyjo.danteb.com/x?a=1", *redirect), "301 https://games.danteb.com/skyjo/x?a=1")
        for scheme in ["http", "https"]:
            for name, game in {"field-tactics": "stratego", "five-crowns": "fivecrowns"}.items():
                self.assertEqual(self.curl(f"{scheme}://{name}.danteb.com/x?a=1", *redirect),
                                 f"301 https://games.danteb.com/{game}/x?a=1")
                self.assertEqual(self.curl(f"{scheme}://{name}.danteb.com/shared/abc", *redirect),
                                 f"301 https://games.danteb.com/{game}/shared/abc")
                self.assertIn("cache-control: no-store", self.curl(f"{scheme}://{name}.danteb.com/", "-i").lower())
        self.assertIn("strict-transport-security: max-age", self.curl("https://games.danteb.com/", "-i").lower())

    def test_what_is_logged(self):
        # Game APIs stay out, as on the old hosts; similar paths do not.
        self.assertEqual(self.logged(
            ["https://games.danteb.com/pandemic/api/rooms/A/ws?token=SECRET"],
            ["http://games.danteb.com/pandemic/api/rooms/A/ws?token=SECRET"],
            ["https://pandemic.danteb.com/api/rooms/A/ws?token=SECRET"]), [])
        lines = self.logged(["https://games.danteb.com/api/x?token=SECRET"], ["https://games.danteb.com/nope/api/x"],
                            ["https://games.danteb.com/accounts/oauth/callback/x?code=SECRET"], ["https://games.danteb.com"])
        self.assertEqual([line.split('"')[1] for line in lines], ["/api/x", "/nope/api/x", "/accounts/oauth/callback/x", "/"])
        self.assertTrue(all(line.endswith('"-"') for line in lines), lines)
        lines = self.logged(["https://games.danteb.com/skyjo/shared/SECRET?a=1", "-e", "https://skyjo.danteb.com/shared/SECRET"],
                            ["https://skyjo.danteb.com/shared/SECRET"], ["https://five-crowns.danteb.com/shared/SECRET"], ["https://games.danteb.com/pandemic/party/SECRET"])
        self.assertEqual([line.split('"')[1] for line in lines], ["/skyjo/shared/", "/shared/", "/shared/", "/pandemic/party/"])
        self.assertTrue(lines[0].endswith('"https://skyjo.danteb.com/shared/"'), lines)
        # From the home network NPM believes X-Real-IP; the log must not.
        network = f'(index .NetworkSettings.Networks "{PROJECT}-backend").IPAddress'
        npm, peer = (docker("inspect", "-f", "{{%s}}" % network, name).strip() for name in ["nginxproxymanager", f"{PROJECT}-skyjo"])
        before = docker("exec", "nginxproxymanager", "wc", "-l", LOG).split()[0]
        self.curl("https://games.danteb.com/lan", container=f"{PROJECT}-skyjo", address=npm)
        line, = docker("exec", "nginxproxymanager", "tail", "-n", f"+{int(before) + 1}", LOG).splitlines()
        self.assertIn(f"[Client {peer}]", line)

    def test_no_log_anywhere_has_the_token(self):
        for scheme in ["http", "https"]:
            for name in ["games", *REPOS, "accounts", "field-tactics", "five-crowns"]:
                for path in ["/", "/api/rooms/A/ws", "/pandemic/api/rooms/A/ws", "/accounts/x", "/.env",
                             "/shared/SECRET", "/skyjo/shared/SECRET", "/skyjo/api/shared/SECRET",
                             "/party/SECRET", "/pandemic/party/SECRET"]:
                    url = f"{scheme}://{name}.danteb.com{path}?token=SECRET"
                    self.curl(url, "-o", "/dev/null", "-e", url)
        docker("stop", f"{PROJECT}-rage")
        self.curl("https://games.danteb.com/rage/?token=SECRET", "-o", "/dev/null")
        docker("start", f"{PROJECT}-rage")
        docker("stop", "games-edge")
        try:
            for path in ["/rage/?token=SECRET", "/skyjo/shared/SECRET"]:
                status = self.curl(f"https://games.danteb.com{path}", "-m", "15", "-o", "/dev/null", "-w", "%{http_code}")
                self.assertIn(status, ["502", "504"])
        finally:
            docker("start", "games-edge")
        for _ in range(30):
            if self.curl("https://games.danteb.com/accounts/x", "-o", "/dev/null", "-w", "%{http_code}") == "200":
                break
            time.sleep(1)
        time.sleep(0.5)
        self.assertEqual(docker("exec", "nginxproxymanager", "sh", "-c", "grep -rl SECRET /data/logs || true"), "")
        for name in ["nginxproxymanager", "games-edge"]:
            logs = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
            self.assertNotIn("SECRET", logs.stdout + logs.stderr)
        self.assertIn("/pandemic/api/rooms/A/ws", docker("logs", "games-edge"))

    def test_edge_is_reachable_only_through_npms_network(self):
        docker("exec", "nginxproxymanager", "curl", "-fsS", "-m", "5", "http://10.253.240.124:8080/healthz")
        for address in ["10.253.240.194", "10.253.240.124"]:
            result = subprocess.run(["docker", "exec", f"{PROJECT}-skyjo", "curl", "-fsS", "-m", "3",
                                     f"http://{address}:8080/healthz"], capture_output=True)
            self.assertNotEqual(result.returncode, 0, address)

    def test_zz_restart_then_rollback(self):
        """Last, because it undoes the move."""
        docker("restart", "nginxproxymanager")
        for _ in range(60):
            try:
                self.ask("/skyjo/api/rooms")
                docker("exec", "nginxproxymanager", "curl", "-fsS", "-o", "/dev/null", "http://127.0.0.1:81/api/")
                break
            except AssertionError:
                time.sleep(1)
        else:
            self.fail(docker("logs", "--tail", "20", "nginxproxymanager"))
        self.assertIn("log format: installed", self.script("--check"))
        self.script("--rollback")
        self.assertEqual(self.configs(), self.before)
        self.assertEqual(docker("exec", "nginxproxymanager", "ls", "/data/nginx/custom").strip(), "server_proxy.conf")
        docker("exec", "nginxproxymanager", "nginx", "-t")
        self.assertEqual(self.script("--check").count(": before"), 11)


if __name__ == "__main__":
    unittest.main()
