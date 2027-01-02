"use strict";
// Le Résumé, la page d'arrivée d'une partie : le verdict, un seul axe à travailler, un conseil, la carte. Script classique,
// chargé après app.js et carte.js. Toutes les phrases viennent du serveur (/api/brief/<id>) : rien n'est jugé ici.
// Le premier jet s'affiche d'abord ; la suite le remplace bloc par bloc, sans bouger la page.
//
//   const R = JD.resume({id, told, map, scenes, rival, detail, story, jungle, who}, garder)
//     map : de quoi faire une JD.carte, ou null ; scenes : la liste de l'analyse ; detail : la vue Avancé existe ;
//     story : la vue Story existe ; jungle : faux si tu tenais un rôle sans module ; who : la ligne « Ce n'est pas toi ? » ; garder : reprend la page déjà à l'écran
//   R.root, R.wait({done, moved}), R.stop()
JD.resume = (() => {
  const EVERY = 3000;              // ms entre deux demandes, seulement tant qu'une suite est annoncée
  const FADE = 220;                // ms, le temps qu'un bloc s'efface avant de changer
  const NEAR = 15;                 // s : une scène aussi proche raconte le même instant
  const MARKS = {good: ["ok", "✓", "bien"], bad: ["bad", "×", "à travailler"], even: ["unknown", "=", "à égalité"], none: ["none", "·", "pas mesuré"]};
  const STATES = {acquis: ["Acquis", "✓"], presque: ["Presque", null], en_cours: ["Tu travailles ça", null], ensuite: ["Ensuite", null],
    plus_tard: ["Plus tard", null], non_mesure: ["Pas mesuré", "·"]};
  const LEVEL = {mesure: "Conseil choisi d'après tes dernières parties.", rang: "Conseil choisi d'après le rang de ton compte.",
    defaut: "Conseil de départ : il s'adaptera après quelques parties, ou avec le rang de ton compte."};

  // Garde ensemble un nombre et son mot (« 1 200 po », « 4 morts »), et les deux-points avec le mot d'avant.
  const tidy = text => String(text).replace(/(\d) (?=[a-zà-ÿ%])/g, "$1\u00a0").replace(/ à (?=\d)/g, " à\u00a0").replace(/ ([:;?!])/g, "\u00a0$1");
  const sign = (kind, cls) => {
    const [name, sym] = MARKS[kind || "none"] || MARKS.none;
    return h("span", {class: "mark " + name + (cls ? " " + cls : ""), "aria-hidden": "true", text: sym});
  };
  const waiting = B => !!B.pending && B.stage !== "complet";

  // ---------------------------------------------------------------- ce qu'on affiche
  // Une partie d'avant les axes, ou dont ce calcul a échoué : le résumé d'avant remplit les mêmes blocs.
  function model(B, ctx) {
    const X = B.axes || null, G = B.goal, verdict = X && X.verdict;
    const point = p => p && {text: (p.domain ? p.label + " : " : "") + p.text + (p.habit && p.habit.text ? " " + p.habit.text : ""), tab: p.tab,
      scene: known(p.moment) ? "m" + p.moment : null};
    const old = !X && G ? {title: G.text, kicker: G.head || "Ta prochaine partie",
      why: B.bad ? (B.bad.domain ? B.bad.label + " : " : "") + B.bad.text : null, tab: B.bad && B.bad.tab,
      moments: (B.bad && B.bad.times || []).slice(0, 3).map(t => ({t, plain: fmt(t) + (B.bad.domain ? ", " + B.bad.label.toLowerCase() + "." : ".")}))} : null;
    const main = X && X.main || old;
    return {
      title: verdict && verdict.title || B.title || "Voici ce qu'on sait de cette partie.",
      sub: verdict ? verdict.sub : B.made && B.made.text, main, second: X && X.second,
      why: !main && X ? X.reason || (X.silent && X.silent.length ? X.silent[0].text : null) : null,
      good: X ? X.good || [] : [point(B.good)].filter(Boolean),
      bad: X ? X.bad || [] : [main ? null : point(B.bad)].filter(Boolean),
      even: X ? X.even || [] : [], silent: X ? X.silent || [] : [], ladder: X && (X.ladder || []).some(q => q.state !== "non_mesure") ? X.ladder : [], level: X && X.level,
      jungle: ctx.jungle !== false || !!main && !!X,
      progress: X ? [X.streak, X.follow, X.trend].filter(Boolean).map(q => q.text).slice(0, 2)
        : [B.last && B.last.head + " : " + B.last.text, G && G.follow].filter(Boolean),
    };
  }

  let last = null;                 // la page à l'écran, reprise quand la suite arrive
  function resume(ctx, keep) {
    if (keep && last && last.root.isConnected) last.stop(); else last = page();
    last.draw(ctx);
    return last;
  }

  // ================================================================= la page
  function page() {
    const slot = (name, tag) => h(tag || "div", {class: "rs-slot rs-" + name});
    const S = {verdict: slot("verdict", "header"), hero: slot("hero", "section"), tale: slot("tale"), also: slot("also"), two: slot("two", "section"), steps: slot("steps", "section"),
      go: slot("go"), more: slot("more"), who: slot("who")};
    const said = h("p", {class: "sr", role: "status"});
    const root = h("article", {class: "rs-page"}, ...Object.values(S), said);
    const shown = new Map();         // bloc → ce qu'il affiche, pour ne toucher qu'à ce qui change
    let ctx = null, stage = null, alive = false, timer = null, map = null, picked = 0;

    // Change un bloc seulement si son contenu change ; la première fois tout de suite, ensuite en fondu.
    function fill(name, key, kids) {
      const text = JSON.stringify(key), el = S[name];
      if (shown.get(name) === text) return;
      const first = !shown.has(name);
      shown.set(name, text);
      const change = () => { put(el, ...kids().flat()); el.classList.remove("rs-out"); };
      if (first || matchMedia("(prefers-reduced-motion: reduce)").matches) { change(); return; }
      el.classList.add("rs-out");
      setTimeout(() => { if (alive && shown.get(name) === text) change(); }, FADE);
    }

    function draw(next) {
      ctx = next; alive = true;
      const {told, id} = ctx, B = told.brief, M = model(B, ctx), wait = waiting(B), early = told.stage !== "complet";
      B.stage = told.stage;
      const label = told.stage === "premier" ? "Premier jet" : told.stage === "attente" && B.pending ? "En attente" : null;
      fill("verdict", [M.title, M.sub, label, wait, B.missing], () => [
        label ? h("p", {class: "rs-stage"}, h("span", {class: "tag" + (wait ? " br-live" : ""), text: label})) : null,
        h("h2", {class: "rs-title", tabindex: "-1", text: tidy(M.title)}), M.sub ? h("p", {class: "rs-sub", text: tidy(M.sub)}) : null,
        B.missing ? h("p", {class: "rs-missing" + (early ? "" : " warn"), text: B.missing}) : null]);
      fill("hero", [M.main, M.why, wait, id, !!ctx.map, ctx.scenes.length, ctx.detail], () => hero(M, wait));
      fill("also", [M.second, ctx.detail], () => M.second ? [also(M.second, M)] : []);
      fill("two", [M.good, M.bad, ctx.detail, wait], () => [column("Ce que tu fais bien", "good", M.good, wait), column("Ce qui coince", "bad", M.bad, false)]);
      fill("steps", [M.ladder, M.progress], () => steps(M));
      fill("tale", [id, ctx.story], () => ctx.story ? [h("a", {class: "rs-story", href: "#/d/" + id + "/story"},
        h("span", {class: "rs-play", "aria-hidden": "true"}), h("span", {class: "rs-tale-text"}, h("strong", {text: "Revivre la partie"}), " ", h("span", {text: "Les moments clés, en images"})))] : []);
      fill("go", [id, ctx.story, ctx.detail], () => [
        ctx.detail ? h("a", {class: "button" + (ctx.story ? "" : " primary"), href: "#/d/" + id + "/avance", text: "Voir tout le détail"}) : null]);
      fill("more", [M.even, M.silent, B.note, M.jungle], () => [fold("À égalité", M.even), fold("Ce qu'on n'a pas pu mesurer", M.silent),
        M.jungle || M.why ? null : h("p", {class: "small muted", text: "Ton rôle n'est pas connu dans cette partie : il n'y a pas d'axe de travail."}),
        B.note ? h("p", {class: "small muted", text: B.note}) : null]);
      put(S.who, ctx.who);
      if (stage && stage !== told.stage) said.textContent = told.stage === "complet" ? "Le résumé complet est affiché." : "Le premier jet est affiché.";
      stage = told.stage;
    }

    // ---- l'axe, le conseil et la carte
    const link = (tab, scene) => "#/d/" + ctx.id + "/avance/" + (tab || "conclusion") + (scene ? "/" + scene : "");
    const sceneOf = m => {
      const byId = m.scene && ctx.scenes.find(q => q.id === m.scene);
      if (byId || !known(m.t)) return byId || null;
      return ctx.scenes.filter(q => Math.abs(q.t - m.t) <= NEAR).sort((a, b) => Math.abs(a.t - m.t) - Math.abs(b.t - m.t))[0] || null;
    };
    function advice(D) {
      return D && D.text ? h("p", {class: "rs-do"}, h("strong", {text: (D.label || "La prochaine fois") + "\u00a0: "}), tidy(D.text.charAt(0).toLowerCase() + D.text.slice(1))) : null;
    }
    // Les chiffres, la limite et la règle : repliés, pour qui veut vérifier.
    function why(axis, M) {
      const rows = axis.compare || [], rule = axis.do && axis.do.rule;
      if (!rows.length && !axis.note && !rule) return null;
      return h("details", {class: "rs-why"}, h("summary", {text: "Pourquoi\u00a0?"}),
        rows.length ? h("div", {class: "table-scroll"}, h("table", {},
          h("thead", {}, h("tr", {}, h("th", {scope: "col", text: "Ce qui est comparé"}), h("th", {scope: "col", class: "num", text: "Toi"}), h("th", {scope: "col", class: "num", text: ctx.rival || "En face"}))),
          h("tbody", {}, ...rows.map(r => h("tr", {}, h("th", {scope: "row", text: r.label}), h("td", {class: "num", text: r.me}), h("td", {class: "num", text: r.rival})))))) : null,
        axis.note ? h("p", {class: "small", text: axis.note}) : null,
        axis.do && M.level && LEVEL[M.level.from] ? h("p", {class: "small muted", text: LEVEL[M.level.from]}) : null,
        rule ? ruleLink(rule) : null, ctx.detail && axis.tab ? h("a", {class: "rule-link small", href: link(axis.tab), text: "Voir les preuves"}) : null);
    }
    const ghost = () => h("div", {class: "rs-ghost", "aria-hidden": "true"}, h("i"), h("i"), h("i"));

    function hero(M, wait) {
      const A = M.main;
      stopMap();
      picked = 0;
      if (!A && wait) return [h("div", {class: "rs-axis"}, h("p", {class: "rs-kicker", text: "À travailler en priorité"}), ghost())];
      if (!A && !M.why) return [];
      const moments = (A && A.moments || []).slice(0, 3), buttons = [], caption = h("p", {class: "rs-caption", "aria-live": "polite"});
      const read = h("button", {class: "rs-read", text: "Lire ce passage", onclick: () => {
        if (map.playing) { map.stop(); return; }
        const q = map.current;
        read.textContent = "Arrêter";
        map.play(q.from, q.to, 8);
      }});
      const box = h("div", {class: "rs-map"});
      const at = (m, i) => {
        const sc = sceneOf(m);
        picked = i;
        buttons.forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
        caption.textContent = tidy(m.text || (sc ? fmt(sc.t) + ", " + sc.title + "." : m.plain || fmt(m.t)));
        const drawn = map.scene(sc || {t: m.t, paths: [ctx.map.me, ctx.map.rival].filter(Boolean), stops: [], marks: []});
        box.classList.toggle("bare", !drawn);
        read.hidden = !drawn;
      };
      for (const [i, m] of moments.entries()) {
        buttons.push(ctx.map ? h("button", {class: "rs-time", "aria-pressed": "false", title: "Voir cet instant sur la carte", text: fmt(m.t), onclick: () => at(m, i)})
          : h("span", {class: "rs-time tag", text: fmt(m.t)}));
      }
      const left = h("div", {class: "rs-axis" + (A && A.more ? " rs-held" : "")}, h("p", {class: "rs-kicker", text: A ? (A.more ? "Réussi cette fois" : A.kicker || "À travailler en priorité") : "Pas d'axe pour cette partie"}),
        A ? h("h2", {}, h("mark", {text: tidy(A.title)})) : h("p", {class: "rs-reason", text: M.why}),
        A && A.why ? h("p", {class: "rs-reason", text: tidy(A.why)}) : null, A ? advice(A.do) : null,
        buttons.length > 1 ? h("div", {class: "rs-times", role: "group", "aria-label": "Les moments à revoir"}, ...buttons) : null, A ? why(A, M) : null);
      // Sans moment daté, la carte montre la scène la plus parlante : celle de l'axe, sinon celle d'un point du dessous.
      const first = moments[0] || [A && ctx.scenes.find(q => (q.steps || []).includes(A.id)), ...M.good.concat(M.bad).map(p => p.scene && ctx.scenes.find(q => q.id === p.scene)), ctx.scenes[0]]
        .filter(Boolean).map(q => ({t: q.t, scene: q.id, text: fmt(q.t) + ", " + q.title + "."}))[0];
      if (!ctx.map || !first) return [left];
      map = JD.carte(box, ctx.map);
      map.options({onStop: () => { read.textContent = "Lire ce passage"; }});
      at(first, 0);
      return [left, h("div", {class: "rs-scene"}, box, h("div", {class: "rs-under"}, caption, read))];
    }
    function also(axis, M) {
      return h("details", {class: "rs-second"}, h("summary", {}, h("span", {text: "Aussi\u00a0: "}), tidy(axis.title)),
        axis.why ? h("p", {text: tidy(axis.why)}) : null, advice(axis.do),
        ctx.detail && (axis.moments || []).length ? h("ul", {class: "rs-links"}, ...axis.moments.map(m => h("li", {}, h("a", {href: link(axis.tab, m.scene), text: tidy(m.text)})))) : null, why(axis, M));
    }

    // ---- ce qui va, ce qui coince ; où tu en es
    function column(title, kind, items, wait) {
      if (!items.length && !wait) return null;
      return h("div", {}, h("h2", {text: title}), items.length ? h("ul", {}, ...items.map(p => h("li", {}, sign(kind),
        ctx.detail && (p.tab || p.scene) ? h("a", {href: link(p.tab || "moments", p.scene), text: tidy(p.text)}) : h("span", {text: tidy(p.text)})))) : ghost());
    }
    function steps(M) {
      if (!M.ladder.length && !M.progress.length) return [];
      const row = M.ladder.map(q => {
        const [word, sym] = STATES[q.state] || STATES.non_mesure, now = q.state === "en_cours";
        return h("li", {class: "st-" + q.state, title: q.name + " : " + word, "aria-current": now ? "step" : null},
          h("b", {"aria-hidden": "true", text: sym || String(q.n)}), now ? h("span", {}, q.name, h("small", {text: word})) : h("span", {class: "sr", text: q.name + " : " + word}));
      });
      return [h("h2", {text: "Où tu en es"}), row.length ? h("ol", {class: "rs-ladder"}, ...row) : null,
        ...M.progress.map(t => h("p", {text: tidy(t)})),
        row.length ? h("details", {class: "rs-all"}, h("summary", {text: "Voir toutes les étapes"}), h("ol", {}, ...M.ladder.map(q => h("li", {},
          h("strong", {text: q.name}), " : " + (STATES[q.state] || STATES.non_mesure)[0].toLowerCase() + (q.text ? ", " + q.text : "") + "."))), ruleLink("echelle", "Pourquoi cet ordre ?")) : null];
    }
    function fold(title, rows) {
      return rows.length ? h("details", {}, h("summary", {text: title}), h("ul", {}, ...rows.map(r => h("li", {text: tidy(r.text)})))) : null;
    }

    // ---- l'attente : premier jet, puis partie complète
    // `moved` : la partie de ce premier jet a été enregistrée  ; `done` : il y en a plus à lire (les chiffres de fin, puis l'analyse).
    function wait({done, moved}) {
      let misses = 0;
      const look = async () => {
        const id = ctx.id;
        let told = null;
        try { told = await api("/api/brief/" + encodeURIComponent(id)); } catch (e) { told = null; }
        if (!alive || ctx.id !== id) return;             // on a changé de page entre-temps
        if (!told || !told.brief) {
          if (++misses < 20) timer = setTimeout(look, EVERY);          // un trou : on garde ce qui est lu
          return;
        }
        misses = 0;
        // La partie est enregistrée : on passe à elle. Pas pendant une partie : ce sera au retour.
        if (told.brief.full && told.brief.full !== id) {
          if (!playingNow()) { moved(told.brief.full); return; }
        } else if (told.stage !== ctx.told.stage) { done(); return; }
        else draw(Object.assign({}, ctx, {told}));
        if (told.brief.pending || told.brief.full) timer = setTimeout(look, EVERY);
      };
      clearTimeout(timer);
      timer = setTimeout(look, EVERY);
    }
    function stopMap() { if (map) map.destroy(); map = null; }
    function stop() { alive = false; clearTimeout(timer); stopMap(); shown.delete("hero"); }
    return {root, draw, wait, stop};
  }

  // ================================================================= Avancé, onglet Bilan : chaque domaine, partie après partie
  const day = ts => ts ? new Date(ts * 1000).toLocaleDateString("fr-FR", {day: "numeric", month: "short"}) : "";
  const won = g => g.win === true ? "victoire" : g.win === false ? "défaite" : "résultat non connu";
  function dots(P, key) {
    return h("ol", {class: "rs-dots"}, ...P.games.map(g => {
      const kind = g.marks[key] || "none";
      const words = [g.now ? "Cette partie" : day(g.created), g.champion_name + (g.rival_name ? " contre " + g.rival_name : ""),
        won(g), MARKS[kind][2]].filter(Boolean).join(", ");
      const kids = [sign(kind), h("span", {class: "sr", text: words})];
      return h("li", {class: g.now ? "now" : null, title: words}, g.id && !g.now ? h("a", {href: "#/d/" + g.id}, ...kids) : h("span", {}, ...kids));
    }));
  }
  resume.domains = told => {
    const D = told && told.brief && told.brief.details, P = told && told.progress;
    if (!D || !(D.points || []).length) return null;
    return h("section", {class: "card"}, h("div", {class: "row between"}, h("h2", {text: "Domaine par domaine"}), ruleLink("bref")),
      h("ul", {class: "rs-points"}, ...D.points.map(p => h("li", {}, sign(p.mark),
        h("div", {}, h("p", {}, h("strong", {text: p.label}), h("span", {class: "sr", text: " : " + (MARKS[p.mark || "none"] || MARKS.none)[2]}),
          p.habit ? h("span", {class: "tag", text: "d'habitude : " + p.habit}) : null),
        h("p", {class: "muted", text: p.text || "Pas mesuré dans cette partie."})),
        P && P.domains.some(d => d.key === p.domain) ? dots(P, p.domain) : null))),
      P ? h("p", {class: "small muted", text: "À droite, tes dernières parties, de la plus ancienne à celle-ci. ✓ bien, × à travailler, = à égalité, · pas mesuré."}) : null,
      P && P.profile ? h("p", {class: "small", text: P.profile}) : null);
  };
  resume.sign = sign;
  return resume;
})();
