"use strict";

// Script classique : ses fonctions sont partagées avec carte.js, resume.js, story.js et style.js, puis avec la page d'accueil : site.js sur
// le site, accueil.js (dans le plugin) sur un ordinateur où les deux moitiés sont là.
// JD porte ce que les autres fichiers ajoutent à la page d'une partie : JD.carte, JD.resume et JD.story.
const JD = {};
const SITE = document.body.dataset.site === "1";
const ON_MAC = "ça se fait sur ton Mac, dans l'appli, qui renvoie ensuite la partie ici.";
const LOOK_EVERY = 2000;           // ms entre deux regards sur une analyse en cours, sur le site
const NO_ANSWER = SITE ? "Le site ne répond pas. Réessaie dans un instant."
  : "Vérifie que l'appli tourne toujours dans le Terminal.";
const $app = document.getElementById("app");
const $tip = document.getElementById("tooltip");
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
// « de LeeSin », « d'Evelynn ».
const of = name => (/^[aeiouyhàâéèêîôû]/i.test(name) ? "d'" : "de ") + name;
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
// « Qui étais-tu ? » : les joueurs des deux équipes, à cliquer. `me` : celui déjà choisi.
const ROLE_ORDER = {TOP: 0, JUNGLE: 1, MIDDLE: 2, BOTTOM: 3, UTILITY: 4};
const ROLE_NAME = {TOP: "Top", JUNGLE: "Jungle", MIDDLE: "Mid", BOTTOM: "ADC", UTILITY: "Support"};
const roleOf = p => p.role || p.position || "";
function whoTeams(id, players, me, pick) {
  const team = side => h("div", {}, h("h3", {}, h("span", {class: "dot", style: {background: `var(--team-${side})`}}), side === "blue" ? "Équipe bleue" : "Équipe rouge"),
    h("div", {class: "who-list"}, ...players.filter(p => p.team === side).sort((p, q) => (ROLE_ORDER[roleOf(p)] ?? 9) - (ROLE_ORDER[roleOf(q)] ?? 9)).map(p => {
      const mine = p.champion === me, name = p.champion_name || p.champion, f = face(id, p.champion, name, "small");
      f.style.setProperty("--team", `var(--team-${side})`);
      return h("button", {class: "who-pick", "aria-pressed": String(mine), onclick: () => pick(p)}, f,
        h("span", {}, h("strong", {text: name}), h("small", {text: [ROLE_NAME[roleOf(p)], p.name].filter(Boolean).join(" · ")})),
        mine ? h("span", {class: "tag", text: "toi"}) : null);
    })));
  return h("div", {class: "cols"}, team("blue"), team("red"));
}
// La question seule, sur le site : l'analyse est refaite dès la réponse. `done` : quoi afficher ensuite. Tant que `busy` est vrai, une
// réponse est en route : la page ne doit pas se refaire, elle reposerait la question.
function whoAsk(id, players, words, done, later) {
  const say = h("p", {class: "small muted", role: "status"});
  const card = h("section", {class: "card who-card who-ask", "aria-label": "Qui étais-tu ?"},
    h("h1", {tabindex: "-1", text: "Qui étais-tu ?"}), h("p", {class: "muted", text: words}),
    whoTeams(id, players, null, async p => {
      const buttons = card.querySelectorAll("button"), clicked = document.activeElement;
      card.busy = true;
      buttons.forEach(b => { b.disabled = true; });
      say.textContent = "C'est noté : " + (p.champion_name || p.champion) + ".";
      let r;
      try { r = await api("/api/session/" + id + "/me", {champion: p.champion}); } catch (e) { r = {}; }
      if (!card.isConnected) return;
      if (r.ok) { done(); return; }
      card.busy = false;
      say.textContent = r.error || "Ton choix n'a pas pu être gardé. " + NO_ANSWER;
      buttons.forEach(b => { b.disabled = false; });
      if (card.contains(clicked)) clicked.focus({preventScroll: true});
    }), say, later);
  return card;
}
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
// L'adresse d'une partie : #/d/<id> (Résumé), #/d/<id>/story[/n], #/d/<id>/avance[/onglet[/scène]]. Les anciennes adresses
// (#/bref/<id>, #/d/<id>/<onglet>[/n]) mènent à la bonne vue : `to` est alors l'adresse à mettre à la place.
const GAME_TABS = [["conclusion", "Conclusion"], ["bilan", "Bilan de fin"], ["duels", "Duels"], ["moments", "Moments clés"], ["or", "Or et objets"],
  ["lane", "Ta lane"], ["jungle", "Ta jungle"], ["fiabilite", "Fiabilité"]];
function gameRoute(hash) {
  const m = String(hash).match(/^#\/(d|bref)\/([A-Za-z0-9_-]+)(?:\/([^?]*))?(?:\?.*)?$/);
  if (!m) return null;
  const id = m[2], [first, second, third] = (m[1] === "d" && m[3] || "").split("/"), base = "#/d/" + id;
  const isTab = t => GAME_TABS.some(q => q[0] === t), scene = t => (/^[a-z]+\d*$/.test(t || "") ? t : null);
  if (first === "avance") return {id, view: "avance", tab: isTab(second) ? second : null, scene: isTab(second) ? scene(third) : null};
  if (first === "story") return {id, view: "story", slide: Number(/^\d{1,3}$/.test(second || "") ? second : 0)};
  if (isTab(first)) {
    const at = /^\d+$/.test(second || "") ? "m" + second : null;
    return {id, view: "avance", tab: first, scene: at, to: base + "/avance/" + first + (at ? "/" + at : "")};
  }
  return Object.assign({id, view: "resume"}, m[1] === "bref" || first ? {to: base} : null);
}
let stopView = () => {};
let gameShow = null;               // la partie affichée : change de vue sans la recharger, si c'est bien elle
let gameSwitch = null;             // passer du premier jet à la partie complète sans remonter en haut (accueil.js s'en sert)
function route() {
  const game = gameRoute(location.hash);
  const rule = location.hash.match(/^#\/regles(?:\/([a-z]+))?/);
  const style = /^#\/style(?:$|[/?])/.test(location.hash);
  document.querySelectorAll(".top-link").forEach(a => {
    const here = (style && a.hash === "#/style") || (rule && a.hash === "#/regles") || (!game && !rule && !style && a.hash === "#/");
    if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  hideTip();
  if (game && game.to) window.history.replaceState(null, "", game.to);
  if (game && gameShow && gameShow(game)) return;
  leave();
  if (game) renderDebrief(game.id);
  else if (rule) renderRules(rule[1]);
  else if (style) renderView("renderStyle");
  else renderView(SITE ? "renderSiteHome" : "renderHome");
}
function leave() {
  stopView();
  stopView = () => {};
  gameShow = gameSwitch = null;
}
// Refait la page affichée depuis le début, même si l'adresse n'a pas changé.
function reload() { leave(); route(); }
// L'appli, sur l'ordinateur, sait si une partie est en cours (accueil.js) : la page ne change alors pas toute seule.
const playingNow = () => typeof Chain !== "undefined" && !!(Chain.last && Chain.last.in_game);
// Une page écrite dans un autre fichier (style.js, site.js, accueil.js).
function renderView(name) {
  if (typeof window[name] === "function") window[name]();
  else put($app, h("p", {text: "Cette page n'a pas pu être chargée. Recharge-la ; si ça continue, réinstalle " + (SITE ? "le site." : "l'appli.")}));
}
window.addEventListener("hashchange", () => route());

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
      h("p", {class: "muted", text: "Ce qu'elle regarde, les seuils qu'elle applique et ce qu'elle ne sait pas. Les nombres affichés ici sont ceux que le calcul utilise."}),
      SITE ? h("p", {}, h("a", {href: "/appli/", text: "Installer l'appli et la relier à ton compte"})) : null), all),
    h("div", {class: "rules-layout"},
      h("nav", {class: "rules-nav", "aria-label": "Sommaire des règles"}, ...data.sections.map(q => h("a", {href: "#/regles/" + q.id, text: q.title,
        onclick: e => { e.preventDefault(); window.history.replaceState(null, "", "#/regles/" + q.id); go(q.id); }}))),
      h("div", {class: "stack"}, ...sections))));
  if (wanted && boxes[wanted]) go(wanted); else window.scrollTo(0, 0);
}

