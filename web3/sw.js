// SPDX-License-Identifier: AGPL-3.0-or-later
// Keeps a copy of the page so it opens without internet.
const C = 'os-tree-wiki-v7';
const FILES = ['./', 'index.html', 'app.html', 'data.json', 'stats.json', 'poster-dark-thumb.png', 'poster-light-thumb.png', 'hero-dark.webp', 'hero-light.webp', 'tree.svg', 'fonts/arimo.woff2', 'fonts/inter.woff2', 'fonts/space-grotesk.woff2', 'manifest.webmanifest', 'icon.svg'];
self.addEventListener('install', e => e.waitUntil(caches.open(C).then(c => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const cp = r.clone(); caches.open(C).then(c => c.put(e.request, cp)); } return r; })
    .catch(() => caches.match(e.request, {ignoreSearch: true}).then(r => r || caches.match('app.html'))));
});
