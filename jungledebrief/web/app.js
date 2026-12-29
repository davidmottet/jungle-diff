"use strict";

// Script classique : ses fonctions sont partagées avec style.js et, sur le site, avec site.js.
// Le site affiche la même interface que l'appli, en lecture seule.
const SITE = document.body.dataset.site === "1";
const ON_MAC = "ça se fait sur ton Mac, dans l'appli. Le débrief est ensuite renvoyé ici.";
const NO_ANSWER = SITE ? "Le site ne répond pas. Réessaie dans un instant."
  : "Vérifie que l'appli tourne toujours dans le Terminal.";
const $app = document.getElementById("app");
const $tip = document.getElementById("tooltip");
const MAP_MIN = [-120, -120], MAP_MAX = [14870, 14980];
const SVG_NS = "http://www.w3.org/2000/svg";
const LANE_NAMES = {top: "top", mid: "mid", bot: "bot"};
const TALLY = {Dragon: ["dragon", "dragons"], Elder: ["dragon ancestral", "dragons ancestraux"], Baron: ["baron", "barons"],
  Herald: ["héraut", "hérauts"], Horde: ["larve du Néant", "larves du Néant"], Atakhan: ["Atakhan", "Atakhan"],
  Tourelles: ["tourelle", "tourelles"], Inhibiteurs: ["inhibiteur", "inhibiteurs"]};
const PERIODS = [
  {id: "8", label: "Début (0–8 min)", end: 480, zones: "zones_8"},
  {id: "14", label: "Phase de lane (0–14 min)", end: 840, zones: "zones_early"},
  {id: "all", label: "Toute la partie", end: Infinity, zones: "zones_all"},
];

// ---------------------------------------------------------------- outils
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
function s(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c) el.append(c);
  return el;
}
// Remplace le contenu d'un élément, en ignorant les enfants absents (null, false).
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
function pct(v) { return Math.round(100 * v) + " %"; }
function plural(n, one, many) { return n + " " + (n > 1 ? many : one); }
function list(names) {
  if (!names.length) return "";
  if (names.length === 1) return names[0];
  return names.slice(0, -1).join(", ") + " et " + names[names.length - 1];
}
function metaTag(name) {
  const el = document.querySelector('meta[name="' + name + '"]');
  return el ? el.content : "";
}
async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json", "X-Jungle-Debrief": "1"},
    body: JSON.stringify(body || {}),
  };
  if (SITE && opt.headers) opt.headers["X-CSRFToken"] = metaTag("csrf-token");
  const r = await fetch(path, opt);
  // Session terminée, ou mot de passe à changer : le site envoie vers la bonne page.
  if (SITE && (r.status === 401 || r.status === 403)) {
    location.assign(metaTag("login-url") || "/connexion/");
    return new Promise(() => {});
  }
  return r.json();
}
function table(headers, rows, emptyText) {
  if (!rows.length) return h("p", {class: "empty", text: emptyText});
  return h("div", {class: "table-scroll"}, h("table", {},
    h("thead", {}, h("tr", {}, ...headers.map(t => h("th", {scope: "col", text: t})))),
    h("tbody", {}, ...rows.map(r => h("tr", {}, ...r.map(c => h("td", {}, c)))))));
}
function cssVar(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
function po(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  const n = Math.round(Math.abs(v));
  const txt = n >= 1000 ? Math.floor(n / 1000) + "\u202f" + String(n % 1000).padStart(3, "0") : String(n);
  return (v < 0 && n ? "−" : "") + txt;
}
function signed(v) { return (Math.round(v) === 0 ? "" : v > 0 ? "+" : "−") + po(Math.abs(v)); }
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1e-9))));
  return [1, 2, 2.5, 5, 10].map(k => k * p).find(v => v >= raw) || 10 * p;
}
// Met en gras les quantités d'une phrase (« 9 fois », « 6 060 po », « 36 % »), pas les heures de jeu.
function emph(text) {
  return String(text).split(/(\d+:\d\d|[+−]?\d[\d\u202f]*(?:,\d+)?(?: (?:fois|po|%|s)(?![a-zà-ÿ]))?)/)
    .map((bit, i) => (i % 2 && !/^\d+:\d\d$/.test(bit) ? h("strong", {text: bit}) : bit));
}
const known = v => v !== null && v !== undefined && !Number.isNaN(v);
// Valeur lisible selon son unité ; une donnée absente se dit « non connu ».
function show(v, unit) {
  if (!known(v)) return "non connu";
  if (unit === "t") return fmt(v);
  if (unit === "/min") return v.toLocaleString("fr-FR", {maximumFractionDigits: v < 5 ? 2 : 1});
  return unit === "%" ? pct(v) : po(v) + (unit ? " " + unit : "");
}
// Lien vers la règle qui explique un résultat.
const ruleLink = (id, text) => h("a", {class: "rule-link small", href: "#/regles/" + id, text: text || "Comment c'est calculé ?"});
// Portrait d'un champion ; s'il manque, ses deux premières lettres le remplacent.
function face(sid, champion, name, cls) {
  const box = h("span", {class: "face " + (cls || ""), "aria-hidden": "true"});
  box.append(h("img", {src: "/api/session/" + sid + "/portrait/" + encodeURIComponent(champion) + ".png", alt: "",
    onerror: () => put(box, String(name || champion).slice(0, 2))}));
  return box;
}
let chartSeq = 0;
const measureCtx = document.createElement("canvas").getContext("2d");
function textWidth(text) {
  measureCtx.font = "12px system-ui, -apple-system, 'Segoe UI', sans-serif";
  return measureCtx.measureText(text).width;
}
// Graphique en lignes à un seul axe : une ou deux séries, repère au survol, clic pour choisir un instant.
function lineChart(box, opt) {
  const W = Math.max(420, box.clientWidth || 800), H = 236;
  const ends = (opt.series.length > 1 ? opt.series : []).map(se => se.end || se.name);
  const left = 58, right = 18 + (ends.length ? Math.max(...ends.map(e => textWidth(e))) + 10 : 0), top = 20, bottom = 30;
  const series = opt.series.map(se => ({...se, pts: se.t.map((t, i) => [t, se.v[i]])
    .filter(q => q[1] !== null && q[1] !== undefined && q[0] <= opt.t1 + 0.5)})).filter(se => se.pts.length > 1);
  if (!series.length) { put(box, h("p", {class: "empty", text: "Pas assez de relevés pour tracer cette courbe."})); return; }
  const all = series.flatMap(se => se.pts.map(q => q[1]));
  let lo = Math.min(0, ...all), hi = Math.max(0, ...all);
  if (hi - lo < 1) hi = lo + 1;
  const step = Math.max(opt.integer ? 1 : 0, niceStep((hi - lo) / 4));
  lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
  const x = t => left + Math.max(0, Math.min(opt.t1, t)) / opt.t1 * (W - left - right);
  const y = v => top + (hi - v) / (hi - lo) * (H - top - bottom);
  const root = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opt.aria});
  for (let v = lo; v <= hi + step / 2; v += step) {
    root.append(s("line", {x1: left, x2: W - right, y1: y(v), y2: y(v), stroke: cssVar(Math.abs(v) < step / 2 ? "--axis" : "--grid"), "stroke-width": 1}));
    root.append(s("text", {x: left - 8, y: y(v) + 4, "text-anchor": "end", class: "tick", text: (opt.signed && v > 0 ? "+" : "") + po(v)}));
  }
  const tick = opt.t1 <= 600 ? 60 : opt.t1 <= 1260 ? 120 : 300;
  for (let t = 0; t <= opt.t1 + 0.5; t += tick) {
    root.append(s("text", {x: x(t), y: H - 8, "text-anchor": "middle", class: "tick", text: fmt(t)}));
  }
  const path = se => se.pts.map((q, i) => (i ? (se.step ? "H" + x(q[0]).toFixed(1) + "V" + y(q[1]).toFixed(1) : "L" + x(q[0]).toFixed(1) + " " + y(q[1]).toFixed(1))
    : "M" + x(q[0]).toFixed(1) + " " + y(q[1]).toFixed(1))).join("");
  if (opt.fills && series.length === 1) {
    // Avance : la surface entre la courbe et zéro prend la couleur de l'équipe qui est devant.
    const se = series[0], id = "clip" + (++chartSeq);
    const area = path(se) + "L" + x(se.pts[se.pts.length - 1][0]).toFixed(1) + " " + y(0).toFixed(1) + "L" + x(se.pts[0][0]).toFixed(1) + " " + y(0).toFixed(1) + "Z";
    root.append(s("clipPath", {id: id + "a"}, s("rect", {x: left, y: top, width: W - left - right, height: Math.max(0, y(0) - top)})));
    root.append(s("clipPath", {id: id + "b"}, s("rect", {x: left, y: y(0), width: W - left - right, height: Math.max(0, H - bottom - y(0))})));
    root.append(s("path", {d: area, fill: opt.fills.pos, "fill-opacity": 0.3, "clip-path": `url(#${id}a)`}));
    root.append(s("path", {d: area, fill: opt.fills.neg, "fill-opacity": 0.3, "clip-path": `url(#${id}b)`}));
  }
  for (const se of series) root.append(s("path", {d: path(se), fill: "none", stroke: se.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"}));
  if (ends.length) {
    // Nom de chaque série au bout de sa ligne, en écartant les deux étiquettes si elles se touchent.
    const tags = series.map(se => ({se, y: y(se.pts[se.pts.length - 1][1]), x: x(se.pts[se.pts.length - 1][0])})).sort((a, b) => a.y - b.y);
    for (let i = 1; i < tags.length; i++) if (tags[i].y - tags[i - 1].y < 14) {
      const mid = (tags[i].y + tags[i - 1].y) / 2;
      tags[i - 1].y = mid - 7; tags[i].y = mid + 7;
    }
    for (const g of tags) {
      root.append(s("circle", {cx: g.x, cy: y(g.se.pts[g.se.pts.length - 1][1]), r: 4, fill: g.se.color, stroke: cssVar("--surface"), "stroke-width": 2}));
      root.append(s("text", {x: g.x + 9, y: g.y + 4, class: "end-label", text: g.se.end || g.se.name}));
    }
  }
  for (const n of opt.marks || []) {
    if (n.t > opt.t1) continue;
    root.append(s("text", {x: x(n.t), y: top - 2, "text-anchor": "middle", class: "glyph small", text: n.glyph}));
  }
  const cross = s("line", {y1: top, y2: H - bottom, stroke: cssVar("--axis"), "stroke-width": 1, visibility: "hidden"});
  const dots = series.map(se => s("circle", {r: 4, fill: se.color, stroke: cssVar("--surface"), "stroke-width": 2, visibility: "hidden"}));
  root.append(cross, ...dots);
  const valueAt = (se, t) => {
    let best = se.pts[0];
    for (const q of se.pts) { if (se.step ? q[0] <= t : Math.abs(q[0] - t) < Math.abs(best[0] - t)) best = q; }
    return best;
  };
  const timeAt = e => {
    const r = root.getBoundingClientRect();
    const px = (e.clientX - r.left) * (W / r.width);
    return Math.max(0, Math.min(1, (px - left) / (W - left - right))) * opt.t1;
  };
  root.addEventListener("pointermove", e => {
    const t = timeAt(e);
    const at = series.map(se => valueAt(se, t));
    const tt = series[0].step ? t : at[0][0];
    cross.setAttribute("x1", x(tt)); cross.setAttribute("x2", x(tt)); cross.setAttribute("visibility", "visible");
    dots.forEach((d, i) => { d.setAttribute("cx", x(series[i].step ? t : at[i][0])); d.setAttribute("cy", y(at[i][1])); d.setAttribute("visibility", "visible"); });
    showTip(e.clientX, e.clientY, [h("div", {class: "t-head", text: fmt(tt)}),
      ...series.map((se, i) => tipRow(se.color, h("strong", {text: (opt.signed ? signed(at[i][1]) : po(at[i][1])) + (opt.unit ? " " + opt.unit : "")}), " · " + se.name)),
      ...(opt.extra ? opt.extra(tt, at.map(q => q[1])) : [])]);
  });
  root.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); dots.forEach(d => d.setAttribute("visibility", "hidden")); hideTip(); });
  if (opt.onPick) { root.style.cursor = "pointer"; root.addEventListener("click", e => opt.onPick(timeAt(e))); }
  put(box, root);
}

function showTip(x, y, nodes) {
  put($tip, ...nodes);
  $tip.hidden = false;
  const r = $tip.getBoundingClientRect();
  let left = x + 14, top = y + 14;
  if (left + r.width > window.innerWidth - 8) left = x - r.width - 14;
  if (top + r.height > window.innerHeight - 8) top = y - r.height - 14;
  $tip.style.left = Math.max(8, left) + "px";
  $tip.style.top = Math.max(8, top) + "px";
}
function hideTip() { $tip.hidden = true; }
function tipRow(color, ...content) {
  return h("div", {class: "t-row"}, h("span", {class: "t-key", style: {borderTopColor: color}}), h("span", {}, ...content));
}