// ================================================================= débrief
// `keep` : la page est refaite sur place (nouvelle analyse), à cette hauteur (`y`) et avec le clavier au même endroit (`focus`).
// `used` : où remettre le clavier quand ce qui l'avait n'existe plus ; il se garde pendant l'attente d'une analyse.
const readAnyway = new Set();      // parties lues sans dire qui tu étais, jusqu'au prochain chargement du site
async function renderDebrief(id, keep) {
  let alive = true;
  const cleanups = [];
  stopView = () => { alive = false; cleanups.forEach(f => f()); };
  gameShow = gameSwitch = null;
  if (keep === undefined) put($app, h("p", {class: "muted", text: "Chargement du débrief…"}));
  // Le débrief et ce qu'il faut en retenir arrivent ensemble. Un premier jet (« r-… », dans l'appli) n'a que le second.
  const draft = /^r-/.test(id), ask = path => api(path).catch(() => null);
  let data, told;
  for (;;) {
    [data, told] = await Promise.all([draft ? null : ask("/api/session/" + id), ask("/api/brief/" + encodeURIComponent(id))]);
    if (!alive) return;
    if ((draft ? told : data) || keep === undefined) break;
    await new Promise(done => setTimeout(done, LOOK_EVERY));        // un trou de réseau : ce qui est affiché reste, on redemande
    if (!alive) return;
  }
  if (!told || !told.brief) told = null;
  const back = h("a", {class: "back", href: "#/"}, "←", h("span", {text: " Retour"}));      // au téléphone, la flèche seule se voit
  const again = (y = window.scrollY, to = id) => {
    const el = document.activeElement, held = el && el !== document.body && $app.contains(el);
    // Un bouton qui vient de servir est désactivé, et a donc déjà perdu le clavier : on revient alors à ce qui l'a ouvert.
    const same = !held ? () => null : el.id ? () => document.getElementById(el.id)
      : () => [...$app.querySelectorAll(el.tagName)].find(x => x.textContent === el.textContent && x.className === el.className);
    const focus = () => same() || (used && used());
    stopView();
    renderDebrief(to, {y, focus, used});
  };
  // Où remettre le clavier : le premier de ces éléments qui est là, et visible.
  const find = (...wanted) => () => wanted.map(q => $app.querySelector(q)).find(el => el && !el.closest("[hidden]"));
  const TAB = find("[role=tab][aria-selected=true]", ".job-card h1", ".views [aria-current]", ".rs-title");
  let used = (keep && keep.used) || null, asking = null;
  const settle = () => {
    if (keep === undefined) return;
    window.scrollTo(0, keep.y);
    const el = keep.focus();
    if (el) el.focus({preventScroll: true});
  };
  gameSwitch = to => {
    window.history.replaceState(null, "", "#/d/" + to);
    again(window.scrollY, to);
  };
  if (draft && told && told.brief.full && told.brief.full !== id && !playingNow()) { gameSwitch(told.brief.full); return; }

  // L'en-tête d'une partie, le même partout. `figs` : [libellé, contenu, ton, libellé court pour le téléphone] ; la couleur est toujours doublée d'un signe.
  const gameHead = ({champ, name, role, win, line, figs, views}) => {
    const pill = (cls, text, sym) => h("span", {class: "pill " + cls}, sym ? h("span", {"aria-hidden": "true", text: sym + " "}) : null, text);
    const amount = v => typeof v === "string" && v.endsWith(" po") ? [v.slice(0, -3), h("span", {class: "unit", text: "\u00a0po"})] : [v];
    return h("header", {class: "masthead" + (win === true ? " won" : win === false ? " lost" : "")}, champ || null,
      h("div", {class: "who"}, h("h1", {}, h("span", {text: name || "Ta partie"}),
        win === true ? pill("ok", "Victoire", "✓") : win === false ? pill("bad", "Défaite", "×") : null, role ? pill("quiet", role) : null),
        line ? h("p", {class: "small muted", text: line}) : null),
      figs && figs.length ? h("dl", {class: "figs"}, ...figs.map(([label, value, tone, short]) => h("div", {class: "fig" + (tone ? " " + tone : "")},
        h("dt", {}, h("span", {class: short ? "long" : null, text: label}), short ? h("span", {class: "short", "aria-hidden": "true", text: short}) : null), h("dd", {}, tone && tone !== "even" ? h("span", {"aria-hidden": "true", text: tone === "good" ? "▲ " : "▼ "}) : null, ...amount(value))))) : null,
      views || null);
  };
  // Pas encore de débrief, mais déjà des chiffres : l'en-tête et le résumé, qui se complète tout seul.
  function early(...above) {
    const B = told.brief, R = JD.resume({id, told, scenes: []}, keep !== undefined);
    cleanups.push(R.stop);
    document.title = "Jungle Diff";
    put($app, h("div", {class: "debrief"}, h("div", {class: "debrief-top"}, back),
      gameHead({champ: B.champion ? face(id, B.champion, B.champion_name, "big") : null, name: B.champion_name || B.champion,
        win: B.result === "victoire" ? true : B.result === "defaite" ? false : null, line: B.sub}), ...above, R.root));
    return R;
  }
  if (draft) {
    if (!told) {
      put($app, h("div", {class: "stack"}, back, h("p", {text: "Cette partie n'est plus là : son premier jet a peut-être été effacé."})));
      return;
    }
    early().wait({done: () => again(), moved: gameSwitch});
    settle();
    return;
  }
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
      else reload();
    };
    setTimeout(wait, 500);
  }});
  const READONLY = !!data.readonly;            // sur le site : pas d'images, ni de fichier de diagnostic
  // Sur le site, l'analyse se fait à part. « alone » : partie envoyée par une ancienne appli, sans de quoi refaire l'analyse.
  const JOB = data.site || null;
  const coming = !!JOB && (JOB.state === "waiting" || JOB.state === "running");
  const canChoose = !READONLY || !!(JOB && JOB.state !== "alone");
  const TOO_OLD = "Cette partie vient d'une ancienne version de l'appli. Pour changer de joueur ou refaire l'analyse, renvoie-la depuis l'appli à jour.";
  const jobSay = h("p", {class: "small wrong", role: "alert", hidden: true});
  const askButton = (label, cls) => h("button", {text: label, class: cls || null, onclick: async e => {
    e.target.disabled = true;
    used = TAB;
    let r;
    try { r = await api("/api/session/" + id + "/analyse", {}); } catch (err) { r = {}; }
    if (!alive) return;
    if (r.ok) { again(); return; }
    jobSay.textContent = r.error || NO_ANSWER;
    jobSay.hidden = false;
    e.target.disabled = false;
  }});
  const lateNote = h("span", {hidden: !(JOB && JOB.late), text: " C'est plus long que d'habitude. Tu peux fermer cette page : l'analyse se fait sans elle."});
  // Une analyse est en route : on regarde de temps en temps, et la page se refait quand elle est prête.
  function watch() {
    let timer = null;
    cleanups.push(() => clearTimeout(timer));
    const look = async () => {
      let st = null;
      if (!document.hidden) { try { st = await api("/api/session/" + id + "/state"); } catch (e) { st = null; } }
      if (!alive) return;
      if (asking && asking.busy) st = null;
      if (st && (st.state === "done" || st.state === "failed" || st.state === "alone" || st.ok === false)) { again(); return; }
      if (st) lateNote.hidden = !st.late;
      timer = setTimeout(look, LOOK_EVERY);
    };
    timer = setTimeout(look, LOOK_EVERY);
  }
  if (coming) watch();
  const images = data.images || {};
  const canRedo = !READONLY && (data.has_frames || !!(A && data.tracks));
  const onMac = what => h("p", {class: "small muted", text: what + " " + ON_MAC});
  const redoButton = cls => jobButton("Relancer l'analyse", "reprocess", "Impossible de relancer l'analyse.", cls);
  const actions = () => READONLY ? (canChoose ? h("div", {}, h("p", {class: "small muted", text: "Le site garde les mesures de cette partie : il peut refaire son analyse sans l'appli."}),
    h("div", {class: "row"}, coming ? h("span", {class: "tag br-live", text: "Analyse en cours"}) : askButton("Refaire l'analyse")), jobSay)
    : h("p", {class: "small muted", text: TOO_OLD})) : h("div", {class: "row"},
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
        if (r.ok) { reload(); return; }
        say.textContent = r.error || "Les images n'ont pas pu être effacées. " + NO_ANSWER;
        say.hidden = false;
        e.target.disabled = false;
      }}), images.busy ? h("span", {class: "small muted", text: "Une analyse est en cours : attends qu'elle soit finie."}) : null), say);
  }
  // Personne n'est désigné : on le demande, seul sur la page. Le débrief se lit quand même si tu préfères.
  if (JOB && canChoose && !JOB.chosen && !(A && A.me) && !readAnyway.has(id)) {
    const list = (A && A.players) || meta.players || [];
    if (list.length) {
      document.title = "Qui étais-tu ? · Jungle Diff";
      const next = () => { used = TAB; again(0); };      // une autre page : on la lit depuis le haut
      asking = whoAsk(id, list, "Partie du " + fmtDate(meta.created) + ". Choisis ton champion : le débrief se fait de ton point de vue.", next,
        A && data.tracks ? h("p", {}, h("button", {class: "quiet", text: "Lire le débrief sans choisir", onclick: () => { readAnyway.add(id); next(); }})) : null);
      put($app, h("div", {class: "stack"}, back, asking));
      settle();
      return;
    }
  }
  // Ton choix vient d'être fait, et le débrief d'avant n'avait pas de point de vue : on attend le nouveau.
  if (JOB && (!A || !data.tracks || (coming && JOB.chosen && !A.me && !readAnyway.has(id)))) {
    const su = meta.summary || {}, name = su.champion_name || su.champion;
    const res = su.win === true ? "Victoire" : su.win === false ? "Défaite" : null;
    const say = coming ? [h("h1", {tabindex: "-1"}, h("span", {class: "br-live"}), "Analyse en cours"),
        h("p", {}, "Ta partie est bien arrivée. Le débrief s'affiche ici tout seul dès qu'il est prêt.", lateNote)]
      : [h("h1", {text: "Pas encore de débrief"}), h("p", {text: JOB.text + " La partie, elle, est bien gardée. Le site réessaiera de lui-même après sa prochaine mise à jour."}),
        h("div", {class: "row"}, askButton("Réessayer", "primary")), jobSay];
    if (told && told.stage === "premier") {
      if (coming) told.brief.missing = null;                   // le bandeau le dit déjà
      early(h("div", {class: "banner job-banner", role: "status"}, coming ? [h("span", {class: "br-live"}), h("strong", {text: "Analyse en cours. "}), "Voici déjà les chiffres de fin : le reste s'affiche ici tout seul dès qu'il est prêt.", lateNote]
        : [h("p", {text: JOB.text + " Voici les chiffres de fin, en attendant."}), h("div", {class: "row"}, askButton("Réessayer")), jobSay]));
    } else {
      document.title = "Jungle Diff";
      put($app, h("div", {class: "stack"}, back, h("section", {class: "card lead job-card", role: "status"},
        h("div", {class: "row"}, su.champion ? face(id, su.champion, name) : null,
          h("p", {class: "small muted", text: [name, res, fmtDate(meta.created), "durée " + fmt(meta.length)].filter(Boolean).join(" · ")})), say)));
    }
    settle();
    return;
  }
  if (!A || !data.tracks) {
    const none = h("section", {class: "card"}, h("h2", {text: "Cette capture n'a pas de débrief"}),
      h("p", {text: meta.status === "error" ? "La capture ou l'analyse a échoué : " + (meta.error || "raison inconnue") + "."
        : data.has_frames ? "Les images ont été enregistrées mais pas encore analysées."
        : "Il ne reste rien à analyser."}),
      imagesBlock(), actions());
    if (!told || !(told.brief.pending || told.stage === "premier")) put($app, h("div", {class: "stack"}, back, none));
    else if (told.brief.pending) early().wait({done: () => again(), moved: gameSwitch});       // l'appli lit le replay
    else { early(); $app.querySelector(".debrief").append(none); }
    settle();
    return;
  }

  // ---- données de base
  document.title = "Jungle Diff";
  const players = A.players || [];
  const byChamp = Object.fromEntries(players.map(p => [p.champion, p]));
  const cname = c => (byChamp[c] && byChamp[c].champion_name) || c || "?";
  const tracks = data.tracks.champions;
  const length = A.length;
  const camps = Object.fromEntries(((A && A.camps) || data.camps || []).map(c => [c.id, c]));
  const teamColor = t => cssVar(t === "blue" ? "--team-blue" : "--team-red");
  const other = t => (t === "blue" ? "red" : "blue");
  const view = {
    team: (A.me && A.me.team) || "blue", period: length <= 540 ? "all" : "14", time: 0, speed: 8, tab: "conclusion", duel: null,
    sort: null, dir: -1, player: null, mode: "free", scene: null, filter: "all", picked: false,
  };
  const period = () => PERIODS.find(p => p.id === view.period);
  const tEnd = () => Math.min(length, period().end);
  const J = team => A.teams[team];
  // Ton rôle en lane, s'il a ses mesures : elles parlent de toi, et non du jungler de ton équipe.
  const laneOf = Object.values(A.lanes || {}).find(q => A.me && q.measures && ((q.measures.teams || {})[view.team] || {}).who === A.me.champion) || null;
  const laneM = laneOf && laneOf.measures.teams[view.team];
  const facingName = laneM ? (laneM.rival ? cname(laneM.rival) : "la personne d'en face") : "l'autre jungler";
  // La frise suit les junglers : « toi » seulement si tu jouais jungle.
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
  // ---- squelette de la page
  const su = meta.summary || {};
  const banners = h("div", {class: "stack"});
  if (meta.simulated) banners.append(h("div", {class: "banner", text: "Partie simulée, créée pour tester l'appli : ce n'est pas une vraie partie et les champions sont fictifs."}));
  if (coming) banners.append(h("div", {class: "banner job-banner", role: "status"}, h("span", {class: "br-live"}), h("strong", {text: "Analyse en cours. "}),
    JOB.chosen && !(A.me && A.me.champion === JOB.chosen) ? "Le débrief se refait du point de vue " + of(cname(JOB.chosen)) + "." : "Ce que tu lis est le débrief d'avant : le nouveau prendra sa place tout seul.", lateNote));
  else if (JOB && JOB.state === "failed") banners.append(h("div", {class: "banner job-banner"}, h("p", {text: JOB.text + " Ce que tu lis est le débrief d'avant."}),
    h("div", {class: "row"}, askButton("Réessayer")), jobSay));
  // Un champion peu vu ne change pas le résumé : c'est dit en petit, en bas. Le reste prévient avant tout.
  const minor = w => w.startsWith("Champions vus moins de"), small = (A.warnings || []).filter(minor);
  for (const w of (A.warnings || []).filter(w => !minor(w))) banners.append(h("div", {class: "banner", text: w}));
  banners.hidden = !banners.childNodes.length;

  // Qui es-tu ? Le replay donne les dix joueurs, pas lequel l'a enregistré : ce choix se fait ici.
  const roleKey = p => (A.lineup && A.lineup.roles && A.lineup.roles[p.champion]) || p.position || "";
  const choose = async p => {
    whoCard.querySelectorAll("button").forEach(b => { b.disabled = true; });
    put(whoState, "Le débrief est refait du point de vue " + of(cname(p.champion)) + "…");
    // Le serveur refait les moments clés du point de vue de ce joueur : on recharge le débrief.
    let r;
    try { r = await api("/api/session/" + id + "/me", {champion: p.champion}); } catch (e) { r = {ok: false}; }
    if (!alive) return;
    used = find(".who-line button", ".views [aria-current]");
    if (r.ok) { if (SITE) again(); else reload(); return; }
    put(whoState, r.error || "Le changement n'a pas pu être fait. " + NO_ANSWER);
    whoCard.querySelectorAll("button").forEach(b => { b.disabled = false; });
  };
  const whoState = h("p", {class: "small muted", role: "status"});
  const whoCard = h("section", {class: "card who-card", id: "qui", hidden: !!A.me, "aria-label": "Choisir ton joueur"},
    h("h2", {text: "Qui étais-tu dans cette partie ?"}),
    h("p", {class: "small muted", text: "Le replay contient les dix joueurs, mais il ne dit pas lequel est toi. Choisis-toi : le débrief est refait de ton point de vue" + (SITE ? "." : ", et ton pseudo est retenu pour les prochaines captures.")
      + (A.me ? "" : " En attendant, il suit le jungler de l'équipe bleue.")}),
    whoTeams(id, players.map(p => ({...p, champion_name: cname(p.champion), role: roleKey(p)})), A.me && A.me.champion,
      p => (A.me && A.me.champion === p.champion ? toggleWho(false) : choose(p))), whoState);
  // « Ce n'est pas toi ? », en petit, en bas du Résumé et dans Fiabilité : la liste des dix joueurs s'ouvre juste dessous.
  let whoBtn = null;
  function toggleWho(open, line, btn) {
    if (whoBtn) whoBtn.setAttribute("aria-expanded", "false");
    if (btn) { whoBtn = btn; line.append(whoCard); }
    whoCard.hidden = !open;
    if (whoBtn) whoBtn.setAttribute("aria-expanded", String(open));
    if (open) (whoCard.querySelector('[aria-pressed="true"]') || whoCard.querySelector("button")).focus();
    else if (whoBtn) whoBtn.focus();
  }
  function whoLine(full) {
    const p = A.me && byChamp[A.me.champion], j = J(view.team) && J(view.team).champion, line = h("div", {class: "who-line"});
    const btn = h("button", {class: "quiet", "aria-controls": "qui", "aria-expanded": "false", text: p ? "Ce n'est pas toi ?" : "Choisir ton champion",
      onclick: () => toggleWho(whoCard.hidden || whoCard.parentNode !== line, line, btn)});
    put(line, h("p", {class: "small muted"}, p && !full ? null : p ? "Partie lue du point de vue " + of(cname(p.champion))
      + (A.me.source === "choice" ? ", choisi par toi" : A.me.source === "name" ? ", reconnu à ton pseudo" : "") + ". " : "On ne sait pas encore qui tu étais. ",
      p && j && p.champion !== j ? "« " + (laneM ? "La" : "Ta") + " jungle » suit " + cname(j) + ", le jungler de ton équipe. " : null,
      canChoose ? btn : "Ça se change dans l'appli."));
    return line;
  }
  const periodSeg = h("div", {class: "segmented", role: "group", "aria-label": "Période affichée"},
    ...PERIODS.filter(p => p.id === "all" || p.end < length + 60).map(p => h("button", {
      text: p.label, "data-id": p.id, onclick: () => { view.period = p.id; renderAll(); drawCharts(); }})));
  const tiles = h("div", {class: "tiles"});
  // ---- la carte à côté des onglets : les scènes de la partie, ou la carte libre
  const scrub = h("input", {type: "range", min: "0", step: "1", value: "0", "aria-label": "Instant affiché sur la carte"});
  const clock = h("span", {class: "clock", text: "0:00"});
  const playBtn = h("button", {text: "Lecture", onclick: () => {
    if (carte.playing) { carte.stop(); return; }
    const from = view.time >= length - 0.5 ? 0 : view.time;
    carte.play(from, length, () => view.speed);
    playBtn.textContent = "Pause";
  }});
  const speedSel = h("select", {"aria-label": "Vitesse de lecture"},
    ...[4, 8, 16, 32].map(v => h("option", {value: v, text: "×" + v})));
  speedSel.value = "8";
  speedSel.addEventListener("change", () => { view.speed = Number(speedSel.value); });
  const trailSel = h("select", {"aria-label": "Trajet affiché"},
    h("option", {value: "all", text: "Trajet depuis 0:00"}),
    h("option", {value: "120", text: "Trajet des 2 dernières minutes"}),
    h("option", {value: "0", text: "Sans trajet"}));
  const setTrail = v => { trailSel.value = v; carte.options({trail: v === "all" ? v : Number(v)}); };
  trailSel.addEventListener("change", () => setTrail(trailSel.value));
  const mapLegend = h("div", {class: "legend"}), sceneLegend = h("div", {class: "legend"});
  const nowText = h("div", {class: "small now"});
  const mapBox = h("div", {class: "carte"});
  const sceneTitle = h("h3", {class: "scene-title"}), sceneRead = h("ul", {class: "scene-read"}), sceneCount = h("span", {class: "small"});
  const sceneSay = h("p", {class: "sr", role: "status"});
  const scenePrev = h("button", {onclick: () => step(-1)}, h("span", {"aria-hidden": "true", text: "◀ "}), "Avant");
  const sceneNext = h("button", {onclick: () => step(1)}, "Suite", h("span", {"aria-hidden": "true", text: " ▶"}));
  const readBtn = h("button", {text: "Lire ce passage", onclick: () => {
    if (carte.playing) { carte.stop(); return; }
    carte.play(view.scene.from, view.scene.to, 8);
    readBtn.textContent = "Arrêter";
  }});
  const filterSeg = h("div", {class: "segmented scene-filters", role: "group", "aria-label": "Scènes affichées"});
  const modeSeg = h("div", {class: "segmented", role: "group", "aria-label": "Ce que montre la carte"},
    h("button", {"data-mode": "scene", text: "Scènes", onclick: () => pickScene(view.scene || firstScene())}),
    h("button", {"data-mode": "free", text: "Carte libre", onclick: () => goTo(view.time, true)}));
  const sceneBox = h("div", {class: "scene-box"}, sceneTitle, sceneRead,
    h("div", {class: "scene-steps"}, scenePrev, sceneCount, sceneNext), filterSeg, h("div", {class: "row"}, readBtn),
    h("details", {class: "map-key"}, h("summary", {text: "Légende de la carte"}), sceneLegend), sceneSay);
  const freeBox = h("div", {class: "free-box"}, h("div", {class: "player"}, playBtn, scrub),
    h("div", {class: "player"}, speedSel, trailSel),
    nowText, h("details", {class: "map-key"}, h("summary", {text: "Légende de la carte"}), mapLegend));
  const closeMap = h("button", {class: "quiet close-map", text: "Fermer", onclick: () => mapPanel.close()});
  const mapCard = h("section", {class: "card map-card", tabindex: "-1", "aria-label": "Carte de la partie", onkeydown: e => {
    if (view.mode !== "scene" || e.target.matches("input, select") || e.altKey || e.ctrlKey || e.metaKey) return;
    const d = {ArrowLeft: -1, ArrowRight: 1}[e.key];
    if (d) { e.preventDefault(); step(d); }
  }}, h("div", {class: "map-head"}, h("h2", {text: "La partie vue de dessus"}), modeSeg, clock, closeMap), mapBox, sceneBox, freeBox);
  // À côté des onglets sur un écran large ; sur un écran étroit, une barre en bas l'ouvre en plein écran.
  const mapPanel = h("dialog", {class: "map-panel", "aria-label": "La scène sur la carte"}, mapCard);
  const mapBar = h("button", {class: "map-bar", "aria-haspopup": "dialog", onclick: () => openMap()});
  const wide = matchMedia("(min-width: 1100px)");
  function openMap() {
    if (wide.matches || mapPanel.open) return;
    mapPanel.append($tip);                       // au-dessus de la page, l'infobulle doit y être aussi
    mapPanel.showModal();
    mapCard.focus();
  }
  const tipHome = () => { hideTip(); document.body.append($tip); };
  mapPanel.addEventListener("close", tipHome);
  function fitMap() {
    if (mapPanel.open) mapPanel.close();
    if (wide.matches) mapPanel.setAttribute("open", "");
  }
  wide.addEventListener("change", fitMap);
  cleanups.push(() => { wide.removeEventListener("change", fitMap); tipHome(); });
  fitMap();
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
  const invasionCard = h("section", {class: "card"}), objectivesCard = h("section", {class: "card"}), advanceCard = h("section", {class: "card"}), routeCard = h("section", {class: "card"});
  const advanceBox = h("div", {class: "chart"});
  const nTimes = n => (!n ? "jamais" : n === 1 ? "une fois" : n + " fois");
  const farmCard = h("section", {class: "card"}), fallsCard = h("section", {class: "card"}), roamsCard = h("section", {class: "card"}), leftCard = h("section", {class: "card"}),
    hitsCard = h("section", {class: "card"}), coverCard = h("section", {class: "card"}), wardsCard = h("section", {class: "card"});
  const duelCard = h("section", {class: "card"}), playersCard = h("section", {class: "card"});
  const boardCard = h("section", {class: "card"}), boardAllCard = h("section", {class: "card"});

  // ---- onglets : le contenu change, la carte reste à côté
  const cards = {
    conclusion: [verdictBox, argueCard, goldCard, weighCard],
    bilan: [boardCard, boardAllCard, playersCard, JD.resume.domains(told)],
    duels: [duelCard],
    moments: [storyCard, objectivesCard, momentsCard],
    or: [advanceCard, invasionCard, ecoCard],
    // Chacun ses cartes : un support n'a pas de sbires à compter, et au bot personne ne suit les départs d'un seul joueur.
    lane: !laneM ? [] : laneM.role === "UTILITY" ? [fallsCard, coverCard, wardsCard, roamsCard] : laneM.role === "BOTTOM" ? [farmCard, fallsCard, hitsCard, roamsCard]
      : [farmCard, fallsCard, roamsCard, leftCard],
    jungle: [
      h("div", {class: "part"},
        h("p", {class: "muted small", text: "Parcours, camps et passages en lane, lus sur la minimap. Cet onglet porte sur la période choisie ici ; les autres couvrent toute la partie. "}, ruleLink("jungle")),
        h("div", {class: "filters"}, h("div", {}, h("span", {class: "filter-label", text: "Période"}), periodSeg))),
      tiles, findingsCard, routeCard, timelineCard, zonesCard, clearCard, lanesCard, theirLanesCard, deathsCard, campsCard],
    fiabilite: [trustCard],
  };
  const TABS = GAME_TABS.filter(([key]) => laneM || key !== "lane").map(([key, label]) => [key, laneM && key === "jungle" ? "La jungle" : label, cards[key]]);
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
    h("aside", {class: "map-side"}, mapPanel));

  // ---- les trois vues : le Résumé, la Story quand elle existe, et tout le détail
  const jungler = J(view.team) || J(other(view.team));
  if (!jungler) {
    put($app, h("div", {class: "stack"}, back, h("p", {text: "Aucun jungler n'a pu être identifié dans cette partie."}), actions()));
    return;
  }
  if (!J(view.team)) view.team = other(view.team);
  const versus = J(other(view.team));
  const mapOf = {id, tracks, players, camps, team: view.team, length, name: cname, me: jungler.champion, rival: versus && versus.champion,
    you: who(view.team) === "Toi"};
  if (laneM) Object.assign(mapOf, {me: laneM.who, rival: laneM.rival, you: true});
  const scenes = (A.scenes && A.scenes.team === view.team && A.scenes.list) || [];
  const mineAlone = laneM || !A.me || A.me.team !== view.team || A.me.champion === jungler.champion;       // sinon, l'avance mesurée est celle d'un autre
  const gained = mineAlone && ((((laneOf || A).advantage || {}).teams || {})[view.team] || null), leadOf = gained && gained.series;
  const slides = (told && told.brief.story && told.brief.story.slides) || [];
  const hasStory = !!JD.story && slides.length >= 3;             // en dessous, il n'y a pas de quoi raconter
  if (!told) {
    const C = A.lineup && A.lineup.teams && A.lineup.teams[view.team] && A.lineup.teams[view.team].conclusion;
    told = {stage: "complet", brief: {title: C && C.headline, made: C && C.sub ? {text: C.sub} : null}};
  }
  // Le Résumé suit la personne, quel que soit son rôle ; la carte libre suit les junglers, sauf si ton rôle en lane a ses mesures.
  const us = A.me && A.me.team === view.team && A.me.champion !== jungler.champion && tracks[A.me.champion] ? A.me.champion : null;
  const facing = us && ((((A.lineup || {}).teams || {})[view.team] || {}).duels || []).find(d => d.us === us);
  const R = JD.resume({id, told, map: us ? {...mapOf, me: us, rival: facing && facing.them, you: true} : mapOf, scenes, rival: facing ? cname(facing.them) : versus && cname(versus.champion), detail: true, story: hasStory,
    jungle: !A.me || !!laneM || A.me.champion === jungler.champion, who: whoLine()}, keep !== undefined);
  cleanups.push(R.stop);
  const storyBox = h("div", {class: "story-host"});
  const PAGES = {resume: ["Résumé", small.length ? h("div", {}, R.root, ...small.map(w => h("p", {class: "small muted doubt", text: "Capture : " + w.charAt(0).toLowerCase() + w.slice(1)}))) : R.root, ""], story: ["Story", storyBox, "/story"], avance: ["Avancé", h("div", {}, layout, mapBar), "/avance"]};
  if (!hasStory) delete PAGES.story;
  const viewLinks = {};
  const viewNav = h("nav", {class: "views", "aria-label": "Façons de lire la partie"}, ...Object.entries(PAGES).map(([key, [label, , path]]) => {
    viewLinks[key] = h("a", {href: "#/d/" + id + path, text: label});
    return viewLinks[key];
  }));
  const head = h("div");
  put($app, h("div", {class: "debrief"}, h("div", {class: "debrief-top"}, back), head, banners, canChoose ? whoCard : null,
    ...Object.entries(PAGES).map(([key, v]) => { v[1].classList.add("view", "view-" + key); return v[1]; })));
  let shownView = null, tale = null;
  function showView(g) {
    if (g.tab && !panels[g.tab]) g = {...g, tab: "jungle"};        // « Ta lane » dans une partie où ce rôle n'est pas mesuré
    const key = PAGES[g.view] ? g.view : "resume", before = shownView, active = document.activeElement;
    const lost = before && before !== key && PAGES[before][1].contains(active);
    if (carte.playing) carte.stop();
    for (const k of Object.keys(PAGES)) {
      PAGES[k][1].hidden = k !== key;
      if (k === key) viewLinks[k].setAttribute("aria-current", "page"); else viewLinks[k].removeAttribute("aria-current");
    }
    shownView = key;
    const handed = tale && key !== "story" && tale.stop();        // la story rend la main au bouton qui l'avait ouverte
    if (key !== "story") tale = null;
    else { tale = tale || JD.story(storyBox, {id, slides, map: mapOf, scenes, lead: leadOf}); tale.show(g.slide || 1); }
    if (key !== g.view) window.history.replaceState(null, "", "#/d/" + id);
    if (key === "avance") {
      const at = g.scene && scenes.find(q => q.id === g.scene), m = g.scene && /^m\d+$/.test(g.scene) && moments.find(q => "m" + q.id === g.scene);
      if (at) { view.picked = true; showScene(at); }
      showTab(g.tab || view.tab, true);
      if (g.tab === "moments" && (m || at && known(at.moment))) openMoment(m || moments.find(q => q.id === at.moment), "open", true);
    }
    if (lost && !handed) (key === "avance" ? tabBtns[view.tab] : viewLinks[key]).focus({preventScroll: true});
  }
  cleanups.push(() => { if (tale) tale.stop(); });
  gameShow = g => {
    if (g.id !== id || !alive) return false;
    window.scrollTo(0, 0);
    showView(g);
    return true;
  };

  function showTab(key, keepScroll) {
    view.tab = key;
    for (const [k] of TABS) {
      const on = k === key;
      panels[k].hidden = !on;
      tabBtns[k].setAttribute("aria-selected", String(on));
      tabBtns[k].tabIndex = on ? 0 : -1;
    }
    tabBar.scrollLeft = Math.max(0, tabBtns[key].offsetLeft - tabBar.clientWidth / 2 + tabBtns[key].offsetWidth / 2);
    address();
    hideTip();
    drawCharts();
    if (!keepScroll && layout.getBoundingClientRect().top < 0) layout.scrollIntoView({block: "start"});
  }
  // Garde l'onglet et la scène choisie au rechargement, sans polluer « Précédent ».
  function address() {
    if (shownView !== "avance") return;
    window.history.replaceState(null, "", "#/d/" + id + "/avance/" + view.tab + (view.mode === "scene" && view.picked ? "/" + view.scene.id : ""));
  }
  // Un graphique a besoin de sa largeur réelle : on ne trace que ceux de l'onglet affiché.
  function drawCharts() {
    if (view.tab === "conclusion") drawGapPanels();
    if (view.tab === "or") { drawEcoCharts(); drawAdvanceChart(); }
    if (view.tab === "jungle") drawTimeline();
  }

  // ---- la carte et ses scènes
  const carte = JD.carte(mapBox, mapOf);
  cleanups.push(() => carte.destroy());
  function onTime(t) {
    view.time = t;
    scrub.value = String(Math.round(t));
    clock.textContent = fmt(t);
    const me = J(view.team), them = J(other(view.team)), ours = who(view.team);
    const am = activeMoment(t);
    put(nowText,
      h("div", {}, h("strong", {text: ours + " (" + (me ? cname(me.champion) : "non reconnu") + ") : "}), activityAt(view.team, t)),
      them ? h("div", {class: "muted"}, h("strong", {text: (ours === "Toi" ? "En face (" : "Jungler d'en face (") + cname(them.champion) + ") : "}), activityAt(other(view.team), t)) : null,
      am ? h("div", {}, h("strong", {text: "Moment clé de " + fmt(am.t0) + " : "}), mview(am).title) : null);
    moveNow();
  }
  carte.options({onTime, onStop: () => { playBtn.textContent = "Lecture"; readBtn.textContent = "Lire ce passage"; },
    marks: t => { const m = activeMoment(t); return m ? m.marks : []; },
    // ordre du premier clear : utile tant qu'on regarde le début de partie, du bruit ensuite
    order: t => (!laneM && jungler.first_clear && t <= jungler.first_clear.t_end + 60
      ? jungler.first_clear.camps.map((c, i) => camps[c.camp] && {x: camps[c.camp].x, y: camps[c.camp].y, n: i + 1}).filter(Boolean) : [])});
  const FILTERS = [["all", "Toutes", () => true], ["axis", "À travailler", q => (q.steps || []).includes(axisId)],
    ["good", "Bonnes", q => q.tone === "good"], ["bad", "Coûteuses", q => q.tone === "bad"]];
  const main = told.brief.axes && told.brief.axes.main, axisId = main && main.id;
  const inFilter = () => scenes.filter(FILTERS.find(f => f[0] === view.filter)[2]);
  const firstScene = () => (main && scenes.find(q => (main.moments || []).some(m => m.scene === q.id))) || scenes[0];
  function setMode(mode) {
    view.mode = mode;
    modeSeg.hidden = !scenes.length;
    mapCard.classList.toggle("scenes", mode === "scene");
    mapCard.querySelector("h2").className = scenes.length ? "sr" : "";          // les deux boutons disent déjà ce que c'est
    sceneBox.hidden = mode !== "scene"; freeBox.hidden = mode !== "free";
    for (const b of modeSeg.children) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  }
  const nameBar = (t, text) => put(mapBar, h("strong", {text: "Voir la scène"}), h("span", {text: fmt(t) + (text ? " · " + text : "")}));
  function showScene(sc) {
    if (!inFilter().includes(sc)) view.filter = "all";
    const all = inFilter(), i = all.indexOf(sc);
    view.scene = sc;
    setMode("scene");
    readBtn.hidden = !carte.scene(sc);
    sceneTitle.textContent = sc.title;
    put(sceneRead, ...(sc.read || []).map(t => h("li", {text: t})));
    sceneCount.textContent = "Scène " + (i + 1) + " sur " + all.length;
    sceneSay.textContent = "Scène " + (i + 1) + " sur " + all.length + ", " + fmt(sc.t) + " : " + sc.title;
    scenePrev.disabled = i === 0; sceneNext.disabled = i === all.length - 1;
    put(filterSeg, ...FILTERS.filter(f => f[0] === "all" || scenes.some(f[2])).map(([key, label]) => h("button", {text: label, "aria-pressed": String(key === view.filter),
      onclick: () => {
        view.filter = key;
        const rows = inFilter();
        pickScene(rows.includes(view.scene) ? view.scene : rows.find(q => q.t >= view.scene.t) || rows[rows.length - 1]);
        filterSeg.querySelector('[aria-pressed="true"]').focus();
      }})));
    nameBar(sc.t, sc.title);
  }
  function pickScene(sc) { view.picked = true; showScene(sc); address(); }
  function step(d) {
    const all = inFilter(), next = all[all.indexOf(view.scene) + d];
    if (!next) return;
    pickScene(next);
    if (document.activeElement === document.body) mapCard.focus({preventScroll: true});       // le bouton vient d'être désactivé
  }
  // Place la carte libre à un instant ; `stay` : sans l'ouvrir sur un écran étroit.
  function goTo(t, stay) {
    setMode("free");
    carte.time(t);
    nameBar(t);
    address();
    if (stay) return;
    carte.ping();
    openMap();
  }
  scrub.addEventListener("input", () => carte.time(Number(scrub.value)));
  // Une heure cliquée ouvre la scène la plus proche (15 s au plus) ; sinon, la carte libre un peu avant.
  function jump(t, lead = 2) {
    const near = scenes.filter(q => Math.abs(q.t - t) <= 15).sort((a, b) => Math.abs(a.t - t) - Math.abs(b.t - t))[0];
    if (!near) { goTo(Math.max(0, t - lead)); return; }
    pickScene(near);
    carte.ping();
    openMap();
  }
  const jumpBtn = t => h("button", {class: "jump", text: fmt(t), title: "Voir cet instant sur la carte", onclick: () => jump(t)});
  const jumps = ts => ((ts || []).length ? h("span", {class: "jumps"}, ...ts.map(jumpBtn)) : null);
  // Montre un moment clé sur la carte ; `mode` : "open" ouvre aussi sa fiche dans la liste. `shown` : la carte y est déjà.
  let momentFilter = "all";
  const openMoments = new Set();
  function openMoment(m, mode, shown) {
    if (!m) return;
    const sc = scenes.find(q => q.id === "m" + m.id) || scenes.find(q => q.moment === m.id);
    if (sc && !shown) { pickScene(sc); carte.ping(); }
    if (!sc) {
      // Sur un moment précis, le trajet depuis 0:00 noie la carte : on ne garde que les deux dernières minutes.
      if (trailSel.value === "all" && m.t0 > 240) setTrail("120");
      goTo(Math.max(0, m.t0 - 8), true);
    }
    if (mode === undefined) openMap();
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

  let lastWidth = 0;
  const ro = new ResizeObserver(() => {
    if (layout.clientWidth && layout.clientWidth !== lastWidth) { lastWidth = layout.clientWidth; drawCharts(); }
  });
  ro.observe(layout);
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
    root.addEventListener("click", e => { const t = timeAt(e); if (t !== null) goTo(t, true); });
    for (const [el, it, color] of bars) {
      el.addEventListener("focus", () => {
        const r = el.getBoundingClientRect();
        showTip(r.left + r.width / 2, r.bottom, [tipRow(color, h("strong", {text: it.desc}))]);
      });
      el.addEventListener("blur", hideTip);
      el.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); goTo(it.a, true); } });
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
    const duel = T && T.duels.find(d => d.us === c), rival = duel ? duel.them : versus && versus.champion, q = row10(rival);
    const kills = team => (LU ? sum(Object.values(LU.players).filter(q => q.team === team).map(q => q.kills)) : null);
    const ours = kills(view.team), theirs = kills(other(view.team)), gold = totals("gold_end");
    const X = told.brief.axes, mine = X && X.verdict && (X.verdict.figures || [])[0];
    const gap = p && q && known(p.gold) && known(q.gold) ? p.gold - q.gold : null, tone = v => (v > 0 ? "good" : v < 0 ? "bad" : "even");
    put(head, gameHead({champ: c ? pic(c, "big") : null, name: c ? cname(c) : null, role: p && p.role_label,
      win: T ? T.conclusion.win : view.team === su.team ? su.win : null,
      line: [rival ? "Contre " + cname(rival) : null, fmt(length), fmtDate(meta.created)].filter(Boolean).join(", "),
      figs: [
        p && known(p.kills) ? [isMe(c) ? "Ton score" : "Score", h("span", {class: "kda", title: "éliminations, morts, assistances"},
          h("span", {class: "k", text: p.kills}), " / ", h("span", {class: "d", text: p.deaths}), " / ", h("span", {class: "a", text: p.assists}))] : null,
        known(ours) && known(theirs) ? ["Éliminations", ours + " – " + theirs, tone(ours - theirs)] : null,
        known(gold) ? ["Or de l'équipe", signed(gold) + " po", tone(gold), "Or d'équipe"] : null,
        mine ? [mine.label, mine.value, mine.tone, "Face à face"] : known(gap) ? [(isMe(c) ? "Toi" : cname(c)) + " face à " + cname(rival), signed(gap) + " po", tone(gap), "Face à face"] : null].filter(Boolean),
      views: viewNav}));
  }

  const redoHow = () => READONLY ? (canChoose ? "le bouton est dans l'onglet « Fiabilité »." : "renvoie d'abord cette partie depuis l'appli à jour.")
    : data.has_frames ? "les images déjà enregistrées suffisent, pas besoin de rejouer le replay." : "elle repart des trajets déjà reconstitués, sans rejouer le replay.";
  const errorNote = () => h("p", {class: "small muted", text: READONLY ? (canChoose ? "Tu peux refaire l'analyse dans l'onglet « Fiabilité ». Si l'erreur revient, signale-la : une fois corrigée, le site refait l'analyse tout seul." : TOO_OLD)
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
  /** Les runes d'un joueur, en mots : la clé de voûte d'abord. Une rune sans nom connu n'est pas montrée. */
  const runesOf = c => { const r = (byChamp[c] || {}).runes, name = i => ((A.runes || {})[i] || {}).name;
    return r ? {key: name(r.picks[0]), second: name(r.trees[1]), others: r.picks.slice(1).map(name).filter(Boolean)} : {others: []}; };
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
        runesOf(c).key ? h("div", {class: "small muted", text: runesOf(c).key + (runesOf(c).second ? " + " + runesOf(c).second : "")}) : null,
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
        runesOf(p.champion).key ? h("div", {class: "chips", "aria-label": "Runes"}, ...[runesOf(p.champion).key, ...runesOf(p.champion).others].map((n, i) => h("span", {class: "chip" + (i ? "" : " done"), text: n}))) : null,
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
    // Fond en gris : c'est un repère, pas la minimap du jeu. Sans ses couleurs, l'appli ne peut pas non plus
    // la confondre avec la vraie minimap quand cette page reste visible sur un autre écran pendant une capture.
    const N = 300, [back, stopBack] = JD.carte.fond(id);
    cleanups.push(stopBack);
    const root = s("svg", {viewBox: `0 0 ${N} ${N}`, role: "group",
      "aria-label": "Carte des moments clés : où ton équipe a gagné ou perdu quelque chose"});
    const max = Math.max(1, ...placed.map(m => Math.abs(mview(m).swing)));
    // les plus gros d'abord : les petits restent cliquables par-dessus
    for (const m of placed.slice().sort((a, b) => Math.abs(mview(b).swing) - Math.abs(mview(a).swing))) {
      const v = mview(m), [u, w] = JD.carte.toPx(m.x, m.y, N);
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
    return h("div", {class: "spotmap"}, back, root);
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
        + (S.heroes[view.team] ? cname(S.heroes[view.team]) : "ton équipe") + ". Ouvre un moment pour son détail : " + (scenes.length ? "la carte montre la scène." : "la carte se place 8 secondes avant.")}),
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
      n.t !== null && n.t !== undefined ? h("button", {class: "quiet", text: "Voir à " + fmt(n.t), onclick: () => jump(n.t, 3)}) : h("span")));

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
      f.t !== null && f.t !== undefined ? h("button", {class: "quiet", text: "Voir à " + fmt(f.t), onclick: () => jump(f.t, 3)}) : h("span")))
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
  // ---- ton avance, ta jungle en route, les objectifs (absents des débriefs faits avant ces mesures)
  const measured = A.measures && A.measures.teams && A.measures.teams[view.team] || null;
  const lead = gained || null;
  const USED = {creuse: ["▲", "creusé"], garde: ["◆", "gardé"], rendu: ["▼", "rendu"], inconnu: ["·", "on ne sait pas"]};
  const cap = t => t.charAt(0).toUpperCase() + t.slice(1);
  function drawAdvance() {
    advanceCard.hidden = !lead || (!lead.list.length && !lead.series && !lead.why);
    if (advanceCard.hidden) return;
    const seriesUsed = lead.series && lead.series.gold.some(known), top = lead.peak, down = lead.descent, cs = down && down.cs || {};
    const words = rows => {                    // « Dragon, Dragon » → « Dragon ×2 »
      const n = new Map();
      for (const q of rows || []) n.set(q.text, (n.get(q.text) || 0) + 1);
      return [...n].map(([t, k]) => (k > 1 ? t + " ×" + k : t)).join(", ");
    };
    put(advanceCard, h("div", {class: "row between"}, h("h2", {text: "Ton avance, et ce que tu en as fait"}), ruleLink("mesures")),
      lead.why === "sans_or" ? h("p", {class: "small muted", text: "Sans l'or minute par minute, on suit tes avantages avec les éliminations, les objectifs et " + (laneM ? "tes sbires." : "tes camps.")})
        : lead.why === "rival_non_vu" ? h("p", {class: "small muted", text: cap(facingName) + " n'est pas assez visible pour suivre ton avance."})
        : lead.why ? h("p", {class: "small muted", text: "Il manque les évènements de la partie pour suivre tes avantages."}) : null,
      top ? h("p", {}, "Ton plus haut : ", h("strong", {text: signed(top.gold) + " po"}), " à ", jumpBtn(top.t), ".",
        down ? [" De ", jumpBtn(down.t0), " à " + fmt(down.t1) + ", il passe de " + signed(down.gold0) + " à " + signed(down.gold1) + " po"
          + (known(cs.me) && known(cs.rival) ? ", avec " + plural(cs.me, "monstre ou sbire", "monstres et sbires") + " contre " + cs.rival : "") + "."] : null) : null,
      seriesUsed ? advanceBox : null,
      seriesUsed ? h("div", {class: "legend"}, h("span", {class: "key", text: "Ton or, moins celui " + of(facingName) + ". Avantages : ▲ creusé, ◆ gardé, ▼ rendu"})) : null,
      seriesUsed ? seriesTable(["Ton avance", "Avance de ton équipe"], lead.series.t, [lead.series.gold, lead.series.team || []], "po") : null,
      table(["Heure", "Avantage", "Ton écart d'or", "Ce que tu en as fait", "Ensuite, contre toi"], lead.list.map(q => {
        const [glyph, word] = USED[q.verdict] || USED.inconnu;
        return [jumpBtn(q.t0), h("strong", {text: cap(q.label)}), known(q.gold0) && known(q.gold1) ? signed(q.gold0) + " → " + signed(q.gold1) + " po" : "–",
          h("div", {}, h("strong", {}, h("span", {"aria-hidden": "true", text: glyph + " "}), cap(word)), h("div", {class: "small", text: words(q.took) || "rien de visible"})),
          words(q.left) || "–"];
      }), lead.why === "sans_evenements" ? "" : "Aucun avantage net repéré."));
  }
  function drawAdvanceChart() {
    if (!lead || !lead.series || !lead.series.gold.some(known)) return;
    lineChart(advanceBox, {t1: length, signed: true, unit: "po", aria: "Ton avance d'or sur " + facingName + " au fil de la partie",
      marks: lead.list.map(q => ({t: q.t0, glyph: (USED[q.verdict] || USED.inconnu)[0]})),
      series: [{name: "ton avance", t: lead.series.t, v: lead.series.gold, color: cssVar("--text")}],
      fills: {pos: teamColor(view.team), neg: teamColor(other(view.team))}, onPick: t => goTo(t),
      extra: t => lead.list.filter(q => t >= q.t0 - 20 && t <= q.t1 + 20).map(q => h("div", {class: "t-note", text: (USED[q.verdict] || USED.inconnu)[0] + " " + fmt(q.t0) + " : " + q.label}))});
  }
  const campNames = ids => list((ids || []).map(c => (camps[c] ? camps[c].nom : c)));
  function drawRoute() {
    const M = measured;
    routeCard.hidden = !M;
    if (!M) return;
    const K = M.camps || {}, stand = K.standing || {}, rows = q => (q || []).filter(r => inPeriod(r.t0 === undefined ? r.t : r.t0));
    const waits = rows(K.waits), idle = rows(M.idle), backs = rows(M.backs), ganks = rows(M.ganks);
    const RESULT = {elimination: "élimination", assistance: "assistance", echange: "échange", mort: "tu meurs", sans: "gank sans élimination"};
    const fold = (title, list, ...body) => h("details", {class: "fold"}, h("summary", {}, h("h3", {text: title}), h("span", {class: "count", text: String(list.length)})), ...body);
    put(routeCard, h("div", {class: "row between"}, h("h2", {text: "Ta jungle en route"}), ruleLink("mesures")),
      K.why ? h("p", {class: "small muted", text: "La jungle n'est pas assez visible dans cette partie pour compter les camps qui attendent."})
        : known(stand.me) ? h("p", {}, "Avant " + fmt(A.measures.end) + ", tes camps attendent ", h("strong", {text: pct(stand.me)}), " du temps",
          known(stand.rival) ? [" ; ceux de l'autre jungler, ", h("strong", {text: pct(stand.rival)})] : null, ".") : null,
      fold("Tes camps qui attendent", waits, table(["Camp", "Côté", "Prêt à", "Attend jusqu'à", "Pendant"],
        waits.map(w => [w.name, w.side || "–", jumpBtn(w.t0), fmt(w.t1), fmt(w.t1 - w.t0)]), "Aucun camp n'attend longtemps sur cette période.")),
      fold("Tes temps creux", idle, table(["De", "À", "Où", "Camps prêts à ce moment-là"],
        idle.map(q => [jumpBtn(q.t0), fmt(q.t1), zoneLabel(A.zone_ids.indexOf(q.zone), view.team), campNames(q.up) || "aucun"]), "Aucun temps creux repéré sur cette période.")),
      fold("Tes retours en base", backs, table(["Heure", "Or en poche", "Camps prêts en partant", "Camps apparus pendant"],
        backs.map(q => [jumpBtn(q.t), known(q.gold) ? po(q.gold) + " po" : "non connu", campNames(q.up) || "aucun", known(q.missed) ? String(q.missed) : "–"]), "Aucun retour en base repéré sur cette période.")),
      fold("Tes passages en lane, et les camps laissés", ganks, table(["Heure", "Lane", "Suite", "Camps qui attendent"],
        ganks.map(q => [jumpBtn(q.t0), LANE_NAMES[q.lane] || q.lane, RESULT[q.result] || "–", campNames(q.up) || "aucun"]), "Aucun passage en lane repéré sur cette période.")));
  }
  // ---- ta lane : sbires, morts, départs, et ceux de la personne d'en face
  function drawLane() {
    if (!laneM) return;
    const F = laneM.farm, T = laneM.there, falls = laneM.falls, end = fmt(A.measures && A.measures.end || 840);
    const two = (label, a, b, unit) => (known(a) || known(b) ? [label, known(a) ? a + (unit || "") : "–", known(b) ? b + (unit || "") : "–"] : null);
    const share = v => (known(v) ? pct(v) : null), BY = {jungler: "leur jungler est là", autre: "quelqu'un arrive d'ailleurs", duel: "en duel", duo: "le duo d'en face", sbires: "sans champion en face"};
    const doubt = laneM.why === "trop_peu_vu" ? h("p", {class: "small muted", text: "Ton icône n'est pas assez visible dans cette partie : ces chiffres sont incomplets."}) : null;
    put(farmCard, h("div", {class: "row between"}, h("h2", {text: "Tes sbires et ton temps en lane"}), ruleLink("lane")), doubt,
      F.exact ? null : h("p", {class: "small muted", text: "Sans le relevé minute par minute du client, le jeu ne donne les sbires que de 10 en 10."}),
      table(["Avant " + end, "Toi", cap(facingName)], [two("Sbires et monstres à 10:00", F.cs10.me, F.cs10.rival), two("Sbires et monstres à 14:00", F.cs14.me, F.cs14.rival),
        two("Temps passé dans la lane", share(T.me), share(T.rival)), two("Retours en base", laneM.backs.length, laneM.rival ? laneM.rival_backs : null)].filter(Boolean), "Ces chiffres manquent dans cette partie."),
      laneM.backs.length ? table(["Retour en base", "Or en poche", "De retour en lane après"], laneM.backs.map(q => [jumpBtn(q.t), known(q.gold) ? "environ " + po(q.gold) + " po" : "non connu",
        known(q.out) ? "environ " + q.out + " s" : "–"]), "") : null);
    put(fallsCard, h("div", {class: "row between"}, h("h2", {text: "Tes morts en lane"}), ruleLink("lane")),
      falls.me ? h("p", {}, "Avant " + end + ", tu meurs ", h("strong", {text: nTimes(falls.me.length)}), " dans ta lane", falls.rival && laneM.rival ? [" ; " + facingName + ", ", h("strong", {text: nTimes(falls.rival.length)})] : null, ".") : null,
      table(["Heure", "Qui", "Où", "Or en poche"], (falls.me || []).map(q => [jumpBtn(q.t), BY[q.by] || "–", q.forward ? "après la rivière" : "de ton côté ou au milieu", known(q.gold) ? "environ " + po(q.gold) + " po" : "non connu"]),
        falls.me ? "Aucune mort dans ta lane avant " + end + "." : "Il manque les évènements de la partie."));
    const RESULT = {elimination: ["ok", "✓", "élimination"], assistance: ["ok", "✓", "assistance"], echange: ["unknown", "=", "échange"], mort: ["bad", "×", "tu meurs"], sans: ["unknown", "=", "sans élimination"]};
    const support = laneM.role === "UTILITY";
    put(roamsCard, h("div", {class: "row between"}, h("h2", {text: "Quand tu quittes ta lane"}), ruleLink("lane")),
      h("p", {class: "small muted", text: "Avant " + end + (support ? "." : ". L'écart de sbires est celui qui se creuse entre vous deux autour du départ, à la minute près.")}),
      table(["Départ", "Vers", "Durée", "Résultat", support ? "Ton ADC pendant ce temps" : "Écart de sbires"], (laneM.ganks || []).map(q => {
        const [cls, sym, word] = RESULT[q.result] || RESULT.sans;
        return [jumpBtn(q.t0), q.objective ? "un objectif" : LANE_NAMES[q.lane] || "la rivière ou la jungle", fmt(q.t1 - q.t0), h("span", {class: "verdict"}, mark(cls, sym), word),
          support ? (q.mate ? "tombe dans la lane" : "reste en vie") : known(q.cost) ? (q.cost > 0 ? "−" + q.cost : q.cost < 0 ? "+" + -q.cost : "0") : "non connu"];
      }), laneM.ganks ? "Aucun départ repéré avant " + end + "." : "Il manque les évènements de la partie."));
    const W = laneM.wards || {}, H = laneM.hits || {}, pairOf = (label, q) => (q ? two(label, known(q.me) ? po(q.me) : null, known(q.rival) ? po(q.rival) : null) : null);
    put(wardsCard, h("div", {class: "row between"}, h("h2", {text: "Ta vision"}), ruleLink("lane")),
      table(["Sur toute la partie", "Toi", cap(facingName)], [pairOf("Score de vision", W.score), pairOf("Balises posées", W.placed), pairOf("Balises de contrôle achetées", W.control)].filter(Boolean),
        "Ces chiffres manquent dans cette partie."),
      h("p", {class: "small muted", text: "Le replay ne montre pas où sont les balises : seulement combien."}));
    const each = who => (known((H.damage || {})[who]) && (H.gold || {})[who] ? 1000 * H.damage[who] / H.gold[who] : null), part = H.part || {};
    put(hitsCard, h("div", {class: "row between"}, h("h2", {text: "Ce que tu pèses dans les combats"}), ruleLink("lane")),
      table(["Sur toute la partie", "Toi", cap(facingName)], [pairOf("Dégâts aux champions", H.damage), pairOf("Dégâts pour 1\u202f000 po gagnés", {me: each("me"), rival: each("rival")}),
        two("Part des éliminations de l'équipe", share(part.me), share(part.rival))].filter(Boolean), "Ces chiffres manquent dans cette partie."));
    const cover = laneM.cover || {}, mateName = laneM.mate ? cname(laneM.mate) : "ton ADC";
    const WITH = {pres: ["ok", "✓", "tu es à côté"], mort: ["", "", "tu attends de réapparaître"], base: ["", "", "tu es en base"], aide: ["", "", "tu aides ailleurs, ou tu reviens de la base"],
      loin: ["bad", "×", "tu es loin"], inconnu: ["", "", "non connu"]};
    put(coverCard, h("div", {class: "row between"}, h("h2", {text: "Quand " + mateName + " tombe dans la lane"}), ruleLink("lane")),
      cover.me && cover.rival ? h("p", {}, "Avant " + end + ", ", h("strong", {text: nTimes(cover.me.length)}), " ; en face, ", h("strong", {text: nTimes(cover.rival.length)}), ".") : null,
      table(["Heure", "Toi"], (cover.me || []).map(q => {
        const [cls, sym, word] = WITH[q.case] || WITH.inconnu;
        return [jumpBtn(q.t), h("span", {class: "verdict"}, sym ? mark(cls, sym) : null, word)];
      }), cover.me ? cap(mateName) + " ne tombe pas dans la lane avant " + end + "." : "Il manque les évènements de la partie."));
    const CASE = {reste: "tu es dans ta lane", ailleurs: "tu es ailleurs", base: "tu es en base", sur_place: "tu es sur place", mort: "tu attends de réapparaître", inconnu: "non connu"};
    put(leftCard, h("div", {class: "row between"}, h("h2", {text: "Quand " + facingName + " quitte la lane"}), ruleLink("lane")),
      table(["Un allié tombe à", "Vers", "Sa lane est vide depuis", "Toi"], (laneM.left || []).map(q => [jumpBtn(q.t), LANE_NAMES[q.lane] || "la rivière ou la jungle",
        known(q.gone) ? "environ " + q.gone + " s" : "non connu", CASE[q.case] || "non connu"]),
        laneM.left ? cap(facingName) + " ne fait tomber personne ailleurs avant " + end + "." : "Il manque les évènements de la partie."));
  }
  const DEAD_RIVAL = {pris: ["ok", "✓", "tu prends"], laisse: ["bad", "×", "tu n'y vas pas"], mort: ["", "", "tu meurs aussi"],
    inferieur: ["", "", "ton équipe est en moins grand nombre"], risque: ["", "", "ses camps sont gardés"], loin: ["", "", "ses camps sont trop loin"],
    vide: ["", "", "ses camps sont déjà pris"], autre: ["", "", "tu prends autre chose"], base: ["", "", "tu rentres en base"],
    tes_camps: ["", "", "tu fais tes camps"], inconnu: ["", "", "non connu"]};
  function drawInvasions() {
    const V = !laneM && A.invasions && A.invasions.teams, mine = V && V[view.team], his = V && V[other(view.team)];
    invasionCard.hidden = !mine || mine.why === "sans_evenements" || !mine.list.length;
    if (invasionCard.hidden) return;
    const chances = mine.taken + mine.left, back = his && !his.why ? his.taken + his.left : 0;
    put(invasionCard, h("div", {class: "row between"}, h("h2", {text: "Quand l'autre jungler meurt"}), ruleLink("avance")),
      mine.why ? h("p", {class: "small muted", text: "Dans cette partie, on ne peut pas savoir quels camps étaient debout chez lui : seuls ceux que tu prends sont comptés."})
        : chances ? h("p", {}, "Un de ses camps est à ta portée ", h("strong", {text: chances + " fois"}), ". ", mine.taken ? ["Tu en prends ", h("strong", {text: mine.taken + " fois"}), "."] : h("strong", {text: "Tu n'y vas pas."}),
          back ? " Quand c'est toi qui meurs, il a " + plural(back, "occasion", "occasions") + (his.taken ? " et en prend " + his.taken + "." : " et n'y va pas.") : null)
          : h("p", {text: "Aucune vraie occasion d'aller chez lui dans cette partie."}),
      table(["Il meurt à", "Toi", "Le plus à ta portée", "En vie", "Il revient vers"], mine.list.map(q => {
        const [cls, sym, word] = DEAD_RIVAL[q.case] || DEAD_RIVAL.inconnu;
        return [jumpBtn(q.t), h("span", {class: sym ? "verdict" : null}, sym ? mark(cls, sym) : null, q.case === "pris" ? word + " " + campNames(q.taken) : q.did || word),
          mine.why ? "non connu" : (campNames(q.near.slice(0, 2)) || "aucun") + (q.near.length > 2 ? " +" + (q.near.length - 2) : ""), q.alive.us + " contre " + q.alive.them, fmt(q.back)];
      }), ""));
  }
  function drawObjectives() {
    const rows = (laneM || measured || {}).objectives || [];
    objectivesCard.hidden = !rows.length;
    const AT = {place: "en place", retard: "en route", loin: "loin", inconnu: "non connu"};
    put(objectivesCard, h("div", {class: "row between"}, h("h2", {text: "Les objectifs, et où tu étais"}), ruleLink("mesures")),
      h("p", {class: "small muted", text: "30 secondes avant chaque prise : où tu te trouves, et combien de joueurs sont en vie."}),
      table(["Heure", "Objectif", "Pris par", mineAlone ? "Toi" : "Ton jungler", cap(facingName), "En vie"], rows.map(q => [jumpBtn(q.t), q.label + (q.count > 1 ? " ×" + q.count : ""),
        h("span", {class: "verdict"}, q.ours ? mark("ok", "✓") : mark("bad", "×"), q.ours ? "ton équipe" : "l'équipe adverse"),
        q.me && (q.me.state === "mort" ? (mineAlone ? "tu attendais" : "attendait") + " de réapparaître" : AT[q.me.state]) || "non connu",
        q.rival && (q.rival.state === "mort" ? "attendait de réapparaître" : AT[q.rival.state]) || "non connu",
        q.alive ? q.alive.us + " contre " + q.alive.them : "–"]), ""));
  }

  const trustWho = whoLine(true);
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
        + (A.app_version ? " Analyse faite avec la version " + A.app_version + "." : "")
        + (meta.game_version ? " Version du jeu : " + String(meta.game_version).split(".").slice(0, 2).join(".") + "." : "")}),
      table(["Champion", READONLY ? null : "Joueur", "Équipe", "Vu directement"].filter(Boolean),
        players.map(p => [cname(p.champion), ...(READONLY ? [] : [p.name || "–"]), p.team === "blue" ? "bleue" : "rouge", pct((A.seen || {})[p.champion] || 0)]), ""),
      h("h3", {text: "Images filmées"}), imagesBlock(),
      h("h3", {text: READONLY ? "Refaire l'analyse" : "Analyse et diagnostic"}), actions(),
      h("h3", {text: "Ton champion"}), trustWho,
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
    put(sceneLegend,
      h("span", {class: "key"}, h("span", {class: "linekey", style: {borderTopColor: teamColor(view.team), borderTopWidth: "3px"}}), "d'où vient " + (mapOf.you ? "ton champion" : cname(me.champion)) + " ; plus le trait est vif, plus c'est récent"),
      them ? h("span", {class: "key"}, h("span", {class: "linekey", style: {borderTopColor: teamColor(other(view.team))}}), "trajet " + of(cname(them.champion))) : null,
      h("span", {class: "key"}, h("span", {class: "linekey dotted", style: {borderTopColor: teamColor(view.team)}}), "ce qui suit"),
      h("span", {class: "key"}, h("span", {class: "linekey dashed", style: {borderTopColor: cssVar("--text-2")}}), "position déduite, icône cachée"),
      h("span", {class: "key", text: "① ② ③ camps faits en route, dans l'ordre"}),
      h("span", {class: "key", text: "× mort, ◆ objectif, ■ tourelle, maison : retour à la base"}));
  }

  function renderAll() {
    for (const b of periodSeg.children) b.setAttribute("aria-pressed", String(b.dataset.id === view.period));
    scrub.max = String(Math.floor(length));
    drawHead(); drawConclusion(); drawDuels(); drawBoard(); drawPlayers();
    drawStory(); drawMoments(); drawEconomy();
    drawTiles(); drawFindings(); drawZones(); drawTables(); drawTrust(); drawMapLegend();
    drawAdvance(); drawInvasions(); drawRoute(); drawLane(); drawObjectives();
  }
  renderAll();
  if (scenes.length) showScene(firstScene());
  else goTo(jungler.first_clear ? Math.min(length, jungler.first_clear.t_end) : Math.min(length, 200), true);
  showView(Object.assign({view: "resume"}, gameRoute(location.hash)));
  settle();
}

api("/api/version").then(v => {
  document.getElementById("version").textContent = "version " + v.version;
  document.getElementById("demo-flag").hidden = !v.demo;
}).catch(() => {});
// Les autres scripts sont chargés après ce fichier : la première page attend qu'ils soient là.
document.addEventListener("DOMContentLoaded", () => route());
