import copy
import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "setup-games-origin-proxy.sh"
OLD = {"skyjo": ("skyjo", 80), "sorry": ("sorry-game", 80), "pandemic": ("pandemic", 80), "stratego": ("stratego", 80),
       "fivecrowns": ("fivecrowns", 80), "flip7": ("flip7", 80), "rage": ("rage", 80), "accounts": ("accounts", 8080)}
ALIASES = {"games": "accounts", "field-tactics": "stratego", "five-crowns": "fivecrowns"}

LOG_FORMAT = SCRIPT.parents[1] / "nginx" / "games-log.conf"

# Runs the inner half here, and pretends NPM reaches Caddy unless EDGE_DOWN is
# set. NPM's files are in $NPM_CUSTOM. As in nginx, hosts that name the log
# format ($NPM_CUSTOM/in-use) are an error without it.
FAKE_DOCKER = """#!/bin/sh
broken() { [ -n "${NGINX_BROKEN:-}" ] || { [ -e "$NPM_CUSTOM/in-use" ] && [ ! -e "$NPM_CUSTOM/http_top.conf" ]; } ||
  { [ -n "${FORMAT_REFUSED:-}" ] && [ -e "$NPM_CUSTOM/http_top.conf" ]; }; }
case "$*" in
  *"nginxproxymanager curl"*) [ -z "${EDGE_DOWN:-}" ] ;;
  *"nginxproxymanager nginx -t") ! broken ;;
  *"nginxproxymanager nginx -s reload") ! broken && echo reload >> "$NPM_CUSTOM/reloads" ;;
  *"nginxproxymanager "*)
    while [ "$1" != nginxproxymanager ]; do shift; done; shift
    command=$(for arg; do printf "'%s' " "$arg"; done | sed "s|/data/nginx/custom|$NPM_CUSTOM|g")
    eval "$command" ;;
  *bmc-ip-monitor*) for mode; do :; done; GAMES_ORIGIN_INNER=1 exec sh -s -- "$mode" ;;
  *) echo "unexpected docker $*" >&2; exit 1 ;;
esac
"""


