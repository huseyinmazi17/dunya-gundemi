/* Dünya Gündemi — çevrimdışı önbellek. Uygulama kabuğu önbellekten, veri önce ağdan (yoksa son kayıtlı). */
var KABUK = "dg-kabuk-a25b22594e";
var VERI = "dg-veri";
var DOSYALAR = ["./", "index.html", "manifest.webmanifest", "simge-180.png", "simge-192.png", "simge-512.png"];

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(KABUK).then(function (c) { return c.addAll(DOSYALAR); }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (adlar) {
    return Promise.all(adlar.filter(function (a) { return a !== KABUK && a !== VERI; }).map(function (a) { return caches.delete(a); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener("fetch", function (e) {
  var u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  if (u.pathname.endsWith("/veri.json")) {
    e.respondWith(fetch(e.request).then(function (y) {
      if (y.ok) { var kopya = y.clone(); caches.open(VERI).then(function (c) { c.put("veri.json", kopya); }); }
      return y;
    }).catch(function () {
      return caches.open(VERI).then(function (c) { return c.match("veri.json"); }).then(function (y) {
        return y || new Response("{}", { status: 503, headers: { "Content-Type": "application/json" } });
      });
    }));
    return;
  }
  if (e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).catch(function () { return caches.match("index.html"); }));
    return;
  }
  e.respondWith(caches.match(e.request).then(function (y) { return y || fetch(e.request); }));
});
