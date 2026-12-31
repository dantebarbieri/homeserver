"""Runs docker/games-edge/Caddyfile in a real Caddy in front of fake apps.

Uses $CADDY_BIN, or `caddy` on PATH. The Caddyfile is the committed one with
only its addresses changed, and every change must apply.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

EDGE = Path(__file__).resolve().parents[1] / "games-edge"
CADDY = os.environ.get("CADDY_BIN") or shutil.which("caddy")
GAMES = ["skyjo", "sorry", "pandemic", "stratego", "fivecrowns", "flip7", "rage"]
WORKERS = {
    "accounts": "/sw.js", "skyjo": "/sw.js", "fivecrowns": "/sw.js", "flip7": "/sw.js", "rage": "/sw.js",
    "pandemic": "/service-worker.js", "stratego": "/service-worker.js",
}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeApp(ThreadingHTTPServer):
    """Echoes each request as JSON, plus a socket, an event stream and cookies."""

    daemon_threads = True

    def __init__(self, name):
        self.name, self.stream_closed = name, threading.Event()
        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def stop(self):
        self.shutdown()
        self.server_close()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.partition("?")[0]
        if self.headers.get("Upgrade") == "websocket":
            return self.echo_socket()
        if path == "/accounts/v1/events":
            return self.event_stream()
        body = json.dumps({
            "app": self.server.name, "method": self.command, "path": self.path,
            "headers": [[k.lower(), v] for k, v in self.headers.items()],
        }).encode()
        self.send_response(302 if path.startswith("/go/") else 200)
        if path.startswith("/go/"):
            self.send_header("Location", self.headers["X-Test-Location"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=60")
        self.send_header("Service-Worker-Allowed", "/")
        self.send_header("Set-Cookie", "refresh_token=r; HttpOnly; SameSite=Strict; Path=/api/auth; Max-Age=60")
        self.send_header("Set-Cookie", "root=r; Path=/")
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_PUT = do_DELETE = do_GET

    def echo_socket(self):
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("X-Path", self.path)
        self.end_headers()
        self.close_connection = True
        while data := self.connection.recv(1024):
            self.connection.sendall(b"echo:" + data)

    def event_stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            for n in range(100):
                self.wfile.write(b"data: %d\n\n" % n)
                self.wfile.flush()
                time.sleep(0.2)
        except OSError:
            self.server.stream_closed.set()


@unittest.skipUnless(CADDY, "needs Caddy: set CADDY_BIN")
class EdgeCase(unittest.TestCase):
    # Tests may rewrite the public origin to stay on this machine.
    public = None

    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.apps = {name: FakeApp(name) for name in ["accounts", *GAMES]}
        cls.dir = Path(tempfile.mkdtemp())
        config = (EDGE / "Caddyfile").read_text()
        changes = [
            (r"\bbind 10\.253\.240\.124\b", "bind 127.0.0.1 ::1"),
            (r"\btrusted_proxies static 10\.253\.240\.122\b", "trusted_proxies static 127.0.0.1"),
            (r"root \* /etc/caddy\b", f"root * {cls.dir}"),
            (r"(?m)^(http://.*):8080 \{", rf"\1:{cls.port} {{"),
            (r"\baccounts:8080\b", f"127.0.0.1:{cls.apps['accounts'].server_port}"),
            *((rf"\b{g}:80\b", f"127.0.0.1:{cls.apps[g].server_port}") for g in GAMES),
        ]
        if cls.public:
            changes += [(r"https://games\.danteb\.com", cls.public.format(port=cls.port)),
                        (r"http://([a-z0-9]+)\.danteb\.com", r"http://\1.localhost")]
        for pattern, replacement in changes:
            config, count = re.subn(pattern, replacement, config)
            assert count, f"the Caddyfile no longer contains {pattern}"
        (cls.dir / "Caddyfile").write_text(config)
        worker = (EDGE / "retired-worker.js").read_text()
        if cls.public:
            worker = worker.replace("https://games.danteb.com", cls.public.format(port=cls.port)).replace(".danteb.com", ".localhost")
        (cls.dir / "retired-worker.js").write_text(worker)
        cls.log = cls.dir / "log"
        cls.start_caddy()

    @classmethod
    def start_caddy(cls):
        with cls.log.open("ab") as log:
            cls.caddy = subprocess.Popen(
                [CADDY, "run", "--config", cls.dir / "Caddyfile", "--adapter", "caddyfile"],
                stdout=log, stderr=log, env={**os.environ, "HOME": str(cls.dir), "XDG_DATA_HOME": str(cls.dir)})
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", cls.port), 1).close()
                return
            except OSError:
                time.sleep(0.05)
        raise AssertionError(cls.log.read_text())

    @classmethod
    def tearDownClass(cls):
        cls.caddy.terminate()
        cls.caddy.wait(15)
        for app in cls.apps.values():
            app.stop()
        shutil.rmtree(cls.dir)
