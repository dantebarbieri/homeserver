import http.client
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest

import server


def state(**extra):
    return {"schemaVersion": 1, "settings": {}, "checkpoints": [], "adjustments": [], "vacations": [], **extra}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.logs = []
        self.store = server.Store(self.dir, clock=lambda: 1_800_000_000, log=self.logs.append)

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_then_revisions_increment(self):
        self.assertEqual(self.store.get(), {"revision": 0, "savedAt": None, "savedBy": None, "state": None})
        first = self.store.put(0, state(note="a"), "dante")
        self.assertEqual(first["revision"], 1)
        self.assertEqual(first["savedBy"], "dante")
        self.assertEqual(self.store.put(1, state(note="b"))["revision"], 2)
        reloaded = server.Store(self.dir).get()
        self.assertEqual(reloaded["revision"], 2)
        self.assertEqual(reloaded["state"]["note"], "b")

    def test_stale_base_revision_conflicts_with_current_state(self):
        self.store.put(0, state(note="theirs"))
        with self.assertRaises(server.APIError) as caught:
            self.store.put(0, state(note="mine"))
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(caught.exception.extra["revision"], 1)
        self.assertEqual(caught.exception.extra["state"]["note"], "theirs")
        self.assertEqual(self.store.get()["state"]["note"], "theirs")

    def test_schema_versions(self):
        with self.assertRaises(server.APIError) as caught:
            self.store.put(0, state(schemaVersion=server.SCHEMA_VERSION + 1))
        self.assertEqual(caught.exception.status, 422)
        for bad in ({"schemaVersion": True}, {"schemaVersion": 0}, {}, []):
            with self.assertRaises(ValueError):
                self.store.put(0, bad)

    def test_atomic_write_leaves_old_file_when_write_fails(self):
        self.store.put(0, state(note="good"))
        original = os.replace
        def fail(*args):
            raise OSError("disk full")
        server.os.replace = fail
        try:
            with self.assertRaises(OSError):
                self.store.put(1, state(note="lost"))
        finally:
            server.os.replace = original
        self.assertEqual(json.loads((self.dir / "state.json").read_text())["state"]["note"], "good")
        self.assertEqual([p.name for p in self.dir.iterdir() if p.name.endswith(".tmp")], [])
        self.assertEqual(self.store.get()["revision"], 1)

    def test_backups_per_revision_and_day_are_pruned(self):
        old = server.KEEP_REVISIONS
        server.KEEP_REVISIONS = 3
        try:
            for revision in range(5):
                self.store.put(revision, state(n=revision))
        finally:
            server.KEEP_REVISIONS = old
        names = sorted(p.name for p in (self.dir / "backups").iterdir())
        self.assertEqual(names, ["rev-00000003.json", "rev-00000004.json", "rev-00000005.json"])
        daily = list((self.dir / "daily").iterdir())
        self.assertEqual(len(daily), 1)
        self.assertEqual(json.loads(daily[0].read_text())["revision"], 5)

    def test_corrupt_state_recovers_from_newest_valid_backup(self):
        for revision in range(3):
            self.store.put(revision, state(n=revision))
        (self.dir / "backups" / "rev-00000003.json").write_text("{broken")
        (self.dir / "state.json").write_text("{broken")
        store = server.Store(self.dir, clock=lambda: 1_800_000_000, log=self.logs.append)
        doc = store.get()
        self.assertEqual(doc["revision"], 2)
        self.assertTrue((self.dir / "state.json.corrupt-1800000000").exists())
        self.assertEqual(json.loads((self.dir / "state.json").read_text())["revision"], 2)
        self.assertTrue(any("recovered revision 2" in line for line in self.logs))

    def test_corrupt_state_without_backup_refuses_and_keeps_file(self):
        (self.dir / "state.json").write_text('{"revision": 1, "state": NaN}')
        for action in (self.store.get, lambda: self.store.put(0, state())):
            with self.assertRaises(server.APIError) as caught:
                action()
            self.assertEqual(caught.exception.status, 503)
        self.assertTrue((self.dir / "state.json").exists())

    def test_missing_state_recovers_backup(self):
        self.store.put(0, state(n=1))
        (self.dir / "state.json").unlink()
        self.assertEqual(server.Store(self.dir, log=self.logs.append).get()["revision"], 1)


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.web = base / "web"
        (self.web / "engine").mkdir(parents=True)
        (self.web / "index.html").write_text("<!doctype html><title>t</title>")
        (self.web / "engine" / "index.mjs").write_text("export {};")
        (self.web / "engine" / "engine.test.mjs").write_text("test")
        (self.web / "engine" / "CONTRACT.md").write_text("doc")
        (self.web / "microsoft").mkdir()
        (self.web / "microsoft" / "index.html").write_text("<!doctype html><title>dto</title>")
        (base / "secret.html").write_text("secret")
        self.store = server.Store(base / "state", log=lambda message: None)
        self.dto = server.Store(base / "state" / "microsoft", log=lambda message: None, schema_version=1)
        self.httpd = server.PlannerServer(("127.0.0.1", 0), self.store, self.web, {server.DTO_API: self.dto})
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=5)
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        all_headers = {"Content-Type": "application/json"} if body is not None else {}
        all_headers.update(headers or {})
        try:
            connection.request(method, path, body=body, headers=all_headers)
            response = connection.getresponse()
            return response, response.read()
        finally:
            connection.close()

    def test_oversized_body_is_rejected_from_headers(self):
        # Only headers are sent: the server must answer before reading (or needing) the body.
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=5)
        try:
            connection.putrequest("PUT", "/api/state")
            connection.putheader("Content-Type", "application/json")
            connection.putheader("Content-Length", str(server.MAX_BODY + 1))
            connection.endheaders()
            response = connection.getresponse()
            self.assertEqual(response.status, 413, response.read())
        finally:
            connection.close()
        self.assertEqual(self.store.get()["revision"], 0)

    def test_get_put_conflict_round_trip(self):
        response, data = self.request("GET", "/api/state")
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)["revision"], 0)
        response, data = self.request("PUT", "/api/state", {"baseRevision": 0, "state": state()}, {"Remote-User": "anjali"})
        self.assertEqual(response.status, 200, data)
        self.assertEqual(json.loads(data)["savedBy"], "anjali")
        response, data = self.request("PUT", "/api/state", {"baseRevision": 0, "state": state()})
        self.assertEqual(response.status, 409)
        body = json.loads(data)
        self.assertEqual(body["revision"], 1)
        self.assertEqual(body["state"]["schemaVersion"], 1)

    def test_deeply_nested_state_is_rejected_with_a_response(self):
        depth = 5000
        body = b'{"baseRevision":0,"state":{"schemaVersion":1,"x":' + b'{"a":' * depth + b"0" + b"}" * depth + b"}}"
        response, data = self.request("PUT", "/api/state", body)
        self.assertEqual(response.status, 400, data)
        self.assertEqual(self.request("GET", "/api/state")[0].status, 200)

    def test_json_depth_limit_ignores_brackets_in_strings(self):
        ok = '{"a":' * server.MAX_DEPTH + '"[[{{\\"[" ' + "}" * server.MAX_DEPTH
        self.assertEqual(len(json.dumps(server.strict_json(ok))) > 0, True)
        with self.assertRaises(ValueError):
            server.strict_json("[" * (server.MAX_DEPTH + 1) + "]" * (server.MAX_DEPTH + 1))

    def test_security_headers(self):
        response, _ = self.request("GET", "/api/state")
        self.assertIn("default-src 'self'", response.getheader("Content-Security-Policy"))
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))

    def test_put_rejections(self):
        good = {"baseRevision": 0, "state": state()}
        cases = [
            (b"{bad", {}, 400),
            (b'{"baseRevision":0,"state":{"schemaVersion":1},"x":1}', {}, 400),
            (b'{"baseRevision":-1,"state":{"schemaVersion":1}}', {}, 400),
            (b'{"baseRevision":0,"state":{"schemaVersion":1,"n":NaN}}', {}, 400),
            (json.dumps(good).encode(), {"Content-Type": "text/plain"}, 415),
            (json.dumps(good).encode(), {"Origin": "https://evil.example"}, 403),
            (json.dumps(good).encode(), {"Sec-Fetch-Site": "cross-site"}, 403),
        ]
        for body, headers, status in cases:
            response, data = self.request("PUT", "/api/state", body, headers)
            self.assertEqual(response.status, status, (headers, data[:80]))
        self.assertEqual(self.store.get()["revision"], 0)
        response, _ = self.request("POST", "/api/state", good)
        self.assertEqual(response.status, 405)

    def test_same_origin_put_allowed(self):
        port = self.httpd.server_address[1]
        response, _ = self.request("PUT", "/api/state", {"baseRevision": 0, "state": state()},
                                   {"Origin": f"http://127.0.0.1:{port}", "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(response.status, 200)

    def test_microsoft_plan_is_stored_separately(self):
        response, data = self.request("PUT", server.DTO_API, {"baseRevision": 0, "state": {"schemaVersion": 1, "owner": "dante"}})
        self.assertEqual(response.status, 200, data)
        self.assertEqual(json.loads(self.request("GET", server.DTO_API)[1])["state"]["owner"], "dante")
        self.assertEqual(json.loads(self.request("GET", "/api/state")[1])["revision"], 0)
        self.assertTrue((self.store.dir / "microsoft" / "state.json").exists())
        self.assertFalse((self.store.dir / "state.json").exists())
        response, data = self.request("PUT", "/api/state", {"baseRevision": 0, "state": state()})
        self.assertEqual(response.status, 200, data)
        self.assertEqual(self.dto.get()["revision"], 1)
        response, _ = self.request("PUT", server.DTO_API, {"baseRevision": 1, "state": {"schemaVersion": 2}})
        self.assertEqual(response.status, 422)
        response, _ = self.request("POST", server.DTO_API, {})
        self.assertEqual((response.status, response.getheader("Allow")), (405, "GET, HEAD, PUT"))
        response, _ = self.request("PUT", "/api/microsoft/other", {"baseRevision": 0, "state": state()})
        self.assertEqual((response.status, response.getheader("Allow")), (405, "GET, HEAD"))

    def test_healthz_checks_every_plan(self):
        self.dto.get()
        (self.dto.dir / "state.json").write_text("{broken")
        self.dto.loaded = False
        response, _ = self.request("GET", "/healthz")
        self.assertEqual(response.status, 503)

    def test_static_files_and_traversal(self):
        response, data = self.request("GET", "/")
        self.assertEqual((response.status, response.getheader("Content-Type")), (200, "text/html; charset=utf-8"))
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        response, _ = self.request("GET", "/engine/index.mjs")
        self.assertEqual(response.getheader("Content-Type"), "text/javascript; charset=utf-8")
        self.assertEqual(response.getheader("Cache-Control"), "no-cache")
        response, data = self.request("GET", "/microsoft/")
        self.assertEqual((response.status, data), (200, b"<!doctype html><title>dto</title>"))
        response, data = self.request("GET", "/microsoft")
        self.assertEqual((response.status, response.getheader("Location"), data), (308, "/microsoft/", b""))
        for path in ("/../secret.html", "/%2e%2e/secret.html", "/engine/..%2f..%2fsecret.html", "/.hidden.html",
                     "/engine/engine.test.mjs", "/engine/CONTRACT.md", "/engine%5c..%5c..%5csecret.html",
                     "/missing.html", "/api/other", "/engine", "/nowhere"):
            response, _ = self.request("GET", path)
            self.assertEqual(response.status, 404, path)

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlinks_are_not_served(self):
        (self.web / "link.html").symlink_to(Path(self.tmp.name) / "secret.html")
        response, _ = self.request("GET", "/link.html")
        self.assertEqual(response.status, 404)

    def test_healthz(self):
        response, data = self.request("GET", "/healthz")
        self.assertEqual((response.status, json.loads(data)), (200, {"ok": True}))
        (self.store.dir / "state.json").write_text("{broken")
        self.store.loaded = False
        response, _ = self.request("GET", "/healthz")
        self.assertEqual(response.status, 503)

    def test_client_disconnect_is_not_a_storage_error(self):
        handler = server.Handler.__new__(server.Handler)
        handler.path, handler.close_connection, sent = "/api/state", False, []
        handler.respond = lambda *args, **kwargs: sent.append(args)

        def abort():
            raise ConnectionAbortedError(10053, "aborted")

        handler.handle_errors(abort)
        self.assertEqual((sent, handler.close_connection), ([], True))

    def test_ipv6_host_also_accepts_ipv4(self):
        try:
            with socket.socket(socket.AF_INET6) as probe:
                probe.bind(("::1", 0))
        except OSError as error:
            self.skipTest(f"No IPv6 loopback: {error}")
        httpd = server.PlannerServer(("::", 0), self.store, self.web)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            for host in ("127.0.0.1", "::1"):
                connection = http.client.HTTPConnection(host, httpd.server_address[1], timeout=5)
                try:
                    connection.request("GET", "/healthz")
                    self.assertEqual(connection.getresponse().status, 200, host)
                finally:
                    connection.close()
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
