const CACHE = 'easylabel-v11';

// Network first, cache as offline fallback, so a new app.js is used right away.
// (Cache-first kept old versions alive until the app was fully closed.)
self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('fetch', (e) => {
    if (e.request.method !== 'GET') return;
    e.respondWith(
        fetch(e.request).then((resp) => {
            if (resp.ok) {
                const clone = resp.clone();
                caches.open(CACHE).then((c) => c.put(e.request, clone));
            }
            return resp;
        }).catch(() => caches.match(e.request)),
    );
});

// Clean up old caches on activation and take over open pages
self.addEventListener('activate', (e) => {
    e.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))),
        ).then(() => self.clients.claim()),
    );
});
