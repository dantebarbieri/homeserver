// Replaces the service worker of a game's old address (docker/docs/GAMES-EDGE.md).
// Without it, installed games would keep opening their cached copy.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => event.waitUntil(retire()));

async function retire() {
  const names = await caches.keys();
  await Promise.allSettled(names.map(name => caches.delete(name)));
  // navigate() only works on pages this worker controls.
  await self.clients.claim();
  const pages = await self.clients.matchAll({ type: "window" });
  await self.registration.unregister();
  // Not awaited: a page load can itself wait for this worker to activate.
  for (const page of pages) page.navigate(page.url).catch(() => {});
}
