// Only the empty shell is cacheable. Never cache authenticated API responses.
const cacheName = "maintenance-shell-1";
self.oninstall = event => event.waitUntil(caches.open(cacheName).then(cache => cache.add("/")));
self.onactivate = event => event.waitUntil(self.clients.claim());
self.onfetch = event => {
  if (event.request.url === self.location.origin + "/" && event.request.method === "GET")
    event.respondWith(caches.open(cacheName).then(cache => cache.match("/")));
};