class OriginProxyTest(unittest.TestCase):
    def setUp(self):
        ids = iter(range(40, 60))
        common = {"certificate_id": 7, "ssl_forced": True, "hsts_enabled": True, "hsts_subdomains": False,
                  "http2_support": True, "block_exploits": True, "enabled": True, "owner_user_id": 1}
        proxy = {**common, "forward_scheme": "http", "caching_enabled": False, "allow_websocket_upgrade": True,
                 "access_list_id": 0, "locations": None, "trust_forwarded_proto": False}
        meta = {"nginx_online": True, "nginx_err": None}
        self.routes = {
            "proxy-hosts": [
                {**proxy, "id": next(ids), "domain_names": [f"{name}.danteb.com"], "forward_host": host, "forward_port": port,
                 "advanced_config": f"# {name}'s own $config;\n", "meta": dict(meta)}
                for name, (host, port) in OLD.items()
            ] + [{**proxy, "id": next(ids), "domain_names": ["cloud.danteb.com"], "forward_host": "nextcloud",
                  "forward_port": 80, "advanced_config": "", "meta": dict(meta)}],
            "redirection-hosts": [
                {**common, "id": next(ids), "domain_names": [f"{name}.danteb.com"], "forward_scheme": "https",
                 "forward_domain_name": f"{target}.danteb.com", "forward_http_code": 301, "preserve_path": True,
                 "advanced_config": "", "meta": dict(meta)} for name, target in ALIASES.items()],
            "dead-hosts": [],
        }
        self.original = copy.deepcopy(self.routes)
        self.writes, self.fail_on = [], None
        case = self

        class FakeNPM(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, body, status=200):
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def handle_any(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                if self.path == "/api/tokens":
                    return self.reply({"token": "test-token"})
                kind, _, row_id = self.path.removeprefix("/api/nginx/").partition("/")
                if kind == "certificates":
                    return self.reply({"domain_names": ["*.danteb.com"]})
                rows = case.routes[kind]
                if self.command == "GET":
                    return self.reply(rows)
                case.writes.append((self.command, kind))
                if case.fail_on == len(case.writes):
                    return self.reply({}, 500)
                if self.command == "DELETE":
                    rows[:] = [r for r in rows if r["id"] != int(row_id)]
                    return self.reply(True)
                # As NPM's schema: flags are booleans, and unknown keys are errors.
                allowed = {"domain_names", "forward_scheme", "certificate_id", "ssl_forced", "hsts_enabled",
                           "hsts_subdomains", "http2_support", "block_exploits", "advanced_config", "meta"}
                allowed |= ({"forward_domain_name", "forward_http_code", "preserve_path"} if kind == "redirection-hosts" else
                            {"forward_host", "forward_port", "trust_forwarded_proto", "caching_enabled",
                             "allow_websocket_upgrade", "access_list_id", "locations"})
                if set(body) - allowed:
                    return self.reply({"unknown": sorted(set(body) - allowed)}, 400)
                if self.command == "PUT":
                    row, = [r for r in rows if r["id"] == int(row_id)]
                else:
                    taken = {d for k in case.routes.values() for r in k for d in r["domain_names"]}
                    if taken & set(body["domain_names"]):
                        return self.reply({}, 400)
                    row = {"id": 100 + len(case.writes), "enabled": True, "trust_forwarded_proto": False, "meta": {}}
                    if kind == "redirection-hosts":
                        del row["trust_forwarded_proto"]
                    rows.append(row)
                row.update({k: v for k, v in body.items() if k != "meta"})
                used = [r for rows in case.routes.values() for r in rows if "games_" in r.get("advanced_config", "")]
                (case.custom / "in-use").touch() if used else (case.custom / "in-use").unlink(missing_ok=True)
                online = not used or (case.custom / "http_top.conf").exists()
                row["meta"] = {**row["meta"], **body.get("meta", {}), "nginx_online": online}
                self.reply({"id": row["id"]})

            do_GET = do_POST = do_PUT = do_DELETE = handle_any

        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeNPM)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.custom = Path(temp.name, "custom")
        self.custom.mkdir()
        self.installed = self.custom / "http_top.conf"
        docker = Path(temp.name, "docker")
        docker.write_text(FAKE_DOCKER)
        docker.chmod(0o755)
        self.state = Path(temp.name, "home", "games-origin", "npm-before.json")
        self.env = dict(os.environ, NPM_CUSTOM=str(self.custom), PATH=f"{temp.name}:{os.environ['PATH']}", HOME=f"{temp.name}/home",
                        NPM_HOST="127.0.0.1", NPM_PORT=str(server.server_port), NPM_EMAIL="e", NPM_PASSWORD="secret-pw")

    def run_script(self, mode, *, ok=True, **env):
        result = subprocess.run(["sh", str(SCRIPT), mode], env={**self.env, **env}, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        self.assertNotIn("secret-pw", result.stdout + result.stderr)
        self.assertNotIn("test-token", result.stdout + result.stderr)
        return result.stdout + result.stderr

    def hosts(self, routes=None):
        """Every host by name, without the parts NPM owns (locations null means [])."""
        return {r["domain_names"][0]: {"kind": kind, **{k: v for k, v in r.items() if k not in ("id", "meta", "owner_user_id")},
                                       **({"locations": r["locations"] or []} if "locations" in r else {})}
                for kind, rows in (routes or self.routes).items() for r in rows}

    def assert_restored(self):
        self.assertEqual(self.hosts(), self.hosts(self.original))
        self.assertFalse(self.installed.exists())

    def reset(self):
        self.routes, self.writes, self.fail_on = copy.deepcopy(self.original), [], None
        self.state.unlink(missing_ok=True)
        for path in self.custom.iterdir():
            path.unlink()

    def assert_switched(self):
        self.assertEqual(self.installed.read_text(), LOG_FORMAT.read_text())
        self.assertEqual({p.name for p in self.custom.iterdir()}, {"http_top.conf", "in-use", "reloads"})
        hosts = self.hosts()
        for name in [*OLD, "games"]:
            host = hosts[f"{name}.danteb.com"]
            self.assertEqual((host["kind"], host["forward_host"], host["forward_port"]), ("proxy-hosts", "games-edge", 8080))
            self.assertIn("X-Forwarded-For $realip_remote_addr;", host["advanced_config"])
            self.assertTrue(host["advanced_config"].startswith("access_log off;"))
            self.assertEqual(host["advanced_config"].count("games_proxy if=$games_log_wanted;"), 2)
            self.assertEqual(host["certificate_id"], 7)
        for alias, game in {"field-tactics": "stratego", "five-crowns": "fivecrowns"}.items():
            host = hosts[f"{alias}.danteb.com"]
            self.assertEqual(host["kind"], "redirection-hosts")
            self.assertIn(f"return 301 https://games.danteb.com/{game}$request_uri;", host["advanced_config"])
        self.assertEqual(hosts["cloud.danteb.com"], self.hosts(self.original)["cloud.danteb.com"])
        self.assertEqual(len(hosts), 12)

    def test_check_apply_repeat_and_rollback(self):
        self.assertEqual(self.run_script("--check").count(": before"), 11)
        self.assertEqual(self.writes, [])
        self.assertFalse(self.state.exists() or self.installed.exists())
        self.run_script("--apply")
        self.assert_switched()
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)
        saved, count = self.state.read_text(), len(self.writes)
        self.run_script("--apply")
        self.assertEqual((self.state.read_text(), len(self.writes)), (saved, count))
        self.assertEqual(self.run_script("--check").count(": switched"), 11)
        self.run_script("--rollback")
        self.assert_restored()
        self.assertEqual(self.run_script("--check").count(": before"), 11)
        self.run_script("--rollback")
        self.run_script("--apply")
        self.assert_switched()

    def test_any_failed_write_can_be_repeated_or_rolled_back(self):
        # games is deleted and created; the other ten are updated.
        for failing in range(1, 13):
            for recover, check in [("--apply", self.assert_switched), ("--rollback", self.assert_restored)]:
                with self.subTest(failing=failing, recover=recover):
                    self.reset()
                    self.fail_on = failing
                    self.run_script("--apply", ok=False)
                    self.fail_on = None
                    self.run_script(recover)
                    check()

    def test_failed_rollback_can_be_repeated(self):
        for failing in range(1, 13):
            self.reset()
            self.run_script("--apply")
            self.writes, self.fail_on = [], failing
            self.run_script("--rollback", ok=False)
            self.assertTrue(self.installed.exists(), "a host may still use it")
            self.fail_on = None
            self.run_script("--rollback")
            self.assert_restored()

    def test_refuses_unexpected_hosts_before_writing(self):
        changes = [
            lambda r: r["proxy-hosts"][0].update(forward_host="elsewhere"),
            lambda r: r["proxy-hosts"][0]["domain_names"].append("extra.danteb.com"),
            lambda r: r["proxy-hosts"][0].update(enabled=False),
            lambda r: r["proxy-hosts"].pop(0),
            lambda r: r["dead-hosts"].append({"id": 9, "domain_names": ["rage.danteb.com"], "enabled": True, "meta": {}}),
            lambda r: r["redirection-hosts"][0].update(forward_domain_name="other.danteb.com"),
        ]
        for change in changes:
            self.routes = copy.deepcopy(self.original)
            change(self.routes)
            self.run_script("--check", ok=False)
            self.run_script("--apply", ok=False)
            self.assertEqual(self.writes, [])
            self.assertFalse(self.state.exists())

    def test_someone_elses_later_change_is_not_overwritten(self):
        self.run_script("--apply")
        self.routes["proxy-hosts"][2]["advanced_config"] = "changed by hand"
        count = len(self.writes)
        self.assertIn("pandemic.danteb.com: other", self.run_script("--rollback", ok=False))
        self.assertEqual(len(self.writes), count)

    def test_needs_the_edge_and_the_saved_settings(self):
        self.run_script("--apply", ok=False, EDGE_DOWN="1")
        self.run_script("--rollback", ok=False)
        self.assertEqual(self.writes, [])
        self.run_script("--apply")
        self.state.unlink()
        # Saving again now would record the new settings as the old ones.
        self.run_script("--apply", ok=False)
        self.assertFalse(self.state.exists())
        self.assertEqual(len(self.writes), 12)

    def test_log_format_is_safe_to_install_and_remove(self):
        # Broken before we start, or refused by nginx: no host is touched.
        self.run_script("--apply", ok=False, NGINX_BROKEN="1")
        self.assertFalse(self.installed.exists())
        self.run_script("--apply", ok=False, FORMAT_REFUSED="1")
        self.assertEqual((self.writes, self.hosts()), ([], self.hosts(self.original)))
        self.assertEqual(list(self.custom.iterdir()), [])
        # Someone else's file is never replaced.
        self.installed.write_text("map $a $b {}\n")
        for mode in ["--check", "--apply", "--rollback"]:
            self.run_script(mode, ok=False)
        self.assertEqual((self.writes, self.installed.read_text()), ([], "map $a $b {}\n"))
        # An older copy of ours is, or comes back if the new one is refused.
        outdated = LOG_FORMAT.read_text().splitlines()[0] + "\n# older\n"
        self.installed.write_text(outdated)
        self.run_script("--apply", ok=False, FORMAT_REFUSED="1")
        self.assertEqual(self.installed.read_text(), outdated)
        self.run_script("--apply")
        self.assert_switched()

    def test_missing_log_format_is_reported_and_repaired(self):
        self.run_script("--apply")
        self.assertIn("log format: installed", self.run_script("--check"))
        self.installed.unlink()
        self.assertIn("before NPM restarts", self.run_script("--check", ok=False))
        self.run_script("--apply")
        self.assertEqual(self.installed.read_text(), LOG_FORMAT.read_text())
        self.run_script("--check")

    def test_log_format_stays_while_something_uses_it(self):
        self.run_script("--apply")
        other = self.routes["proxy-hosts"][8]
        self.assertEqual(other["domain_names"], ["cloud.danteb.com"])
        other["advanced_config"] = "access_log /x games_proxy;"
        self.run_script("--rollback", ok=False)
        self.assertEqual(self.installed.read_text(), LOG_FORMAT.read_text())

    def test_offline_host_can_be_rolled_back(self):
        self.run_script("--apply")
        self.routes["proxy-hosts"][0]["meta"]["nginx_online"] = False
        self.assertIn("not online", self.run_script("--check", ok=False))
        self.run_script("--rollback")
        self.assert_restored()


if __name__ == "__main__":
    unittest.main()
