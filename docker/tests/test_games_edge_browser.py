"""Old installed games and cached redirects, in real browsers.

Skipped without Playwright:
  uv run --no-project --with playwright python -m unittest discover -s docker/tests -p 'test_games_edge_browser.py'
GAMES_EDGE_BROWSERS picks the browsers (default: chromium).
"""
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from games_edge import EdgeCase

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

OLD_WORKER = b"""
self.addEventListener("install", e => e.waitUntil(caches.open("old-v1").then(c => c.add("/"))));
self.addEventListener("activate", e => e.waitUntil(clients.claim()));
self.addEventListener("fetch", e => { if (e.request.mode === "navigate") e.respondWith(caches.match("/")); });
"""


class OldSite(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        host = self.headers["Host"]
        if host.startswith("games."):
            self.send_response(301)
            self.send_header("Location", f"http://{host.replace('games.', 'accounts.', 1)}{self.path}")
            self.end_headers()
            return
        worker = self.path in ("/sw.js", "/service-worker.js")
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript" if worker else "text/html")
        self.end_headers()
        self.wfile.write(OLD_WORKER if worker else b"<title>old</title>")


@unittest.skipUnless(sync_playwright, "needs Playwright")
class BrowserTest(EdgeCase):
    public = "http://games.localhost:{port}"

    def test_installed_games_and_cached_redirects_move(self):
        for name in os.environ.get("GAMES_EDGE_BROWSERS", "chromium").split():
            with self.subTest(browser=name), sync_playwright() as playwright:
                browser = getattr(playwright, name).launch()
                try:
                    self.move(browser.new_context())
                finally:
                    browser.close()

    def url(self, host, path="/"):
        return f"http://{host}.localhost:{self.port}{path}"

    def move(self, context):
        self.caddy.terminate()
        self.caddy.wait(15)
        old = ThreadingHTTPServer(("127.0.0.1", self.port), OldSite)
        old.daemon_threads = True
        threading.Thread(target=old.serve_forever, daemon=True).start()
        page = context.new_page()
        for host, worker in [("skyjo", "/sw.js"), ("stratego", "/service-worker.js")]:
            page.goto(self.url(host))
            page.evaluate("""async url => {
                await navigator.serviceWorker.register(url);
                await navigator.serviceWorker.ready;
                if (!navigator.serviceWorker.controller)
                  await new Promise(r => navigator.serviceWorker.addEventListener("controllerchange", r));
            }""", worker)
        page.goto(self.url("games"))
        self.assertEqual(page.url, self.url("accounts"))
        old.shutdown()
        old.server_close()
        type(self).start_caddy()

        for host, worker in [("skyjo", "/sw.js"), ("stratego", "/service-worker.js")]:
            page.goto(self.url(host, "/rooms/ABCD?x=1"), wait_until="commit")
            self.assertEqual(page.title(), "old", "the old worker should answer first")
            page.wait_for_url(self.url("games", f"/{host}/rooms/ABCD?x=1"), timeout=60000)
            page.goto(self.url(host, worker))
            self.assertEqual(page.evaluate("caches.keys()"), [])
            self.assertEqual(page.evaluate("navigator.serviceWorker.getRegistrations().then(r => r.length)"), 0)

        # The old permanent redirect may be cached; it must not loop, and is then forgotten.
        response = page.goto(self.url("games"))
        self.assertEqual(response.status, 200)
        self.assertIn(page.url, [self.url("games"), self.url("games", "/?from=accounts")])
        page.goto(self.url("games"))
        self.assertEqual(page.url, self.url("games"))


if __name__ == "__main__":
    unittest.main()
