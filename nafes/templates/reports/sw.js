// عامل الخدمة: يخزن غلاف الواجهة للعمل عند انقطاع الاتصال بالخادم؛ طلبات /api لا تُخزَّن أبدًا (لا بيانات طلاب في الكاش).
const V = 'nafes-shell-v2';
const SHELL = ['/', '/static/css/app.css', '/static/js/app.js', '/static/js/api.js', '/static/js/ui.js', '/static/js/charts.js',
  '/static/js/pages_core.js', '/static/js/pages_edu.js', '/static/js/pages_results.js', '/static/js/pages_ops.js', '/static/manifest.webmanifest'];
self.addEventListener('install', e => e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/')) return;
  e.respondWith(fetch(e.request).then(r => { const cp = r.clone(); caches.open(V).then(c => c.put(e.request, cp)); return r; }).catch(() => caches.match(e.request)));
});