// ---------------------------------------------------------------- navigation
let stopView = () => {};
function route() {
  stopView();
  stopView = () => {};
  hideTip();
  const m = location.hash.match(/^#\/d\/([A-Za-z0-9_-]+)/);
  const rule = location.hash.match(/^#\/regles(?:\/([a-z]+))?/);
  const style = /^#\/style(?:$|[/?])/.test(location.hash);
  const brief = !SITE && /^#\/bref\/[A-Za-z0-9_-]+/.test(location.hash);
  document.querySelectorAll(".top-link").forEach(a => {
    const here = (style && a.hash === "#/style") || (rule && a.hash === "#/regles") || (!m && !rule && !style && !brief && a.hash === "#/");
    if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  if (m) renderDebrief(m[1]);
  else if (rule) renderRules(rule[1]);
  else if (style) renderView("renderStyle");
  else if (brief) renderView("renderBrief");
  else if (SITE) renderView("renderSiteHome");
  else renderHome();
}
// Une page écrite dans un autre fichier (style.js, site.js).
function renderView(name) {
  if (typeof window[name] === "function") window[name]();
  else put($app, h("p", {text: "Cette page n'a pas pu être chargée. Recharge-la ; si ça continue, réinstalle " + (SITE ? "le site." : "l'appli.")}));
}
window.addEventListener("hashchange", () => { route(); Chain.draw(); });

// ================================================================= j'enchaîne
// Un temps qu'on ne connaît qu'à peu près se dit à la minute.
function about(seconds) {
  if (!known(seconds)) return "";
  return seconds < 50 ? "moins d'une minute" : "environ " + Math.max(1, Math.round(seconds / 60)) + " min";
}
let briefSwitch = null;           // posé par brief.js : passer du premier jet au résumé complet sans recharger la page
// Où en est le mode « J'enchaîne », en une phrase : la même sur l'accueil et dans la barre du haut.
function chainLine(c) {
  if (!c || !c.on) return null;
  const f = c.file, wait = c.eta === null ? "" : " Résumé dans " + about(c.eta) + ".";
  const other = {
    old_replay: "Le replay ouvert était déjà là : je n'y touche pas. Pour l'enregistrer quand même, clique sur « Démarrer la capture ».",
    ambiguous: "Un replay est ouvert, mais plusieurs fichiers ont la même durée : je ne sais pas lequel c'est. Clique sur « Démarrer la capture » pour l'enregistrer.",
    api_disabled: "Un replay est ouvert, mais il ne me répond pas. Active l'API de replay dans « Préparation », puis relance-le.",
  }[c.note];
  if (c.phase === "game") return {text: "Partie en cours. Je ne fais plus de bruit jusqu'à ton retour."};
  if (c.phase === "busy") {
    if (c.state === "processing" && f && f.state === "ready") return {live: true, text: "Je finis la partie d'avant, puis je prends la suivante toute seule : ouvre son replay et laisse-le à l'écran."
      + (c.eta === null || !known(f.eta) ? "" : " Son résumé dans " + about(c.eta + f.eta) + ".")};
    if (c.state === "processing") return {live: true, text: (c.interrupted ? "Replay arrêté à " + fmt(c.game_time) + " : je fais ton résumé avec ce que j'ai." : "Partie enregistrée, tu peux fermer le replay.") + wait};
    if (c.state === "paused_hidden") return {warn: true, text: "En pause : je ne vois plus la minimap du replay. Remets-la à l'écran."};
    if (c.state === "waiting_screen" && c.hint) return {warn: true, text: "Je ne vois pas la minimap du replay. Affiche-la, sans rien par-dessus."};
    if (c.state === "recording") return {live: true, text: "J'enregistre : " + fmt(c.game_time) + (c.length ? " sur " + fmt(c.length) : "") + "." + wait};
    return {live: true, text: "Le replay est ouvert, l'enregistrement démarre." + wait};
  }
  if (other) return {warn: true, text: other};
  if (c.error) return {warn: true, text: c.error};
  if (c.phase === "writing") return {live: true, text: "Un replay arrive…"};
  if (c.phase === "unreadable") return {warn: true, text: "Ce replay ne se laisse pas lire (" + f.name + "). Télécharge-le à nouveau, ou lance la capture à la main."};
  if (c.phase === "ready") return {text: "Replay reçu. Lance-le dans le client : le résumé arrive " + about(f.eta) + " après.", draft: f.id};
  return {text: "J'attends ton prochain replay."};
}
// Une seule demande légère à la fois, sur toutes les pages, et seulement quand le mode est allumé.
const Chain = (() => {
  const strip = document.getElementById("chain");
  let last = null, seen = null, timer = null, shown = null;
  const typing = () => { const el = document.activeElement; return !!el && el.matches("input:not([type=checkbox]):not([type=range]), select, textarea"); };
  function draw() {
    if (!strip) return;
    const line = chainLine(last), home = !location.hash || location.hash === "#/";
    const text = line && !home && last.phase !== "wait" ? line.text : "";       // sur l'accueil, la carte le dit déjà
    if (text === shown) return;
    shown = text;
    strip.hidden = !text;
    if (text) put(strip, h("span", {class: "chain-dot" + (line.live ? " live" : line.warn ? " warn" : ""), "aria-hidden": "true"}), h("span", {text}));
  }
  // Un premier jet ou un résumé vient d'arriver : l'onglet déjà ouvert y va. Jamais à l'ouverture de la page, ni pendant une saisie.
  function follow(c) {
    const o = c.open;
    if (seen === null) { seen = o ? o.seq : 0; return; }
    if (!o || o.seq <= seen || typing()) return;
    seen = o.seq;
    const to = "#/bref/" + o.id;
    if (location.hash === to) return;
    // Le premier jet de cette partie est sous les yeux : la page se complète sur place, sans remonter en haut.
    if (o.draft && location.hash === "#/bref/" + o.draft && briefSwitch) { briefSwitch(o.id); return; }
    if (/^#\/bref\/r-/.test(location.hash)) location.replace(to); else location.hash = to;
  }
  function take(c) { last = c; if (c.on) follow(c); else seen = seen || 0; draw(); }
  async function poll() {
    clearTimeout(timer);
    let c = null;
    try { c = await api("/api/chain"); } catch (e) { /* appli arrêtée : on réessaie plus tard */ }
    if (c) take(c);
    if (!c || c.on) timer = setTimeout(poll, c ? (c.in_game ? 10000 : 2000) : 10000);
  }
  if (!SITE) document.addEventListener("visibilitychange", () => { if (!document.hidden && last && last.on) poll(); });
  return {draw, poll, get last() { return last; }};
})();
if (!SITE) Chain.poll();

// ================================================================= règles
async function renderRules(wanted) {
  let alive = true;
  stopView = () => { alive = false; };
  let data;
  try { data = await api("/api/rules"); } catch (e) { data = null; }
  if (!alive) return;
  const back = h("a", {href: "#/", text: "← Retour", onclick: e => {
    if (window.history.length > 1) { e.preventDefault(); window.history.back(); }
  }});
  if (!data || !data.sections) {
    put($app, h("div", {class: "stack"}, back, h("section", {class: "card"}, h("p", {text: "Les règles n'ont pas pu être chargées. " + NO_ANSWER}))));
    return;
  }
  const block = a => typeof a === "string" ? h("p", {text: a})
    : a.list ? h("ul", {}, ...a.list.map(t => h("li", {text: t})))
    : h("div", {class: "table-scroll"}, h("table", {},
      h("thead", {}, h("tr", {}, ...a.head.map(t => h("th", {scope: "col", text: t})))),
      h("tbody", {}, ...a.rows.map(row => h("tr", {}, ...row.map((c, i) => h(i ? "td" : "th", i ? {text: c} : {scope: "row", text: c})))))));
  const boxes = {};
  const sections = data.sections.map(q => boxes[q.id] = h("section", {class: "card rules", id: "regle-" + q.id, tabindex: "-1"},
    h("h2", {text: q.title}),
    ...q.items.map(i => h("details", {class: "faq", open: q.id === wanted}, h("summary", {text: i.q}), h("div", {class: "answer"}, ...i.a.map(block))))));
  // Depuis le sommaire : on ouvre la section et on y va, sans empiler des pages dans l'historique.
  const go = id => {
    if (!boxes[id]) return;
    boxes[id].querySelectorAll("details").forEach(d => { d.open = true; });
    boxes[id].scrollIntoView({block: "start"});
    boxes[id].focus({preventScroll: true});
  };
  const all = h("button", {text: "Tout déplier", onclick: () => {
    const open = all.textContent === "Tout déplier";
    $app.querySelectorAll("details.faq").forEach(d => { d.open = open; });
    all.textContent = open ? "Tout replier" : "Tout déplier";
  }});
  put($app, h("div", {class: "rules-page"}, back,
    h("div", {class: "rules-head"}, h("div", {}, h("h1", {text: "Les règles de l'appli"}),
      h("p", {class: "muted", text: "Ce qu'elle regarde, les seuils qu'elle applique et ce qu'elle ne sait pas. Les nombres affichés ici sont ceux que le calcul utilise."})), all),
    h("div", {class: "rules-layout"},
      h("nav", {class: "rules-nav", "aria-label": "Sommaire des règles"}, ...data.sections.map(q => h("a", {href: "#/regles/" + q.id, text: q.title,
        onclick: e => { e.preventDefault(); window.history.replaceState(null, "", "#/regles/" + q.id); go(q.id); }}))),
      h("div", {class: "stack"}, ...sections))));
  if (wanted && boxes[wanted]) go(wanted); else window.scrollTo(0, 0);
}

// ================================================================= accueil
const HINTS = {
  api_disabled: "Le jeu tourne, mais son API de replay ne répond pas. Elle doit être activée avant le lancement du replay : vérifie la ligne « API de replay » plus haut, puis ferme le replay et relance-le depuis le client. Si rien n'y fait, annule et essaie le mode manuel.",
  screen_permission: "macOS n'autorise pas encore cette appli à voir l'écran. Ouvre Réglages Système → Confidentialité et sécurité → Enregistrement de l'écran (ou « Enregistrement de l'écran et audio système »), active « Terminal », puis quitte complètement le Terminal (Cmd+Q) et relance l'appli.",
  minimap_not_found: "Je ne vois la minimap du jeu sur aucun écran. Affiche le replay et vérifie que sa minimap est affichée et que rien ne la recouvre. Si le jeu disparaît dès que tu cliques ailleurs, règle-le en « Sans bordure » ou « Fenêtré » (options vidéo du jeu). Si le test de capture ne montre que ton fond d'écran, c'est l'autorisation d'enregistrement de l'écran qui manque.",
  minimap_other: "Il y a bien une image du jeu à l'écran, mais ce n'est pas la minimap du replay : quand l'appli demande au jeu de masquer la sienne, cette image ne change pas (vidéo, capture d'écran, autre débrief ?). Affiche la fenêtre du replay : elle est peut-être réduite ou cachée. Si rien ne change, l'appli reprendra dans quelques secondes avec ce qu'elle voit, et le débrief le signalera.",
};

const CLIENT_NOTICE = "L'appli lira, dans le client League of Legends ouvert sur ce Mac, l'historique de la partie : l'or, l'expérience et les sbires de chaque joueur minute par minute, les achats, les éliminations et les objectifs (les chiffres de l'onglet « Graphiques » de ton historique).\n\nElle ne fait que lire et ne modifie rien dans le client. Ces chiffres restent sur ton Mac, sauf si tu envoies tes débriefs à ton propre site : ils en font alors partie. Cette lecture passe par l'interface locale du client, que Riot ne documente pas officiellement pour les applis tierces : c'est pour cela qu'elle est désactivée par défaut, et tu peux la couper à tout moment.";

function renderHome() {
  let alive = true, state = null, lastRecState = null, previewTick = 0;
  const checks = h("ul", {class: "checks"});
  const testOut = h("div");
  const sessions = h("div", {class: "sessions"});
  const until = h("select", {},
    h("option", {value: "", text: "Toute la partie"}),
    h("option", {value: "900", text: "Les 15 premières minutes"}),
    h("option", {value: "1200", text: "Les 20 premières minutes"}));
  const speed = h("select", {},
    h("option", {value: "8", text: "×8 (conseillé)"}),
    h("option", {value: "4", text: "×4 (si le Mac peine)"}),
    h("option", {value: "16", text: "×16"}));
  const replaySel = h("select", {});
  const startBtn = h("button", {class: "primary", text: "Démarrer la capture", onclick: () => start("auto")});
  const cfgInput = h("input", {type: "text", placeholder: "/chemin/vers/game.cfg", size: "34", "aria-label": "Chemin du fichier game.cfg"});
  const cfgForm = h("div", {class: "row", style: {marginTop: "6px"}}, cfgInput,
    h("button", {text: "Utiliser ce fichier", onclick: async () => {
      const r = await api("/api/config", {game_cfg: cfgInput.value.trim()});
      if (!r.ok) alert(r.error || "Chemin refusé.");
      checkSig = null;
      cfgInput.blur();
      poll();
    }}));
  let replaySig = null, checkSig = null, sessionSig = null;
  const manualEnd = h("input", {type: "text", placeholder: "ex. 29:37", size: "8", "aria-label": "Temps de jeu à l'arrêt"});
  const form = h("div", {},
    h("ol", {class: "steps"},
      h("li", {}, "Dans le client League of Legends, lance le replay de la partie (Profil → Historique, bouton de lecture du replay téléchargé)."),
      h("li", {}, "Clique sur « Démarrer la capture » ci-dessous."),
      h("li", {}, "Affiche le jeu et laisse tourner : l'appli remet le replay à 0:00, l'accélère et filme la minimap. Une voix annonce « Capture terminée » (environ 4 minutes pour une partie de 30 minutes en ×8).")),
    h("p", {class: "small muted"}, "La minimap du jeu doit rester visible pendant toute la capture, sans rien par-dessus. Si le jeu disparaît quand tu changes de fenêtre, laisse-lui l'écran jusqu'à l'annonce ; en ×16, l'attente est deux fois plus courte. Au début, la minimap clignote une fois : l'appli vérifie que c'est bien celle du replay."),
    h("div", {class: "options"},
      h("label", {}, "Replay", replaySel),
      h("label", {}, "Enregistrer", until),
      h("label", {}, "Vitesse du replay", speed)),
    h("div", {class: "row"}, startBtn),
    h("details", {style: {marginTop: "14px"}},
      h("summary", {text: "L'API de replay ne répond pas ? Mode manuel"}),
      h("p", {class: "small", style: {marginTop: "8px"}},
        "Mets le replay en pause tout au début (0:00) et règle sa vitesse, dans la barre du replay, sur celle choisie ci-dessus (×8 conseillé). Clique sur le bouton ci-dessous, reviens dans le jeu et appuie sur Espace. Laisse jouer jusqu'à la fin sans toucher à la vitesse, puis reviens ici et clique sur « Terminer ». L'heure de chaque image est alors reconstituée à partir de la fin du replay, moins précisément qu'avec l'API."),
      h("div", {class: "row"},
        h("label", {class: "small muted"}, "Si tu arrêtes avant la fin, temps affiché à l'arrêt : ", manualEnd),
        h("button", {text: "Démarrer en mode manuel", onclick: () => start("manual")}))));
  const demoLive = h("input", {type: "checkbox", checked: true});
  const demoClient = h("input", {type: "checkbox"});
  const demoOptions = h("div", {class: "row small", hidden: true, style: {marginBottom: "12px"}},
    h("label", {}, demoLive, " simuler les données du jeu pendant le replay"),
    h("label", {}, demoClient, " simuler la chronologie du client"));
  form.insertBefore(demoOptions, form.children[2]);
  const live = h("div", {hidden: true});
  const siteBox = h("div"), siteSay = h("p", {class: "small", role: "status", hidden: true});
  const siteCard = h("section", {class: "card site-card", id: "ton-site"}, h("h2", {text: "Ton site"}), siteBox, siteSay);
  const captureCard = h("section", {class: "card lead"}, h("h1", {text: "Capturer un replay"}), form, live);
  const lastCard = h("section", {class: "card last-game", "aria-label": "Ta dernière partie", hidden: true});

  // Le mode « J'enchaîne » : trois gestes, et le résumé arrive tout seul.
  let switching = false;
  const chainSwitch = h("button", {role: "switch", class: "switch", "aria-checked": "false", "aria-labelledby": "chain-title", onclick: async () => {
    const on = chainSwitch.getAttribute("aria-checked") !== "true";
    if (switching) return;                 // pas « disabled » : le bouton perdrait le focus au clavier
    switching = true;
    const r = await api("/api/config", {chain: on}).catch(() => ({ok: false, error: NO_ANSWER}));
    switching = false;
    if (!r.ok) { alert(r.error || "Ce réglage n'a pas pu être enregistré."); return; }
    chainSig = null;
    Chain.poll();
    await poll();
  }}, h("span", {class: "knob", "aria-hidden": "true"}));
  const chainNow = h("div", {class: "chain-now", role: "status"}), chainTime = h("p", {class: "small muted"}), chainTodo = h("p", {class: "small wrong", hidden: true});
  const chainCard = h("section", {class: "card chain-card"},
    h("div", {class: "chain-head"}, h("div", {}, h("h2", {id: "chain-title", text: "J'enchaîne"}),
      h("p", {class: "muted", text: "Ton résumé, à lire pendant la file et la draft."})), chainSwitch),
    chainNow,
    h("ol", {class: "gestures"},
      h("li", {}, h("strong", {text: "Télécharge"}), " le replay depuis l'écran de fin de partie."),
      h("li", {}, h("strong", {text: "Lance-le"}), " dans le client. Je l'enregistre tout seul, en accéléré."),
      h("li", {}, h("strong", {text: "Laisse la minimap visible"}), " jusqu'à «\u00a0Capture terminée\u00a0». Ton résumé s'ouvre ici.")),
    chainTime, chainTodo,
    h("details", {}, h("summary", {text: "Ce qui n'est pas garanti"}),
      h("ul", {class: "small chain-limits"},
        h("li", {text: "Relancer une recherche pendant que le replay tourne : je ne sais pas si le client te laisse faire. Essaie une fois. Sinon, attends la fin de l'enregistrement et ferme le replay."}),
        h("li", {text: "Si ta partie démarre avant la fin, je garde ce qui est enregistré et je me tais. Le résumé t'attend au retour, et il dit jusqu'où il va."}),
        h("li", {text: "Seul un replay téléchargé après avoir allumé ce mode démarre tout seul. Un vieux replay ne déclenche rien, une vraie partie non plus."}),
        h("li", {text: "Je ne lis ni tes picks ni ceux des autres : le résumé ne parle que de tes parties finies."}))));

  put($app, h("div", {class: "home"},
    h("div", {class: "stack home-main"}, lastCard, chainCard, captureCard,
      h("section", {class: "card"}, h("h2", {text: "Mes débriefs"}), sessions)),
    h("div", {class: "stack home-side"},
      h("section", {class: "card"}, h("h2", {text: "Préparation"}), checks, testOut),
      siteCard)));

  let chainSig = null, lastSig = null;
  function renderChain() {
    const c = state.chain, line = chainLine(c);
    // Ce qui manque pour que ça marche : dit avant la première partie, pas après.
    const todo = state.demo ? [] : [!state.lol.cfg.enabled ? "active l'API de replay" : null, state.screen_permission === false ? "autorise l'enregistrement de l'écran" : null,
      !state.config.me ? "écris ton pseudo" : null].filter(Boolean);
    const sig = JSON.stringify([c.on, line, c.offer, c.usual.map(u => about(u.eta)), todo]);
    if (sig === chainSig) return;
    chainSig = sig;
    chainSwitch.setAttribute("aria-checked", String(c.on));
    chainCard.classList.toggle("on", c.on);
    put(chainNow, state.demo && c.on ? h("p", {text: "Mode test : clique sur « Démarrer la capture », le résumé s'ouvrira à la fin."})
      : line ? h("p", {}, h("span", {class: "chain-dot" + (line.live ? " live" : line.warn ? " warn" : ""), "aria-hidden": "true"}), h("span", {}, line.text,
          line.draft ? [" ", h("a", {href: "#/bref/" + line.draft, text: "Lire le premier jet"})] : null)) : null,
      c.offer ? h("div", {class: "row small"}, h("span", {text: "Un replay est déjà là, téléchargé " + ago(c.offer.mtime) + "."}),
        h("button", {text: "Prendre aussi celui-là", onclick: async e => {
          e.target.disabled = true;
          const r = await api("/api/chain/take", {name: c.offer.name});
          if (!r.ok) alert(r.error);
          chainSig = null;
          poll();
        }})) : null);
    chainTime.textContent = "Du lancement du replay au résumé, en ×" + c.speed.toLocaleString("fr-FR") + " : " + list(c.usual.map((u, i) =>
      about(u.eta) + (i ? " pour " + u.minutes : " pour une partie de " + u.minutes + " min"))) + ".";
    chainTodo.hidden = !todo.length;
    chainTodo.textContent = todo.length ? "À faire avant, dans « Préparation » : " + list(todo) + "." : "";
  }
  function ago(ts) {
    const min = Math.round((Date.now() / 1000 - ts) / 60);
    return min < 1 ? "à l'instant" : "il y a " + min + " min";
  }
  // La dernière partie analysée : c'est elle qu'on veut relire en revenant.
  function renderLast() {
    const se = state.sessions.find(x => x.status === "done" && (state.demo || !x.simulated));
    const sig = JSON.stringify(se ? [se.id, se.summary, state.chain.in_game] : null);
    if (sig === lastSig) return;
    lastSig = sig;
    lastCard.hidden = !se;
    if (!se) return;
    const su = se.summary || {};
    const result = su.win === true ? ["ok", "✓", "Victoire"] : su.win === false ? ["bad", "×", "Défaite"] : null;
    put(lastCard, su.champion ? face(se.id, su.champion, su.champion_name, "big") : null,
      h("div", {class: "last-what"}, h("h2", {text: "Ta dernière partie"}),
        h("p", {class: "session-title"}, h("strong", {text: su.champion_name || "Partie"}),
          result ? h("span", {class: "verdict"}, h("span", {class: "mark " + result[0], "aria-hidden": "true", text: result[1]}), result[2]) : null,
          known(su.kills) ? h("span", {class: "kda", title: "éliminations / morts / assistances", text: su.kills + " / " + su.deaths + " / " + su.assists}) : null,
          h("span", {class: "small muted", text: fmtDate(se.created)}))),
      h("div", {class: "row"}, h("a", {class: "button primary", href: "#/bref/" + se.id, text: "Lire le résumé"}),
        h("a", {class: "button", href: "#/d/" + se.id, text: "Débrief complet"})));
  }

  function parseClock(v) {
    const m = String(v || "").trim().match(/^(\d+)[:.,](\d{1,2})$/);
    return m ? Number(m[1]) * 60 + Number(m[2]) : null;
  }
  async function start(mode) {
    startBtn.disabled = true;
    const body = {mode, replay: replaySel.value || null, until: until.value || null, speed: Number(speed.value)};
    if (mode === "manual") body.manual_end = parseClock(manualEnd.value);
    if (state && state.demo) { body.demo_live = demoLive.checked; body.demo_client = demoClient.checked; }
    const r = await api("/api/record/start", body);
    startBtn.disabled = false;
    if (!r.ok) { alert(r.error || "Impossible de démarrer."); return; }
    put(testOut);          // l'image du test montre une copie de la minimap : on ne la laisse pas à l'écran
    lastRecState = null;
    pollRec();
  }

  // Ton pseudo : sert à te reconnaître parmi les dix joueurs du replay.
  let editName = false;
  const nameInput = h("input", {type: "text", placeholder: "ton pseudo", "aria-label": "Ton pseudo en jeu", maxlength: "60", autocomplete: "off"});
  const nameForm = h("form", {class: "row name-form", onsubmit: async e => {
    e.preventDefault();
    const value = nameInput.value.trim();
    if (!value && !(state.config || {}).me) return;
    await api("/api/config", {me: value});
    editName = false;
    nameInput.blur();
    poll();
  }}, nameInput, h("button", {type: "submit", text: "Enregistrer"}));
  // Durée de vie des images filmées.
  let editDays = false;
  const daysInput = h("input", {type: "number", min: "1", max: "60", step: "1", inputmode: "numeric", "aria-label": "Nombre de jours avant d'effacer les images"});
  const daysSay = h("p", {class: "small", role: "alert", hidden: true});
  const daysForm = h("form", {class: "row name-form", novalidate: true, onsubmit: async e => {
    e.preventDefault();
    const r = await api("/api/config", {frames_days: Number(daysInput.value)});
    daysSay.hidden = !!r.ok;
    daysSay.textContent = r.ok ? "" : r.error || "Ce réglage n'a pas pu être enregistré.";
    if (!r.ok) return;
    editDays = false;
    daysInput.blur();
    poll();
  }}, h("label", {class: "row"}, daysInput, " jours"), h("button", {type: "submit", text: "Enregistrer"}));

  // Ton site : connexion et envoi des débriefs.
  const codeInput = h("input", {type: "text", placeholder: "https://…#jd_…", autocomplete: "off", spellcheck: "false", autocapitalize: "off", maxlength: "400"});
  const codeForm = h("form", {class: "code-form", onsubmit: async e => {
    e.preventDefault();
    const code = codeInput.value.trim();
    if (!code) { codeInput.focus(); return; }
    await siteCall(e.submitter || codeForm.querySelector("button"), "Connexion…", "/api/site/connect", {code}, r => {
      codeInput.value = "";
      return "Connecté. Tes prochains débriefs partiront tout seuls." + (r.to_send ? " Tu en as déjà " + r.to_send
        + " sur ce Mac : « Tout envoyer » les met aussi sur le site." : "");
    });
  }}, h("label", {}, "Code de connexion", codeInput), h("button", {type: "submit", text: "Connecter"}));
  const autoBox = h("input", {type: "checkbox", onchange: () => siteCall(null, "", "/api/site/auto", {auto: autoBox.checked}, () => "")});
  const noMe = r => (r.no_me ? " " + plural(r.no_me, "débrief attend", "débriefs attendent") + " que tu choisisses ton joueur." : "");
  const sendAllBtn = h("button", {class: "primary", text: "Tout envoyer", onclick: e => siteCall(e.target, "Je regarde…", "/api/site/send-all", {},
    r => (r.queued ? plural(r.queued, "débrief part", "débriefs partent") + " vers le site." : r.no_me ? "Rien d'autre à envoyer." : "Le site est à jour, rien à envoyer.") + noMe(r))});
  const leaveBtn = h("button", {class: "quiet", text: "Déconnecter", onclick: e => {
    if (!confirm("Déconnecter ce Mac du site ?\n\nLes débriefs déjà envoyés restent sur le site. Pour que ce code ne serve plus à personne, révoque-le aussi sur la page « Appareils » du site.")) return;
    siteCall(e.target, "…", "/api/site/disconnect", {}, () => "Ce Mac n'est plus connecté au site.");
  }});
  // Envoie une demande à l'appli, puis dit en clair ce qui s'est passé.
  async function siteCall(btn, busy, path, body, done) {
    const label = btn && btn.textContent;
    if (btn) { btn.disabled = true; btn.textContent = busy; }
    let r;
    try { r = await api(path, body); } catch (err) { r = {ok: false, error: "L'appli ne répond plus. " + NO_ANSWER}; }
    if (btn) { btn.disabled = false; btn.textContent = label; }
    if (!alive) return;
    const text = r.ok ? done(r) : r.error || "Ça n'a pas marché.";
    siteSay.textContent = text;
    siteSay.hidden = !text;
    siteSay.classList.toggle("wrong", !r.ok);
    sending = r.ok && r.queued ? r : null;
    poll();
  }
  let sending = null;            // réponse du dernier « Tout envoyer », le temps que tout soit parti
  let siteSig = null;
  function renderSite() {
    const st = Object.assign({left: 0}, state.site);
    st.left = state.sessions.filter(se => se.site && ["new", "changed", "error"].includes(se.site.state)).length;
    const sig = JSON.stringify(st);
    if (sig === siteSig) return;
    siteSig = sig;
    const focused = siteBox.contains(document.activeElement) ? document.activeElement : null;
    drawSite(st);
    if (focused && focused.isConnected) focused.focus({preventScroll: true});
  }
  function drawSite(st) {
    if (sending && !st.waiting) {
      siteSay.hidden = !!st.error;
      siteSay.textContent = plural(sending.queued, "débrief envoyé.", "débriefs envoyés.") + noMe(sending);
      sending = null;
    }
    if (!st.connected) {
      put(siteBox,
        h("p", {class: "small", text: "Tu peux envoyer tes débriefs vers ton propre site Jungle Diff, pour les relire ailleurs que sur ce Mac."}),
        h("p", {class: "small muted", text: "Il reçoit les débriefs, les trajets et le fond de carte. Il ne reçoit ni les images filmées, ni ta capture d'écran, ni aucun pseudo."}),
        codeForm,
        h("p", {class: "small muted", text: "Le code se crée sur ton site, page « Appareils ». Il vaut un mot de passe : ne le montre à personne."}));
      return;
    }
    autoBox.checked = !!st.auto;
    const wait = !st.waiting ? null : st.retry_in ? plural(st.waiting, "débrief attend", "débriefs attendent") + " : nouvel essai dans " + (st.retry_in > 90 ? Math.round(st.retry_in / 60) + " minutes." : st.retry_in + " s.")
      : "Envoi en cours : " + plural(st.waiting, "débrief", "débriefs") + ".";
    const left = !st.left || st.waiting ? null : plural(st.left, "débrief n'est pas encore sur le site.", "débriefs ne sont pas encore sur le site.");
    sendAllBtn.classList.toggle("primary", !!left);
    const who = [st.user ? "compte " + st.user : null, st.device ? "appareil " + st.device : null].filter(Boolean).join(" · ");
    put(siteBox, h("ul", {class: "checks"}, check(st.error ? "bad" : "ok", h("span", {}, "Connecté à ", h("a", {href: st.url + "/", target: "_blank", rel: "noopener noreferrer", text: st.host})),
        h("div", {}, who ? h("div", {text: who}) : null,
          h("div", {text: st.last_sent ? "Dernier envoi : " + fmtDate(st.last_sent) : "Rien n'a encore été envoyé."}),
          wait || left ? h("div", {text: wait || left}) : null))),
      st.error ? h("div", {class: "hint error", text: st.error}) : null,
      h("label", {class: "row small auto-send"}, autoBox, "Envoyer chaque débrief dès qu'il est prêt"),
      h("div", {class: "row"}, sendAllBtn, leaveBtn));
  }
  function check(kind, title, detail, action) {
    const sym = {ok: "✓", todo: "!", bad: "×", unknown: "…"}[kind];
    return h("li", {}, h("span", {class: "mark " + kind, "aria-hidden": "true", text: sym}),
      h("div", {}, h("div", {class: "title"}, title), detail ? h("div", {class: "detail"}, detail) : null),
      action || h("span"));
  }
  function renderChecks() {
    const st = state, items = [];
    // Pas de nouveau tracé pendant une saisie, ni si rien n'a changé (le bouton visé au clavier resterait sans suite).
    if ([cfgInput, nameInput, daysInput].some(i => i.isConnected && document.activeElement === i)) return;
    const seen = JSON.stringify([st.demo, st.lol, st.screen_permission, st.replays, st.api, st.client, st.config, editName, editDays]);
    if (seen === checkSig) return;
    checkSig = seen;
    if (st.demo) {
      items.push(check("unknown", "Mode test", "League of Legends est remplacé par un replay simulé : rien de ce qui s'affiche ici ne vient d'une vraie partie."));
    } else {
      items.push(st.lol.app ? check("ok", "League of Legends", st.lol.app)
        : check("bad", "League of Legends introuvable", st.platform === "darwin"
            ? "Je l'ai cherché dans le dossier Applications." : "Cette appli est prévue pour macOS."));
      const cfg = st.lol.cfg;
      if (!cfg.exists) items.push(check(st.lol.app ? "bad" : "unknown", "API de replay",
        h("div", {}, "Fichier game.cfg introuvable. Pour le retrouver, colle cette commande dans le Terminal : ",
          h("code", {text: "find /Applications ~/Library ~/Documents -name game.cfg 2>/dev/null"}),
          " puis indique ici le chemin qu'elle affiche.", cfgForm)));
      else if (cfg.enabled) items.push(check("ok", "API de replay activée", cfg.path));
      else items.push(check("todo", "API de replay à activer",
        "Ajoute la ligne EnableReplayApi=1 à " + cfg.path + " (une copie de l'original est gardée à côté). À faire une seule fois ; un replay déjà ouvert doit être relancé.",
        h("button", {text: "Activer", onclick: async (e) => {
          e.target.disabled = true;
          const r = await api("/api/enable-replay-api", {});
          if (!r.ok) alert(r.error || "Échec de l'activation.");
          checkSig = null;
          poll();
        }})));
      const perm = st.screen_permission;
      const testBtn = h("button", {text: "Tester la capture", onclick: testCapture});
      if (perm === true) items.push(check("ok", "Enregistrement de l'écran autorisé", null, testBtn));
      else if (perm === false) items.push(check("todo", "Enregistrement de l'écran à autoriser",
        "Réglages Système → Confidentialité et sécurité → Enregistrement de l'écran (ou « Enregistrement de l'écran et audio système ») → active « Terminal », puis quitte complètement le Terminal (Cmd+Q) et relance l'appli.", testBtn));
      else items.push(check("unknown", "Enregistrement de l'écran", "Sera vérifié au premier essai.", testBtn));
      const n = st.replays.length;
      items.push(n ? check("ok", plural(n, "replay téléchargé", "replays téléchargés"),
          h("div", {}, ...st.replays.slice(0, 4).map(r => h("div", {text: replayLabel(r) + (r.error ? " — fichier illisible : " + r.error : "")}))))
        : check("todo", "Aucun replay téléchargé", "Télécharge un replay depuis ton historique de parties dans le client."));
      const a = st.api || {};
      items.push(a.replay ? check("ok", "Un replay est en cours de lecture", "Prêt à être capturé.")
        : st.chain && st.chain.in_game ? check("unknown", "Partie en cours", "L'appli n'y touche pas.")
        : a.running ? check("todo", "Le jeu tourne, sans API de replay", "Active l'API ci-dessus puis relance le replay.")
        : check("unknown", "Aucun replay en cours", "Lance-le depuis le client quand tu veux."));
    }
    const cl = st.client || {};
    const toggle = on => h("button", {text: on ? "Activer" : "Désactiver", onclick: async () => {
      if (on && !confirm(CLIENT_NOTICE + "\n\nActiver cette lecture ?")) return;
      await api("/api/config", {client_data: on});
      poll();
    }});
    if (!st.demo) {
      items.push(!cl.enabled ? check("unknown", "Chronologie du client (option, désactivée)",
          "Pour l'or minute par minute, les achats à la seconde et l'endroit exact des éliminations, l'appli peut lire l'historique de la partie dans le client League of Legends ouvert sur ce Mac.", toggle(true))
        : check(cl.open ? "ok" : "todo", "Chronologie du client activée",
          cl.open ? "Client League of Legends ouvert : la chronologie de la partie sera lue pendant la capture."
            : "Je ne trouve pas le client League of Legends : laisse-le ouvert pendant la capture (c'est déjà le cas quand tu lances un replay).", toggle(false)));
    }
    if (!st.demo) {
      const mine = st.config.me;
      items.push(mine && !editName ? check("ok", "Ton pseudo : " + mine, "C'est à lui que l'appli te reconnaît parmi les dix joueurs.",
          h("button", {text: "Changer", onclick: () => { editName = true; nameInput.value = mine; renderChecks(); nameInput.focus(); }}))
        : check(mine ? "ok" : "unknown", "Ton pseudo en jeu", h("div", {}, "Le replay ne dit pas quel joueur est toi. Écris ton pseudo, ou choisis-toi dans ton premier débrief.", nameForm)));
    }
    const days = st.config.frames_days, keep = (st.images || {}).keep;
    const daysText = "Elles restent sur ce Mac, et seuls les " + keep + " derniers débriefs en gardent. Une fois effacées, l'analyse se relance encore depuis les trajets ; pour refaire la reconnaissance, il faut relancer le replay et le capturer à nouveau.";
    items.push(check("ok", editDays ? "Effacer les images filmées après" : "Images filmées effacées après " + plural(days, "jour", "jours"),
      editDays ? h("div", {}, daysForm, daysSay) : daysText,
      editDays ? null : h("button", {text: "Changer", "aria-label": "Changer la durée de garde des images", onclick: () => { editDays = true; daysSay.hidden = true; daysInput.value = days; renderChecks(); daysInput.focus(); }})));
    demoOptions.hidden = !st.demo;
    put(checks, ...items);
    const sig = JSON.stringify(st.replays.map(r => [r.path, r.mtime]));
    if (sig !== replaySig) {
      replaySig = sig;
      const current = replaySel.value;
      put(replaySel, h("option", {value: "", text: st.demo ? "Replay simulé" : "Celui qui est en cours de lecture"}),
        ...st.replays.map(r => h("option", {value: r.path, text: replayLabel(r)})));
      replaySel.value = current;
      if (replaySel.selectedIndex < 0) replaySel.value = "";
    }
  }
  function replayLabel(r) {
    const bits = [fmtDate(r.mtime)];
    if (r.length) bits.push(fmt(r.length));
    const me = (r.players || []).find(p => state.config.me && p.name && p.name.toLowerCase() === String(state.config.me).toLowerCase());
    if (me) bits.push(me.champion + " " + me.kills + "/" + me.deaths + "/" + me.assists + (me.win === true ? ", victoire" : me.win === false ? ", défaite" : ""));
    return bits.join(" · ") + " (" + r.name + ")";
  }
  async function testCapture(e) {
    e.target.disabled = true;
    put(testOut, h("p", {class: "muted small", text: "Capture en cours…"}));
    const r = await api("/api/test-capture", {});
    e.target.disabled = false;
    const many = r.screens > 1;
    const msg = !r.ok ? "La capture a échoué : " + (r.error || "raison inconnue")
      : r.found ? "Minimap repérée" + (many ? " sur l'écran " + r.screen + " (" + r.screens + " écrans vus)" : "") + ", " + r.matched + " bâtiments alignés : elle est encadrée en jaune."
      : "La capture fonctionne, mais aucune minimap n'est visible" + (many ? " sur tes " + r.screens + " écrans (l'image montre l'écran principal)" : "") + ". C'est normal si le replay n'est pas affiché à l'écran ; si tu ne vois que ton fond d'écran, l'autorisation manque.";
    put(testOut, h("p", {class: "small", text: msg}),
      r.image ? h("img", {src: r.image, alt: "Ce que l'appli voit de ton écran", style: {maxWidth: "min(100%, 760px)", borderRadius: "8px", display: "block"}}) : null);
  }
  // Où en est chaque débrief vis-à-vis du site.
  function sendLine(se) {
    const w = se.site;
    if (!w) return null;
    const send = label => h("button", {class: "jump", text: label, onclick: async e => {
      e.target.disabled = true;
      const r = await api("/api/session/" + se.id + "/send", {});
      if (!r.ok) alert(r.error || "Impossible d'envoyer ce débrief.");
      sessionSig = null;
      poll();
    }});
    const on = w.sent_at ? "Sur le site depuis le " + fmtDate(w.sent_at) : "";
    const body = {
      sent: () => [w.url ? h("a", {href: w.url, target: "_blank", rel: "noopener noreferrer", text: "Sur le site"}) : "Sur le site", " · envoyé le " + fmtDate(w.sent_at) + (w.old ? ", avec son ancienne analyse : elle n'a pas pu être refaite par cette version" : "")],
      changed: () => ["Modifié depuis l'envoi. ", send("Renvoyer")],
      new: () => ["Pas encore envoyé. ", send("Envoyer")],
      waiting: () => ["En attente d'envoi"],
      sending: () => ["Envoi en cours…"],
      older: () => ["Tu as capturé cette partie à nouveau : c'est l'autre débrief qui va sur le site."],
      no_me: () => ["Pas envoyé : ", h("a", {href: "#/d/" + se.id, text: "choisis d'abord ton joueur"})],
      error: () => ["Envoi raté. " + w.error + " ", send("Réessayer")],
    }[w.state];
    return body ? h("div", {class: "small muted send-line" + (w.state === "error" ? " wrong" : ""), title: w.state === "changed" ? on : null}, ...body()) : null;
  }
  function renderSessions() {
    const seen = JSON.stringify(state.sessions);
    if (seen === sessionSig) return;
    sessionSig = seen;
    const rows = state.sessions.map(se => {
      const su = se.summary || {};
      const title = su.champion_name ? su.champion_name + (su.name ? " · " + su.name : "") : (se.replay || "Capture");
      const bits = [fmtDate(se.created)];
      if (se.length) bits.push("jusqu'à " + fmt(se.length));
      const status = {done: null, error: "échec", cancelled: "annulée", captured: "à analyser", recording: "en cours"}[se.status];
      const result = su.win === true ? ["ok", "✓", "Victoire"] : su.win === false ? ["bad", "×", "Défaite"] : null;
      return h("div", {class: "session"},
        se.status === "done" && su.champion ? face(se.id, su.champion, su.champion_name) : h("span", {class: "face", "aria-hidden": "true", text: "–"}),
        h("div", {}, h("div", {class: "session-title"}, h("strong", {text: title}),
            result ? h("span", {class: "verdict"}, h("span", {class: "mark " + result[0], "aria-hidden": "true", text: result[1]}), result[2]) : null,
            known(su.kills) ? h("span", {class: "kda", title: "éliminations / morts / assistances", text: su.kills + " / " + su.deaths + " / " + su.assists}) : null,
            se.simulated ? h("span", {class: "tag", text: "partie simulée"}) : null,
            status ? h("span", {class: "tag", text: status}) : null),
          h("div", {class: "small muted", text: bits.join(" · ")}), sendLine(se)),
        h("div", {class: "row"},
          h("a", {class: "button", href: "#/d/" + se.id, text: "Ouvrir"}),
          h("button", {class: "quiet", text: "Supprimer", onclick: async () => {
            if (!confirm("Supprimer ce débrief et ses images ?" + (se.site && se.site.sent_at ? "\n\nSa copie sur le site n'est pas touchée : supprime-la sur le site si tu n'en veux plus." : ""))) return;
            await api("/api/session/" + se.id + "/delete", {});
            poll();
          }})));
    });
    put(sessions, ...(rows.length ? rows : [h("p", {class: "empty", text: "Aucun débrief pour l'instant."})]));
  }

  function renderLive(st) {
    const running = st && st.running;
    const show = st && (running || st.state === "error");
    form.hidden = !!show;
    live.hidden = !show;
    if (!show) return;
    const total = st.until && st.length ? Math.min(st.until, st.length) : (st.until || st.length);
    const frac = st.state === "processing" ? st.progress : (total ? Math.min(1, st.game_time / total) : 0);
    const img = h("img", {alt: "Dernière image de la minimap enregistrée"});
    if (st.has_preview) img.src = "/api/record/preview.jpg?t=" + (previewTick++);
    const info = st.state === "processing" ? st.detail
      : st.mode === "manual" ? plural(st.frames, "image", "images")
      : fmt(st.game_time) + (total ? " sur " + fmt(total) : "") + " · " + plural(st.frames, "image", "images");
    put(live, h("div", {class: "live"},
      h("div", {},
        h("div", {class: "state", text: st.label}),
        st.state !== "processing" && st.detail ? h("p", {class: "muted", text: st.detail}) : null,
        h("div", {class: "progress", role: "progressbar", "aria-valuenow": Math.round(frac * 100), "aria-valuemin": 0, "aria-valuemax": 100},
          h("div", {style: {width: (frac * 100).toFixed(1) + "%"}})),
        h("div", {class: "small muted", text: info}),
        known(st.eta) ? h("p", {class: "eta", text: (st.brief ? "Résumé dans " : "Débrief dans ") + about(st.eta) + "."}) : null,
        st.hint && HINTS[st.hint] ? h("div", {class: "hint", text: HINTS[st.hint]}) : null,
        st.state === "error" ? h("div", {class: "hint error", text: "La capture s'est arrêtée : " + (st.error || "erreur inconnue")}) : null,
        h("div", {class: "row", style: {marginTop: "12px"}},
          st.state === "recording" || st.state === "paused_hidden" ? h("button", {text: st.mode === "manual" ? "Terminer" : "Arrêter et analyser maintenant",
            onclick: () => api("/api/record/stop", {action: "finish"})}) : null,
          running ? h("button", {class: "quiet", text: "Annuler", onclick: () => api("/api/record/stop", {action: "cancel"})}) : null,
          st.state === "error" ? h("button", {text: "Fermer", onclick: () => { lastRecState = "closed"; form.hidden = false; live.hidden = true; }}) : null,
          st.state === "error" ? h("a", {class: "button", href: "/api/session/" + st.session + "/diagnostic.zip", text: "Fichier de diagnostic"}) : null),
        h("details", {style: {marginTop: "12px"}}, h("summary", {text: "Journal"}), h("pre", {class: "log", text: (st.log || []).join("\n")}))),
      st.has_preview ? img : h("div")));
  }

  let recTimer = null;
  async function pollRec() {
    clearTimeout(recTimer);
    if (!alive) return;
    let st = null;
    try { st = await api("/api/record/status"); } catch (e) { /* serveur arrêté */ }
    if (!alive) return;
    // En mode « J'enchaîne », c'est Chain qui ouvre le résumé (et qui attend si une partie a commencé).
    if (st && st.state === "done" && !st.brief && lastRecState && lastRecState !== "done") {
      location.hash = "#/d/" + st.session;
      return;
    }
    if (st && lastRecState !== "closed") renderLive(st);
    if (st && lastRecState !== "closed") lastRecState = st.state;
    if (st && st.running) recTimer = setTimeout(pollRec, 700);
    else if (st && st.state === "cancelled") { form.hidden = false; live.hidden = true; poll(); }
  }
  let timer = null;
  let asked = 0;
  async function poll() {
    clearTimeout(timer);
    if (!alive) return;
    const turn = ++asked;
    try {
      const got = await api("/api/state");
      if (!alive || turn !== asked) return;          // une demande plus récente est partie : c'est elle qui compte
      state = got;
      document.getElementById("version").textContent = "version " + state.version;
      document.getElementById("demo-flag").hidden = !state.demo;
      renderChecks();
      renderChain();
      renderLast();
      renderSessions();
      renderSite();
      if (state.recorder && state.recorder.running && !recTimer) pollRec();
    } catch (e) {
      checkSig = null;
      put(checks, check("bad", "L'appli ne répond plus", "Relance-la depuis le Terminal."));
    }
    timer = setTimeout(poll, state && state.chain && state.chain.in_game ? 10000 : state && state.site && state.site.waiting ? 1000 : 3000);
  }
  poll();
  pollRec();
  stopView = () => { alive = false; clearTimeout(timer); clearTimeout(recTimer); };
}

// ================================================================= débrief
async function renderDebrief(id) {
  let alive = true;
  const wantedHash = location.hash;
  const cleanups = [];
  stopView = () => { alive = false; cleanups.forEach(f => f()); };
  put($app, h("p", {class: "muted", text: "Chargement du débrief…"}));
  let data;
  try { data = await api("/api/session/" + id); } catch (e) { data = null; }
  if (!alive) return;
  const back = h("a", {href: "#/", text: "← Retour"});
  if (!data || data.error) {
    put($app, h("div", {class: "stack"}, back, h("p", {text: "Ce débrief est introuvable."})));
    return;
  }
  const A = data.analysis, meta = data.meta || {};
  // Lance un travail du serveur (analyse, lecture du client) et recharge le débrief quand il est fini.
  const jobButton = (label, path, failure, cls) => h("button", {text: label, class: cls || null, onclick: async (e) => {
    const btn = e.target;
    btn.disabled = true; btn.textContent = "En cours…";
    const reset = () => { btn.disabled = false; btn.textContent = label; };
    let started;
    try { started = await api("/api/session/" + id + "/" + path, {}); } catch (err) { started = {ok: false}; }
    if (!started.ok) { alert(started.error || failure); reset(); return; }
    const wait = async () => {
      if (!alive) return;
      let d;
      try { d = await api("/api/session/" + id); } catch (err) { setTimeout(wait, 1500); return; }
      if (d.job && d.job.running) { btn.textContent = "Analyse en cours… " + Math.round(100 * d.job.progress) + " %"; setTimeout(wait, 1000); }
      else if (d.job && d.job.error) { alert("L'analyse a échoué : " + d.job.error); reset(); }
      else route();
    };
    setTimeout(wait, 500);
  }});
  const READONLY = !!data.readonly;            // sur le site : tout se lit, rien ne se change
  const images = data.images || {};
  const canRedo = !READONLY && (data.has_frames || !!(A && data.tracks));
  const onMac = what => h("p", {class: "small muted", text: what + " " + ON_MAC});
  const redoButton = cls => jobButton("Relancer l'analyse", "reprocess", "Impossible de relancer l'analyse.", cls);
  const actions = () => READONLY ? onMac("Relancer l'analyse, changer de joueur ou effacer les images :") : h("div", {class: "row"},
    canRedo ? redoButton() : null,
    h("a", {class: "button", href: "/api/session/" + id + "/diagnostic.zip", text: "Télécharger le fichier de diagnostic"}));
  // Images filmées : quand elles seront effacées, et ce qu'on perd avec elles.
  function imagesBlock() {
    if (READONLY) return h("p", {class: "small muted", text: "Les images filmées et ta capture d'écran restent sur ton Mac : le site ne les reçoit jamais."});
    const after = "L'analyse se relance encore depuis les trajets, mais pour refaire la reconnaissance il faut relancer le replay et le capturer à nouveau.";
    if (!images.present) {
      return h("p", {class: "small"}, images.deleted ? "Images effacées le " + fmtDate(images.deleted) + ". " : "Il n'y a plus d'images pour cette capture. ",
        A && data.tracks ? after : "Rien ne peut plus être analysé : relance le replay et capture-le à nouveau.");
    }
    const say = h("p", {class: "small wrong", role: "alert", hidden: true});
    const date = new Date(images.expires * 1000).toLocaleDateString("fr-FR", {weekday: "long", day: "numeric", month: "long"});
    return h("div", {},
      h("p", {class: "small"}, images.expires * 1000 < Date.now() ? "Effacement prévu dans l'heure" : "Effacement prévu le " + date,
        meta.status === "done" ? ", ou plus tôt si tu captures " + images.keep + " autres parties : seuls les " + images.keep + " derniers débriefs gardent leurs images. "
          : ", ou plus tôt si " + images.keep + " autres captures échouent. ",
        A && data.tracks ? "Ensuite : " + after.charAt(0).toLowerCase() + after.slice(1) : "Ensuite, il faudra relancer le replay et le capturer à nouveau."),
      h("div", {class: "row"}, h("button", {text: "Effacer les images maintenant", disabled: !!images.busy, onclick: async e => {
        if (!confirm("Effacer les images filmées et la capture d'écran de cette partie ?\n\n" + (A && data.tracks ? "Le débrief ne change pas. " + after : "Cette capture n'a pas de débrief : il ne restera rien à analyser. Il faudra relancer le replay et le capturer à nouveau."))) return;
        e.target.disabled = true;
        let r;
        try { r = await api("/api/session/" + id + "/delete-images", {}); } catch (err) { r = {ok: false}; }
        if (!alive) return;
        if (r.ok) { route(); return; }
        say.textContent = r.error || "Les images n'ont pas pu être effacées. " + NO_ANSWER;
        say.hidden = false;
        e.target.disabled = false;
      }}), images.busy ? h("span", {class: "small muted", text: "Une analyse est en cours : attends qu'elle soit finie."}) : null), say);
  }
  if (!A || !data.tracks) {
    put($app, h("div", {class: "stack"}, back,
      h("section", {class: "card"}, h("h2", {text: "Cette capture n'a pas de débrief"}),
        h("p", {text: meta.status === "error" ? "La capture ou l'analyse a échoué : " + (meta.error || "raison inconnue") + "."
          : data.has_frames ? "Les images ont été enregistrées mais pas encore analysées."
          : "Il ne reste rien à analyser."}),
        imagesBlock(), actions())));
    return;
  }

  // ---- données de base
  const players = A.players || [];
  const byChamp = Object.fromEntries(players.map(p => [p.champion, p]));
  const cname = c => (byChamp[c] && byChamp[c].champion_name) || c || "?";
  const tracks = data.tracks.champions;
  const length = A.length;
  const camps = Object.fromEntries((data.camps || []).map(c => [c.id, c]));
  const teamColor = t => cssVar(t === "blue" ? "--team-blue" : "--team-red");
  const other = t => (t === "blue" ? "red" : "blue");
  const view = {
    team: (A.me && A.me.team) || "blue", period: length <= 540 ? "all" : "14", time: 0, playing: false,
    speed: 8, trail: "all", tab: (location.hash.match(/^#\/d\/[^/]+\/([a-z]+)/) || [])[1] || "conclusion", duel: null, sort: null, dir: -1, player: null,
  };
  const period = () => PERIODS.find(p => p.id === view.period);
  const tEnd = () => Math.min(length, period().end);
  const J = team => A.teams[team];
  // La carte et la frise suivent les junglers : « toi » seulement si tu jouais jungle.
  const who = team => (team !== view.team ? "En face" : A.me && J(team) && A.me.champion !== J(team).champion ? "Ton jungler" : "Toi");
  // Moments clés, or et objets (absents des débriefs faits avec la version 0.1)
  const S = A.story || null, E = A.economy || null, SRC = A.sources || {};
  const moments = S ? S.moments : [];
  const mview = m => m.views[view.team];
  const VERDICT = {good: ["ok", "✓", "Gagné"], bad: ["bad", "×", "Perdu"], even: ["unknown", "=", "Partagé"]};
  const GLYPH = {good: "▲", bad: "▼", even: "◆"};
  const AGENCY = {toi: "tu avais la main", partie: "en partie entre tes mains", avant: "ça se jouait avant",
    peu: "peu de prise", inconnu: "impossible à dire"};
  const verdictBadge = v => {
    const [cls, sym, label] = VERDICT[v] || VERDICT.even;
    return h("span", {class: "verdict"}, h("span", {class: "mark " + cls, "aria-hidden": "true", text: sym}), label);
  };
  function activeMoment(t) {
    let best = null, bestD = Infinity;
    for (const m of moments) {
      if (t < m.t0 - 20 || t > m.t_end + 12) continue;
      const d = t < m.t0 ? m.t0 - t : t > m.t_end ? t - m.t_end : 0;
      if (d < bestD) { best = m; bestD = d; }
    }
    return best;
  }
  const teamName = t => (t === "blue" ? "l'équipe bleue" : "l'équipe rouge");
  function markText(k) {
    if (k.kind === "death") return cname(k.champion) + " meurt";
    return (k.kind === "building" ? k.label.charAt(0).toUpperCase() + k.label.slice(1) + " détruite par " : k.label + " pour ") + teamName(k.team);
  }

  function zoneLabel(idx, team) {
    const zid = idx >= 0 ? A.zone_ids[idx] : null;
    if (!zid) return "position inconnue";
    const en = other(team), mine = team === view.team;
    const own = mine ? "ta" : "sa", theirs = mine ? "la jungle adverse" : "ta jungle";
    const map = {
      ["jungle_" + team + "_top"]: "dans " + own + " jungle, côté top", ["jungle_" + team + "_bot"]: "dans " + own + " jungle, côté bot",
      ["jungle_" + en + "_top"]: "dans " + theirs + ", côté top", ["jungle_" + en + "_bot"]: "dans " + theirs + ", côté bot",
      river_top: "dans la rivière, côté top", river_bot: "dans la rivière, côté bot",
      top: "sur la top lane", mid: "sur la mid lane", bot: "sur la bot lane",
      ["base_" + team]: "dans " + own + " base", ["base_" + en]: mine ? "dans la base adverse" : "dans ta base",
    };
    return map[zid] || zid;
  }
  function activityAt(team, t) {
    const T = J(team);
    if (!T) return "—";
    const dead = T.deaths.find(d => t >= d.t && t < (d.respawn || d.t + 15));
    if (dead) return "en attente de réapparition" + (A.exact_deaths ? "" : " (mort probable)");
    const v = T.visits.find(v => t >= v.t_in && t < v.t_out);
    if (v) return "sur " + v.nom + (v.enemy ? (team === view.team ? " (camp adverse)" : " (un de tes camps)") : "") + (v.empty ? ", camp déjà fait" : "");
    const l = T.lanes.find(l => t >= l.t_in && t < l.t_out);
    if (l) return "sur la " + LANE_NAMES[l.lane] + " lane" + (l.enemies.length ? ", au contact de " + list(l.enemies.map(cname)) : "");
    const seq = T.zone_seq || [];
    return zoneLabel(seq[Math.min(seq.length - 1, Math.floor(t))], team);
  }
  function posAt(champ, t) {
    const tr = tracks[champ];
    if (!tr) return null;
    const i = Math.floor(t), f = t - i;
    if (i < 0 || i >= tr.x.length || tr.x[i] === null) return null;
    let x = tr.x[i], y = tr.y[i];
    if (i + 1 < tr.x.length && tr.x[i + 1] !== null && Math.hypot(tr.x[i + 1] - x, tr.y[i + 1] - y) < 1500) {
      x += f * (tr.x[i + 1] - x); y += f * (tr.y[i + 1] - y);
    }
    return {x, y, inferred: !!(tr.inf && tr.inf[i])};
  }

  // ---- images
  // Fond de carte atténué : les couleurs vives sont réservées aux trajets et aux champions. Sans les couleurs
  // d'équipe de ses bâtiments, la carte ne peut pas non plus être prise pour la minimap du jeu par l'appli
  // quand cette page reste visible sur un autre écran pendant une capture.
  const MAP_COLOR = 0.3;          // part de la saturation d'origine qui est gardée
  function muted(img) {
    try {
      const c = document.createElement("canvas");
      c.width = img.naturalWidth; c.height = img.naturalHeight;
      const g = c.getContext("2d");
      g.drawImage(img, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height), a = d.data;
      for (let i = 0; i < a.length; i += 4) {
        const m = Math.max(a[i], a[i + 1], a[i + 2]);
        a[i] = m - (m - a[i]) * MAP_COLOR; a[i + 1] = m - (m - a[i + 1]) * MAP_COLOR; a[i + 2] = m - (m - a[i + 2]) * MAP_COLOR;
      }
      g.putImageData(d, 0, 0);
      return c;
    } catch (e) { return null; }
  }
  let mapBack = null;
  const mapImg = new Image();
  mapImg.src = "/api/session/" + id + "/map.jpg";
  const portraits = {};
  for (const p of players) {
    const img = new Image();
    img.src = "/api/session/" + id + "/portrait/" + encodeURIComponent(p.champion) + ".png";
    img.onload = () => drawMap();
    portraits[p.champion] = img;
  }
  mapImg.onload = () => { mapBack = muted(mapImg); drawMap(); };

  // ---- squelette de la page
  const su = meta.summary || {};
  const titleBits = [fmtDate(meta.created), "jusqu'à " + fmt(length)];
  if (meta.game_version) titleBits.push("version du jeu " + String(meta.game_version).split(".").slice(0, 2).join("."));
  const banners = h("div", {class: "stack"});
  if (meta.simulated) banners.append(h("div", {class: "banner", text: "Partie simulée, créée pour tester l'appli : ce n'est pas une vraie partie et les champions sont fictifs."}));
  for (const w of A.warnings || []) banners.append(h("div", {class: "banner", text: w}));

  // Qui es-tu ? Le replay donne les dix joueurs, pas lequel l'a enregistré : ce choix se fait ici.
  const ROLE_ORDER = {TOP: 0, JUNGLE: 1, MIDDLE: 2, BOTTOM: 3, UTILITY: 4};
  const ROLE_NAME = {TOP: "Top", JUNGLE: "Jungle", MIDDLE: "Mid", BOTTOM: "ADC", UTILITY: "Support"};
  const roleKey = p => (A.lineup && A.lineup.roles && A.lineup.roles[p.champion]) || p.position || "";
  const choose = async p => {
    whoCard.querySelectorAll("button").forEach(b => { b.disabled = true; });
    put(whoState, "Le débrief est refait du point de vue de " + cname(p.champion) + "…");
    // Le serveur refait les moments clés du point de vue de ce joueur : on recharge le débrief.
    let r;
    try { r = await api("/api/session/" + id + "/me", {champion: p.champion}); } catch (e) { r = {ok: false}; }
    if (!alive) return;
    if (r.ok) { route(); return; }
    put(whoState, r.error || "Le changement n'a pas pu être fait. " + NO_ANSWER);
    whoCard.querySelectorAll("button").forEach(b => { b.disabled = false; });
  };
  const whoState = h("p", {class: "small muted", role: "status"});
  const whoTeam = team => h("div", {}, h("h3", {}, h("span", {class: "dot", style: {background: teamColor(team)}}), team === "blue" ? "Équipe bleue" : "Équipe rouge"),
    h("div", {class: "who-list"}, ...players.filter(p => p.team === team).sort((p, q) => (ROLE_ORDER[roleKey(p)] ?? 9) - (ROLE_ORDER[roleKey(q)] ?? 9)).map(p => {
      const me = !!(A.me && A.me.champion === p.champion), f = face(id, p.champion, cname(p.champion), "small");
      f.style.setProperty("--team", teamColor(team));
      return h("button", {class: "who-pick", "aria-pressed": String(me), onclick: () => (me ? toggleWho(false) : choose(p))}, f,
        h("span", {}, h("strong", {text: cname(p.champion)}), h("small", {text: [ROLE_NAME[roleKey(p)], p.name].filter(Boolean).join(" · ")})),
        me ? h("span", {class: "tag", text: "toi"}) : null);
    })));
  const whoCard = h("section", {class: "card who-card", id: "qui", hidden: !!A.me, "aria-label": "Choisir ton joueur"},
    h("h2", {text: "Qui étais-tu dans cette partie ?"}),
    h("p", {class: "small muted", text: "Le replay contient les dix joueurs, mais il ne dit pas lequel est toi. Choisis-toi : le débrief est refait de ton point de vue, et ton pseudo est retenu pour les prochaines captures."
      + (A.me ? "" : " En attendant, il suit le jungler de l'équipe bleue.")}),
    h("div", {class: "cols"}, whoTeam("blue"), whoTeam("red")), whoState);
  const whoBtn = h("button", {"aria-controls": "qui", "aria-expanded": String(!A.me), text: A.me ? "Changer" : "Choisir", onclick: () => toggleWho(whoCard.hidden)});
  function toggleWho(open) {
    whoCard.hidden = !open;
    whoBtn.setAttribute("aria-expanded", String(open));
    if (open) (whoCard.querySelector('[aria-pressed="true"]') || whoCard.querySelector("button")).focus({preventScroll: true});
    else whoBtn.focus();
  }
  const meNote = h("div", {class: "small muted"});
  function updateMeNote() {
    const p = A.me && byChamp[A.me.champion], j = J(view.team) && J(view.team).champion;
    put(meNote, READONLY ? "se change sur ton Mac" : !p ? "pas encore choisi" : (A.me.source === "choice" ? "choisi par toi" : A.me.source === "name" ? "reconnu à ton pseudo" : null),
      p && j && p.champion !== j ? h("div", {text: "« Ta jungle » suit " + cname(j) + ", le jungler de ton équipe."}) : null);
  }
  const periodSeg = h("div", {class: "segmented", role: "group", "aria-label": "Période affichée"},
    ...PERIODS.filter(p => p.id === "all" || p.end < length + 60).map(p => h("button", {
      text: p.label, "data-id": p.id, onclick: () => { view.period = p.id; renderAll(); }})));
  const meBox = h("div", {class: "me-box"}, h("div", {class: "filter-label", text: "Tu jouais"}),
    h("div", {class: "row"}, h("strong", {text: A.me ? cname(A.me.champion) : "?"}), READONLY ? null : whoBtn), meNote);
  const head = h("div", {class: "masthead"});

  const tiles = h("div", {class: "tiles"});
  const canvas = h("canvas", {"aria-label": "Carte de la partie vue de dessus", role: "img"});
  const scrub = h("input", {type: "range", min: "0", step: "1", value: "0", "aria-label": "Instant affiché sur la carte"});
  const clock = h("span", {class: "clock", text: "0:00"});
  const playBtn = h("button", {text: "Lecture", onclick: () => setPlaying(!view.playing)});
  const speedSel = h("select", {"aria-label": "Vitesse de lecture"},
    ...[4, 8, 16, 32].map(v => h("option", {value: v, text: "×" + v})));
  speedSel.value = "8";
  speedSel.addEventListener("change", () => { view.speed = Number(speedSel.value); });
  const trailSel = h("select", {"aria-label": "Trajet affiché"},
    h("option", {value: "all", text: "Trajet depuis 0:00"}),
    h("option", {value: "120", text: "Trajet des 2 dernières minutes"}),
    h("option", {value: "0", text: "Sans trajet"}));
  trailSel.addEventListener("change", () => { view.trail = trailSel.value; drawMap(); });
  const mapLegend = h("div", {class: "legend"});
  const nowText = h("div", {class: "small now"});
  const backToRead = h("button", {class: "primary back-read", hidden: true, text: "Revenir à la lecture", onclick: () => {
    backToRead.hidden = true;
    window.scrollTo({top: returnY, behavior: "smooth"});
  }});
  let returnY = 0;
  const mapWrap = h("div", {class: "map-wrap"}, canvas);
  const mapCard = h("section", {class: "card map-card", "aria-label": "Carte de la partie"},
    h("div", {class: "map-head"}, h("h2", {text: "La partie vue de dessus"}), clock),
    mapWrap,
    h("div", {class: "player"}, playBtn, scrub),
    h("div", {class: "player"}, speedSel, trailSel),
    nowText, h("details", {class: "map-key"}, h("summary", {text: "Légende de la carte"}), mapLegend), backToRead);
  const findings = h("ul", {class: "findings"});
  const findingsCard = h("section", {class: "card"}, h("h2", {text: "Constats"}), findings);
  const timeline = h("div", {class: "chart wide"});
  const timelineLegend = h("div", {class: "legend"});
  const timelineCard = h("section", {class: "card"}, h("h2", {text: "Frise des deux junglers"}),
    h("p", {class: "small muted", text: "Survole la frise pour lire ce que faisait chacun ; clique pour placer la carte à cet instant. Le détail est dans les tableaux plus bas."}),
    timeline, timelineLegend);
  const zonesBox = h("div", {class: "zone-rows"});
  const zonesLegend = h("div", {class: "legend", style: {margin: "0 0 12px"}});
  const zonesCard = h("section", {class: "card"}, h("h2", {text: "Où chacun a passé son temps"}), zonesLegend, zonesBox);
  const clearCard = h("section", {class: "card"});
  const lanesCard = h("section", {class: "card"});
  const theirLanesCard = h("section", {class: "card"});
  const deathsCard = h("section", {class: "card"});
  const campsCard = h("section", {class: "card"});
  const trustCard = h("section", {class: "card"});
  const storyCard = h("section", {class: "card"});
  const momentsCard = h("section", {class: "card"});
  const ecoCard = h("section", {class: "card"});
  const leadBox = h("div", {class: "chart"}), duelBox = h("div", {class: "chart"});

  const verdictBox = h("section", {class: "conclusion", "aria-label": "Conclusion"});
  const argueCard = h("section", {class: "card"}), goldCard = h("section", {class: "card"}), weighCard = h("section", {class: "card"});
  const duelCard = h("section", {class: "card"}), playersCard = h("section", {class: "card"});
  const boardCard = h("section", {class: "card"}), boardAllCard = h("section", {class: "card"});

  // ---- onglets : le contenu change, la carte reste à côté
  const TABS = [
    ["conclusion", "Conclusion", [verdictBox, argueCard, goldCard, weighCard]],
    ["bilan", "Bilan de fin", [boardCard, boardAllCard, playersCard]],
    ["duels", "Duels", [duelCard]],
    ["moments", "Moments clés", [storyCard, momentsCard]],
    ["or", "Or et objets", [ecoCard]],
    ["jungle", "Ta jungle", [
      h("div", {class: "part"},
        h("p", {class: "muted small", text: "Parcours, camps et passages en lane, lus sur la minimap. Cet onglet porte sur la période choisie ici ; les autres couvrent toute la partie. "}, ruleLink("jungle")),
        h("div", {class: "filters"}, h("div", {}, h("span", {class: "filter-label", text: "Période"}), periodSeg))),
      tiles, findingsCard, timelineCard, zonesCard, clearCard, lanesCard, theirLanesCard, deathsCard, campsCard]],
    ["fiabilite", "Fiabilité", [trustCard]],
  ];
  if (!TABS.some(q => q[0] === view.tab)) view.tab = "conclusion";
  const tabBtns = {}, panels = {};
  const tabBar = h("div", {class: "tabs", role: "tablist", "aria-label": "Parties du débrief"}, ...TABS.map(([key, label], i) => {
    tabBtns[key] = h("button", {role: "tab", id: "tab-" + key, "aria-controls": "panel-" + key, text: label, onclick: () => showTab(key),
      onkeydown: e => {
        const n = TABS.length, to = {ArrowRight: (i + 1) % n, ArrowLeft: (i + n - 1) % n, Home: 0, End: n - 1}[e.key];
        if (to === undefined) return;
        e.preventDefault();
        showTab(TABS[to][0]);
        tabBtns[TABS[to][0]].focus();
      }});
    return tabBtns[key];
  }));
  const layout = h("div", {class: "layout"},
    h("div", {class: "reading"}, tabBar, ...TABS.map(([key, , kids]) => {
      panels[key] = h("div", {class: "panel stack", role: "tabpanel", id: "panel-" + key, "aria-labelledby": "tab-" + key}, ...kids);
      return panels[key];
    })),
    h("aside", {class: "map-side"}, mapCard));
  const top = h("div", {class: "debrief-top"}, back, SITE || READONLY ? null : h("a", {class: "button", href: "#/bref/" + id, text: "Résumé court"}));
  put($app, h("div", {class: "debrief"}, top, head, READONLY ? null : whoCard, banners, layout));

  function showTab(key, keepScroll) {
    view.tab = key;
    for (const [k] of TABS) {
      const on = k === key;
      panels[k].hidden = !on;
      tabBtns[k].setAttribute("aria-selected", String(on));
      tabBtns[k].tabIndex = on ? 0 : -1;
    }
    tabBar.scrollLeft = Math.max(0, tabBtns[key].offsetLeft - tabBar.clientWidth / 2 + tabBtns[key].offsetWidth / 2);
    history.replaceState(null, "", "#/d/" + id + "/" + key);      // garde l'onglet au rechargement, sans polluer « Précédent »
    hideTip();
    drawCharts();
    if (!keepScroll && layout.getBoundingClientRect().top < 0) layout.scrollIntoView({block: "start"});
  }
  // Un graphique a besoin de sa largeur réelle : on ne trace que ceux de l'onglet affiché.
  function drawCharts() {
    if (view.tab === "conclusion") drawGapPanels();
    if (view.tab === "or") drawEcoCharts();
    if (view.tab === "jungle") drawTimeline();
  }

  // ---- lecture
  function setTime(t, fromScrub) {
    view.time = Math.max(0, Math.min(length, t));        // la carte couvre toute la partie, quelle que soit la période
    if (!fromScrub) scrub.value = String(Math.round(view.time));
    clock.textContent = fmt(view.time);
    const me = J(view.team), them = J(other(view.team));
    const am = activeMoment(view.time);
    put(nowText, 
      h("div", {}, h("strong", {text: who(view.team) + " (" + (me ? cname(me.champion) : "—") + ") : "}), activityAt(view.team, view.time)),
      them ? h("div", {class: "muted"}, h("strong", {text: "En face (" + cname(them.champion) + ") : "}), activityAt(other(view.team), view.time)) : null,
      am ? h("div", {}, h("strong", {text: "Moment clé de " + fmt(am.t0) + " : "}), mview(am).title) : null);
    drawMap();
    moveNow();
  }
  // Place la carte à un instant. Sur écran étroit la carte est plus bas : on y va, avec un bouton pour revenir.
  function goTo(t, stay) {
    setPlaying(false);
    setTime(t);
    mapWrap.classList.remove("ping");
    void mapWrap.offsetWidth;
    mapWrap.classList.add("ping");
    if (stay) return;
    const r = canvas.getBoundingClientRect();
    if (r.top < 0 || r.bottom > window.innerHeight) {
      returnY = window.scrollY;
      backToRead.hidden = !window.matchMedia("(max-width: 1099px)").matches;
      canvas.scrollIntoView({behavior: "smooth", block: "center"});
    }
  }
  scrub.addEventListener("input", () => { setPlaying(false); setTime(Number(scrub.value), true); });
  let raf = null, last = 0;
  function setPlaying(on) {
    view.playing = on;
    playBtn.textContent = on ? "Pause" : "Lecture";
    cancelAnimationFrame(raf);
    if (!on) return;
    if (view.time >= length - 0.5) view.time = 0;
    last = performance.now();
    const step = now => {
      if (!alive || !view.playing) return;
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      const t = view.time + dt * view.speed;
      if (t >= length) { setTime(length); setPlaying(false); return; }
      setTime(t);
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
  }
  cleanups.push(() => cancelAnimationFrame(raf));
  function jump(t) { goTo(t); }
  const jumpBtn = t => h("button", {class: "jump", text: fmt(t), title: "Voir cet instant sur la carte", onclick: () => jump(Math.max(0, t - 2))});
  const jumps = ts => ((ts || []).length ? h("span", {class: "jumps"}, ...ts.map(jumpBtn)) : null);
  // Place la carte quelques secondes avant un moment clé ; `mode` : "open" ouvre aussi sa fiche dans la liste,
  // "stay" ne fait pas défiler la page.
  let momentFilter = "all";
  const openMoments = new Set();
  function openMoment(m, mode) {
    if (!m) return;
    // Sur un moment précis, le trajet depuis 0:00 noie la carte : on ne garde que les deux dernières minutes.
    if (view.trail === "all" && m.t0 > 240) { view.trail = "120"; trailSel.value = "120"; }
    goTo(Math.max(0, m.t0 - 8), !!mode);
    if (mode !== "open") return;
    momentFilter = "all";
    openMoments.add(m.id);
    drawMoments();
    showTab("moments", true);
    const el = document.getElementById("moment-" + m.id);
    if (!el) return;
    el.scrollIntoView({behavior: "smooth", block: "start"});
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1800);
  }
  const momentAt = t => moments.find(m => Math.abs(m.t0 - t) < 0.01);
  const momentBtn = (m, label) => h("button", {class: "jump", text: label || fmt(m.t0), title: "Ouvrir ce moment clé",
    onclick: () => openMoment(m, "open")});

  // ---- carte
  function toPx(x, y, size) {
    return [(x - MAP_MIN[0]) / (MAP_MAX[0] - MAP_MIN[0]) * size, (1 - (y - MAP_MIN[1]) / (MAP_MAX[1] - MAP_MIN[1])) * size];
  }
  function drawTrail(ctx, champ, color, size, width) {
    if (view.trail === "0") return;
    const tr = tracks[champ];
    if (!tr) return;
    const t1 = Math.floor(view.time), t0 = view.trail === "all" ? 0 : Math.max(0, t1 - Number(view.trail));
    const runs = [];
    let cur = null;
    for (let i = t0; i <= t1 && i < tr.x.length; i++) {
      if (tr.x[i] === null) { cur = null; continue; }
      const inf = !!(tr.inf && tr.inf[i]);
      const jumpFar = cur && Math.hypot(tr.x[i] - cur.last[0], tr.y[i] - cur.last[1]) > 2500;
      if (!cur || cur.inf !== inf || jumpFar) {
        const start = cur && !jumpFar ? [cur.last] : [];
        cur = {inf, pts: start.slice(), last: null};
        runs.push(cur);
      }
      cur.pts.push([tr.x[i], tr.y[i]]);
      cur.last = [tr.x[i], tr.y[i]];
    }
    for (const pass of ["halo", "line"]) {
      for (const run of runs) {
        if (run.pts.length < 2) continue;
        ctx.beginPath();
        run.pts.forEach((p, k) => { const [u, v] = toPx(p[0], p[1], size); if (k) ctx.lineTo(u, v); else ctx.moveTo(u, v); });
        ctx.lineJoin = ctx.lineCap = "round";
        ctx.setLineDash(run.inf ? [6, 5] : []);
        ctx.lineWidth = pass === "halo" ? width + 2.5 : width;
        ctx.strokeStyle = pass === "halo" ? "rgba(255,255,255,0.85)" : color;
        ctx.stroke();
      }
    }
    ctx.setLineDash([]);
  }
  function drawMap() {
    if (!alive) return;
    const dpr = window.devicePixelRatio || 1;
    const size = canvas.clientWidth;
    if (!size) return;
    if (canvas.width !== Math.round(size * dpr)) { canvas.width = canvas.height = Math.round(size * dpr); }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size, size);
    if (mapImg.complete && mapImg.naturalWidth) ctx.drawImage(mapBack || mapImg, 0, 0, size, size);
    ctx.fillStyle = "rgba(0,0,0,0.38)";
    ctx.fillRect(0, 0, size, size);
    const me = J(view.team), them = J(other(view.team));
    if (them) drawTrail(ctx, them.champion, teamColor(other(view.team)), size, 2);
    if (me) drawTrail(ctx, me.champion, teamColor(view.team), size, 3);
    // ordre du premier clear : utile tant qu'on regarde le début de partie, du bruit ensuite
    if (me && me.first_clear && view.time <= me.first_clear.t_end + 60) {
      me.first_clear.camps.forEach((c, k) => {
        const camp = camps[c.camp];
        if (!camp) return;
        const [u, v] = toPx(camp.x, camp.y, size);
        ctx.beginPath(); ctx.arc(u, v - 15, 8, 0, Math.PI * 2);
        ctx.fillStyle = "#ffffff"; ctx.fill();
        ctx.fillStyle = "#191919"; ctx.font = "600 11px system-ui, sans-serif";
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText(String(k + 1), u, v - 14.5);
      });
    }
    const order = players.slice().sort((a, b) => {
      const w = p => (me && p.champion === me.champion ? 2 : them && p.champion === them.champion ? 1 : 0);
      return w(a) - w(b);
    });
    for (const p of order) {
      const pos = posAt(p.champion, view.time);
      if (!pos) continue;
      const [u, v] = toPx(pos.x, pos.y, size);
      const isMe = me && p.champion === me.champion, isThem = them && p.champion === them.champion;
      const r = isMe ? 15 : isThem ? 13 : 10;
      ctx.globalAlpha = pos.inferred ? 0.55 : 1;
      ctx.save();
      ctx.beginPath(); ctx.arc(u, v, r, 0, Math.PI * 2); ctx.clip();
      const img = portraits[p.champion];
      if (img && img.complete && img.naturalWidth) ctx.drawImage(img, u - r * 1.12, v - r * 1.12, r * 2.24, r * 2.24);
      else { ctx.fillStyle = "#444"; ctx.fillRect(u - r, v - r, 2 * r, 2 * r); }
      ctx.restore();
      ctx.beginPath(); ctx.arc(u, v, r, 0, Math.PI * 2);
      ctx.lineWidth = isMe || isThem ? 3 : 2;
      ctx.setLineDash(pos.inferred ? [4, 3] : []);
      ctx.strokeStyle = teamColor(p.team); ctx.stroke();
      ctx.setLineDash([]);
      if (isMe) { ctx.beginPath(); ctx.arc(u, v, r + 2.5, 0, Math.PI * 2); ctx.lineWidth = 1.5; ctx.strokeStyle = "#ffffff"; ctx.stroke(); }
      ctx.globalAlpha = 1;
    }
    // Repères du moment clé en cours : morts, objectifs, tourelles (estompés tant que ce n'est pas arrivé).
    const am = activeMoment(view.time);
    for (const k of (am ? am.marks : [])) {
      if (k.x === null || k.x === undefined) continue;
      const [u, v] = toPx(k.x, k.y, size);
      const color = teamColor(k.team);
      ctx.globalAlpha = k.t > view.time + 0.5 ? 0.45 : 1;
      ctx.lineCap = "round";
      if (k.kind === "death") {
        for (const [w, col] of [[5.5, "#ffffff"], [2.5, color]]) {
          ctx.beginPath();
          ctx.moveTo(u - 6, v - 6); ctx.lineTo(u + 6, v + 6); ctx.moveTo(u + 6, v - 6); ctx.lineTo(u - 6, v + 6);
          ctx.lineWidth = w; ctx.strokeStyle = col; ctx.stroke();
        }
      } else {
        ctx.beginPath();
        if (k.kind === "objective") { ctx.moveTo(u, v - 8); ctx.lineTo(u + 8, v); ctx.lineTo(u, v + 8); ctx.lineTo(u - 8, v); ctx.closePath(); }
        else ctx.rect(u - 6, v - 6, 12, 12);
        ctx.fillStyle = color; ctx.fill();
        ctx.lineWidth = 1.5; ctx.strokeStyle = "#ffffff"; ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }
  }
  function markNear(mx, my, size) {
    const am = activeMoment(view.time);
    let best = null, bestD = 13;
    for (const k of (am ? am.marks : [])) {
      if (k.x === null || k.x === undefined) continue;
      const [u, v] = toPx(k.x, k.y, size);
      const d = Math.hypot(u - mx, v - my);
      if (d < bestD) { best = k; bestD = d; }
    }
    return best;
  }
  canvas.addEventListener("pointermove", e => {
    const rect = canvas.getBoundingClientRect();
    const size = rect.width, mx = e.clientX - rect.left, my = e.clientY - rect.top;
    const mark = markNear(mx, my, size);
    if (mark) {
      return showTip(e.clientX, e.clientY, [h("div", {class: "t-head", text: fmt(mark.t)}),
        tipRow(teamColor(mark.team), h("strong", {text: markText(mark)}),
          mark.t > view.time + 0.5 ? " · pas encore arrivé à l'instant affiché" : "")]);
    }
    let best = null, bestD = 22;
    for (const p of players) {
      const pos = posAt(p.champion, view.time);
      if (!pos) continue;
      const [u, v] = toPx(pos.x, pos.y, size);
      const d = Math.hypot(u - mx, v - my);
      if (d < bestD) { best = {p, pos}; bestD = d; }
    }
    if (!best) return hideTip();
    showTip(e.clientX, e.clientY, [
      h("div", {class: "t-head", text: cname(best.p.champion) + (best.p.name ? " · " + best.p.name : "")}),
      tipRow(teamColor(best.p.team), best.p.team === "blue" ? "Équipe bleue" : "Équipe rouge",
        best.pos.inferred ? " · position déduite (icône cachée sous une autre)" : "")]);
  });
  canvas.addEventListener("pointerleave", hideTip);
  let lastWidth = 0;
  const ro = new ResizeObserver(() => {
    drawMap();
    if (layout.clientWidth !== lastWidth) { lastWidth = layout.clientWidth; drawCharts(); }
  });
  ro.observe(mapCard); ro.observe(layout);
  cleanups.push(() => ro.disconnect());

  // ---- frise
  let nowLine = null, tlScale = null;
  const measure = document.createElement("canvas").getContext("2d");
  measure.font = "11px system-ui, -apple-system, 'Segoe UI', sans-serif";
  function barLabels(nom) {
    const short = nom.replace(/^Fosse du /, "").replace(/ (haut|bas)$/, "");
    const cap = short.charAt(0).toUpperCase() + short.slice(1);
    return [...new Set([nom, cap, cap.slice(0, 2)])];
  }
  function moveNow() {
    if (!nowLine || !tlScale) return;
    const x = tlScale(view.time);
    nowLine.setAttribute("x1", x); nowLine.setAttribute("x2", x);
    nowLine.style.display = view.time > tEnd() + 0.5 ? "none" : "";     // instant hors de la période de la frise
  }
  function drawTimeline() {
    const W = Math.max(560, timeline.clientWidth || 900);
    const left = 176, right = 20, top = 26, rowH = 24, groupH = 28, barH = 14;
    const t0 = 0, t1 = tEnd();
    const plotW = W - left - right;
    const x = t => left + (Math.max(t0, Math.min(t1, t)) - t0) / (t1 - t0) * plotW;
    tlScale = x;
    const rowsDef = [
      {key: "own", label: "Camps de sa jungle"}, {key: "enemy", label: "Camps adverses"},
      {key: "neutral", label: "Crabes et fosses"}, {key: "lanes", label: "Lanes"}, {key: "deaths", label: "Morts"}];
    const groups = [view.team, other(view.team)].filter(t => J(t));
    const shown = moments.filter(m => m.t0 <= t1);
    const H = top + (shown.length ? rowH + 4 : 0) + groups.length * (groupH + rowsDef.length * rowH) + 8;
    const root = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": "Frise chronologique des moments clés, des camps, des passages en lane et des morts des deux junglers"});
    const span = t1 - t0, tick = span <= 600 ? 60 : span <= 1260 ? 120 : 300;
    for (let t = 0; t <= t1 + 0.5; t += tick) {
      root.append(s("line", {x1: x(t), x2: x(t), y1: top - 4, y2: H - 6, stroke: cssVar("--grid"), "stroke-width": 1}));
      root.append(s("text", {x: x(t), y: 12, "text-anchor": "middle", class: "tick", text: fmt(t)}));
    }
    let y = top;
    const bars = [];
    if (shown.length) {
      root.append(s("text", {x: 10, y: y + rowH / 2 + 4, class: "group-label", text: "Moments clés"}));
      root.append(s("line", {x1: left, x2: W - right, y1: y + rowH, y2: y + rowH, stroke: cssVar("--grid"), "stroke-width": 1}));
      for (const m of shown) {
        const v = mview(m), desc = fmt(m.t0) + " · " + VERDICT[v.verdict][2].toLowerCase() + " · " + v.title;
        const g = s("g", {tabindex: 0, class: "bar", role: "img", "aria-label": desc});
        g.append(s("rect", {x: x(m.t0) - 9, y: y, width: 18, height: rowH, class: "hit"}));
        g.append(s("text", {x: x(m.t0), y: y + rowH / 2 + 5, "text-anchor": "middle", class: "glyph", text: GLYPH[v.verdict]}));
        bars.push([g, {a: Math.max(0, m.t0 - 8), desc}, cssVar("--text")]);
        root.append(g);
      }
      y += rowH + 4;
    }
    for (const team of groups) {
      const T = J(team), color = teamColor(team);
      root.append(s("rect", {x: 0, y: y + 6, width: 4, height: 14, rx: 2, fill: color}));
      root.append(s("text", {x: 10, y: y + 18, class: "group-label", text: who(team) + " · " + cname(T.champion)}));
      y += groupH;
      for (const row of rowsDef) {
        const mine = team === view.team;
        const rowLabel = row.key === "own" ? (mine ? "Camps de ta jungle" : "Camps de sa jungle")
          : row.key === "enemy" ? (mine ? "Camps de la jungle adverse" : "Camps de ta jungle") : row.label;
        root.append(s("text", {x: 10, y: y + rowH / 2 + 4, class: "row-label", text: rowLabel}));
        root.append(s("line", {x1: left, x2: W - right, y1: y + rowH, y2: y + rowH, stroke: cssVar("--grid"), "stroke-width": 1}));
        const items = [];
        if (row.key === "lanes") {
          for (const l of T.lanes) items.push({a: l.t_in, b: l.t_out, labels: [LANE_NAMES[l.lane], LANE_NAMES[l.lane].charAt(0)], light: !l.gank,
            desc: "Sur la " + LANE_NAMES[l.lane] + " lane de " + fmt(l.t_in) + " à " + fmt(l.t_out)
              + (l.enemies.length ? ", au contact de " + list(l.enemies.map(cname)) : ", sans adversaire à portée")});
        } else if (row.key === "deaths") {
          for (const d of T.deaths) items.push({a: d.t, death: true,
            desc: (A.exact_deaths ? "Mort à " : "Mort probable vers ") + fmt(d.t) + (d.zone ? ", " + zoneLabel(A.zone_ids.indexOf(d.zone), team) : "")});
        } else {
          for (const v of T.visits) {
            const kind = v.own ? "own" : v.enemy ? "enemy" : "neutral";
            if (kind !== row.key || v.empty) continue;
            if (!v.clear && !(kind === "neutral" && v.dur >= 6)) continue;
            items.push({a: v.t_in, b: v.t_out, labels: barLabels(v.nom),
              light: !v.clear, desc: v.nom + " de " + fmt(v.t_in) + " à " + fmt(v.t_out) + (v.clear ? "" : " (passage)")});
          }
        }
        for (const it of items) {
          if (it.a > t1 || (it.b !== undefined && it.b < t0)) continue;
          if (it.death) {
            const g = s("g", {tabindex: 0, class: "bar", role: "img", "aria-label": it.desc});
            g.append(s("rect", {x: x(it.a) - 12, y: y, width: 24, height: rowH, class: "hit"}));
            g.append(s("text", {x: x(it.a), y: y + rowH / 2 + 5, "text-anchor": "middle", class: "death", text: "×"}));
            bars.push([g, it, color]);
            root.append(g);
            continue;
          }
          const bx = x(it.a) + 1, bw = Math.max(2, x(it.b) - x(it.a) - 2);
          const rect = s("rect", {x: bx, y: y + (rowH - barH) / 2, width: bw, height: barH, rx: 3, fill: color,
            "fill-opacity": it.light ? 0.4 : 1, class: "bar", tabindex: 0, role: "img", "aria-label": it.desc});
          bars.push([rect, it, color]);
          root.append(rect);
          const label = it.light ? null : it.labels.find(l => measure.measureText(l).width + 6 <= bw);
          if (label) {
            root.append(s("text", {x: bx + bw / 2, y: y + rowH / 2 + 4, "text-anchor": "middle", class: "in-bar", text: label}));
          }
        }
        y += rowH;
      }
    }
    const cross = s("line", {y1: top - 4, y2: H - 6, stroke: cssVar("--axis"), "stroke-width": 1, visibility: "hidden"});
    nowLine = s("line", {y1: top - 6, y2: H - 6, stroke: cssVar("--text"), "stroke-width": 1.5, "pointer-events": "none"});
    root.append(cross, nowLine);
    const timeAt = e => {
      const r = root.getBoundingClientRect();
      const px = (e.clientX - r.left) * (W / r.width);
      return px < left - 2 ? null : t0 + Math.max(0, Math.min(1, (px - left) / plotW)) * (t1 - t0);
    };
    root.addEventListener("pointermove", e => {
      const t = timeAt(e);
      if (t === null) { cross.setAttribute("visibility", "hidden"); return hideTip(); }
      cross.setAttribute("x1", x(t)); cross.setAttribute("x2", x(t)); cross.setAttribute("visibility", "visible");
      const near = moments.find(m => Math.abs(x(m.t0) - x(t)) <= 9) || null;
      showTip(e.clientX, e.clientY, [h("div", {class: "t-head", text: fmt(t)}),
        ...groups.map(team => tipRow(teamColor(team), h("strong", {text: activityAt(team, t)}), " · " + who(team).toLowerCase() + " (" + cname(J(team).champion) + ")")),
        near ? h("div", {class: "t-note", text: GLYPH[mview(near).verdict] + " Moment clé de " + fmt(near.t0) + " (" + VERDICT[mview(near).verdict][2].toLowerCase() + ") : " + mview(near).title}) : null]);
    });
    root.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
    root.addEventListener("click", e => { const t = timeAt(e); if (t !== null) { setPlaying(false); setTime(t); } });
    for (const [el, it, color] of bars) {
      el.addEventListener("focus", () => {
        const r = el.getBoundingClientRect();
        showTip(r.left + r.width / 2, r.bottom, [tipRow(color, h("strong", {text: it.desc}))]);
      });
      el.addEventListener("blur", hideTip);
      el.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); jump(it.a); } });
    }
    put(timeline, root);
    moveNow();
    put(timelineLegend, 
      ...groups.map(team => h("span", {class: "key"}, h("span", {class: "swatch", style: {background: teamColor(team)}}),
        who(team) + " · " + cname(J(team).champion) + (team === "blue" ? " (équipe bleue)" : " (équipe rouge)"))),
      h("span", {class: "key"}, h("span", {class: "swatch light", style: {background: cssVar("--text-2")}}), "teinte claire : simple passage, ou lane sans adversaire à portée"),
      h("span", {class: "key"}, h("strong", {text: "×"}), A.exact_deaths ? "mort" : "mort probable"),
      shown.length ? h("span", {class: "key", text: "▲ moment gagné · ▼ moment perdu · ◆ partagé"}) : null);
  }

  // ---- les dix joueurs : en-tête, conclusion, écart d'or, duels, tableau
  const LU = A.lineup || null;
  const LT = () => (LU && LU.teams && LU.teams[view.team]) || null;
  const row10 = c => (LU && LU.players && LU.players[c]) || null;
  const hero = () => (A.me && A.me.team === view.team ? A.me.champion : (J(view.team) || {}).champion);
  const isMe = c => !!(A.me && A.me.champion === c);
  const pic = (c, cls) => {
    const f = face(id, c, cname(c), cls);
    f.style.setProperty("--team", teamColor((byChamp[c] || {}).team));
    return f;
  };
  const sum = list => (list.length && list.every(known) ? list.reduce((a, v) => a + v, 0) : null);
  const mark = (cls, sym) => h("span", {class: "mark " + cls, "aria-hidden": "true", text: sym});
  // État d'un poste ou d'un duel, vu de ton équipe : icône et libellé.
  const STATE = {good: ["ok", "✓", "à ton avantage"], bad: ["bad", "×", "à leur avantage"], even: ["unknown", "=", "équilibré"]};
  const stateBadge = v => {
    const [cls, sym, label] = STATE[v] || STATE.even;
    return h("span", {class: "verdict"}, mark(cls, sym), label);
  };
  const totals = key => { const T = LT(); return T && T.sectors.length === 4 ? sum(T.sectors.map(q => q[key])) : null; };

  function drawHead() {
    const T = LT(), c = hero(), p = row10(c);
    const win = T ? T.conclusion.win : view.team === su.team ? su.win : null;
    const res = win === true ? ["ok", "✓", "Victoire"] : win === false ? ["bad", "×", "Défaite"] : null;
    const kills = team => (LU ? sum(Object.values(LU.players).filter(q => q.team === team).map(q => q.kills)) : null);
    const ours = kills(view.team), theirs = kills(other(view.team)), gold = totals("gold_end");
    const fig = (label, value) => h("div", {class: "fig"}, h("dt", {text: label}), h("dd", {text: value}));
    put(head,
      c ? pic(c, "big") : null,
      h("div", {class: "who"},
        h("h1", {}, res ? h("span", {class: "result"}, mark(res[0], res[1]), res[2]) : "Débrief",
          c ? h("span", {class: "as"}, cname(c), p && p.role_label ? h("small", {text: p.role_label}) : null) : null),
        h("div", {class: "small muted", text: titleBits.join(" · ")})),
      h("dl", {class: "figs"},
        p && known(p.kills) ? fig(isMe(c) ? "Toi, É / M / A" : "É / M / A", p.kills + " / " + p.deaths + " / " + p.assists) : null,
        known(ours) && known(theirs) ? fig("Éliminations", ours + " – " + theirs) : null,
        known(gold) ? fig("Écart d'or", signed(gold) + " po") : null),
      meBox);
  }

  const redoHow = () => READONLY ? "ça se fait sur ton Mac, puis le débrief est renvoyé ici."
    : data.has_frames ? "les images déjà enregistrées suffisent, pas besoin de rejouer le replay." : "elle repart des trajets déjà reconstitués, sans rejouer le replay.";
  const errorNote = () => h("p", {class: "small muted", text: READONLY ? "Le détail de l'erreur est sur ton Mac, dans le fichier de diagnostic de ce débrief (onglet « Fiabilité »)."
    : "Le fichier de diagnostic, dans l'onglet « Fiabilité », contient le détail de l'erreur : c'est lui qui permet de la corriger."});
  function missingLineup(what) {
    return A.lineup_error
      ? [h("p", {text: "La comparaison des dix joueurs n'a pas pu être calculée pour cette partie : une erreur s'est produite pendant l'analyse. Le reste du débrief est complet."}),
        errorNote()]
      : [h("p", {text: "Ce débrief a été fait avec une version précédente de l'appli. Relance l'analyse pour obtenir " + what + " : " + redoHow()}),
        canRedo ? h("div", {class: "row"}, redoButton("primary")) : null];
  }

  // Surligne dans la phrase l'endroit ou le moment où ça s'est joué.
  function highlight(text) {
    const m = text.match(/au top|dans la jungle|au mid|au bot|à ton poste|entre \d+:\d\d et \d+:\d\d/);
    return m ? [text.slice(0, m.index), h("mark", {text: m[0]}), text.slice(m.index + m[0].length)] : [text];
  }
  const WHERE = {top: "Au top", jungle: "Dans la jungle", mid: "Au mid", bot: "Au bot"};
  const CERTAINTY = {clear: [3, "Conclusion nette"], shared: [2, "Conclusion partagée"], none: [0, "Rien ne ressort nettement"]};
  function drawConclusion() {
    const T = LT(), C = T && T.conclusion;
    goldCard.hidden = argueCard.hidden = !C;
    drawWeigh();
    if (!C) {
      put(verdictBox, h("h2", {class: "say", text: A.lineup_error ? "Pas de conclusion pour cette partie." : "Où est-ce que ça s'est joué ?"}),
        ...missingLineup("la conclusion, les duels par rôle et le tableau des dix joueurs"));
      return;
    }
    const [level, label] = CERTAINTY[C.confidence] || CERTAINTY.none;
    const pairs = T.duels.filter(d => C.focus.includes(d.us));
    const inside = C.scenario && C.scenario.moments ? pick(C.scenario.moments) : [];
    const ends = C.scenario && known(C.scenario.t0) ? [C.scenario.t0, C.scenario.t1].filter(known) : [];
    put(verdictBox,
      h("div", {class: "said"},
        h("div", {class: "certainty"}, h("span", {class: "pips", "aria-hidden": "true"}, ...[1, 2, 3].map(i => h("i", {class: i <= level ? "on" : null}))), label),
        h("h2", {class: "say"}, ...highlight(C.headline)),
        C.sub ? h("p", {class: "sub", text: C.sub}) : null,
        ends.length || inside.length ? h("p", {class: "small"},
          ends.length ? ["Voir sur la carte : ", jumps(ends)] : null,
          inside.length ? [ends.length ? h("br") : null, "Moments perdus dans cet intervalle : ", h("span", {class: "jumps"}, ...inside.map(m => momentBtn(m)))] : null) : null,
        C.sector === "bot" && T.duo ? h("button", {class: "quiet more", text: "Voir le duo bot en lane", onclick: () => openDuo()}) : null),
      pairs.length ? h("div", {class: "versus" + (pairs.length > 1 ? " many" : "")}, ...pairs.map(d => h("button", {class: "pair", title: "Ouvrir le duel " + d.label,
          onclick: () => { view.duel = d.role; drawDuels(); showTab("duels"); }},
        h("span", {class: "pair-role", text: d.label}),
        h("span", {class: "pair-faces"}, pic(d.us), h("span", {class: "vs", text: "face à"}), pic(d.them)),
        h("span", {class: "pair-names"}, h("strong", {text: isMe(d.us) ? "Toi" : cname(d.us)}), h("span", {text: cname(d.them)})),
        h("span", {class: "pair-go", text: "Voir le duel"})))) : null);

    // Deux preuves aux mêmes heures (sous tourelle et seul) : inutile de répéter la liste.
    const same = (e, before) => before && e.times.length > 1 && String(e.times) === String(before.times);
    const point = (e, icon, before) => h("li", {class: icon ? "with-icon" : null}, icon || null,
      h("div", {}, h("p", {}, ...emph(e.text), e.depends ? h("span", {class: "aside", text: " Dépend aussi du champion joué."}) : null,
        same(e, before) ? h("span", {class: "aside", text: " Aux mêmes heures."}) : null), same(e, before) ? null : jumps(e.times)));
    const KIND = {good: ["ok", "✓"], bad: ["bad", "×"], info: ["unknown", "i"]};
    const block = (title, cls, items) => (items.length ? h("div", {class: "arg " + cls}, h("h3", {text: title}), h("ul", {}, ...items)) : null);
    const left = [block(C.scenario && C.scenario.kind === "throw" && WHERE[C.sector] ? WHERE[C.sector] + ", ce qui a le plus coûté" : "Ce qui le montre", "proof", C.evidence.map((e, i, all) => point(e, null, all[i - 1]))), block("Ce qui nuance", "nuance", C.against.map(e => point(e)))].filter(Boolean);
    const right = [block("Et toi là-dedans", "you", C.you.map(e => point(e, mark(...(KIND[e.kind] || KIND.info))))),
      block("Pour la prochaine", "next", C.next.map(t => h("li", {}, h("p", {text: t}))))].filter(Boolean);
    argueCard.className = left.length || right.length ? "card" : "bare";
    put(argueCard,
      left.length || right.length ? h("div", {class: "argue" + (left.length && right.length ? "" : " one")},
        left.length ? h("div", {}, ...left) : null, right.length ? h("div", {}, ...right) : null) : null,
      h("p", {class: "limits"}, C.approx ? "Les lieux et heures des morts sont déduits de la minimap : à quelques secondes et quelques pas près. " : null, C.limits, " ", ruleLink("conclusion", "Comment l'appli arrive à cette conclusion")));
    verdictBox.parentNode && verdictBox.after(...(C.confidence === "none" ? [weighCard, goldCard, argueCard] : [argueCard, goldCard, weighCard]));
    drawGold(T, C);
  }

  // Les moments clés qui ont le plus pesé, sans quitter la conclusion.
  function drawWeigh() {
    const q = S && S.summary[view.team];
    const worst = q ? pick(q.worst) : [], best = q ? pick(q.best) : [];
    weighCard.hidden = !worst.length && !best.length;
    const ranked = (title, ms) => (ms.length ? h("div", {}, h("h3", {text: title}),
      h("ol", {class: "ranked"}, ...ms.map(m => h("li", {}, momentBtn(m), h("span", {text: mview(m).title}))))) : null);
    put(weighCard, h("h2", {text: "Les moments qui ont le plus pesé"}),
      h("div", {class: "cols tight"}, ranked("Les plus coûteux", worst), ranked("Les plus rentables", best)),
      h("button", {class: "quiet more", text: "Voir les " + moments.length + " moments clés", onclick: () => showTab("moments")}));
  }

  // ---- d'où vient l'écart d'or
  const gapPanels = h("div", {class: "gap-panels"});
  function drawGold(T, C) {
    const secs = T.sectors, mine = teamColor(view.team), theirs = teamColor(other(view.team));
    const has14 = secs.some(q => known(q.gold_14)), hasEnd = secs.some(q => known(q.gold_end));
    goldCard.hidden = !secs.length;
    const roleOf = q => (T.duels.find(d => q.us.includes(d.us) && C.focus.includes(d.us)) || T.duels.find(d => q.us.includes(d.us)) || {}).role;
    const name = q => h("div", {class: "gap-name"},
      h("button", {class: "gap-link", title: "Ouvrir le duel", onclick: () => { view.duel = roleOf(q) || view.duel; drawDuels(); showTab("duels"); }}, q.label),
      h("span", {class: "small muted", text: list(q.us.map(cname)) + " face à " + list(q.them.map(cname))}), stateBadge(q.verdict));
    const deathsTable = () => table(["Poste", "Morts, ton équipe", "Morts, en face"], secs.map(q => [q.label, String(q.deaths[0]), String(q.deaths[1])]), "");
    if (!has14 && !hasEnd) {
      put(goldCard, h("h2", {text: "Les quatre postes"}),
        h("p", {class: "small muted", text: "L'or de chaque joueur n'est pas connu pour cette partie : il reste les morts repérées pour comparer les postes."}),
        h("div", {class: "gap-rows"}, ...secs.map(q => h("div", {class: "gap-row" + (q.key === C.sector ? " focus" : "")}, name(q),
          h("div", {class: "small"}, ...emph(q.deaths[0] + " " + (q.deaths[0] > 1 ? "morts" : "mort") + " pour ton équipe, " + q.deaths[1] + " en face"))))));
      return;
    }
    const max = Math.max(1, ...secs.flatMap(q => [q.gold_14, q.gold_end]).filter(known).map(Math.abs));
    const bar = (q, key, when) => {
      const v = q[key];
      if (!known(v)) return h("div", {class: "gap-bar empty small", text: when + " : non connu"});
      const w = (Math.abs(v) / max * 100).toFixed(2) + "%", up = v >= 0;
      const text = q.label + ", " + when + " : " + po(Math.abs(v)) + " po " + (up ? "d'avance pour ton équipe" : "de retard");
      const el = h("div", {class: "gap-bar" + (up ? " up" : " down") + (key === "gold_14" ? " early" : ""), tabindex: 0, role: "img", "aria-label": text},
        h("span", {class: "track"}, h("i", {style: {width: w, background: up ? mine : theirs}}), h("b", {style: {[up ? "left" : "right"]: w}, text: signed(v)})));
      const tip = e => { const r = el.getBoundingClientRect(); showTip(e.clientX || r.left + r.width / 2, e.clientY || r.bottom, [tipRow(up ? mine : theirs, h("strong", {text: signed(v) + " po"}), " · " + q.label + ", " + when)]); };
      el.addEventListener("pointermove", tip); el.addEventListener("focus", tip);
      el.addEventListener("pointerleave", hideTip); el.addEventListener("blur", hideTip);
      return el;
    };
    const t14 = totals("gold_14"), tEndGold = totals("gold_end");
    const total = [known(t14) ? signed(t14) + " po à 14:00" : null, known(tEndGold) ? signed(tEndGold) + " po à la fin" : null].filter(Boolean);
    const G = T.gold_series;
    put(goldCard, h("div", {class: "row between"}, h("h2", {text: "D'où vient l'écart d'or"}), ruleLink("or")),
      h("p", {}, total.length ? ["Écart total de ton équipe : ", ...emph(total.join(", ")), ". C'est la somme de ces quatre postes. "] : null,
        C.scenario && C.scenario.kind !== "throw" ? C.scenario.text : null),
      h("div", {class: "gap-rows"},
        h("div", {class: "gap-row heads small muted", "aria-hidden": "true"}, h("span"), h("div", {class: "gap-heads"}, h("span", {text: "en face devant"}), h("span", {text: "ton équipe devant"}))),
        ...secs.map(q => h("div", {class: "gap-row" + (q.key === C.sector ? " focus" : "")}, name(q),
          h("div", {class: "gap-bars"}, has14 ? bar(q, "gold_14", "à 14:00") : null, hasEnd ? bar(q, "gold_end", "à la fin") : null)))),
      has14 && hasEnd ? h("div", {class: "legend"},
        h("span", {class: "key"}, h("span", {class: "swatch early", style: {background: cssVar("--text-2")}}), "teinte atténuée : à 14:00"),
        h("span", {class: "key"}, h("span", {class: "swatch", style: {background: cssVar("--text-2")}}), "teinte pleine : à la fin")) : null,
      G ? h("h3", {class: "spaced", text: "Au fil de la partie, poste par poste"}) : null,
      G ? h("p", {class: "small muted", text: "Même échelle partout. Au-dessus de la ligne, ton équipe est devant à ce poste. Clique pour placer la carte."}) : null,
      G ? gapPanels : null,
      G ? seriesTable(secs.map(q => q.label), G.t, secs.map(q => G.roles[q.key] || []), "po")
        : h("details", {class: "twin"}, h("summary", {text: "Voir les morts par poste"}), deathsTable()));
  }
  // Un petit graphique par poste, à la même échelle : aucune couleur nouvelle à retenir.
  function drawGapPanels() {
    const T = LT(), G = T && T.gold_series;
    if (!G) return;
    const mine = teamColor(view.team), theirs = teamColor(other(view.team));
    const secs = T.sectors.filter(q => (G.roles[q.key] || []).some(known));
    const all = secs.flatMap(q => G.roles[q.key].filter(known)).concat(0);
    const step = Math.max(500, niceStep((Math.max(...all) - Math.min(...all)) / 3));
    const lo = Math.floor(Math.min(...all) / step) * step, hi = Math.max(step, Math.ceil(Math.max(...all) / step) * step);
    const boxes = secs.map(q => h("div", {class: "chart gap-panel" + (q.key === T.conclusion.sector ? " focus" : "")}));
    put(gapPanels, ...boxes);
    const live = [];
    const hoverAt = (i, e) => {
      const t = G.t[i];
      live.forEach(f => f(i));
      showTip(e.clientX, e.clientY, [h("div", {class: "t-head", text: fmt(t)}), ...secs.map(q => {
        const v = G.roles[q.key][i];
        return tipRow(known(v) ? (v >= 0 ? mine : theirs) : cssVar("--axis"), h("strong", {text: known(v) ? signed(v) + " po" : "non connu"}), " · " + q.label);
      })]);
    };
    secs.forEach((q, n) => {
      const W = Math.max(220, boxes[n].clientWidth || 380), H = 128, left = 46, right = 18, top = 8, bottom = 20;
      const x = t => left + t / length * (W - left - right), y = v => top + (hi - v) / (hi - lo) * (H - top - bottom);
      const pts = G.t.map((t, i) => [Math.min(t, length), G.roles[q.key][i]]).filter(p => known(p[1]));
      const last = pts[pts.length - 1];
      const root = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": q.label + " : écart d'or au fil de la partie, " + signed(last[1]) + " po à " + fmt(last[0])});
      for (let v = lo; v <= hi + 1; v += step) {
        root.append(s("line", {x1: left, x2: W - right, y1: y(v), y2: y(v), stroke: cssVar(Math.abs(v) < 1 ? "--axis" : "--grid"), "stroke-width": 1}));
        root.append(s("text", {x: left - 6, y: y(v) + 4, "text-anchor": "end", class: "tick", text: (v > 0 ? "+" : "") + po(v)}));
      }
      const every = length <= 600 ? 120 : length <= 1260 ? 300 : 600;
      for (let t = 0; t <= length + 0.5; t += every) root.append(s("text", {x: x(t), y: H - 4, "text-anchor": "middle", class: "tick", text: fmt(t)}));
      const line = pts.map((p, i) => (i ? "L" : "M") + x(p[0]).toFixed(1) + " " + y(p[1]).toFixed(1)).join("");
      const area = line + "L" + x(last[0]).toFixed(1) + " " + y(0) + "L" + x(pts[0][0]).toFixed(1) + " " + y(0) + "Z", cid = "gap" + (++chartSeq);
      root.append(s("clipPath", {id: cid + "a"}, s("rect", {x: 0, y: 0, width: W, height: y(0)})), s("clipPath", {id: cid + "b"}, s("rect", {x: 0, y: y(0), width: W, height: H - y(0)})));
      root.append(s("path", {d: area, fill: mine, "fill-opacity": 0.3, "clip-path": `url(#${cid}a)`}), s("path", {d: area, fill: theirs, "fill-opacity": 0.3, "clip-path": `url(#${cid}b)`}));
      root.append(s("path", {d: line, fill: "none", stroke: cssVar("--text"), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"}));
      const cross = s("line", {y1: top, y2: H - bottom, stroke: cssVar("--text-2"), "stroke-width": 1, visibility: "hidden"});
      const dot = s("circle", {r: 4, fill: cssVar("--text"), stroke: cssVar("--surface"), "stroke-width": 2, visibility: "hidden"});
      root.append(cross, dot);
      live.push(i => {
        const v = i === null ? null : G.roles[q.key][i], on = i === null ? "hidden" : "visible";
        cross.setAttribute("visibility", on); dot.setAttribute("visibility", known(v) ? on : "hidden");
        if (i === null) return;
        const px = x(Math.min(G.t[i], length));
        cross.setAttribute("x1", px); cross.setAttribute("x2", px);
        if (known(v)) { dot.setAttribute("cx", px); dot.setAttribute("cy", y(v)); }
      });
      const near = e => {
        const r = root.getBoundingClientRect(), t = ((e.clientX - r.left) * (W / r.width) - left) / (W - left - right) * length;
        return G.t.reduce((b, v, i) => (Math.abs(v - t) < Math.abs(G.t[b] - t) ? i : b), 0);
      };
      root.style.cursor = "pointer";
      root.addEventListener("pointermove", e => hoverAt(near(e), e));
      root.addEventListener("pointerleave", () => { live.forEach(f => f(null)); hideTip(); });
      root.addEventListener("click", e => goTo(Math.min(length, G.t[near(e)])));
      put(boxes[n], h("div", {class: "gap-title"}, h("strong", {text: q.label}), h("span", {text: signed(last[1]) + " po"})), root);
    });
  }

  // ---- une mort après l'autre
  function deathList(p) {
    const ds = p.deaths_list || [];
    if (!ds.length) return h("p", {class: "empty", text: "Aucune mort repérée."});
    return h("ol", {class: "deaths"}, ...ds.map(d => {
      const m = known(d.moment) ? moments.find(q => q.id === d.moment) : null;
      const place = (d.place && d.place[view.team]) || "lieu non connu";
      return h("li", {}, h("span", {class: "d-time"}, jumpBtn(d.t), d.exact ? null : h("small", {text: " env."})),
        h("div", {}, place.charAt(0).toUpperCase() + place.slice(1) + (d.killer ? ", par " + cname(d.killer) : ""),
          (d.tags || []).length ? h("span", {class: "tags"}, ...d.tags.map(q => h("span", {class: "tag", text: q}))) : null),
        m ? h("button", {class: "quiet", text: "Moment clé", title: mview(m).title, onclick: () => openMoment(m, "open")}) : h("span"));
    }));
  }

  // ---- duels par rôle
  const GROUPS = [["Or et farm", ["gold", "cs"]], ["Combats", ["kp", "damage", "cc", "protect", "damage_objectives"]],
    ["Morts", ["deaths", "deaths_tower", "deaths_alone", "deaths_first"]], ["Présence et vision", ["near", "away", "vision"]]];
  function drawDuels() {
    const T = LT();
    if (!T || !T.duels.length) {
      put(duelCard, h("h2", {text: "Duels par rôle"}), ...(T ? [h("p", {class: "empty", text: "Les rôles des joueurs n'ont pas pu être établis : pas de duel à comparer."})]
        : missingLineup("les duels par rôle et le tableau des dix joueurs")));
      return;
    }
    const C = T.conclusion, focus = T.duels.filter(d => C.focus.includes(d.us)).map(d => d.role);
    if (view.duel !== "DUO" && !T.duels.some(d => d.role === view.duel)) {
      view.duel = focus.length === 2 && T.duo ? "DUO" : focus[0] || (T.duels.find(d => d.us === hero()) || T.duels[0]).role;
    }
    const bot = T.sectors.find(q => q.key === "bot");
    const choices = T.duels.concat(bot ? [{role: "DUO", label: "Duo bot", verdict: bot.verdict}] : []);
    const picker = h("div", {class: "roles", role: "group", "aria-label": "Rôle comparé"}, ...choices.map(d => {
      const [cls, sym, label] = STATE[d.verdict] || STATE.even;
      return h("button", {"aria-pressed": String(d.role === view.duel), class: focus.includes(d.role) ? "focus" : null, "data-role": d.role,
        title: d.label + " : " + label + (focus.includes(d.role) ? ", poste cité dans la conclusion" : ""),
        onclick: () => { view.duel = d.role; drawDuels(); duelCard.querySelector(`[data-role="${d.role}"]`).focus(); }},
        h("span", {text: d.label}), mark(cls, sym), h("span", {class: "sr", text: label}));
    }));
    if (view.duel === "DUO") return drawDuo(T, picker);
    const D = T.duels.find(d => d.role === view.duel), a = row10(D.us) || {}, b = row10(D.them) || {};
    const side = (c, p, cls) => h("div", {class: "side " + cls}, pic(c, "huge"),
      h("div", {}, h("div", {class: "small muted", text: isMe(c) ? "Toi" : cls === "ours" ? "Ton équipe" : "En face"}),
        h("strong", {class: "side-name", text: cname(c)}),
        h("div", {class: "kda", text: known(p.kills) ? p.kills + " / " + p.deaths + " / " + p.assists : known(p.deaths) ? plural(p.deaths, "mort repérée", "morts repérées") : ""}),
        byChamp[c] && byChamp[c].name ? h("div", {class: "small muted pseudo", text: byChamp[c].name}) : null));
    const mine = teamColor((byChamp[D.us] || {}).team || view.team), theirs = teamColor((byChamp[D.them] || {}).team || other(view.team));
    let starred = false;
    const top = r => Math.max(known(r.a) ? r.a : 0, known(r.b) ? r.b : 0);
    const line = (r, i, group) => {
      const max = top(r.label.startsWith("…") ? group[0] : r);         // les « dont » se lisent à l'échelle du total
      const cell = (v, cls, color, best, times) => h("div", {class: "dr " + cls + (best ? " best" : "")},
        h("div", {class: "dr-top"}, h("span", {class: "dr-v" + (known(v) ? "" : " none")}, best ? h("span", {class: "tick-best", "aria-hidden": "true", text: "✓"}) : null, show(v, r.unit), best ? h("span", {class: "sr", text: " (avantage)"}) : null),
          h("span", {class: "dr-track", "aria-hidden": "true"}, h("i", {style: {width: (max && known(v) ? 100 * v / max : 0).toFixed(1) + "%", background: color}}))),
        jumps(times));
      if (r.champion) starred = true;
      const label = r.label.replace(/^…\s*/, "dont ");
      return h("li", {class: label !== r.label ? "part-of" : null},
        cell(r.a, "a", mine, r.better === "a", r.times_a),
        h("div", {class: "dr-l"}, label, r.champion ? h("abbr", {title: "Dépend aussi du champion joué", text: "*"}) : null),
        cell(r.b, "b", theirs, r.better === "b", r.times_b));
    };
    const seen = new Set(GROUPS.flatMap(g => g[1]));
    const groups = GROUPS.map(([t, keys]) => [t, keys.map(k => D.rows.find(r => r.key === k)).filter(Boolean)])
      .concat([["Autres chiffres", D.rows.filter(r => !seen.has(r.key))]]).filter(g => g[1].length);
    const deathsOf = (c, p) => (p.deaths_list && p.deaths_list.length ? h("details", {class: "their-deaths"},
      h("summary", {text: (isMe(c) ? "Tes " : "Les ") + (p.deaths_list.length > 1 ? p.deaths_list.length + " morts" : "détails de la seule mort") + (isMe(c) ? "" : " de " + cname(c)) + ", une par une"}), deathList(p)) : null);
    put(duelCard, h("div", {class: "row between"}, h("h2", {text: "Duels par rôle"}), ruleLink("duels")),
      h("p", {class: "small muted", text: "Chaque joueur face à celui qui tient le même rôle dans l'autre équipe." + (focus.length ? " Le surlignage indique le poste cité dans la conclusion." : "")}),
      picker,
      h("div", {class: "faceoff"}, side(D.us, a, "ours"),
        h("div", {class: "faceoff-mid"}, stateBadge(D.verdict), known(D.gold_14) ? h("div", {class: "small"}, ...emph(signed(D.gold_14) + " po"), " à 14:00") : null),
        side(D.them, b, "theirs")),
      D.rows.length ? null : h("p", {class: "empty", text: "Aucun chiffre à comparer pour ce rôle."}),
      ...groups.map(([t, rows]) => h("div", {class: "dgroup"}, h("h3", {text: t}), h("ul", {class: "drows"}, ...rows.map(line)))),
      T.duo && ["BOTTOM", "UTILITY"].includes(D.role) ? h("button", {class: "quiet more", text: "Voir le duo bot : les combats en lane et ce qu'ils disent", onclick: () => openDuo()}) : null,
      h("p", {class: "small muted", style: {marginTop: "12px"}, text: "✓ et gras : chiffre à l'avantage de ce joueur." + (starred ? " * Dépend aussi du champion joué." : "") + " Clique sur une heure pour voir l'instant sur la carte."}),
      h("div", {class: "cols tight"}, deathsOf(D.us, a), deathsOf(D.them, b)));
  }

  // ---- le duo bot : ses combats en lane, et si on peut dire à cause de quoi elle s'est perdue
  function openDuo() { view.duel = "DUO"; drawDuels(); showTab("duels"); }
  const LANE_RESULT = {good: ["ok", "✓", "gagné"], bad: ["bad", "×", "perdu"], even: ["unknown", "=", "à égalité"]};
  function drawDuo(T, picker) {
    const B = T.duo, top = h("div", {class: "row between"}, h("h2", {text: "Duels par rôle"}), ruleLink("duobot"));
    if (!B) {
      put(duelCard, top, picker, ...(B === undefined ? missingLineup("la partie « Duo bot »")
        : [h("p", {class: "empty", text: "Le support et l'ADC de chaque équipe n'ont pas pu être reconnus : pas de lecture du duo bot."})]));
      return;
    }
    const pair = (cs, cls) => h("div", {class: "side " + cls}, h("div", {class: "duo-faces"}, ...cs.map(c => pic(c))),
      h("div", {}, h("div", {class: "small muted", text: cls === "ours" ? "Ton équipe" : "En face"}),
        h("strong", {class: "side-name", text: cs.map((c, i) => (isMe(c) ? (i ? "toi" : "Toi") : cname(c))).join(" et ")})));
    const said = ["open", "even"].includes(B.cause) ? "Sans verdict" : "Ce qui revient le plus";
    const fight = f => {
      const [cls, sym, label] = LANE_RESULT[f.verdict] || LANE_RESULT.even;
      return h("li", {}, h("details", {class: "lane-fight"},
        h("summary", {}, h("span", {class: "lane-when", text: fmt(f.t)}), h("span", {class: "verdict"}, mark(cls, sym), label), h("span", {class: "lane-title", text: f.title}),
          f.tags.length ? h("span", {class: "tags"}, ...f.tags.map(t => h("span", {class: "tag", text: t}))) : null),
        h("dl", {class: "facts"}, ...f.rows.flatMap(r => [h("dt", {text: r.label}), h("dd", {}, ...emph(r.text))])),
        h("p", {class: "small"}, "Voir sur la carte : ", jumps([f.t]))));
    };
    const half = (n, times, cls) => h("div", {class: "dr " + cls}, h("div", {class: "dr-top"}, h("span", {class: "dr-v", text: String(n)})), jumps(times));
    put(duelCard, top,
      h("p", {class: "small muted", text: "Le support et l'ADC pris ensemble, surtout en début de partie. Les dix joueurs suivent les mêmes règles."}),
      picker,
      h("div", {class: "faceoff"}, pair(B.us, "ours"), h("div", {class: "faceoff-mid"}, stateBadge((T.sectors.find(q => q.key === "bot") || {}).verdict)), pair(B.them, "theirs")),
      h("div", {class: "lane-verdict arg"}, h("div", {class: "small muted", text: said}), h("p", {class: "lane-say", text: B.headline}),
        B.why ? h("p", {}, ...emph(B.why)) : null,
        B.note ? h("p", {class: "small muted", text: B.note}) : null,
        B.evidence.length ? h("ul", {}, ...B.evidence.map(e => h("li", {}, h("p", {}, ...emph(e.text)), jumps(e.times)))) : null,
        B.jungler ? h("div", {class: "lane-jungle"}, h("h3", {text: "Et la jungle"}), h("p", {}, ...emph(B.jungler.text)), jumps(B.jungler.times)) : null,
        h("p", {class: "limits", text: B.caution}),
        B.missing.length ? h("ul", {class: "lane-missing small muted"}, ...B.missing.map(t => h("li", {text: t}))) : null),
      h("div", {class: "dgroup"}, h("h3", {text: `Les combats au bot, de ${fmt(B.window[0])} à ${fmt(B.window[1])}`}),
        B.fights.length ? h("ol", {class: "lane-fights"}, ...B.fights.map(fight)) : h("p", {class: "empty", text: "Aucune mort repérée au bot pendant ce temps."})),
      !B.fights.length ? null : h("div", {class: "dgroup"}, h("h3", {text: "Les situations qui reviennent"}),
        h("ul", {class: "drows"}, ...B.counts.filter(r => r.a || r.b).map(r => h("li", {}, half(r.a, r.times_a, "a"), h("div", {class: "dr-l", text: r.label}), half(r.b, r.times_b, "b")))),
        h("p", {class: "small muted", text: "Ton équipe à gauche, celle d'en face à droite. Un même combat peut compter dans plusieurs lignes. Ce qui n'arrive à personne n'est pas affiché."})),
      B.draft.length ? h("div", {class: "dgroup arg lane-draft"}, h("h3", {text: "Le contexte : l'assemblage des champions"}),
        h("ul", {}, ...B.draft.map(i => h("li", {class: "with-icon"}, mark(i.sign ? "bad" : "unknown", i.sign ? "!" : "i"), h("div", {}, h("p", {}, ...emph(i.text), i.sign ? h("span", {class: "aside", text: " Joue contre ton équipe."}) : null))))),
        h("p", {class: "small muted", text: "Chiffres de toute la partie. La draft aide à comprendre, elle n'excuse ni n'accuse. Les profils de champions sont des choix écrits à la main."})) : null);
  }

  // ---- tableau des dix joueurs
  const RANK = {TOP: 0, JUNGLE: 1, MIDDLE: 2, BOTTOM: 3, UTILITY: 4};
  const col = (key, short, long, unit, best) => [key, short, long, p => p[key], p => show(p[key], unit || ""), best === undefined ? 1 : best];
  const KDA = ["kda", "É / M / A", "Éliminations, morts, assistances", p => (known(p.kills) ? (p.kills + p.assists) / Math.max(1, p.deaths) : known(p.deaths) ? -p.deaths : null),
    p => (known(p.kills) ? p.kills + " / " + p.deaths + " / " + p.assists : known(p.deaths) ? "– / " + p.deaths + " / –" : null), 1];
  // Dernier élément : 1 = le plus haut est mis en avant, -1 = le plus bas, 0 = aucun.
  const VIEWS = [
    ["all", "Vue d'ensemble", [KDA, col("kp", "Particip.", "Participation aux éliminations de l'équipe", "%"), col("level", "Niveau", "Niveau de fin"), col("gold", "Or", "Or gagné"),
      col("cs", "Sbires", "Sbires et monstres"), col("damage_champions", "Dégâts", "Dégâts aux champions"), col("damage_taken", "Subis", "Dégâts subis", "", 0), col("vision", "Vision", "Score de vision")]],
    ["damage", "Dégâts", [col("damage_champions", "Aux champions", "Dégâts aux champions"), col("dpm", "Par minute", "Dégâts aux champions par minute"),
      col("damage_share", "Part équipe", "Part des dégâts de l'équipe", "%"), col("damage_total", "Totaux", "Dégâts totaux, monstres et sbires compris"),
      col("damage_taken", "Subis", "Dégâts subis", "", 0), col("mitigated", "Réduits", "Dégâts réduits ou bloqués", "", 0), col("cc_time", "Contrôle", "Temps de contrôle infligé", "s")]],
    ["gold", "Or et farm", [col("gold", "Or", "Or gagné"), col("gpm", "Or / min", "Or par minute"), col("gold_share", "Part équipe", "Part de l'or de l'équipe", "%"),
      col("cs", "Sbires", "Sbires et monstres"), col("csm", "/ min", "Sbires et monstres par minute", "/min"), col("jungle_cs", "Jungle", "Monstres de jungle tués"),
      col("jungle_cs_enemy", "Chez l'autre", "Monstres pris dans la jungle d'en face")]],
    ["map", "Objectifs et vision", [col("damage_objectives", "Objectifs", "Dégâts aux objectifs"), col("damage_turrets", "Tourelles", "Dégâts aux tourelles"), col("epics", "Épiques", "Dragons, hérauts et barons achevés"),
      col("vision", "Vision", "Score de vision"), col("wards_placed", "Posées", "Balises posées"), col("wards_killed", "Détruites", "Balises détruites"), col("control_wards", "Contrôle", "Balises de contrôle achetées")]],
    ["deaths", "Morts", [col("deaths", "Morts", "Nombre de morts", "", -1), col("deaths_tower", "Sous tourelle", "Morts sous une tourelle adverse", "", 0), col("deaths_alone", "Sans allié", "Morts sans allié à proximité", "", 0),
      col("deaths_first", "En premier", "Morts en premier dans un combat", "", 0), col("time_dead", "Temps mort", "Temps passé à attendre de réapparaître", "t", -1)]],
  ];
  const SB = A.scoreboard || null;

  // ---- bilan de fin de partie, orienté jungle
  const RESULT = {a: ["ok", "✓", "devant"], b: ["bad", "×", "derrière"], even: ["unknown", "=", "à égalité"]};
  function drawBoard() {
    const B = SB && SB.teams && SB.teams[view.team];
    boardAllCard.hidden = !B || !SB.complete;
    if (!B) {
      put(boardCard, h("h2", {text: "Bilan de fin de partie"}), ...(A.scoreboard_error
        ? [h("p", {text: "Le bilan n'a pas pu être calculé pour cette partie : une erreur s'est produite pendant l'analyse. Le reste du débrief est complet."})]
        : missingLineup("le bilan de fin de partie")));
      return;
    }
    const you = isMe(B.hero) ? "Toi" : cname(B.hero), foe = B.rival ? cname(B.rival) : "en face";
    const title = B.jungle ? "Ton bilan de jungler" : "Ton bilan";
    const noFile = SB.complete ? null : h("p", {text: "Les chiffres de fin de partie n'ont pas été trouvés : ils viennent du fichier du replay. Télécharge à nouveau ce replay dans le client, puis relance l'analyse."
      + (B.keys.length ? " En attendant, voici ce que la minimap permet de dire." : "")});
    const key = k => {
      const res = RESULT[k.better];
      return h("li", {}, h("div", {class: "label", text: k.label}),
        h("div", {class: "vs"}, h("span", {class: "value", text: show(k.a, k.unit)}), h("span", {class: "foe"}, "contre ", h("strong", {text: show(k.b, k.unit)}))),
        res ? h("span", {class: "verdict"}, mark(res[0], res[1]), res[2]) : null,
        h("p", {class: "small muted", text: k.why + (k.approx ? " Ici, durée estimée d'après la minimap." : "")}));
    };
    put(boardCard, h("div", {class: "row between"}, h("h2", {text: title}), ruleLink("bilan", "Pourquoi ces chiffres ?")),
      B.rival ? h("div", {class: "versus"}, pic(B.hero, "small"), h("strong", {text: you}), h("span", {class: "muted", text: "face à"}), h("strong", {text: foe}), pic(B.rival, "small")) : null,
      noFile, B.text ? h("p", {class: "board-say", text: B.text}) : null,
      B.keys.length ? h("ul", {class: "keys"}, ...B.keys.map(key)) : null,
      B.objectives.length ? h("div", {}, h("h3", {text: "Objectifs pris"}), h("dl", {class: "objs"}, ...B.objectives.map(o =>
        h("div", {}, h("dt", {text: o.label}), h("dd", {}, h("strong", {text: o.us}), " – " + o.them)))),
        h("p", {class: "small muted", text: "Ton équipe à gauche, l'équipe adverse à droite."})) : null);
    const cell = (r, side) => {
      const v = r[side], win = r.better === side;
      return h("td", {class: "num" + (win ? " win" : "")}, win ? h("span", {class: "tick", role: "img", "aria-label": "meilleur chiffre", text: "✓ "}) : null,
        known(v) ? show(v, r.unit) : h("span", {class: "muted", title: "non connu", text: "–"}));
    };
    put(boardAllCard, h("h2", {text: "Tous tes chiffres"}),
      h("div", {class: "board-groups"}, ...B.groups.map(g => h("div", {class: "table-scroll"}, h("table", {class: "board"},
        h("thead", {}, h("tr", {}, h("th", {scope: "col", text: g.label}), h("th", {scope: "col", class: "num", text: you}), h("th", {scope: "col", class: "num", text: foe}))),
        h("tbody", {}, ...g.rows.map(r => h("tr", {}, h("th", {scope: "row", class: r.label.startsWith("…") ? "sub" : null, text: r.label + (r.champion ? " *" : "")}), cell(r, "a"), cell(r, "b")))))))),
      h("p", {class: "small muted", text: "✓ et gras : meilleur chiffre, à plus de 5 % d'écart. Une ligne sans ✓ est à égalité, ou ne se juge pas seule. * Dépend aussi du champion joué."}));
  }

  function drawPlayers() {
    const T = LT();
    playersCard.hidden = !T;
    if (!T) return;
    const all = Object.values(LU.players).map(p => Object.assign({}, p, (SB && SB.players && SB.players[p.champion]) || {gold: p.gold, damage_champions: p.damage, damage_taken: p.taken, cc_time: p.cc, wards_placed: p.wards, time_dead: p.dead_s}));
    const usable = VIEWS.map(([k, l, cs]) => [k, l, cs.filter(c => all.some(p => known(c[3](p))))]).filter(q => q[2].length > 1);
    const shown = usable.find(q => q[0] === view.board) || usable[0], cols = shown[2];
    const best = new Map(cols.map(c => { const vs = all.map(c[3]).filter(known), top = c[5] ? (c[5] > 0 ? Math.max(...vs) : Math.min(...vs)) : null;
      return [c[0], vs.length > 1 && top !== null && vs.some(v => v !== top) && (c[5] < 0 || top > 0) ? top : null]; }));
    const viewSeg = h("div", {class: "segmented", role: "group", "aria-label": "Chiffres affichés"}, ...usable.map(([k, l]) =>
      h("button", {text: l, "data-view": k, "aria-pressed": String(k === shown[0]), onclick: () => { view.board = k; view.sort = null; drawPlayers(); playersCard.querySelector(`[data-view="${k}"]`).focus(); }})));
    const byRole = (p, q) => (RANK[p.role] ?? 9) - (RANK[q.role] ?? 9);
    const sorted = view.sort && cols.find(c => c[0] === view.sort);
    const sortBy = key => { if (view.sort === key) view.dir = -view.dir; else { view.sort = key; view.dir = -1; } drawPlayers(); const b = playersCard.querySelector(`[data-sort="${key}"]`); if (b) b.focus(); };
    const facts = p => [["Niveau", p.level, ""], ["Or par minute", p.gpm, ""], ["Dégâts par minute", p.dpm, ""], ["Part des dégâts de l'équipe", p.damage_share, "%"],
      ["Dégâts subis", p.taken, ""], ["Dégâts réduits", p.mitigated, ""], ["Dégâts aux objectifs", p.damage_objectives, ""], ["Soins et boucliers aux alliés", p.protect, ""],
      ["Balises posées", p.wards, ""], ["Balises de contrôle", p.control_wards, ""]].filter(q => known(q[1]));
    const rowsOf = p => {
      const open = view.player === p.champion, focus = T.conclusion.focus.includes(p.champion);
      const toggle = () => { view.player = open ? null : p.champion; drawPlayers(); playersCard.querySelector(`[data-player="${p.champion}"]`).focus(); };
      const tr = h("tr", {class: "p-row" + (open ? " open" : "") + (focus ? " focus" : ""), onclick: e => { if (!e.target.closest("button")) toggle(); }},
        h("th", {scope: "row"}, h("button", {class: "p-name", "aria-expanded": String(open), "data-player": p.champion, onclick: toggle}, pic(p.champion, "tiny"),
          h("span", {}, h("strong", {text: cname(p.champion)}), h("small", {text: (p.role_label || "rôle non connu") + (p.me ? " · toi" : "")})))),
        ...cols.map(c => { const v = c[3](p), top = known(v) && v === best.get(c[0]); return h("td", {class: "num" + (view.sort === c[0] ? " sorted" : "") + (top ? " win" : ""), title: top ? "Meilleur chiffre de la partie" : null}, known(v) ? c[4](p) : h("span", {class: "muted", title: "non connu", text: "–"})); }));
      return open ? [tr, h("tr", {class: "p-detail"}, h("td", {colspan: cols.length + 1}, h("div", {class: "p-in"},
        p.items && p.items.length ? h("div", {class: "chips"}, ...p.items.map(o => h("span", {class: "chip" + (o.completed ? " done" : ""), text: o.name}))) : null,
        facts(p).length ? h("dl", {class: "mini"}, ...facts(p).map(([k, v, u]) => h("div", {}, h("dt", {text: k}), h("dd", {text: show(v, u)})))) : null,
        h("h3", {text: (p.me ? "Tes morts" : "Les morts de " + cname(p.champion)) + (p.deaths_exact === false ? " (repérées sur la minimap)" : "")}), deathList(p))))] : [tr];
    };
    // Totaux de l'équipe, seulement là où une somme a un sens.
    const total = (t, c) => {
      const sums = SB && SB.totals && SB.totals[t];
      if (!sums) return null;
      if (c[0] === "kda") return known(sums.kills) && known(sums.deaths) && known(sums.assists) ? sums.kills + " / " + sums.deaths + " / " + sums.assists : null;
      return known(sums[c[0]]) ? show(sums[c[0]], c[0] === "time_dead" ? "t" : c[0] === "cc_time" ? "s" : "") : null;
    };
    const team = t => h("tbody", {}, h("tr", {class: "p-team"}, h("th", {scope: "rowgroup"},
      h("span", {class: "dot", style: {background: teamColor(t)}}), t === view.team ? "Ton équipe" : "En face"),
      ...cols.map(c => h("td", {class: "num", title: "Total de l'équipe", text: total(t, c) || ""}))),
      ...all.filter(p => p.team === t).sort(byRole).flatMap(rowsOf));
    const bodies = sorted ? [h("tbody", {}, ...all.slice().sort((p, q) => {
      const x = sorted[3](p), y = sorted[3](q);
      return !known(x) ? 1 : !known(y) ? -1 : view.dir * (x - y) || byRole(p, q);
    }).flatMap(rowsOf))] : [team(view.team), team(other(view.team))];
    put(playersCard, h("h2", {text: "Tableau de fin de partie, les dix joueurs"}), usable.length > 1 ? viewSeg : null,
      h("div", {class: "row between", style: {marginTop: "10px"}}, h("p", {class: "small muted", text: "En gras : le meilleur chiffre des dix. Clique sur un joueur pour ses objets et ses morts, sur un titre de colonne pour trier."}),
        sorted ? h("button", {class: "quiet", text: "Regrouper par équipe", onclick: () => { view.sort = null; drawPlayers(); }}) : null),
      h("div", {class: "table-scroll"}, h("table", {class: "ten"},
        h("thead", {}, h("tr", {}, h("th", {scope: "col", text: "Joueur"}), ...cols.map(c => h("th", {scope: "col", class: "num", title: c[2],
          "aria-sort": view.sort === c[0] ? (view.dir < 0 ? "descending" : "ascending") : null},
          h("button", {class: "sorter", "data-sort": c[0], "aria-label": "Trier par : " + c[2], onclick: () => sortBy(c[0])}, c[1], view.sort === c[0] ? (view.dir < 0 ? " ↓" : " ↑") : null))))),
        ...bodies)));
  }

  // ---- le fil de la partie
  function sourceLine() {
    const bits = [];
    const from = SRC.client ? "lus dans l'historique du client" : "annoncés par le jeu pendant le replay";
    const fromF = SRC.client ? "lues dans l'historique du client" : "annoncées par le jeu pendant le replay";
    bits.push(SRC.deaths === "events" ? "éliminations " + fromF + ", à la seconde" + (SRC.client ? " et avec leur emplacement" : "")
      : "morts déduites de la minimap (icône qui disparaît puis réapparaît à la fontaine) : heure et lieu approximatifs, sans savoir qui a tué");
    bits.push(SRC.objectives === "events" ? "dragons, baron et autres objectifs " + from
      : "dragons et baron non connus pour cette partie (la minimap ne les montre pas)");
    bits.push(SRC.buildings === "events" ? "tourelles " + fromF
      : SRC.buildings === "minimap" ? "tourelles vues disparaître de la minimap (heure à quelques secondes près)" : "tourelles non connues");
    return "D'où ça vient : " + bits.join(" ; ") + ". Les positions viennent de la minimap du replay : tu vois ici toute la carte, y compris ce que tu ne voyais pas en partie.";
  }
  const pick = ids => (ids || []).map(i => moments.find(m => m.id === i)).filter(Boolean);
  function drawStory() {
    if (!S && A.story_error) {
      put(storyCard, h("h2", {text: "Moments clés"}),
        h("p", {text: "Les moments clés n'ont pas pu être calculés pour cette partie : une erreur s'est produite pendant l'analyse. Le reste du débrief (ta jungle, la carte, les tableaux) est complet."}),
        errorNote());
      return;
    }
    if (!S) {
      put(storyCard, h("h2", {text: "Moments clés, or et objets"}),
        h("p", {text: "Ce débrief a été fait avec une version précédente de l'appli. Relance l'analyse pour obtenir les moments qui ont fait basculer la partie, l'or et les objets : " + redoHow()}),
        canRedo ? h("div", {class: "row"}, redoButton("primary")) : null);
      return;
    }
    const sum = S.summary[view.team];
    const icon = {bad: ["bad", "×"], good: ["ok", "✓"], chain: ["todo", "!"], rival: ["unknown", "i"]};
    const lines = sum.lines.map(l => {
      const [cls, sym] = icon[l.type] || icon.rival;
      const ms = (l.times || []).map(momentAt).filter(Boolean);
      return h("li", {}, h("span", {class: "mark " + cls, "aria-hidden": "true", text: sym}),
        h("div", {}, l.texte, ms.length ? h("span", {class: "jumps"}, ...ms.slice(0, 10).map(m => momentBtn(m))) : null));
    });
    const anyGold = sum.phases.some(p => p.gold !== null && p.gold !== undefined);
    const kLabel = A.exact_deaths ? "Éliminations" : "Morts probables";
    const nb = (n, one, many) => n + " " + (n > 1 ? many : one);
    const grouped = names => {          // « Baron, Baron » → « Baron ×2 »
      const n = {};
      for (const x of names) n[x] = (n[x] || 0) + 1;
      return list(Object.entries(n).map(([k, c]) => (c > 1 ? k + " ×" + c : k)));
    };
    const objCell = p => (SRC.objectives !== "events" ? "non connus"
      : [p.objectives[0].length ? "pour : " + grouped(p.objectives[0]) : null,
        p.objectives[1].length ? "contre : " + grouped(p.objectives[1]) : null].filter(Boolean).join(" · ") || "aucun");
    const towerCell = p => (!SRC.buildings ? "non connues"
      : nb(p.towers[0], "prise", "prises") + " · " + nb(p.towers[1], "perdue", "perdues"));
    const phaseRows = sum.phases.map(p => [p.label, p.kills[0] + " pour · " + p.kills[1] + " contre", objCell(p),
      towerCell(p), nb(p.won, "gagné", "gagnés") + " · " + nb(p.lost, "perdu", "perdus")]
      .concat(anyGold ? [p.gold === null || p.gold === undefined ? "–" : signed(p.gold) + " po"] : []));
    const spots = spotMap();
    put(storyCard, h("div", {class: "row between"}, h("h2", {text: "Le fil de la partie"}), ruleLink("moments")),
      h("div", {class: spots ? "story-top" : null},
        h("div", {},
          h("p", {class: "headline", text: sum.headline}),
          sum.turn ? h("p", {}, sum.turn.text, " ",
            h("span", {class: "jumps"}, ...pick(sum.turn.moments).slice(0, 8).map(m => momentBtn(m)))) : null,
          lines.length ? h("ul", {class: "story-lines"}, ...lines) : null),
        spots ? h("div", {}, spots, h("div", {class: "legend"},
          h("span", {class: "key", text: "Où ça s'est joué : ▲ gagné, ▼ perdu, ◆ partagé ; plus le signe est gros, plus le moment a pesé."})) ) : null),
      moments.length ? h("div", {class: "phases"}, h("h3", {text: "Phase par phase"}),
        table(["Phase", kLabel, "Objectifs", "Tourelles", "Moments clés"]
          .concat(anyGold ? ["Écart d'or en fin de phase"] : []), phaseRows, "")) : null,
      h("p", {class: "small muted", style: {marginTop: "10px"}, text: sourceLine()}),
      SRC.client || READONLY ? null : h("p", {class: "small muted"},
        SRC.deaths === "events" ? "Pour l'or minute par minute et l'endroit exact de chaque élimination : "
          : "Pour savoir qui a tué qui, à quelle seconde et où, et pour suivre l'or minute par minute : ",
        h("button", {class: "jump", text: "voir la lecture de l'historique du client",
          onclick: () => showTab("or")}),
        ", dans l'onglet « Or et objets »."));
  }
  // Carte des moments clés : où ton équipe a gagné ou perdu quelque chose.
  function spotMap() {
    const placed = moments.filter(m => m.x !== null && m.x !== undefined);
    if (!placed.length) return null;
    const N = 300;
    const root = s("svg", {viewBox: `0 0 ${N} ${N}`, class: "spotmap", role: "group",
      "aria-label": "Carte des moments clés : où ton équipe a gagné ou perdu quelque chose"});
    // Fond en gris : c'est un repère, pas la minimap du jeu. Sans ses couleurs, l'appli ne peut pas non plus
    // la confondre avec la vraie minimap quand cette page reste visible sur un autre écran pendant une capture.
    const gray = s("filter", {id: "spot-gray"});
    gray.append(s("feColorMatrix", {type: "saturate", values: "0"}));
    const defs = s("defs", {});
    defs.append(gray);
    root.append(defs);
    root.append(s("image", {href: "/api/session/" + id + "/map.jpg", x: 0, y: 0, width: N, height: N, preserveAspectRatio: "none", filter: "url(#spot-gray)"}));
    root.append(s("rect", {x: 0, y: 0, width: N, height: N, fill: "rgba(0,0,0,0.5)"}));
    const max = Math.max(1, ...placed.map(m => Math.abs(mview(m).swing)));
    // les plus gros d'abord : les petits restent cliquables par-dessus
    for (const m of placed.slice().sort((a, b) => Math.abs(mview(b).swing) - Math.abs(mview(a).swing))) {
      const v = mview(m), [u, w] = toPx(m.x, m.y, N);
      const size = 12 + 10 * Math.abs(v.swing) / max;
      const desc = fmt(m.t0) + " · " + VERDICT[v.verdict][2].toLowerCase() + " · " + v.title;
      const g = s("g", {class: "spot", tabindex: 0, role: "img", "aria-label": desc});
      g.append(s("circle", {cx: u, cy: w, r: size * 0.6 + 4, class: "hit"}));
      g.append(s("text", {x: u, y: w + size * 0.36, "text-anchor": "middle", "font-size": size, class: "spot-glyph", text: GLYPH[v.verdict]}));
      const tip = e => {
        const r = g.getBoundingClientRect();
        showTip(e.clientX || r.right, e.clientY || r.bottom, [h("div", {class: "t-head", text: fmt(m.t0) + " · " + VERDICT[v.verdict][2].toLowerCase()}), h("div", {text: v.title})]);
      };
      g.addEventListener("pointermove", tip); g.addEventListener("focus", tip);
      g.addEventListener("pointerleave", hideTip); g.addEventListener("blur", hideTip);
      g.addEventListener("click", () => openMoment(m, "open"));
      g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openMoment(m, "open"); } });
      root.append(g);
    }
    return root;
  }

  // ---- moments clés
  function momentCard(m, sum) {
    const v = mview(m), tags = [];
    if (sum.worst.includes(m.id)) tags.push("parmi les plus coûteux");
    if (sum.best.includes(m.id)) tags.push("parmi les plus rentables");
    if (!m.exact) tags.push("heure et lieu approximatifs");
    const side = e => (e.side === "for" ? view.team : other(view.team));
    const row = (label, text) => text ? [h("dt", {text: label}), h("dd", {text})] : [];
    const card = h("details", {class: "moment", id: "moment-" + m.id, open: openMoments.has(m.id)},
      h("summary", {onclick: () => { if (!card.open) openMoment(m, "stay"); }},
        h("span", {class: "when", text: fmt(m.t0)}), verdictBadge(v.verdict),
        h("h3", {text: v.title}),
        tags.length ? h("span", {class: "tags"}, ...tags.map(t => h("span", {class: "tag", text: t}))) : null),
      h("ul", {class: "events"}, ...v.events.map(e => h("li", {},
        h("span", {class: "ev-time", text: fmt(e.t)}),
        h("span", {class: "dot", style: {background: teamColor(side(e))}, title: e.side === "for" ? "pour ton équipe" : "pour l'équipe adverse"}),
        h("span", {text: e.text})))),
      h("dl", {class: "facts"}, ...row("Toi", v.you), ...row("Jungler adverse", v.rival), ...row("Contexte", (v.facts || []).join(" "))),
      v.question ? h("div", {class: "qa"}, h("div", {class: "q"}, v.question, v.agency ? h("span", {class: "tag", text: AGENCY[v.agency]}) : null),
        h("div", {text: v.answer})) : null,
      (v.pistes || []).length ? h("ul", {class: "pistes"}, ...v.pistes.map(p => h("li", {text: p}))) : null,
      h("div", {class: "row"}, h("button", {text: "Voir sur la carte", onclick: () => openMoment(m)})));
    card.addEventListener("toggle", () => { if (card.open) openMoments.add(m.id); else openMoments.delete(m.id); });
    return card;
  }
  function drawMoments() {
    if (!S) { momentsCard.hidden = true; return; }
    const sum = S.summary[view.team];
    const hand = m => mview(m).verdict === "bad" && ["toi", "partie"].includes(mview(m).agency);
    const sets = {all: moments, bad: moments.filter(m => mview(m).verdict === "bad"),
      good: moments.filter(m => mview(m).verdict === "good"), hand: moments.filter(hand)};
    const labels = [["all", "Tous"], ["bad", "Perdus"], ["good", "Gagnés"], ["hand", "Où tu avais la main"]];
    if (!sets[momentFilter].length) momentFilter = "all";
    const seg = h("div", {class: "segmented", role: "group", "aria-label": "Moments affichés"},
      ...labels.filter(([k]) => k === "all" || sets[k].length).map(([k, label]) => h("button", {
        text: label + " (" + sets[k].length + ")", "aria-pressed": String(k === momentFilter),
        onclick: () => { momentFilter = k; drawMoments(); }})));
    const me = J(view.team);
    const allOpen = sets[momentFilter].length > 0 && sets[momentFilter].every(m => openMoments.has(m.id));
    const unfold = h("button", {class: "quiet", text: allOpen ? "Tout replier" : "Tout déplier", onclick: () => {
      for (const m of sets[momentFilter]) { if (allOpen) openMoments.delete(m.id); else openMoments.add(m.id); }
      drawMoments();
    }});
    put(momentsCard, h("h2", {text: "Moments clés"}),
      h("p", {class: "small muted", text: "Chaque combat, objectif ou tourelle qui a compté, dans l'ordre de la partie, vu depuis "
        + (S.heroes[view.team] ? cname(S.heroes[view.team]) : "ton équipe") + ". Ouvre un moment pour son détail : la carte se place 8 secondes avant."}),
      moments.length ? h("div", {class: "row", style: {marginBottom: "4px"}}, seg, unfold) : null,
      moments.length ? h("div", {class: "legend", style: {margin: "8px 0 4px"}},
        h("span", {class: "key"}, h("span", {class: "dot", style: {background: teamColor(view.team)}}), "pour ton équipe"),
        h("span", {class: "key"}, h("span", {class: "dot", style: {background: teamColor(other(view.team))}}), "pour l'équipe adverse")) : null,
      moments.length ? h("div", {class: "moments"}, ...sets[momentFilter].map(m => momentCard(m, sum)))
        : h("p", {class: "empty", text: "Aucun combat, objectif ou tourelle repéré sur cette capture"
          + (me && !A.exact_deaths ? " (sans les annonces du jeu, seules les morts visibles sur la minimap sont comptées)." : ".")}));
  }

  // ---- or, farm et objets
  const ecoPick = {lead: null, duel: null};
  let ecoCharts = () => {};
  function drawEcoCharts() { if (E) ecoCharts(); }
  function seriesTable(headers, t, cols, unit) {
    const idx = [];
    if (t.length > 45) {           // relevés toutes les 5 s : une ligne par minute suffit dans le tableau
      let next = 0;
      t.forEach((v, i) => { if (v >= next - 0.01) { idx.push(i); next = (Math.floor(v / 60) + 1) * 60; } });
      if (idx[idx.length - 1] !== t.length - 1) idx.push(t.length - 1);
    } else t.forEach((v, i) => idx.push(i));
    const cell = v => (v === null || v === undefined ? "–" : po(v) + (unit ? " " + unit : ""));
    return h("details", {class: "twin"}, h("summary", {text: "Voir les chiffres"}),
      table(["Temps de jeu"].concat(headers), idx.map(i => [fmt(t[i])].concat(cols.map(c => cell(c[i])))), ""));
  }
  function clientPrompt() {
    const cd = meta.client_data || {};
    if (SRC.client) return null;
    if (READONLY) return onMac("L'or minute par minute, les achats à la seconde et l'endroit exact des éliminations se lisent dans le client League of Legends :");
    const why = cd.error ? " Dernier essai : " + cd.error + "." : "";
    if (meta.simulated || (data.client && data.client.enabled)) {
      return h("div", {class: "hint"}, h("div", {text: "L'or minute par minute, les achats à la seconde et l'endroit exact des éliminations sont dans l'historique du client League of Legends"
          + (meta.simulated ? " (ici : un client simulé)." : " : laisse le client ouvert, puis clique.") + why}),
        h("div", {class: "row", style: {marginTop: "8px"}},
          jobButton("Lire la chronologie de cette partie dans le client", "client-data", "Impossible de lire la chronologie.")));
    }
    return h("p", {class: "small muted", text: "Pour avoir l'or minute par minute, les achats à la seconde et l'endroit exact des éliminations, active l'option « Chronologie du client » sur la page d'accueil (désactivée par défaut), puis reviens ici : pas besoin de refaire la capture."});
  }
  function buildBox(side, e, label) {
    const it = e.items[side];
    if (!it) return null;
    const mile = [["first_item", "Premier objet terminé"], ["second_item", "Deuxième objet terminé"], ["boots", "Bottes améliorées"]]
      .filter(([k]) => it.milestones && it.milestones[k]);
    const final = (it.final || []).filter(o => !o.trinket);
    const cost = final.reduce((a, o) => a + (o.total || 0), 0);
    return h("div", {class: "build"},
      h("h3", {}, h("span", {class: "dot", style: {background: teamColor(side === "hero" ? view.team : other(view.team))}}), " " + label + " · " + cname(it.champion)),
      mile.length ? h("ul", {class: "plain"}, ...mile.map(([k, text]) => h("li", {}, text + " : ", jumpBtn(it.milestones[k].t), " (" + it.milestones[k].name + ")"))) : null,
      it.trips === null || it.trips === undefined ? h("p", {class: "empty", text: "Achats au fil de la partie non connus pour cette capture."})
        : it.trips.length ? table(["Passage à la boutique", "Achats"], it.trips.map(tr => [
            [jumpBtn(tr.t), it.approx ? " env." : ""],
            h("span", {}, ...tr.items.map((o, i) => [i ? ", " : "", o.completed ? h("strong", {text: o.name}) : o.name]).flat())]), "")
        : h("p", {class: "empty", text: "Aucun achat relevé."}),
      final.length ? h("div", {}, h("div", {class: "small muted", style: {margin: "10px 0 4px"}, text: "Objets à la fin de la capture" + (cost ? " (" + po(cost) + " po)" : "")}),
        h("div", {class: "chips"}, ...final.map(o => h("span", {class: "chip" + (o.completed ? " done" : ""), text: o.name})))) : null);
  }
  function drawEconomy() {
    const e = E && E[view.team];
    if (!e) {
      put(ecoCard, h("h2", {text: "Or, farm et objets"}), h("p", {class: "empty", text: "Pas de chiffres d'or, de farm ou d'objets dans ce débrief."
        + (canRedo ? " Relance l'analyse, dans l'onglet « Fiabilité », pour les obtenir." : "")}));
      return;
    }
    const hero = cname(e.hero), rival = e.rival ? cname(e.rival) : null;
    const mine = teamColor(view.team), theirs = teamColor(other(view.team));
    const src = SRC.client ? "Chiffres lus dans l'historique du client : or, expérience et sbires relevés chaque minute, achats et éliminations à la seconde."
      : SRC.live ? "Chiffres relevés pendant le replay, toutes les 5 secondes : niveaux, sbires" + (SRC.live_items ? ", objets" : "")
        + ". Le jeu n'y donne pas l'or des joueurs : " + (SRC.live_items ? "la valeur des objets achetés le remplace." : "il n'apparaît qu'en fin de partie.")
      : SRC.rofl ? "Pour cette capture, seuls les chiffres de fin de partie sont connus (lus dans le fichier du replay) : rien minute par minute."
      : "Aucun chiffre d'or, de farm ou d'objets n'a pu être lu pour cette capture.";
    const notes = (e.notes || []).map(n => h("li", {}, h("span", {text: n.texte}),
      n.t !== null && n.t !== undefined ? h("button", {class: "quiet", text: "Voir à " + fmt(n.t), onclick: () => jump(Math.max(0, n.t - 3))}) : h("span")));

    // Courbes : avance de l'équipe, puis duel des deux junglers. Une mesure à la fois, un seul axe.
    const leadKeys = ["gold", "items", "kills"].filter(k => e.lead && e.lead[k]);
    const duelKeys = ["gold", "items", "cs", "xp"].filter(k => e.duel && e.duel[k]);
    if (!leadKeys.includes(ecoPick.lead)) ecoPick.lead = leadKeys[0] || null;
    if (!duelKeys.includes(ecoPick.duel)) ecoPick.duel = duelKeys[0] || null;
    const picker = (keys, src, which, aria) => keys.length < 2 ? null : h("div", {class: "segmented", role: "group", "aria-label": aria},
      ...keys.map(k => h("button", {text: src[k].label, "aria-pressed": String(k === ecoPick[which]), onclick: () => { ecoPick[which] = k; drawEconomy(); }})));
    const marks = moments.map(m => ({t: m.t0, glyph: GLYPH[mview(m).verdict], m}));
    const momentRow = t => {
      const m = moments.find(q => t >= q.t0 - 15 && t <= q.t_end + 15);
      return m ? [h("div", {class: "t-note", text: GLYPH[mview(m).verdict] + " Moment clé de " + fmt(m.t0) + " : " + mview(m).title})] : [];
    };
    const L = ecoPick.lead ? e.lead[ecoPick.lead] : null, D = ecoPick.duel ? e.duel[ecoPick.duel] : null;
    const leadTwin = h("div"), duelTwin = h("div");
    ecoCharts = () => {
      if (L) lineChart(leadBox, {t1: length, signed: true, integer: !L.unit, unit: L.unit, step: L.step, marks,
        aria: L.label + " : avance de ton équipe sur l'équipe adverse au fil de la partie",
        series: [{name: "avance de ton équipe", t: L.t, v: L.v, color: cssVar("--text"), step: L.step}],
        fills: {pos: mine, neg: theirs}, extra: momentRow, onPick: t => goTo(t)});
      if (D) lineChart(duelBox, {t1: length, integer: !D.unit, unit: D.unit, marks,
        aria: D.label + " : " + hero + " face à " + rival,
        series: [{name: "toi · " + hero, end: "toi", t: D.t, v: D.hero, color: mine}, {name: rival, t: D.t, v: D.rival, color: theirs}],
        extra: (t, vals) => (vals.length === 2 ? [h("div", {class: "t-note", text: "écart : " + signed(vals[0] - vals[1]) + (D.unit ? " " + D.unit : "")})] : []).concat(momentRow(t)),
        onPick: t => goTo(t)});
    };
    if (L) leadTwin.append(seriesTable(["Avance de ton équipe"], L.t, [L.v], L.unit));
    if (D) duelTwin.append(seriesTable(["Toi · " + hero, rival], D.t, [D.hero, D.rival], D.unit));
    const glyphKey = () => (moments.length ? h("span", {class: "key", text: "▲ ▼ ◆ moments clés (gagné, perdu, partagé)"}) : null);
    const only = (keys, S) => (keys.length === 1 && S ? " · " + S.label.charAt(0).toLowerCase() + S.label.slice(1) : "");
    const leadCard = L ? h("div", {class: "subcard"}, h("h3", {text: "Avance de ton équipe" + only(leadKeys, L)}), picker(leadKeys, e.lead, "lead", "Mesure de l'avance"),
      leadBox, h("div", {class: "legend"},
        h("span", {class: "key"}, h("span", {class: "swatch", style: {background: mine, opacity: 0.45}}), "au-dessus de zéro : ton équipe devant"),
        h("span", {class: "key"}, h("span", {class: "swatch", style: {background: theirs, opacity: 0.45}}), "en dessous : l'équipe adverse devant"), glyphKey()),
      leadTwin) : null;
    const duelCard = D && rival ? h("div", {class: "subcard"}, h("h3", {text: "Toi face au jungler adverse" + only(duelKeys, D)}), picker(duelKeys, e.duel, "duel", "Mesure comparée"),
      duelBox, h("div", {class: "legend"},
        h("span", {class: "key"}, h("span", {class: "linekey", style: {borderTopColor: mine}}), "toi · " + hero),
        h("span", {class: "key"}, h("span", {class: "linekey", style: {borderTopColor: theirs}}), rival), glyphKey()),
      duelTwin) : null;

    // Repères : toi et le jungler adverse à 5, 10, 14 min…
    const cps = e.checkpoints || [];
    const has = k => cps.some(c => (c.hero && c.hero[k] !== null && c.hero[k] !== undefined));
    const pair = (c, k) => {
      const a = c.hero ? c.hero[k] : null, b = c.rival ? c.rival[k] : null;
      if (a === null || a === undefined) return "–";
      return po(a) + (b === null || b === undefined ? "" : " · " + po(b));
    };
    const cols = [["gold", "Or gagné"], ["cs", "Sbires"], ["level", "Niveau"], ["items_value", "Valeur des objets"]].filter(([k]) => has(k));
    const teamGold = cps.some(c => c.team_gold !== null && c.team_gold !== undefined);
    const cpTable = cps.length && cols.length ? h("div", {}, h("h3", {text: "Aux moments repères"}),
      table(["Temps de jeu"].concat(cols.map(([, label]) => label + (rival ? " (toi · " + rival + ")" : "")), teamGold ? ["Écart d'or de l'équipe"] : []),
        cps.map(c => [c.end ? "Fin (" + fmt(c.t) + ")" : c.label].concat(cols.map(([k]) => pair(c, k)),
          teamGold ? [c.team_gold === null || c.team_gold === undefined ? "–" : signed(c.team_gold) + " po"] : [])), "")) : null;

    const tallyText = t => list(Object.entries(t || {}).map(([k, n]) => {
      const w = TALLY[k];
      return n + " " + (w ? w[n > 1 ? 1 : 0] : k);
    })) || "aucun";
    put(ecoCard, h("h2", {text: "Or, farm et objets"}),
      h("p", {class: "small muted", text: src}),
      clientPrompt(),
      leadCard || duelCard ? h("div", {class: "cols", style: {margin: "14px 0 24px"}}, leadCard, duelCard) : null,
      notes.length ? h("h3", {text: "Ce que disent les chiffres"}) : null,
      notes.length ? h("ul", {class: "findings"}, ...notes) : null,
      cpTable,
      h("h3", {text: "Objets"}),
      h("div", {class: "cols"}, buildBox("hero", e, "Toi"), e.items.rival ? buildBox("rival", e, "En face") : null),
      (e.items.hero && e.items.hero.approx) ? h("p", {class: "small muted", style: {marginTop: "8px"}, text: "Heures d'achat à 5 secondes près (inventaires relevés pendant le replay). En gras : objet terminé."})
        : (e.items.hero && e.items.hero.trips) ? h("p", {class: "small muted", style: {marginTop: "8px"}, text: "En gras : objet terminé."}) : null,
      SB ? h("p", {class: "small", style: {marginTop: "12px"}}, h("button", {class: "quiet more", text: "Voir les chiffres de fin de partie", onclick: () => showTab("bilan")})) : null,
      e.tally ? h("p", {class: "small", style: {marginTop: "10px"}},
        h("strong", {text: "Objectifs et bâtiments — "}), "ton équipe : " + tallyText(e.tally.for) + " ; en face : " + tallyText(e.tally.against) + ".") : null);
    if (view.tab === "or") ecoCharts();
  }

  // ---- tuiles
  function tile(label, value, sub) {
    return h("div", {class: "tile"}, h("div", {class: "label", text: label}), h("div", {class: "value", text: value}),
      sub ? h("div", {class: "sub", text: sub}) : null);
  }
  function drawTiles() {
    const me = J(view.team), them = J(other(view.team));
    const early = l => l.gank && l.early;
    const out = [];
    const fc = me.first_clear, efc = them && them.first_clear;
    out.push(tile("Fin du premier clear", fc ? fmt(fc.t_end) : "–",
      (fc ? plural(fc.count, "camp", "camps") : "pas de clear repéré") + (efc ? " · en face " + fmt(efc.t_end) + " (" + efc.count + ")" : "")));
    const g = me.lanes.filter(early), eg = them ? them.lanes.filter(early) : [];
    out.push(tile("Passages en lane au contact, avant 14:00", String(g.length),
      plural(g.filter(l => l.kills.length).length, "suivi", "suivis") + (A.exact_deaths ? " d'une élimination" : " d'une mort adverse probable")
        + (them ? " · en face " + eg.length : "")));
    const d = me.deaths.filter(d => d.t < 840), ed = them ? them.deaths.filter(d => d.t < 840) : [];
    out.push(tile((A.exact_deaths ? "Morts" : "Morts probables") + " avant 14:00", String(d.length), them ? "en face " + ed.length : ""));
    const c = me.visits.filter(v => v.clear && v.t_in < 840), ec = them ? them.visits.filter(v => v.clear && v.t_in < 840) : [];
    out.push(tile("Camps faits avant 14:00 (estimation)", String(c.length),
      "dont " + c.filter(v => v.enemy).length + " chez l'adversaire" + (them ? " · en face " + ec.length : "")));
    const sshare = me.zones_early.side_share, es = them && them.zones_early.side_share;
    out.push(tile("Temps côté top / côté bot, avant 14:00", pct(sshare.top) + " / " + pct(sshare.bot),
      es ? "en face " + pct(es.top) + " / " + pct(es.bot) : ""));
    put(tiles, ...out);
  }

  // ---- constats
  function drawFindings() {
    const me = J(view.team);
    put(findings, ...(me.findings.length ? me.findings.map(f => h("li", {},
      h("span", {text: f.texte}),
      f.t !== null && f.t !== undefined ? h("button", {class: "quiet", text: "Voir à " + fmt(f.t), onclick: () => jump(Math.max(0, f.t - 3))}) : h("span")))
      : [h("li", {}, h("span", {class: "empty", text: "Rien de notable repéré."}))]));
  }

  // ---- zones
  function drawZones() {
    const key = period().zones;
    const teams = [view.team, other(view.team)].filter(t => J(t));
    const rows = [["own_top", "Sa propre jungle, côté top"], ["own_bot", "Sa propre jungle, côté bot"],
      ["enemy", "Jungle adverse"], ["river", "Rivière"], ["lanes", "Lanes"], ["base", "Base"]];
    const max = Math.max(0.05, ...teams.flatMap(t => rows.map(r => (J(t)[key] || J(t).zones_all).share[r[0]])));
    put(zonesLegend, ...teams.map(team => h("span", {class: "key"},
      h("span", {class: "swatch", style: {background: teamColor(team)}}), who(team) + " · " + cname(J(team).champion))),
      h("span", {class: "key", text: "part du temps où le champion était repéré, " + period().label.toLowerCase()}));
    put(zonesBox, ...rows.map(([k, label]) => h("div", {class: "zone-row"},
      h("div", {class: "name", text: label}),
      h("div", {class: "zone-bars"}, ...teams.map(team => {
        const z = J(team)[key] || J(team).zones_all, v = z.share[k];
        const bar = h("div", {class: "zone-bar", tabindex: 0, role: "img",
          "aria-label": cname(J(team).champion) + " : " + pct(v) + " du temps, " + label.toLowerCase()},
          h("div", {class: "fill", style: {width: "calc((100% - 52px) * " + (v / max).toFixed(4) + ")", background: teamColor(team)}}),
          h("span", {class: "num", text: pct(v)}));
        const tip = e => {
          const r = bar.getBoundingClientRect();
          showTip(e.clientX || r.left + 40, e.clientY || r.bottom, [
            tipRow(teamColor(team), h("strong", {text: pct(v)}), " · " + cname(J(team).champion) + " · " + Math.round(z.seconds[k]) + " s")]);
        };
        bar.addEventListener("pointermove", tip); bar.addEventListener("focus", tip);
        bar.addEventListener("pointerleave", hideTip); bar.addEventListener("blur", hideTip);
        return bar;
      })))));
  }

  // ---- tableaux
  const inPeriod = t => t <= tEnd();
  function drawTables() {
    const me = J(view.team), them = J(other(view.team));
    const fc = me.first_clear, efc = them && them.first_clear;
    const n = Math.max(fc ? fc.camps.length : 0, efc ? efc.camps.length : 0);
    const cell = c => c ? [c.nom + (c.own ? "" : " (camp adverse)") + " · ", jumpBtn(c.t_in), " → " + fmt(c.t_out)] : "–";
    put(clearCard, h("h2", {text: "Premier clear, camp par camp"}),
      table(["", who(view.team) + " · " + cname(me.champion), them ? "En face · " + cname(them.champion) : "En face"],
        Array.from({length: n}, (_, i) => [String(i + 1), cell(fc && fc.camps[i]), cell(efc && efc.camps[i])]),
        "Aucun enchaînement de camps repéré au début de la partie."),
      h("p", {class: "small muted", style: {marginTop: "10px"},
        text: "Un camp est compté quand le champion s'arrête au moins 5 secondes dessus : c'est une estimation, la minimap ne montre pas les monstres tués."}));

    const whereOther = (team, t) => activityAt(team, t);
    const outcome = (l, subject) => {
      const bits = [];
      if (l.kills.length) bits.push((A.exact_deaths ? "élimination de " : "mort probable de ") + list(l.kills.map(cname)));
      if (l.died) bits.push(subject === "me" ? (A.exact_deaths ? "tu meurs" : "tu meurs probablement") : (A.exact_deaths ? "il meurt" : "il meurt probablement"));
      return bits.join(" ; ") || "rien de visible";
    };
    const laneRows = (T, subject, otherTeam) => T.lanes.filter(l => inPeriod(l.t_in)).map(l => [
      jumpBtn(l.t_in), LANE_NAMES[l.lane], Math.round(l.dur) + " s",
      l.enemies.length ? list(l.enemies.map(cname)) : "aucun à portée",
      l.allies.length ? list(l.allies.map(cname)) : "–", outcome(l, subject),
      whereOther(otherTeam, (l.t_in + l.t_out) / 2)]);
    const fold = (title, n, open, ...body) => h("details", {class: "fold", open: open && n > 0},
      h("summary", {}, h("h2", {text: title}), h("span", {class: "count", text: String(n)})), ...body);
    const count = (T, list) => (T ? T[list].filter(q => inPeriod(q.t === undefined ? q.t_in : q.t)).length : 0);
    put(lanesCard, fold("Tes passages en lane", count(me, "lanes"), true,
      table(["Arrivée", "Lane", "Durée", "Adversaires à portée", "Alliés présents", "Suite", "Le jungler adverse à ce moment-là"],
        laneRows(me, "me", other(view.team)), "Aucun passage en lane repéré sur cette période.")));
    put(theirLanesCard, fold("Les passages en lane du jungler adverse", count(them, "lanes"), false,
      them ? table(["Arrivée", "Lane", "Durée", "Tes alliés à portée", "Ses alliés présents", "Suite", "Toi à ce moment-là"],
        laneRows(them, "them", view.team), "Aucun passage en lane repéré sur cette période.")
        : h("p", {class: "empty", text: "Jungler adverse non identifié."})));
    put(deathsCard, fold(A.exact_deaths ? "Tes morts" : "Tes morts probables", count(me, "deaths"), false,
      table(["Heure", "Où", "Adversaires à proximité dans les 5 s d'avant", "Alliés à proximité", "Le jungler adverse"],
        me.deaths.filter(d => inPeriod(d.t)).map(d => [
          [jumpBtn(d.t), d.approx ? " (environ)" : ""], d.zone ? zoneLabel(A.zone_ids.indexOf(d.zone), view.team) : "position inconnue",
          (d.enemies || []).length ? list(d.enemies.map(cname)) : "aucun repéré",
          (d.allies || []).length ? list(d.allies.map(cname)) : "aucun repéré",
          them ? whereOther(other(view.team), Math.max(0, d.t - 3)) : "–"]),
        "Aucune mort repérée sur cette période."),
      A.exact_deaths ? null : h("p", {class: "small muted", style: {marginTop: "10px"},
        text: "Une mort est déduite quand ton icône disparaît puis réapparaît à la fontaine. Un retour à la base alors que ton icône était cachée sous une autre peut être pris pour une mort."})));
    const kindOf = v => v.empty ? "passage, camp déjà fait" : v.clear ? "camp fait (estimation)" : "passage";
    const campRows = T => T.visits.filter(v => inPeriod(v.t_in)).map(v => [jumpBtn(v.t_in), v.nom + (v.enemy ? " (adverse)" : ""),
      Math.round(v.dur) + " s", kindOf(v)]);
    put(campsCard, h("h2", {text: "Tous les arrêts sur les camps"}),
      h("details", {}, h("summary", {text: who(view.team) + " · " + cname(me.champion) + " (" + campRows(me).length + ")"}),
        table(["Arrivée", "Camp", "Durée", "Lecture"], campRows(me), "Aucun arrêt repéré.")),
      them ? h("details", {}, h("summary", {text: "En face · " + cname(them.champion) + " (" + campRows(them).length + ")"}),
        table(["Arrivée", "Camp", "Durée", "Lecture"], campRows(them), "Aucun arrêt repéré.")) : null);
  }
  function drawTrust() {
    const q = A.calibration && A.calibration.quality;
    put(trustCard, h("h2", {text: "Fiabilité de la lecture"}),
      h("p", {class: "small muted", text: "Les positions sont lues sur la minimap du replay, une par seconde. Part du temps où chaque icône a été vue directement (le reste : champion mort, ou icône cachée sous une autre)."
        + (q ? " Qualité de reconnaissance des icônes : " + Math.round(q * 100) + " sur 100." : "")
        + " Morts : " + (A.exact_deaths ? "annoncées par le jeu." : "déduites des disparitions.")}),
      h("p", {class: "small muted", text: "Données utilisées pour ce débrief : minimap du replay"
        + (SRC.rofl ? " ; chiffres de fin de partie du fichier du replay" : "")
        + (SRC.live ? " ; relevés du jeu pendant le replay (toutes les 5 s)" : "")
        + (SRC.client ? " ; chronologie lue dans le client League of Legends" : "") + "."
        + (A.app_version ? " Analyse faite avec la version " + A.app_version + "." : "")}),
      table(["Champion", READONLY ? null : "Joueur", "Équipe", "Vu directement"].filter(Boolean),
        players.map(p => [cname(p.champion), ...(READONLY ? [] : [p.name || "–"]), p.team === "blue" ? "bleue" : "rouge", pct((A.seen || {})[p.champion] || 0)]), ""),
      h("h3", {text: "Images filmées"}), imagesBlock(),
      h("h3", {text: READONLY ? "Modifier ce débrief" : "Analyse et diagnostic"}), actions(),
      READONLY ? null : h("p", {class: "small muted", style: {marginTop: "10px"},
        text: "Le fichier de diagnostic contient le journal, les résultats, quelques images de la minimap, une capture de ton écran au début de l'enregistrement et, si tu as activé cette option, la chronologie lue dans le client (sans identifiant de compte ni mot de passe). Les pseudos des dix joueurs y sont remplacés par « Joueur 1 », « Joueur 2 »…, et le numéro de la partie est retiré. Les pseudos peuvent rester lisibles sur la capture d'écran, si le jeu les affichait. Il ne quitte ton Mac que si tu l'envoies toi-même."}));
  }
  function drawMapLegend() {
    const me = J(view.team), them = J(other(view.team));
    put(mapLegend, 
      h("span", {class: "key"}, h("span", {class: "linekey", style: {borderTopColor: teamColor(view.team), borderTopWidth: "3px"}}), "ton trajet (" + cname(me.champion) + ")"),
      them ? h("span", {class: "key"}, h("span", {class: "linekey", style: {borderTopColor: teamColor(other(view.team))}}), "trajet du jungler adverse (" + cname(them.champion) + ")") : null,
      h("span", {class: "key"}, h("span", {class: "linekey dashed", style: {borderTopColor: cssVar("--text-2")}}), "position déduite, icône cachée"),
      h("span", {class: "key", text: "① ② ③ ordre de ton premier clear (affiché pendant le début de partie)"}),
      moments.length ? h("span", {class: "key", text: "pendant un moment clé : × mort, ◆ objectif, ■ tourelle (couleur de l'équipe du champion mort, ou de l'équipe qui prend)"}) : null);
  }

  function renderAll() {
    for (const b of periodSeg.children) b.setAttribute("aria-pressed", String(b.dataset.id === view.period));
    scrub.max = String(Math.floor(length));
    updateMeNote();
    drawHead(); drawConclusion(); drawDuels(); drawBoard(); drawPlayers();
    drawStory(); drawMoments(); drawEconomy();
    drawTiles(); drawFindings(); drawZones(); drawTables(); drawTrust(); drawMapLegend();
    setTime(view.time);
    showTab(view.tab, true);
  }
  if (!J(view.team)) view.team = other(view.team);
  if (!J(view.team)) {
    put($app, h("div", {class: "stack"}, back, h("p", {text: "Aucun jungler n'a pu être identifié dans cette partie."}), actions()));
    return;
  }
  renderAll();
  const fc0 = J(view.team).first_clear;
  setTime(fc0 ? Math.min(length, fc0.t_end) : Math.min(length, 200));
  // Lien direct vers un moment clé, depuis le résumé : #/d/<id>/moments/<numéro>
  const aimed = (wantedHash.match(/^#\/d\/[^/]+\/moments\/(\d+)$/) || [])[1];
  if (aimed !== undefined) openMoment(moments.find(m => String(m.id) === aimed), "open");
}

api("/api/version").then(v => {
  document.getElementById("version").textContent = "version " + v.version;
  document.getElementById("demo-flag").hidden = !v.demo;
}).catch(() => {});
// style.js et site.js sont chargés après ce fichier : la première page attend qu'ils soient là.
document.addEventListener("DOMContentLoaded", route);
