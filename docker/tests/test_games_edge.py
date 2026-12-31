import http.client
import json
import re
import socket
import time
import unittest
from pathlib import Path

from games_edge import EDGE, GAMES, WORKERS, EdgeCase

DOCKER = Path(__file__).resolve().parents[1]
CLIENT = "203.0.113.7"


class RoutingTest(EdgeCase):
    def send(self, path, host="games.danteb.com", *, headers=(), method="GET", peer="127.0.0.1", chain=CLIENT):
        conn = http.client.HTTPConnection(peer, self.port, timeout=10)
        self.addCleanup(conn.close)
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for name, value in [("Host", host), ("X-Forwarded-For", chain), ("X-Forwarded-Proto", "https"), *headers]:
            conn.putheader(name, value)
        conn.endheaders()
        return conn.getresponse()

    def echo(self, path, **kwargs):
        response = self.send(path, **kwargs)
        self.assertEqual(response.status, 200, path)
        seen = json.loads(response.read())
        seen["headers"] = [(k, v) for k, v in seen["headers"]]
        return seen, response

    def header(self, seen, name):
        return [v for k, v in seen["headers"] if k == name]

    def test_accounts_paths_keep_their_prefix(self):
        for path in ["/", "/sw.js", "/manifest.webmanifest", "/accounts/history?page=2", "/accounts/v1/ready",
                     "/accounts/oauth/callback/github?code=c&state=s", "/accounts/static/a.js"]:
            seen, response = self.echo(path)
            self.assertEqual((seen["app"], seen["path"]), ("accounts", path))
            self.assertEqual(self.header(seen, "host"), ["games.danteb.com"])
            self.assertEqual(self.header(seen, "x-forwarded-proto"), ["https"])
            self.assertEqual(response.headers["Cache-Control"], "public, max-age=60")

    def test_games_lose_their_prefix(self):
        for game in GAMES:
            for path in ["/", "/rooms/ABCD?from=a%2Fb&x=1", "/a%20b/c", "/api/health", f"/{game}/twice"]:
                seen, _ = self.echo(f"/{game}{path}")
                self.assertEqual((seen["app"], seen["path"]), (game, path))
            for query in ["", "?match=1&x=%2F"]:
                response = self.send(f"/{game}{query}")
                self.assertEqual(response.status, 308)
                self.assertEqual(response.headers["Location"], f"/{game}/{query}")
        seen, _ = self.echo("/skyjo/api/rooms", method="POST")
        self.assertEqual((seen["method"], seen["path"]), ("POST", "/api/rooms"))

    def test_other_paths_and_hosts_reach_no_app(self):
        for path in ["/skyjox/", "/v1/ready", "/history", "/api/rooms", "/internal/v1/health", "/accountsx"]:
            self.assertEqual(self.send(path).status, 404, path)
        self.assertEqual(self.send("/skyjo/", "other.example").status, 404)
        self.assertEqual(self.send("/healthz", "127.0.0.1").status, 200)

    def test_only_account_cookies_are_removed_from_game_requests(self):
        cases = {
            "__Host-acct_session=a": None,
            "__Host-acct_session=a; theme=dark": "theme=dark",
            "theme=dark; __Host-acct_session=a": "theme=dark",
            "a=1; __Host-acct_s=x; b=2;__Host-acct_t=y=z; c=3": "a=1; b=2; c=3",
            "__Host-acct_s=x;__Host-acct_t=y": None,
            "x__Host-acct_s=keep; __Host-other=keep; acct=__Host-acct_x": "x__Host-acct_s=keep; __Host-other=keep; acct=__Host-acct_x",
            "refresh_token=r": "refresh_token=r",
        }
        for sent, kept in cases.items():
            for path in ["/skyjo/", "/rage/api/rooms"]:
                seen, _ = self.echo(path, headers=[("Cookie", sent)])
                self.assertEqual("".join(self.header(seen, "cookie")), kept or "", sent)
            seen, _ = self.echo("/accounts/v1/session/ensure", headers=[("Cookie", sent)])
            self.assertEqual(self.header(seen, "cookie"), [sent])
        seen, _ = self.echo("/skyjo/", headers=[("Cookie", "__Host-acct_s=1"), ("Cookie", "b=2; __Host-acct_t=3")])
        self.assertNotIn("__Host-acct_", str(seen["headers"]))
        self.assertIn("b=2", str(self.header(seen, "cookie")))
        # A path that only looks like another route once cleaned up is no way around it.
        response = self.send("/accounts/../skyjo/x", headers=[("Cookie", "__Host-acct_s=1")])
        self.assertNotIn(b"__Host-acct_", response.read())

    def test_client_address_comes_only_from_npm(self):
        for path in ["/", "/skyjo/", "/flip7/api/rooms"]:
            for chain, expected in [
                (CLIENT, CLIENT),
                (f"198.51.100.1, {CLIENT}", CLIENT),
                (f"nonsense, {CLIENT}", CLIENT),
                ("2001:db8::7", "2001:db8::7"),
                ("192.168.50.20", "192.168.50.20"),
            ]:
                seen, _ = self.echo(path, chain=chain, headers=[
                    ("X-Real-IP", "198.51.100.9"), ("Forwarded", "for=198.51.100.9")])
                self.assertEqual(self.header(seen, "x-forwarded-for"), [expected], chain)
                self.assertEqual(self.header(seen, "x-real-ip"), [expected], chain)
                self.assertEqual(self.header(seen, "forwarded"), [])
            # ::1 stands in for another container: its claims are ignored.
            seen, _ = self.echo(path, peer="::1")
            self.assertEqual(self.header(seen, "x-forwarded-for"), ["::1"])

    def test_game_responses_stay_under_the_game(self):
        for game in ["skyjo", "pandemic"]:
            _, response = self.echo(f"/{game}/api/auth/refresh")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIsNone(response.headers["Service-Worker-Allowed"])
            self.assertEqual(response.headers.get_all("Set-Cookie"), [
                f"refresh_token=r; HttpOnly; SameSite=Strict; Path=/{game}/api/auth; Max-Age=60",
                f"root=r; Path=/{game}/"])
            _, response = self.echo(f"/{game}/assets/a.js")
            self.assertEqual(response.headers["Cache-Control"], "public, max-age=60")
            for sent, expected in {
                "http://games.danteb.com/icons/": f"/{game}/icons/", "/rooms/A?x=1": f"/{game}/rooms/A?x=1",
                "/": f"/{game}/", f"/{game}/rooms/A": f"/{game}/rooms/A", f"/{game}": f"/{game}/",
                "https://example.com/x": "https://example.com/x",
            }.items():
                response = self.send(f"/{game}/go/", headers=[("X-Test-Location", sent)])
                self.assertEqual(response.headers["Location"], expected, sent)

    def test_websocket_upgrade_and_frames(self):
        with socket.create_connection(("127.0.0.1", self.port), 10) as s:
            s.sendall(b"GET /pandemic/api/rooms/ABCD/ws?token=seat-secret HTTP/1.1\r\nHost: games.danteb.com\r\n"
                      b"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                      b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nCookie: __Host-acct_s=1\r\n\r\n")
            head = b""
            while b"\r\n\r\n" not in head:
                head += s.recv(1024)
            self.assertTrue(head.startswith(b"HTTP/1.1 101"), head)
            self.assertIn(b"/api/rooms/ABCD/ws?token=seat-secret", head)
            for message in [b"one", b"two"]:
                s.sendall(message)
                self.assertEqual(s.recv(1024), b"echo:" + message)

    def test_events_stream_and_end_with_the_page(self):
        started = time.monotonic()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/accounts/v1/events", headers={"Host": "games.danteb.com"})
        response = conn.getresponse()
        self.assertEqual(response.headers["Content-Type"], "text/event-stream")
        self.assertEqual([response.readline() for _ in range(3)], [b"data: 0\n", b"\n", b"data: 1\n"])
        self.assertLess(time.monotonic() - started, 2)
        self.apps["accounts"].stream_closed.clear()
        response.close()
        conn.close()
        self.assertTrue(self.apps["accounts"].stream_closed.wait(5), "accounts kept a stream nobody reads")

    def test_old_addresses_redirect(self):
        for game in GAMES:
            for path in ["/", "/rooms/ABCD?x=1&y=a%2Fb", "/api/rooms/A/ws?token=t", "/shared/abc_-123", "/a%20b", "//x"]:
                response = self.send(path, f"{game}.danteb.com")
                self.assertEqual(response.status, 301)
                self.assertEqual(response.headers["Location"], f"https://games.danteb.com/{game}{path}")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
        for path, target in {
            "/": "/?from=accounts", "/?a=1&b=2": "/?from=accounts&a=1&b=2",
            "/history?game=skyjo": "/accounts/history?game=skyjo", "/login": "/accounts/login",
            "/profiles/7": "/accounts/profiles/7", "/recover": "/accounts/recover", "/v1/ready": "/accounts/v1/ready",
            "/manifest.webmanifest": "/manifest.webmanifest",
        }.items():
            response = self.send(path, "accounts.danteb.com")
            self.assertEqual((response.status, response.headers["Location"]), (301, "https://games.danteb.com" + target))
            self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_cached_portal_redirect_is_cleared(self):
        _, response = self.echo("/?from=accounts")
        self.assertEqual(response.headers["Clear-Site-Data"], '"cache"')
        for path in ["/", "/accounts/login?from=accounts"]:
            self.assertIsNone(self.echo(path)[1].headers["Clear-Site-Data"])

    def test_only_sorry_clears_the_cache(self):
        for host in WORKERS:
            self.assertIsNone(self.send("/", f"{host}.danteb.com").headers["Clear-Site-Data"], host)
        self.assertEqual(self.send("/", "sorry.danteb.com").headers["Clear-Site-Data"], '"cache"')

    def test_old_workers_are_replaced(self):
        worker = (EDGE / "retired-worker.js").read_bytes()
        self.assertEqual(dict(re.findall(r'"(\w+)\.danteb\.com": "/(\w+)"', worker.decode())), {name: name for name in WORKERS})
        stale = [("If-None-Match", '"old"'), ("If-Modified-Since", "Thu, 31 Dec 2099 00:00:00 GMT"), ("Range", "bytes=0-9")]
        for name, path in WORKERS.items():
            response = self.send(path, f"{name}.danteb.com", headers=stale)
            self.assertEqual((response.status, response.read()), (200, worker), name)
            self.assertIn("javascript", response.headers["Content-Type"])
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        for host, path in [("sorry", "/sw.js"), ("skyjo", "/service-worker.js"), ("skyjo", "/retired-worker.js")]:
            self.assertEqual(self.send(path, f"{host}.danteb.com").status, 301)


