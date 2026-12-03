#!/usr/bin/env python3
"""Vacation Planner state + static server. Standard library only.

One JSON document per plan (PwC at /api/state, Microsoft DTO at
/api/microsoft/state), each saved atomically with an integer revision for
optimistic concurrency and rolling backups. The forecasts run in the browser.
"""

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import socket
import socketserver
import sys
import tempfile
import threading
import time
from urllib.parse import unquote, urlsplit

MAX_BODY = 1024 * 1024
MAX_FILE = 8 * 1024 * 1024
MAX_DEPTH = 64  # State nests ~5 deep; deep input can overflow small (musl) thread stacks in json.
SCHEMA_VERSION = 1  # Newest PwC state schema this build's engine understands.
DTO_SCHEMA_VERSION = 1  # Newest Microsoft DTO state schema (web/engine/dto.mjs).
PWC_API = "/api/state"
DTO_API = "/api/microsoft/state"
KEEP_REVISIONS = 200
KEEP_DAILY = 120
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json", ".woff2": "font/woff2",
}
SEGMENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}\Z")
USER = re.compile(r"[A-Za-z0-9._@+-]{1,100}\Z")
BACKUP = re.compile(r"rev-(\d{8,})\.json\Z")
DAILY = re.compile(r"\d{4}-\d{2}-\d{2}\.json\Z")
JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
BRACKET = re.compile(r"[\[\]{}]")
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


class APIError(Exception):
    def __init__(self, status, message, extra=None):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra or {}


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def strict_json(raw):
    def reject(value):
        raise ValueError("Non-finite JSON number")
    # Checked without recursion before json parses (and later encodes) anything.
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    depth = 0
    for match in BRACKET.finditer(JSON_STRING.sub("", raw)):
        depth += 1 if match.group() in "[{" else -1
        if depth > MAX_DEPTH:
            raise ValueError("JSON nested too deeply")
    return json.loads(raw, parse_constant=reject)


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def check_state(state):
    if not isinstance(state, dict):
        raise ValueError("state must be an object")
    version = state.get("schemaVersion")
    if not is_int(version) or version < 1:
        raise ValueError("state.schemaVersion must be an integer >= 1")
    return version


def check_document(doc):
    if not isinstance(doc, dict) or not is_int(doc.get("revision")) or doc["revision"] < 1:
        raise ValueError("Invalid revision")
    if not isinstance(doc.get("savedAt"), str) or not (doc.get("savedBy") is None or isinstance(doc["savedBy"], str)):
        raise ValueError("Invalid metadata")
    check_state(doc.get("state"))
    return doc


def fsync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return  # Windows cannot open directories; rename is still atomic there.
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data):
    """Write bytes to path via temp file + fsync + rename + directory fsync."""
    path = Path(path)
    fd, temp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
    fsync_dir(path.parent)


def read_limited(path):
    with open(path, "rb") as stream:
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError("File too large")
    return raw


