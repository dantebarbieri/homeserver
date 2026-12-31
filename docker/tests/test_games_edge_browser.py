"""Browsers that used the old addresses, after the move, in real browsers.

Skipped without Playwright:
  uv run --no-project --with playwright python -m unittest discover -s docker/tests -p 'test_games_edge_browser.py'
GAMES_EDGE_BROWSERS picks the browsers (default: chromium).
"""
import functools
import os
import tempfile
import threading
import time
import unittest
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from games_edge import WORKERS, EdgeCase

try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    sync_playwright = None

# The three kinds of worker the old addresses had.
CLAIM = 'self.addEventListener("activate", e => e.waitUntil(clients.claim()));'
CACHE = 'self.addEventListener("install", e => e.waitUntil(caches.open("old-v1").then(c => c.add("/"))));' + CLAIM
CACHE_FIRST = CACHE + """
self.addEventListener("fetch", e => { if (e.request.mode === "navigate") e.respondWith(caches.match("/")); });"""
# SvelteKit's: a redirect to another host is no usable answer, so it shows its copy.
NETWORK_FIRST = CACHE + """
self.addEventListener("fetch", e => { if (e.request.mode === "navigate") e.respondWith(
  fetch(e.request).then(r => r.status >= 200 ? r : caches.match("/").then(c => c ?? Response.error()))); });"""
PUSH_ONLY = 'self.addEventListener("install", () => self.skipWaiting());' + CLAIM
OLD_WORKERS = {"accounts": PUSH_ONLY, "pandemic": NETWORK_FIRST, "stratego": NETWORK_FIRST}
OLD_PAGE = """<title>old</title><script>
fetch("/api/meta").catch(() => {});
// As Skyjo does. Without it, going to the page's own address is a reload to
// Chromium, which skips the stored copy and hides a loop.
if (location.host.startsWith("skyjo.") && location.pathname === "/") history.replaceState({}, "", "/rules");
if (%s) addEventListener("load", () => navigator.serviceWorker.register("%s"));
</script>"""
# Skyjo and Sorry sent pages without Cache-Control: browsers reuse those for a
# tenth of their age.
NO_CACHE_CONTROL = ["skyjo", "sorry"]
AGE = 10 * 86400
# A visit takes a handful of page loads and requests. A loop makes thousands.
LIMIT = 25


class OldSite(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 1  # Or a connection opened ahead would still reach it after the move.

    def log_message(self, *args):
        pass

    def do_GET(self):
        name = self.headers["Host"].split(".")[0]
        if name == "games":
            self.send_response(301)
            self.send_header("Location", f"http://{self.headers['Host'].replace('games.', 'accounts.', 1)}{self.path}")
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        worker = self.path == WORKERS.get(name)
        body = OLD_WORKERS.get(name, CACHE_FIRST) if worker else OLD_PAGE % (int(name in WORKERS), WORKERS.get(name))
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript" if worker else "text/html")
        self.send_header("Content-Length", str(len(body.encode())))
        self.send_header("Connection", "close")
        self.send_header("Last-Modified", formatdate(time.time() - AGE, usegmt=True))
        if worker or name not in NO_CACHE_CONTROL or self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body.encode())


def each_browser(test):
    @functools.wraps(test)
    def run(self):
        for name in os.environ.get("GAMES_EDGE_BROWSERS", "chromium").split():
            with self.subTest(browser=name), sync_playwright() as playwright:
                self.browser, self.contexts = getattr(playwright, name), []
                try:
                    test(self)
                finally:
                    for context in self.contexts:
                        context.close()
    return run