class LogTest(EdgeCase):
    def test_no_query_or_token_is_logged(self):
        self.apps["rage"].stop()
        for host, path in [
            ("games", "/pandemic/api/rooms/A/ws?token=SECRET"), ("games", "/accounts/oauth/callback/x?code=SECRET"),
            ("games", "/skyjo?token=SECRET"), ("games", "/nowhere?token=SECRET"), ("games", "/rage/api/x?token=SECRET"),
            ("skyjo", "/api/rooms/A/ws?token=SECRET"), ("accounts", "/?token=SECRET"), ("unknown", "/?token=SECRET"),
            ("games", "/skyjo/shared/SECRET"), ("games", "/skyjo/api/shared/SECRET?x=1"), ("games", "/rage/shared/SECRET"),
            ("games", "/pandemic/party/SECRET"), ("games", "/flip7/api/party/SECRET"), ("pandemic", "/party/SECRET?x=1"),
            ("skyjo", "/shared/SECRET?x=1"), ("skyjo", "/shared/SECRET/shared/SECRET"),
        ]:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            conn.request("GET", path, headers={
                "Host": f"{host}.danteb.com", "Referer": "https://games.danteb.com/x?token=SECRET",
                "Cookie": "a=SECRET", "Authorization": "Bearer SECRET", "X-Forwarded-For": CLIENT})
            response = conn.getresponse()
            response.read()
            if path.startswith("/rage"):
                self.assertEqual((response.status, response.headers["Cache-Control"]), (502, "no-store"))
            conn.close()
        time.sleep(0.3)
        log = self.log.read_text()
        self.assertNotIn("SECRET", log)
        self.assertNotIn("?", log)
        lines = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
        access = [line for line in lines if line.get("logger", "").startswith("http.log.access")]
        self.assertGreaterEqual(len(access), 12)
        paths = [line["request"]["uri"] for line in access]
        for path in ["/pandemic/api/rooms/A/ws", "/skyjo/shared/", "/skyjo/api/shared/", "/rage/shared/", "/shared/",
                     "/pandemic/party/", "/flip7/api/party/", "/party/"]:
            self.assertIn(path, paths)
        self.assertEqual({line["request"]["client_ip"] for line in access}, {CLIENT})
        self.assertTrue([line for line in lines if line["level"] == "error"], log)


