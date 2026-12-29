"use strict";

// Les aides de l'accueil quand les pages du débrief ne sont pas là. Les mêmes que dans app.js, mot pour mot (un test le
// vérifie tant que les deux moitiés sont dans le même dépôt).
const NO_ANSWER = "Vérifie que l'appli tourne toujours dans le Terminal.";
const $app = document.getElementById("app");

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style") {
      // Toujours par le DOM : un attribut style écrit dans la page serait bloqué par la politique de sécurité (CSP).
      if (typeof v === "string") el.style.cssText = v;
      else for (const [name, value] of Object.entries(v)) { if (name.startsWith("--")) el.style.setProperty(name, value); else el.style[name] = value; }
    }
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}
function put(el, ...kids) {
  el.replaceChildren(...kids.flat().filter(k => k !== null && k !== undefined && k !== false));
}
function fmt(t) {
  if (t === null || t === undefined || Number.isNaN(t)) return "–";
  const v = Math.max(0, Math.round(t));
  return Math.floor(v / 60) + ":" + String(v % 60).padStart(2, "0");
}
function fmtDate(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString("fr-FR", {day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit"});
}
function plural(n, one, many) { return n + " " + (n > 1 ? many : one); }
function list(names) {
  if (!names.length) return "";
  if (names.length === 1) return names[0];
  return names.slice(0, -1).join(", ") + " et " + names[names.length - 1];
}
async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json", "X-Jungle-Debrief": "1"},
    body: JSON.stringify(body || {}),
  };
  const r = await fetch(path, opt);
  return r.json();
}
const known = v => v !== null && v !== undefined && !Number.isNaN(v);
// Portrait d'un champion ; s'il manque, ses deux premières lettres le remplacent.
function face(sid, champion, name, cls) {
  const box = h("span", {class: "face " + (cls || ""), "aria-hidden": "true"});
  box.append(h("img", {src: "/api/session/" + sid + "/portrait/" + encodeURIComponent(champion) + ".png", alt: "",
    onerror: () => put(box, String(name || champion).slice(0, 2))}));
  return box;
}

let stopView = () => {};
let briefSwitch = null;
api("/api/version").then(v => {
  document.getElementById("version").textContent = "version " + v.version;
  document.getElementById("demo-flag").hidden = !v.demo;
}).catch(() => {});
document.addEventListener("DOMContentLoaded", () => renderHome());
