/* Only the public UI shell can enter this named cache. No /api/ route is intercepted. */
const PREFIX = 'stopbell-public-v1-';
const NAME = PREFIX + 'r001-03';
const FILES = ['/index.html', '/ride.svg', '/bell.svg', '/station.css',
  '/client.js', '/station.js', '/vendor/react.production.min.js',
  '/vendor/react-dom.production.min.js'];
async function warm() {
  const bucket = await caches.open(NAME);
  const missing = [];
  for (const name of FILES) if (!await bucket.match(name)) missing.push(name);
  if (missing.length) await bucket.addAll(missing.map(url => new Request(url, {cache:'reload'})));
}
self.addEventListener('install', ev => ev.waitUntil(warm().then(() => self.skipWaiting())));
self.addEventListener('activate', ev => ev.waitUntil((async () => {
  for (const name of await caches.keys()) {
    if (name !== NAME && name.startsWith(PREFIX)) await caches.delete(name);
  }
  await self.clients.claim();
})()));
self.addEventListener('message', ev => {
  if (ev.data === 'warm-stopbell') ev.waitUntil(warm().catch(() => undefined));
});
self.addEventListener('fetch', ev => {
  const req = ev.request;
  if (req.method !== 'GET' || req.headers.has('Authorization')) return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  const name = url.pathname === '/' ? '/index.html' : url.pathname;
  if (!FILES.includes(name)) return;
  // Do not persist query strings, channels, applicant data or requests.
  ev.respondWith((async () => {
    const hit = await caches.match(name, {cacheName:NAME});
    return hit || fetch(req);
  })());
});