class Store:
    """state.json plus backups/rev-NNNNNNNN.json and daily/YYYY-MM-DD.json."""

    def __init__(self, state_dir, clock=time.time, log=None, schema_version=None):
        self.dir = Path(state_dir)
        self.schema_version = SCHEMA_VERSION if schema_version is None else schema_version
        self.file = self.dir / "state.json"
        self.backups = self.dir / "backups"
        self.daily = self.dir / "daily"
        self.clock = clock
        self.log = log or (lambda message: print(message, file=sys.stderr, flush=True))
        self.lock = threading.Lock()
        self.doc = None
        self.loaded = False
        self.error = None

    def _load(self):
        """Load once; on corruption, set the file aside and recover the newest valid backup."""
        if self.loaded:
            if self.error:
                raise APIError(503, self.error)
            return self.doc
        for folder in (self.backups, self.daily):
            folder.mkdir(parents=True, exist_ok=True)
        try:
            self.doc = check_document(strict_json(read_limited(self.file)))
        except FileNotFoundError:
            self.doc = self._newest_backup()
            if self.doc:
                self.log(f"state.json missing; recovered revision {self.doc['revision']} from backup")
                atomic_write(self.file, self._encode(self.doc))
        except (OSError, ValueError, UnicodeError) as error:
            self.doc = self._newest_backup()
            if not self.doc:
                # Leave the file in place so a restart can't silently start from empty.
                self.loaded, self.error = True, "Saved state is unreadable and no backup is valid; see the server log"
                self.log(f"state.json unreadable ({type(error).__name__}); no valid backup; refusing to serve or save")
                raise APIError(503, self.error) from None
            aside = self.dir / f"state.json.corrupt-{int(self.clock())}"
            os.replace(self.file, aside)
            self.log(f"state.json unreadable ({type(error).__name__}); moved to {aside.name}; "
                     f"recovered revision {self.doc['revision']} from backup")
            atomic_write(self.file, self._encode(self.doc))
        self.loaded = True
        return self.doc

    def _newest_backup(self):
        for path in sorted(self._revision_backups(), key=lambda item: item[0], reverse=True):
            try:
                return check_document(strict_json(read_limited(path[1])))
            except (OSError, ValueError, UnicodeError):
                continue
        return None

    def _revision_backups(self):
        try:
            entries = list(self.backups.iterdir())
        except OSError:
            return []
        return [(int(match.group(1)), entry) for entry in entries if (match := BACKUP.fullmatch(entry.name))]

    @staticmethod
    def _encode(doc):
        return (json.dumps(doc, allow_nan=False, ensure_ascii=False, separators=(",", ":")) + "\n").encode()

    def get(self):
        with self.lock:
            self._load()
            return self.get_unlocked()

    def put(self, base_revision, state, user=None):
        version = check_state(state)
        if version > self.schema_version:
            raise APIError(422, f"State schema {version} is newer than this server supports ({self.schema_version})")
        with self.lock:
            doc = self._load()
            current = doc["revision"] if doc else 0
            if base_revision != current:
                raise APIError(409, "Someone else saved first", self.get_unlocked())
            if doc and version < doc["state"]["schemaVersion"]:
                raise APIError(409, "Saved state uses a newer schema; reload the page", self.get_unlocked())
            now = self.clock()
            new = {"revision": current + 1, "savedAt": utc(now), "savedBy": user, "state": state}
            data = self._encode(new)
            if len(data) > MAX_FILE:
                raise APIError(413, "State too large")
            atomic_write(self.file, data)
            self.doc = new
            self._backup(new, data, now)
            return {"revision": new["revision"], "savedAt": new["savedAt"], "savedBy": user}

    def get_unlocked(self):
        doc = self.doc
        if doc is None:
            return {"revision": 0, "savedAt": None, "savedBy": None, "state": None}
        return doc

    def _backup(self, doc, data, now):
        # Backups are best effort: a failure here must not fail a save that already succeeded.
        try:
            atomic_write(self.backups / f"rev-{doc['revision']:08d}.json", data)
            atomic_write(self.daily / (datetime.fromtimestamp(now, timezone.utc).date().isoformat() + ".json"), data)
            for _, path in sorted(self._revision_backups())[:-KEEP_REVISIONS]:
                path.unlink(missing_ok=True)
            days = sorted(entry for entry in self.daily.iterdir() if DAILY.fullmatch(entry.name))
            for path in days[:-KEEP_DAILY]:
                path.unlink(missing_ok=True)
        except OSError as error:
            self.log(f"backup failed: {type(error).__name__}")

    def healthy(self):
        with self.lock:
            self._load()
        if not os.access(self.dir, os.W_OK) or not os.access(self.backups, os.W_OK):
            raise APIError(503, "State directory is not writable")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "VacationPlanner"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, format, *args):
        pass  # Never log URLs or bodies.

    def respond(self, status, body, content_type="application/json; charset=utf-8", cache="no-store", location=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), interest-cohort=()")
        self.send_header("Content-Security-Policy", CSP)
        if status == 405:
            self.send_header("Allow", "GET, HEAD, PUT" if urlsplit(self.path).path in self.server.stores else "GET, HEAD")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_errors(self, action):
        try:
            if len(self.path) > 2048:
                raise APIError(414, "Request target too long")
            action()
        except APIError as error:
            self.respond(error.status, {"error": error.message, **error.extra})
        except (ValueError, UnicodeError, RecursionError):
            self.respond(400, {"error": "Invalid request"})
        except (ConnectionError, TimeoutError):  # Client went away (reset, aborted, broken pipe).
            self.close_connection = True
        except OSError as error:
            self.server.store.log(f"I/O error: {type(error).__name__}")
            self.respond(503, {"error": "Storage unavailable"})

    def do_GET(self):
        self.handle_errors(self._get)

    do_HEAD = do_GET

    def do_PUT(self):
        self.handle_errors(self._put)

    def do_POST(self):
        self.handle_errors(self._not_allowed)

    def _not_allowed(self):
        raise APIError(405, "Method not allowed")

    do_PATCH = do_DELETE = do_OPTIONS = do_TRACE = do_CONNECT = do_POST

    def _get(self):
        path = urlsplit(self.path).path
        stores = self.server.stores
        if path in stores:
            self.respond(200, stores[path].get())
        elif path == "/healthz":
            for store in stores.values():
                store.healthy()
            self.respond(200, {"ok": True})
        elif path.startswith("/api/"):
            raise APIError(404, "Not found")
        else:
            self._static(path)

    def _static(self, path):
        name = unquote(path, errors="strict")
        if name.endswith("/"):
            name += "index.html"
        parts = name.split("/")[1:]
        if (not name.startswith("/") or "\\" in name or "\0" in name or not parts
                or any(not SEGMENT.fullmatch(part) for part in parts)
                or parts[-1].endswith(".test.mjs")):
            raise APIError(404, "Not found")
        suffix = os.path.splitext(parts[-1])[1].lower()
        root = self.server.web_root
        if not suffix and root.joinpath(*parts, "index.html").is_file():
            self.respond(308, b"", "text/plain; charset=utf-8", location=f"{name}/")
            return
        if suffix not in STATIC_TYPES:
            raise APIError(404, "Not found")
        target = root.joinpath(*parts)
        try:
            resolved = target.resolve(strict=True)
        except (OSError, RuntimeError):
            raise APIError(404, "Not found") from None
        if resolved != target or root not in resolved.parents or not resolved.is_file():
            raise APIError(404, "Not found")  # Symlinks and escapes.
        try:
            raw = read_limited(resolved)
        except (OSError, ValueError):
            raise APIError(404, "Not found") from None
        self.respond(200, raw, STATIC_TYPES[suffix], cache="no-store" if suffix == ".html" else "no-cache")  # Authenticated pages are never stored.

    def _put(self):
        store = self.server.stores.get(urlsplit(self.path).path)
        if store is None:
            raise APIError(405, "Method not allowed")
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin is not None and origin not in (f"https://{host}", f"http://{host}"):
            raise APIError(403, "Cross-origin request refused")
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            raise APIError(403, "Cross-origin request refused")
        content_type = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            raise APIError(415, "Content-Type must be application/json")
        if self.headers.get("Transfer-Encoding"):
            raise APIError(411, "Content-Length required")
        length = self.headers.get("Content-Length")
        if length is None or not length.isdigit():
            raise APIError(411, "Content-Length required")
        length = int(length)
        if length > MAX_BODY:
            raise APIError(413, f"Body over {MAX_BODY} bytes")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise APIError(400, "Truncated body")
        try:
            body = strict_json(raw.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError):
            raise APIError(400, "Invalid JSON") from None
        try:
            if not isinstance(body, dict) or set(body) != {"baseRevision", "state"}:
                raise ValueError("Body must be {baseRevision, state}")
            if not is_int(body["baseRevision"]) or body["baseRevision"] < 0:
                raise ValueError("baseRevision must be an integer >= 0")
            check_state(body["state"])
        except ValueError as error:
            raise APIError(400, str(error)) from None
        user = self.headers.get("Remote-User")
        user = user if user and USER.fullmatch(user) else None
        self.respond(200, store.put(body["baseRevision"], body["state"], user))


class PlannerServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, address, store, web_root, extra_stores=None):
        """store serves /api/state; extra_stores maps other API paths to their stores."""
        self.store, self.web_root = store, Path(web_root).resolve()
        self.stores = {PWC_API: store, **(extra_stores or {})}
        self.workers = threading.BoundedSemaphore(16)
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, Handler)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:  # "::" also accepts IPv4, as NPM may try either.
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

    def process_request(self, request, client_address):
        if not self.workers.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.workers.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.workers.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", default=os.environ.get("STATE_DIR", "/state"))
    parser.add_argument("--web-root", default=str(Path(__file__).resolve().parent.parent / "web"))
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    store = Store(args.state_dir)
    dto = Store(Path(args.state_dir) / "microsoft", schema_version=DTO_SCHEMA_VERSION)
    for plan in (store, dto):
        try:
            plan.get()
        except APIError as error:
            plan.log(f"{plan.dir}: {error.message}")  # Keep serving so /healthz reports it.
    with PlannerServer((args.host, args.port), store, args.web_root, {DTO_API: dto}) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
