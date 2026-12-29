"use strict";
// Le résumé à lire entre deux parties (#/bref/<id>). Script classique, chargé après app.js, dont il reprend les fonctions
// (h, put, api, fmt, face, ruleLink…). Toutes les phrases viennent du serveur (brief.py) : rien n'est recalculé ici.
// Le premier jet s'affiche d'abord ; le résumé complet le remplace bloc par bloc, sans bouger la page.
const BRIEF_EVERY = 3000;          // ms entre deux demandes, seulement tant qu'une suite est annoncée
const BRIEF_FADE = 220;            // ms, le temps qu'un bloc s'efface avant de changer
const BRIEF_MARKS = {good: ["ok", "✓", "réussi"], bad: ["bad", "×", "raté"], even: ["unknown", "=", "entre les deux"],
  none: ["br-none", "·", "pas mesuré"]};

// Garde ensemble un nombre et son mot (« 1 200 po », « 4 morts »), et les deux-points avec le mot d'avant.
const briefText = text => String(text).replace(/(\d) (?=[a-zà-ÿ%])/g, "$1\u00a0").replace(/ à (?=\d)/g, " à\u00a0").replace(/ ([:;])/g, "\u00a0$1");

let briefSwitch = null;            // passer du premier jet au résumé complet sans recharger la page (accueil.js s'en sert)