@unittest.skipUnless(sync_playwright, "needs Playwright")
class BrowserTest(EdgeCase):
    public = "http://games.localhost:{port}"

    def url(self, host, path="/"):
        return f"http://{host}.localhost:{self.port}{path}"

    def person(self):
        """A page in a browser profile on disk. WebKit's temporary ones soon forget
        a worker's caches but keep the worker, which then can only fail."""
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        context = self.browser.launch_persistent_context(folder.name)
        self.contexts.append(context)
        return context.pages[0] if context.pages else context.new_page()

    def old_visits(self, hosts):
        """A page for each host, of someone who used its old address."""
        self.caddy.terminate()
        self.caddy.wait(15)
        old = ThreadingHTTPServer(("127.0.0.1", self.port), OldSite)
        old.daemon_threads = True
        old.handle_error = lambda *args: None
        threading.Thread(target=old.serve_forever, daemon=True).start()
        pages = []
        try:
            for host in hosts:
                page = self.person()
                page.goto(self.url("games"))
                self.assertEqual(page.url, self.url("accounts"))
                if host != "accounts":  # Already there. Leaving now could stop its worker's installation for good.
                    page.goto(self.url(host))
                if host in WORKERS:
                    # Not by events or worker.state, which WebKit can miss.
                    for _ in range(40):
                        if page.evaluate("!!navigator.serviceWorker.controller"):
                            break
                        page.wait_for_timeout(250)
                        if page.evaluate("navigator.serviceWorker.getRegistration().then(r => !!r?.active)"):
                            page.goto(self.url(host))
                    else:
                        self.fail(f"{host}: the old worker did not start")
                page.goto("about:blank")
                pages.append(page)
        finally:
            old.shutdown()
            old.server_close()
            time.sleep(OldSite.timeout + 0.5)
            type(self).start_caddy()
        return pages

    def visit(self, page, address, expected, seconds=15):
        """Opens an old address, waits for the new one and then a little more, and
        fails on any loop. Returns whether the browser arrived."""
        loads = []
        note = lambda frame: loads.append(frame.url) if frame == page.main_frame else None
        requests = lambda: self.log.read_text().count("http.log.access")
        page.on("framenavigated", note)
        before = requests()
        try:
            page.goto(address, wait_until="commit")
        except Error:
            pass  # Interrupted by the move itself.
        end = time.monotonic() + seconds
        while page.url != expected and time.monotonic() < end and len(loads) <= LIMIT:
            page.wait_for_timeout(50)
        page.wait_for_timeout(1500)
        page.remove_listener("framenavigated", note)
        self.assertLessEqual(len(loads), LIMIT, f"{address} loops: {loads[-3:]}")
        self.assertLessEqual(requests() - before, LIMIT, f"{address} loops")
        return page.url == expected

    @each_browser
    def test_every_old_address_moves_on_the_first_visit(self):
        rest = "/rooms/ABCD?x=1&y=a%2Fb#top"
        cases = [(host, path, self.url("games", f"/{host}{path}"))
                 for host in WORKERS if host != "accounts" for path in ["/", rest]]
        cases += [("skyjo", "//evil.example/x?y=//evil.example", self.url("games", "/skyjo//evil.example/x?y=//evil.example")),
                  # Not the bare address, which these browsers know as a redirect back.
                  ("accounts", "/", self.url("games", "/?from=accounts")),
                  ("accounts", "/?a=1#top", self.url("games", "/?from=accounts&a=1#top")),
                  ("accounts", "/history?game=skyjo#top", self.url("games", "/accounts/history?game=skyjo#top"))]
        pages = self.old_visits([host for host, _, _ in cases])
        for page, (host, path, expected) in zip(pages, cases):
            with self.subTest(host=host, path=path):
                stored = self.browser.name == "webkit" and (host, path) == ("skyjo", "/")
                moved = self.visit(page, self.url(host, path), expected, 3 if stored else 15)
                if stored and not moved:
                    # WebKit then shows its stored page without looking for a
                    # new worker, until the copy is too old (GAMES-EDGE.md).
                    continue
                self.assertTrue(moved, page.url)
                if host == "accounts":
                    continue  # Its worker never answers for a page, so it may be replaced later.
                # Nothing of the old site is left to come back.
                page.goto(self.url(host, WORKERS[host]))
                self.assertEqual(page.evaluate("caches.keys()"), [])
                self.assertEqual(page.evaluate("navigator.serviceWorker.getRegistrations().then(r => r.length)"), 0)

    @each_browser
    def test_sorry_moves_by_the_second_visit(self):
        expected = self.url("games", "/sorry/")
        page, = self.old_visits(["sorry"])
        self.assertTrue(self.visit(page, self.url("sorry"), expected, 3) or
                        self.visit(page, self.url("sorry"), expected), page.url)

    @each_browser
    def test_a_page_that_cannot_be_moved_does_not_loop(self):
        script = self.dir / "retired-worker.js"
        real = script.read_text()
        self.addCleanup(script.write_text, real)
        refused = real.replace("page.navigate(address)", 'Promise.reject(new TypeError("refused"))')
        unknown = real.replace('"skyjo.localhost"', '"other.localhost"')
        for text in [refused, unknown]:
            self.assertNotEqual(text, real)
            script.write_text(text)
            page, = self.old_visits(["skyjo"])
            self.visit(page, self.url("skyjo"), self.url("games", "/skyjo/"), 3)
        script.write_text(real)

    @each_browser
    def test_the_cached_portal_redirect_is_forgotten(self):
        page, = self.old_visits(["accounts"])
        self.assertTrue(self.visit(page, self.url("games"), self.url("games", "/?from=accounts"), 5) or
                        page.url == self.url("games"), page.url)
        page.goto(self.url("games"))
        self.assertEqual(page.url, self.url("games"))


if __name__ == "__main__":
    unittest.main()
