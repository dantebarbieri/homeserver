// Replaces the service worker of a game's old address (docker/docs/GAMES-EDGE.md).
// Without it, installed games would keep opening their cached copy.
const HOME = "https://games.danteb.com";
const PATHS = {
  "accounts.danteb.com": "/accounts",
  "skyjo.danteb.com": "/skyjo",
  "pandemic.danteb.com": "/pandemic",
  "stratego.danteb.com": "/stratego",
  "fivecrowns.danteb.com": "/fivecrowns",
  "flip7.danteb.com": "/flip7",
  "rage.danteb.com": "/rage",
};

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => event.waitUntil(retire()));

async function retire() {
  // navigate() only works on pages this worker controls.
  await self.clients.claim();
  const pages = await self.clients.matchAll({ type: "window" });
  await self.registration.unregister();
  for (const page of pages) {
    const address = page.frameType === "nested" ? null : moved(page.url);
    // Once, and never to the page's own address: the browser may have stored the
    // old page, which registers this worker again, and so on for ever. Not
    // awaited: a page load can itself wait for this worker to activate.
    if (address) page.navigate(address).catch(() => {});
  }
  const names = await caches.keys();
  await Promise.allSettled(names.map(name => caches.delete(name)));
}

// The same redirects as in the Caddyfile. The host comes only from this file.
function moved(url) {
  const prefix = PATHS[self.location.hostname];
  if (!prefix) return null;
  const { pathname, search, hash } = new URL(url);
  // The bare address may be stored as a permanent redirect back to accounts.
  if (prefix === "/accounts" && pathname === "/") return `${HOME}/?from=accounts${search.replace("?", "&")}${hash}`;
  return HOME + prefix + pathname + search + hash;
}
