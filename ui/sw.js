/* Miko — cache mínimo do shell. Nunca cacheia API, áudio ou WebSocket. */
const CACHE = "miko-shell-v50";

function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  const output = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) output[i] = raw.charCodeAt(i);
  return output;
}
const SHELL = [
  "/",
  "/static/style.css",
  "/static/app.js",
  "/static/network.js",
  "/static/home.js",
  "/static/gaming.js",
  "/static/music-dance.js",
  "/static/avatar.js",
  "/static/live2d.js",
  "/static/music.js",
  "/static/camera.js",
  "/static/handsfree.js",
  "/static/library.js",
  "/static/style.js",
  "/manifest.webmanifest",
  "/static/icons/miko-192.png",
  "/static/icons/miko-512.png",
  "/static/icons/miko-maskable-512.png",
  "/static/icons/miko-180.png",
  "/static/icons/favicon-32.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname === "/ws") return;
  if (url.pathname.startsWith("/models/")) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() => caches.match("/").then((hit) => hit || Response.error()))
    );
    return;
  }

  if (url.pathname.startsWith("/static/") || url.pathname === "/manifest.webmanifest") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => caches.match(request).then((hit) => hit || Response.error()))
    );
  }
});

self.addEventListener("push", (event) => {
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch (_) {
    payload = { body: event.data ? event.data.text() : "" };
  }
  const title = payload.title || "Miko";
  const options = {
    body: payload.body || "Você tem uma novidade.",
    icon: "/static/icons/miko-192.png",
    badge: "/static/icons/miko-192.png",
    tag: payload.tag || "miko",
    data: {
      url: payload.url || "/",
      kind: payload.kind || "routine",
      ts: payload.ts || Date.now(),
    },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const relative =
    (event.notification.data && event.notification.data.url) || "/";
  const targetUrl = new URL(relative, self.location.origin).href;
  event.waitUntil(
    (async () => {
      const list = await clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const client of list) {
        if ("focus" in client) {
          try {
            await client.focus();
            if ("navigate" in client) await client.navigate(targetUrl);
          } catch (_) {
            /* cliente antigo pode recusar navegação */
          }
          return;
        }
      }
      if (clients.openWindow) await clients.openWindow(targetUrl);
    })()
  );
});

self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil(
    (async () => {
      try {
        const response = await fetch("/api/push/status", { credentials: "same-origin" });
        if (!response.ok) return;
        const status = await response.json();
        if (!status.public_key) return;
        const subscription = await self.registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(status.public_key),
        });
        await fetch("/api/push/subscribe", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            subscription: subscription.toJSON(),
            user_agent: "service-worker",
          }),
        });
      } catch (_) {
        /* renovação automática é opcional */
      }
    })()
  );
});
