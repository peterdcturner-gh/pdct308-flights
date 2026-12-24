// Flights app offline helper v2.7 — caches the app itself; timetables are saved by the app on the device.
var CACHE = "flights-v2.7";
var FILES = ["./", "index.html", "app.css?v=2.7", "app.js?v=2.7", "manifest.json", "icon-180.png", "airlines/", "airlines/data.js?v=2.7"];
self.addEventListener("install", function (e) { e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(FILES); })); self.skipWaiting(); });
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (ks) { return Promise.all(ks.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); })); }));
  self.clients.claim();
});
self.addEventListener("fetch", function (e) {
  var u = new URL(e.request.url);
  if (u.pathname.indexOf("/api/") === 0 || e.request.method !== "GET") return;   // live data never cached here
  e.respondWith(fetch(e.request).then(function (r) {
    var copy = r.clone(); caches.open(CACHE).then(function (c) { c.put(e.request, copy); }); return r;
  }).catch(function () { return caches.match(e.request).then(function (m) { return m || caches.match(u.pathname.indexOf("/airlines") === 0 ? "airlines/" : "index.html"); }); }));
});