class ComposeTest(unittest.TestCase):
    """The addresses Caddy, NPM and Accounts rely on must agree."""

    def test_addresses_and_origin(self):
        web, core = ((DOCKER / f"compose.{name}.yml").read_text() for name in ["websites", "core"])
        caddyfile = (EDGE / "Caddyfile").read_text()
        npm = re.search(r"accounts_proxy:\n\s+ipv4_address: (\S+)", core)[1]
        edge = web[web.index("\n  games-edge:\n"):]
        bind = re.search(r"accounts_proxy:\n\s+ipv4_address: (\S+)", edge)[1]
        self.assertEqual(set(re.findall(r"\bbind (.+)", caddyfile)), {bind})
        self.assertEqual(re.findall(r"trusted_proxies static (.+)", caddyfile), [npm])
        self.assertEqual(re.search(r"ACCOUNTS_TRUSTED_PROXIES: (\S+)", web)[1], f"{npm},{bind}")
        self.assertRegex(edge, r"image: caddy:[\d.]+-alpine@sha256:[0-9a-f]{64}\n")
        self.assertNotIn("ports:", edge[:edge.index("healthcheck:")])
        addresses = re.findall(r"games_edge:\n\s+ipv4_address: (\S+)", web)
        self.assertEqual(len(addresses), len(set(addresses)))
        self.assertEqual(len(addresses), len(GAMES) + 1)
        self.assertNotIn("accounts.danteb.com", web)

    def test_a_cpu_limit_does_not_leave_one_thread(self):
        web = (DOCKER / "compose.websites.yml").read_text()
        for game in GAMES:
            service = re.search(rf"\n  {game}_server:\n(.*?)(?=\n  [\w-]+:\n)", web, re.S)[1]
            if "\n    cpus:" in service:
                self.assertIn('TOKIO_WORKER_THREADS: "8"', service, game)

    def test_registry(self):
        games = json.loads((DOCKER / "accounts/games.json").read_text())
        self.assertEqual({g["id"]: g["url"] for g in games}, {g: f"https://games.danteb.com/{g}" for g in GAMES})
        self.assertFalse(any("origin" in g for g in games))


if __name__ == "__main__":
    unittest.main()
