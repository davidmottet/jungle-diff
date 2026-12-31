"use strict";

// La carte « Notifications » de la page Compte : activer sur cet appareil, ou dire ce qu'il manque pour y arriver.
(() => {
  const card = document.getElementById("notifications"), now = document.getElementById("push-now");
  if (!card || !now) return;
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const installed = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const able = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const show = (...nodes) => now.replaceChildren(...nodes);

  async function post(path, body) {
    const r = await fetch(path, {method: "POST", body: JSON.stringify(body), headers: {"Content-Type": "application/json",
      "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value}});
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "Le site ne répond pas comme prévu. Réessaie.");
    return data;
  }

  // Le navigateur n'enregistre un script de service que si une règle nommée en donne l'adresse (parties/middleware.py).
  function worker() {
    const rule = window.trustedTypes && window.trustedTypes.createPolicy("notifications", {createScriptURL: () => "/sw.js"});
    return navigator.serviceWorker.register(rule ? rule.createScriptURL("") : "/sw.js", {scope: "/"});
  }

  const bytes = text => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
  const b64 = buffer => btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const sameKey = sub => !sub.options || !sub.options.applicationServerKey || b64(sub.options.applicationServerKey) === card.dataset.key;

  function deviceName() {
    const ua = navigator.userAgent;
    if (/iPhone|iPod/.test(ua)) return "iPhone";
    if (ios) return "iPad";
    const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Navigateur";
    const on = /Android/.test(ua) ? "Android" : /Mac/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows" : /Linux/.test(ua) ? "Linux" : "";
    return on ? browser + " sur " + on : browser;
  }

  function askInstall() {
    const steps = el("ol", null, "push-steps");
    steps.append(
      el("li", "Dans Safari, touche Partager (le carré avec une flèche). Tu ne le vois pas ? Il est dans le menu «\u00a0•••\u00a0»."),
      el("li", "Choisis «\u00a0Sur l'écran d'accueil\u00a0», puis «\u00a0Ajouter\u00a0»."),
      el("li", "Ouvre Jungle Diff avec sa nouvelle icône et connecte-toi. Ensuite, dans le menu en haut à droite : Notifications."));
    show(el("p", "Sur iPhone et iPad, il faut d'abord ajouter le site à l'écran d'accueil :"), steps);
  }

  const denied = () => show(el("p", ios
    ? "Les notifications sont coupées pour Jungle Diff. Pour les remettre : Réglages de l'appareil, Notifications, Jungle Diff."
    : "Ce navigateur bloque les notifications de ce site. Autorise-les dans les réglages du site, puis recharge la page."));

  function offer(problem) {
    const go = el("button", "Activer sur cet appareil", "primary push-go");
    go.type = "button";
    go.addEventListener("click", () => turnOn(go));
    show(go, ...(problem ? [el("p", problem, "field-error")] : []));
  }

  // La permission se demande d'abord, dans l'appui lui-même : sinon l'iPhone la refuse.
  async function turnOn(go) {
    go.disabled = true;
    try {
      const said = await Notification.requestPermission();
      if (said === "denied") return denied();
      if (said !== "granted") return offer();
      go.textContent = "Un instant…";
      await ready;
      const reg = await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (sub && !sameKey(sub)) { await sub.unsubscribe(); sub = null; }
      sub = sub || await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: bytes(card.dataset.key)});
      await post("/api/notifications", {endpoint: sub.endpoint, p256dh: b64(sub.getKey("p256dh")), auth: b64(sub.getKey("auth")),
        name: deviceName()});
      location.reload();
    } catch (e) {
      offer(e instanceof TypeError ? "Pas de réseau, on dirait. Réessaie." : e.name === "Error" ? e.message
        : "Ce navigateur n'a pas réussi à s'abonner. Réessaie dans un moment.");
    }
  }

  let ready = null;
  async function start() {
    if (!able) {
      if (ios && !installed) return askInstall();
      return show(el("p", ios ? "Il faut iOS 16.4 ou plus récent." : "Ce navigateur ne sait pas recevoir de notifications.", "muted"));
    }
    if (Notification.permission === "denied") return denied();
    try {
      ready = worker();
      const reg = await ready, sub = Notification.permission === "granted" ? await reg.pushManager.getSubscription() : null;
      if (sub && sameKey(sub) && (await post("/api/notifications/connu", {endpoint: sub.endpoint})).known) {
        return show(el("p", "Activées sur cet appareil.", "push-on"));
      }
      offer();
    } catch (e) {
      show(el("p", "Les notifications ne peuvent pas s'activer ici : le site doit être ouvert en HTTPS, avec un certificat reconnu.", "muted"));
    }
  }
  start();
})();