function renderBrief() {
  let alive = true, timer = null, misses = 0, stage = null;
  let id = (location.hash.match(/^#\/bref\/([A-Za-z0-9_-]+)/) || [])[1] || "";
  const shown = new Map();         // bloc → ce qu'il affiche, pour ne toucher qu'à ce qui change
  stopView = () => { alive = false; clearTimeout(timer); hideTip(); briefSwitch = null; };
  briefSwitch = to => { clearTimeout(timer); id = to; history.replaceState(null, "", "#/bref/" + id); load(); };

  const slot = (name, tag) => h(tag || "div", {class: "br-slot br-" + name});
  const S = {bar: slot("bar"), head: slot("head", "header"), made: slot("made", "section"), good: slot("good", "section"),
    bad: slot("bad", "section"), goal: slot("goal", "section"), foot: slot("foot"), line: slot("line", "section"),
    more: slot("more")};
  const said = h("p", {class: "sr", role: "status"});
  const page = h("article", {class: "br-page"}, S.bar, S.head, S.made, h("div", {class: "br-two"}, S.good, S.bad), S.goal, S.foot,
    S.line, S.more, said);
  put(S.head, h("h1", {class: "br-title muted", text: "Lecture du résumé…"}));
  put($app, page);
  window.scrollTo(0, 0);
  load();

  async function load() {
    let data;
    const asked = id;
    try { data = await api("/api/brief/" + encodeURIComponent(id)); } catch (e) { data = null; }
    if (!alive || asked !== id) return;                  // on a changé de partie entre-temps
    if (!data || !data.brief) {
      misses++;
      if (!data && shown.size && misses < 20) { timer = setTimeout(load, BRIEF_EVERY); return; }      // un trou : on garde ce qui est lu
      failed(!!data);
      return;
    }
    misses = 0;
    // Le premier jet d'une partie enregistrée depuis : on passe à elle. Pas pendant une partie : app.js le fera au retour.
    const chain = typeof Chain === "undefined" ? null : Chain.last;          // accueil.js, absent du site
    if (data.brief.full && data.brief.full !== id && !(chain && chain.in_game)) { briefSwitch(data.brief.full); return; }
    draw(data);
    if (data.brief.pending) timer = setTimeout(load, BRIEF_EVERY);
  }

  function failed(missing) {
    shown.clear();
    put(page, h("section", {class: "card"}, h("h2", {text: missing ? "Cette partie n'est plus là" : "Le résumé n'a pas pu être lu"}),
      h("p", {text: missing ? "Son débrief a peut-être été supprimé." : NO_ANSWER}),
      h("div", {class: "row"}, missing ? null : h("button", {text: "Réessayer", onclick: renderBrief}),
        h("a", {class: "button", href: "#/", text: "Retour à l'accueil"}))));
  }

  // Change un bloc seulement si son contenu change ; la première fois tout de suite, ensuite en fondu.
  function fill(name, key, kids) {
    const text = JSON.stringify(key);
    if (shown.get(name) === text) return;
    const first = !shown.has(name), el = S[name];
    shown.set(name, text);
    if (first || matchMedia("(prefers-reduced-motion: reduce)").matches) { put(el, ...kids()); return; }
    el.classList.add("br-out");
    setTimeout(() => {
      if (!alive || shown.get(name) !== text) return;
      put(el, ...kids());
      el.classList.remove("br-out");
    }, BRIEF_FADE);
  }

  function draw({stage: now, brief: B, progress: P}) {
    const early = now !== "complet", waiting = B.pending && early;
    const label = now === "premier" ? "Premier jet" : now === "attente" && B.pending ? "En attente" : null;
    fill("bar", [now, B.pending, B.seconds, B.simulated], () => [
      h("a", {class: "st-back", href: "#/", text: "← Accueil"}),
      h("span", {class: "br-when"}, label ? h("span", {class: "tag" + (waiting ? " br-live" : ""), text: label}) : null,
        B.simulated ? h("span", {class: "tag", text: "Partie simulée"}) : null,
        now === "attente" ? null : h("span", {class: "muted", text: "À lire en " + B.seconds + " s"}))]);
    fill("head", [B.title, B.sub, B.champion], () => [
      B.champion ? face(id, B.champion, B.champion_name, "br-face") : null,
      h("div", {}, h("h1", {class: "br-title", text: briefText(B.title)}), B.sub ? h("p", {class: "br-sub muted", text: B.sub}) : null)]);
    fill("made", B.made && [B.made.head, B.made.text], () => B.made ? [
      B.made.head ? h("h2", {class: "br-kicker", text: B.made.head}) : null,
      h("p", {class: "br-lead", text: briefText(B.made.text)})] : []);
    fill("good", [B.good, waiting], () => point(B.good, "good", B, waiting));
    fill("bad", [B.bad, waiting], () => point(B.bad, "bad", B, waiting));
    fill("goal", [B.goal, B.last, waiting], () => goal(B, waiting));
    fill("foot", [B.note, B.missing, B.action, now, id], () => [
      B.missing ? h("p", {class: early ? "br-missing" : "br-missing br-warn", text: B.missing}) : null,
      B.note ? h("p", {class: "muted", text: B.note}) : null,
      now === "complet" || B.action ? h("p", {}, h("a", {class: "button br-open", href: "#/d/" + id + "/" + (B.action ? B.action.tab : "conclusion"),
        text: B.action ? B.action.text : "Ouvrir le débrief"})) : null]);
    fill("line", P, () => P ? line(P) : []);
    const open = S.more.querySelector("details[open]");
    fill("more", [B.details, B.stage === "complet" && [B.made, B.good, B.bad], P && P.games], () => more(B, P, !!open));
    if (stage && stage !== now) said.textContent = now === "complet" ? "Le résumé complet est affiché." : "Le premier jet est affiché.";
    stage = now;
  }

  function mark(kind, cls) {
    const [name, sign] = BRIEF_MARKS[kind || "none"];
    return h("span", {class: "mark " + name + (cls ? " " + cls : ""), "aria-hidden": "true", text: sign});
  }

  // Bloc pas encore connu : sa place est gardée, pour que la suite arrive sans pousser la page.
  function ghost(title) {
    return [h("h2", {class: "br-kicker muted", text: title}), h("div", {class: "br-ghost", "aria-hidden": "true"}, h("i"), h("i"), h("i"))];
  }

  function point(p, kind, B, waiting) {
    if (!p) return waiting ? ghost(B.heads[kind]) : [];
    const own = !!p.domain;                              // un domaine chiffré, ou seulement un moment à garder ou à revoir
    return [h("h2", {class: "br-kicker"}, mark(own || kind === "good" ? kind : "even"), B.heads[kind === "bad" && !own ? "watch" : kind]),
      own ? h("p", {class: "br-domain", text: p.label}) : null,
      h("p", {class: "br-text", text: briefText(p.text)}),
      p.habit && p.habit.text ? h("p", {class: "br-habit br-" + p.habit.kind, text: briefText(p.habit.text)}) : null];
  }

  function goal(B, waiting) {
    const G = B.goal, L = B.last;
    if (!G) return waiting ? ghost(B.heads.goal) : [];
    const kind = L && (L.status === "tenu" ? "good" : L.status === "rate" ? "bad" : null);
    return [h("h2", {class: "br-kicker", text: G.head || B.heads.goal}),
      h("p", {class: "br-goal-text"}, h("mark", {text: briefText(G.text)})),
      G.follow || L ? h("div", {class: "br-follow"},
        L ? h("p", {}, mark(kind), h("span", {}, h("strong", {text: L.head + ","}), " ", briefText(L.text[0].toLowerCase() + L.text.slice(1)))) : null,
        G.follow ? h("p", {class: "muted", text: briefText(G.follow)}) : null) : null];
  }

  // ---- la progression : une pastille par partie, avec un signe, et la lettre du résultat dessous
  const day = ts => ts ? new Date(ts * 1000).toLocaleDateString("fr-FR", {day: "numeric", month: "short"}) : "";
  const won = g => g.win === true ? "victoire" : g.win === false ? "défaite" : "résultat non connu";
  function dots(P, key, big) {
    return h("ol", {class: "br-dots" + (big ? " br-big" : "")}, ...P.games.map(g => {
      const kind = g.marks[key] || "none";
      const words = [g.now ? "Cette partie" : day(g.created), g.champion_name + (g.rival_name ? " contre " + g.rival_name : ""),
        won(g), BRIEF_MARKS[kind][2]].filter(Boolean).join(", ");
      const kids = [mark(kind), h("span", {class: "sr", text: words}),
        big ? h("span", {class: "br-win", "aria-hidden": "true", text: g.win === true ? "V" : g.win === false ? "D" : "–"}) : null];
      return h("li", {class: g.now ? "br-now" : null, title: words},
        big && g.id && !g.now ? h("a", {href: "#/bref/" + g.id}, ...kids) : h("span", {class: "br-dot"}, ...kids));
    }));
  }
  function line(P) {
    return [h("h2", {class: "br-kicker"}, "Tes dernières parties : ", P.label.toLowerCase()), dots(P, P.domain, true),
      h("p", {class: "br-count", text: briefText(P.text)}),
      P.profile ? h("p", {class: "br-count br-profile", text: briefText(P.profile)}) : null,
      h("p", {class: "small muted", text: briefText("✓ réussi, × raté, = entre les deux, · pas mesuré. V : victoire, D : défaite." + (P.hint ? " " + P.hint : ""))})];
  }

  // ---- replié : tous les domaines, le duel de fin de partie, et où regarder dans le débrief
  function more(B, P, open) {
    const D = B.details;
    if (!D) return [];
    const base = "#/d/" + id + "/", spots = [];
    if (B.stage === "complet") {
      const spot = (title, p) => {
        if (!p || !p.tab) return;
        const at = p.t === null || p.t === undefined ? "" : " à " + fmt(p.t);
        spots.push(h("li", {}, h("a", {href: base + p.tab + (p.moment === null || p.moment === undefined ? "" : "/" + p.moment),
          text: title + at})));
      };
      spot("Le moment qui pèse le plus", B.made && B.made.moment !== null ? B.made : null);
      spot("Réussi, " + (B.good ? B.good.label.toLowerCase() : ""), B.good);
      spot((B.bad && B.bad.domain ? "Raté, " : "À revoir, ") + (B.bad ? B.bad.label.toLowerCase() : ""), B.bad);
    }
    return [h("details", {class: "card fold", open},
      h("summary", {}, h("h2", {text: "Les détails"}), h("span", {class: "count", text: "chaque domaine, le duel, où regarder"})),
      h("ul", {class: "br-points"}, ...D.points.map(p => h("li", {}, mark(p.mark),
        h("div", {}, h("p", {}, h("strong", {text: p.label}), h("span", {class: "sr", text: " : " + BRIEF_MARKS[p.mark || "none"][2]}),
          p.habit ? h("span", {class: "tag", text: "d'habitude : " + p.habit}) : null),
        h("p", {class: "muted", text: p.text || (B.stage === "complet" ? "Pas mesuré dans cette partie." : "Pas dans le fichier du replay.")})),
        P && P.domains.some(d => d.key === p.domain) ? dots(P, p.domain) : null))),
      D.duel ? h("div", {class: "table-scroll"}, h("table", {class: "br-duel"},
        h("thead", {}, h("tr", {}, h("th", {scope: "col", text: "Fin de partie"}), h("th", {scope: "col", class: "num", text: D.duel.me}),
          h("th", {scope: "col", class: "num", text: D.duel.rival}))),
        h("tbody", {}, ...D.duel.rows.map(r => h("tr", {}, h("th", {scope: "row", text: r[0]}),
          h("td", {class: "num", text: r[1]}), h("td", {class: "num", text: r[2]})))))) : null,
      spots.length ? h("div", {}, h("h3", {text: "Où regarder dans le débrief"}), h("ul", {class: "br-spots"}, ...spots)) : null,
      ruleLink("bref"))];
  }
}
