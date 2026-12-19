// App shell offline; API calls always go to the network (the app queues readings itself).
const CACHE = "fogline-v2";
const SHELL = ["./", "index.html", "styles.css", "app.js", "config.js", "vendor/maplibre-gl.js", "vendor/maplibre-gl.css", "assets/icon.svg", "assets/hero.jpg", "estimator.js"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL))));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request)));
});
