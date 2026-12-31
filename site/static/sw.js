"use strict";

// Le service des notifications, dans le navigateur. Il ne garde aucune page et ne touche à aucune requête : il montre ce que le site
// envoie, et ouvre la partie quand on appuie.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

self.addEventListener("push", e => {
  let told = {};
  try { told = e.data.json().notification || {}; } catch (err) { /* un message illisible se montre quand même : l'iPhone l'exige */ }
  e.waitUntil(self.registration.showNotification(told.title || "Jungle Diff", {
    body: told.body || "Une partie est analysée.", lang: "fr", tag: told.tag || "partie", renotify: true,
    icon: "/static/icone-192.png", data: {to: told.navigate || "/"}}));
});

self.addEventListener("notificationclick", e => {
  e.notification.close();
  const asked = new URL((e.notification.data || {}).to || "/", self.location.origin);
  const to = asked.origin === self.location.origin ? asked.href : "/";
  e.waitUntil((async () => {
    const pages = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    for (const page of pages) {
      try { await page.focus(); } catch (err) { /* elle change quand même de partie */ }
      try { if (await page.navigate(to)) return; } catch (err) { /* cette page ne se laisse pas conduire : on en ouvre une autre */ }
    }
    await self.clients.openWindow(to);
  })());
});
