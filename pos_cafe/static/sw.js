// Service worker de b´coffe. Hace instalable la app y guarda lo mínimo para arrancar rápido.
// Reglas importantes:
//  - Nada de /api/ ni de formularios (POST) pasa por aquí: siempre van directo al servidor.
//  - Las páginas (HTML) NO se guardan: traen datos de ventas, caja y usuarios y no deben quedar en el equipo.
//  - Sin internet solo se muestra /offline: por ahora no se pueden registrar ventas sin conexión.
const VERSION = "bcoffe-v3";            // súbelo (v2, v3…) si cambias este archivo
const ESTATICOS = VERSION + "-estaticos";
const IMAGENES = VERSION + "-imagenes";
const PRECARGA = ["/offline", "/static/css/pos.css", "/static/css/glass.css", "/static/js/pwa.js", "/static/js/glass.js",
                  "/static/icons/icon-192.png", "/static/icons/icon-512.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(ESTATICOS).then(c => c.addAll(PRECARGA)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(
    caches.keys()
      .then(ks => Promise.all(ks.filter(k => !k.startsWith(VERSION)).map(k => caches.delete(k))))
      .then(() => self.clients.claim()));
});

self.addEventListener("fetch", e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;   // fuentes de Google, POST, etc.: normal
  if (url.pathname.startsWith("/api/")) return;                          // datos en vivo: nunca desde caché

  if (req.mode === "navigate") {                                         // páginas: siempre del servidor
    e.respondWith(fetch(req).catch(() => caches.match("/offline")));
    return;
  }
  if (url.pathname.startsWith("/static/")) {                             // código y estilos: lo más nuevo, o el guardado
    e.respondWith(
      fetch(req).then(res => {
        if (res.ok) { const copia = res.clone(); caches.open(ESTATICOS).then(c => c.put(req, copia)); }
        return res;
      }).catch(() => caches.match(req, { ignoreSearch: true })));
    return;
  }
  if (/^\/productos\/\d+\/imagen$/.test(url.pathname)) {                 // fotos: la URL cambia con ?v=, así que se guardan
    e.respondWith(caches.open(IMAGENES).then(c => c.match(req).then(hit => hit || fetch(req).then(res => {
      if (res.ok) c.put(req, res.clone());
      return res;
    }))));
  }
});
