// 3City Saha: uygulama kabuğunu önbellekte tutar, internet yokken de açılır.
// İş listesi ve bekleyen eylemler uygulamanın kendi deposunda (localStorage) durur; API istekleri önbelleğe alınmaz.
const CACHE = 'saha-v1'
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(['/saha.html', '/saha.webmanifest', '/saha-icon.svg']))); self.skipWaiting() })
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))); self.clients.claim() })
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url)
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/')) return
  if (u.pathname === '/saha.html' || e.request.mode === 'navigate') {
    // önce ağ, yoksa önbellek
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put('/saha.html', c)); return r }).catch(() => caches.match('/saha.html')))
    return
  }
  if (u.pathname.startsWith('/assets/')) {
    // derleme dosyaları değişmez adlı: önce önbellek
    e.respondWith(caches.match(e.request).then(h => h || fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r })))
  }
})
