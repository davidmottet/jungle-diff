"use strict";
// La page « Ton style de jeu » : ce qui revient d'une partie à l'autre. Script classique, chargé après app.js, dont il
// reprend les fonctions (h, s, put, api, fmt, face, ruleLink…). Toutes les phrases viennent du serveur : rien n'est recalculé ici.
const styleFilter = {role: "jungle", champion: ""};      // gardé quand on ouvre une partie puis qu'on revient

function renderStyle() {
  let alive = true, asked = 0;
  const cleanups = [];
  stopView = () => { alive = false; cleanups.forEach(f => f()); hideTip(); };
  const body = h("div", {class: "stack st-body"}, h("p", {class: "muted", text: "Lecture de tes parties…"}));
  const filters = h("div", {class: "filters st-filters"});
  put($app, h("div", {class: "st-page"},
    h("a", {class: "st-back", href: "#/", text: "← Retour"}),
    h("div", {class: "st-head"}, h("h1", {text: "Ton style de jeu"}), filters), body));
  window.scrollTo(0, 0);
  load();

  async function load() {
    const turn = ++asked;
    let data;
    try {
      data = await api("/api/style?role=" + encodeURIComponent(styleFilter.role)
        + (styleFilter.champion ? "&champion=" + encodeURIComponent(styleFilter.champion) : ""));
    } catch (e) { data = null; }
    if (!alive || turn !== asked) return;
    hideTip();
    if (!data || !data.style || !data.games) {
      put(body, h("section", {class: "card"}, h("h2", {text: "Tes parties n'ont pas pu être lues"}),
        h("p", {text: NO_ANSWER}),
        h("button", {text: "Réessayer", onclick: load})));
      return;
    }
    // Le champion choisi n'a plus de partie (débrief supprimé, autre rôle) : on revient à tous les champions.
    if (styleFilter.champion && !data.filters.champions.some(c => c.champion === styleFilter.champion)) {
      styleFilter.champion = "";
      load();
      return;
    }
    drawFilters(data.filters);
    draw(data);
  }

  // ---- filtres
  function drawFilters(F) {
    const change = (key, value) => {
      styleFilter[key] = value;
      load();
    };
    const back = filters.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    const role = (key, label, n) => h("button", {"data-key": "role-" + key, "aria-pressed": String(F.role === key),
      text: label + " (" + n + ")", onclick: () => change("role", key)});
    put(filters, F.total === 0 ? null : [
      h("div", {class: "segmented", role: "group", "aria-label": "Rôle joué"},
        role("jungle", "Parties en jungle", F.jungle), role("all", "Tous les rôles", F.total)),
      F.champions.length > 1 ? h("label", {class: "st-champ"}, h("span", {class: "filter-label", text: "Champion"}),
        h("select", {"data-key": "champion", onchange: e => change("champion", e.target.value)},
          h("option", {value: "", text: "Tous"}),
          ...F.champions.map(c => h("option", {value: c.champion, selected: c.champion === F.champion, text: c.champion_name + " (" + c.games + ")"})))) : null]);
    const again = back && [...filters.querySelectorAll("[data-key]")].find(el => el.dataset.key === back);
    if (again) again.focus();
  }

  // ---- outils de la page
  function draw(data) {
    const S = data.style, G = data.games;
    const mark = (kind, sym) => h("span", {class: "mark " + kind, "aria-hidden": "true", text: sym});
    const day = ts => ts ? new Date(ts * 1000).toLocaleDateString("fr-FR", {day: "numeric", month: "short"}) : "";
    const num = v => known(v) ? v.toLocaleString("fr-FR", {maximumFractionDigits: 1}) : "–";
    const won = g => g.win === true ? "victoire" : g.win === false ? "défaite" : "résultat non connu";
    const versus = g => g.champion_name + (g.rival_name ? " contre " + g.rival_name : "");
    const href = i => "#/d/" + G[i].id;
    const kda = k => k ? k.map(num).join(" / ") : "–";
    const result = g => g.win === null ? h("span", {class: "muted", text: "–"})
      : h("span", {class: "verdict"}, mark(g.win ? "ok" : "bad", g.win ? "✓" : "×"), g.win ? "Victoire" : "Défaite");
    const link = i => h("a", {class: "st-game", href: href(i)}, versus(G[i]), h("span", {class: "muted", text: " · " + [day(G[i].created), won(G[i])].filter(Boolean).join(" · ")}));
    const grid = (heads, rows, cls) => h("div", {class: "table-scroll"}, h("table", {class: cls || null},
      h("thead", {}, h("tr", {}, ...heads.map((t, i) => h("th", {scope: "col", class: i ? "num" : null, text: t})))),
      h("tbody", {}, ...rows.map(r => h("tr", {}, ...r.map((c, i) => h(i ? "td" : "th", i ? {class: "num"} : {scope: "row"}, c)))))));
    const kit = {S, G, mark, day, num, versus, won, href, kda, result, link, grid};

    if (!S.games) { put(body, emptyCard(data), skippedCard(data)); return; }
    if (!S.enough) { put(body, fewCard(kit), championCard(kit), gamesCard(kit), skippedCard(data)); return; }
    put(body, portrait(kit), priorityCard(kit), axesCard(kit), habitsCard(kit),
      h("div", {class: "st-two"}, contrastCard(kit), trendCard(kit)), championCard(kit), gamesCard(kit), skippedCard(data));
  }

  // ---- rien, ou trop peu de parties
  function emptyCard(data) {
    const others = data.filters.total;
    return h("section", {class: "card"}, h("h2", {text: others ? "Aucune partie en jungle pour l'instant" : "Pas encore de partie à compter"}),
      others ? h("p", {text: "Tu as " + plural(others, "partie analysée", "parties analysées") + " dans un autre rôle. Choisis « Tous les rôles » pour la voir."})
        : h("p", {text: "Cette page compare tes parties entre elles. Il en faut au moins " + data.style.least + ", analysées, où tu as dit quel joueur tu es."}),
      h("p", {}, h("a", {class: "button", href: "#/", text: SITE ? "Voir mes parties" : "Capturer un replay"})),
      ruleLink("style", "Quelles parties comptent ?"));
  }
  function skippedCard(data) {
    const rows = data.skipped || [];
    if (!rows.length) return null;
    return h("details", {class: "card fold"}, h("summary", {}, h("h2", {text: "Parties laissées de côté"}), h("span", {class: "count", text: String(rows.length)})),
      h("ul", {class: "st-list"}, ...rows.map(r => h("li", {}, h("a", {class: "st-game", href: "#/d/" + r.id, text: (r.champion_name || "Partie") + (r.created ? " du " + fmtDate(r.created) : "")}),
        h("div", {class: "small muted", text: r.text})))));
  }
  function figures(kit) {
    const {S, num, kda} = kit, f = S.figures, unknown = S.games - S.wins - S.losses;
    const fig = (label, value, title) => h("div", {class: "fig"}, h("dt", {text: label, title: title || null}), h("dd", {text: value}));
    return h("dl", {class: "figs"},
      fig("Parties", String(S.games)),
      fig("Résultats", plural(S.wins, "victoire", "victoires") + ", " + plural(S.losses, "défaite", "défaites") + (unknown ? ", " + plural(unknown, "non connu", "non connus") : "")),
      fig("Score médian", kda(f.kda), "éliminations / morts / assistances"),
      fig("Participation", known(f.kp) ? pct(f.kp) : "–"),
      fig("Farm", known(f.farm) ? num(f.farm) + " /min" : "–"),
      fig("Or", known(f.gpm) ? num(Math.round(f.gpm)) + " /min" : "–"));
  }
  function fewCard(kit) {
    const {S} = kit, left = S.least - S.games;
    return h("section", {class: "card"}, h("h2", {text: "Trop peu de parties pour parler de style"}),
      h("p", {class: "st-count"}, h("span", {class: "pips", "aria-hidden": "true"}, ...Array.from({length: S.least}, (_, i) => h("i", {class: i < S.games ? "on" : null}))),
        plural(S.games, "partie", "parties") + " sur " + S.least + (styleFilter.champion ? " avec ce champion" : "")),
      h("p", {text: "Avec si peu de parties, une seule mauvaise suffit à tout changer. " + (left > 1 ? "Encore " + left + ", et cette page dira ce qui revient." : "Encore une, et cette page dira ce qui revient.")
        + " En attendant, voici tes chiffres bruts."}),
      figures(kit), h("p", {class: "small muted st-note", text: "Médianes : la moitié de tes parties sont au-dessus, l'autre moitié en dessous."}));
  }

  // ---- le portrait
  function portrait(kit) {
    const {S} = kit, P = S.portrait;
    return h("section", {class: "st-portrait", "aria-label": "Ton portrait"},
      h("h2", {class: "say", text: P.text}),
      P.rest || P.way ? h("p", {class: "st-way", text: [P.rest, P.way].filter(Boolean).join(" ")}) : null,
      figures(kit),
      h("div", {class: "row st-under"}, h("span", {class: "small muted", text: "Score, participation, farm et or : médianes de ces parties."}), ruleLink("style")));
  }

  // ---- à travailler en premier
  function priorityCard(kit) {
    const {S, G, versus, day, href, result} = kit, P = S.priority;
    if (!P.found) {
      return h("section", {class: "card"}, h("h2", {text: "À travailler en premier"}),
        h("p", {class: "headline", text: "Rien ne ressort assez pour en faire une priorité."}),
        h("p", {class: "muted", text: P.followed ? "Aucun des " + P.followed + " points suivis ne revient dans assez de tes parties. Ce n'est pas un défaut : c'est que tes parties se suivent sans se ressembler."
          : "Il manque trop de données dans ces parties pour suivre quoi que ce soit."}), ruleLink("style", "Comment la priorité est choisie ?"));
    }
    const proof = r => {
      const g = G[r.i];
      return h("li", {}, h("a", {class: "st-proof", href: href(r.i)}, face(g.id, g.champion, g.champion_name, "small"),
        h("span", {class: "st-proof-text"}, h("strong", {text: versus(g)}), h("span", {class: "small muted"}, day(g.created), " · ", kit.won(g)),
          h("span", {class: "small", text: r.note + (r.times.length ? " : à " + list(r.times.map(fmt)) : "")})),
        h("span", {class: "st-go", "aria-hidden": "true", text: "→"})));
    };
    return h("section", {class: "card st-priority"},
      h("div", {class: "st-main"}, h("h2", {text: "À travailler en premier"}),
        h("p", {class: "st-title"}, h("mark", {text: P.title})),
        h("p", {class: "st-lead", text: P.text}),
        P.recent ? h("p", {class: "st-count"}, h("span", {class: "pips", "aria-hidden": "true"}, ...Array.from({length: P.recent[1]}, (_, i) => h("i", {class: i < P.recent[0] ? "on" : null}))),
          "Dans tes " + P.recent[1] + " dernières parties : " + (P.recent[0] ? P.recent[0] + " fois" : "aucune fois")) : null,
        h("p", {class: "st-look"}, h("strong", {text: "À regarder dans le replay. "}), P.look),
        h("p", {class: "small muted", text: "C'est, sur les " + P.followed + " points suivis, celui qui revient dans la plus grande part de tes parties."}), ruleLink("style", "Comment la priorité est choisie ?")),
      h("div", {class: "st-proofs"}, h("h3", {text: P.proofs.length > 1 ? "Les parties où c'est le plus marqué" : "La partie où c'est le plus marqué"}), h("ul", {}, ...P.proofs.map(proof))));
  }

  // ---- face à l'autre
  const VERDICT = {ahead: ["ok", "✓", "le plus souvent devant"], behind: ["bad", "×", "le plus souvent derrière"], mixed: ["unknown", "=", "partagé"]};
  function axesCard(kit) {
    const {S, mark} = kit;
    if (!S.axes.length) {
      return h("section", {class: "card"}, h("h2", {text: "Face à " + S.rival}),
        h("p", {text: "Aucune de ces parties n'a ses chiffres de fin de partie. Ils viennent du fichier du replay : " + (SITE ? "sur ton Mac, " : "") + "télécharge-le à nouveau dans le client, puis " + (SITE ? "renvoie la partie depuis l'appli." : "relance l'analyse.")}));
    }
    const most = Math.max(...S.axes.map(a => Math.max(a.ahead, a.behind, 1)));
    const chart = h("div", {class: "chart st-chart"}), about = h("p", {class: "small muted", "aria-live": "polite"}), twin = h("div");
    const buttons = {};
    const first = S.axes.find(a => S.portrait.behind.includes(a.key)) || S.axes.find(a => S.portrait.ahead.includes(a.key)) || S.axes[0];
    let now = first;
    const pick = a => {
      now = a;
      for (const [key, el] of Object.entries(buttons)) {
        el.setAttribute("aria-pressed", String(key === a.key));
        el.closest("li").classList.toggle("on", key === a.key);
      }
      drawGames(kit, a, chart, about, twin);
    };
    const bar = (n, side) => h("span", {class: "st-half " + side}, h("i", {style: {width: "calc((100% - 34px) * " + (n / most).toFixed(4) + ")"}}), h("b", {text: String(n)}));
    const rows = S.axes.map(a => {
      const v = VERDICT[a.verdict];
      const row = h("li", {}, h("div", {class: "st-name"},
          buttons[a.key] = h("button", {class: "gap-link", "aria-pressed": "false", title: "Voir partie par partie", text: a.label, onclick: () => pick(a)}),
          v ? h("span", {class: "verdict"}, mark(v[0], v[1]), v[2]) : h("span", {class: "small muted", text: "trop peu de parties connues"})),
        h("div", {class: "st-bars", role: "img", "aria-label": "derrière dans " + a.behind + ", devant dans " + a.ahead + ", à égalité dans " + a.even + ", sur " + a.n + " parties"}, bar(a.behind, "behind"), bar(a.ahead, "ahead")),
        h("div", {class: "st-gap"}, h("span", {text: a.gap_text}), h("span", {class: "small muted", text: (a.even ? a.even + " à égalité, " : "") + "sur " + plural(a.n, "partie", "parties")})));
      return row;
    });
    const card = h("section", {class: "card"}, h("div", {class: "row between"}, h("h2", {text: "Face à " + S.rival}), ruleLink("style")),
      h("p", {class: "muted st-intro", text: "Dans chaque partie, ton chiffre est comparé à celui de " + S.rival + " de cette partie-là. L'écart donné est la médiane. Aucune moyenne de rang là-dedans."}),
      h("ul", {class: "st-axes"},
        h("li", {class: "st-axes-head", "aria-hidden": "true"}, h("span"), h("div", {class: "st-bars"}, h("span", {text: "parties où tu es derrière"}), h("span", {text: "parties où tu es devant"})), h("span", {text: "écart habituel"})), ...rows),
      h("div", {class: "st-by-game"}, about, chart, h("details", {class: "twin"}, h("summary", {text: "Voir le tableau"}), twin)));
    let width = 0;
    const watch = new ResizeObserver(() => { if (chart.clientWidth && chart.clientWidth !== width) { width = chart.clientWidth; drawGames(kit, now, chart, about, twin, true); } });
    watch.observe(chart);
    cleanups.push(() => watch.disconnect());
    pick(first);
    return card;
  }

  const SIDE_TEXT = {ahead: "devant", behind: "derrière", even: "à égalité"};
  // Un même chiffre, partie par partie : vers le haut quand tu es devant, vers le bas quand tu es derrière.
  function drawGames(kit, a, box, about, twin, onlyChart) {
    const {G, versus, day, won, href, result, grid} = kit;
    const LIMIT = 40, rows = a.games.slice(-LIMIT);
    const scale = a.unit === "%" ? 100 : 1, up = r => (a.lower ? -1 : 1) * r.gap * scale;
    const W = Math.max(300, box.clientWidth || 800), H = 210, left = 52, right = 8, top = 24, bottom = 34;
    const reach = Math.max(...rows.map(r => Math.abs(up(r))), 1e-6), step = Math.max(Number.isInteger(reach) && reach < 2 ? 1 : 0, niceStep(reach / 2));
    const hi = rows.some(r => up(r) > 0) ? Math.max(step, Math.ceil(Math.max(...rows.map(up)) / step - 1e-9) * step) : step;
    const lo = rows.some(r => up(r) < 0) ? Math.min(-step, Math.floor(Math.min(...rows.map(up)) / step + 1e-9) * step) : -step;
    const y = v => top + (hi - v) / (hi - lo) * (H - top - bottom), slot = (W - left - right) / rows.length, wide = Math.min(24, Math.max(3, slot - 4));
    const tick = v => Math.abs(v).toLocaleString("fr-FR", {maximumFractionDigits: 2}) + (a.unit === "%" ? " pts" : "");
    const root = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": a.label + ", partie par partie : devant dans " + a.ahead + ", derrière dans " + a.behind + ", à égalité dans " + a.even + ". Le détail est dans le tableau."});
    for (let v = lo; v <= hi + step / 2; v += step) {
      const zero = Math.abs(v) < step / 2;
      root.append(s("line", {x1: left, x2: W - right, y1: y(v), y2: y(v), stroke: cssVar(zero ? "--axis" : "--grid"), "stroke-width": 1}));
      root.append(s("text", {x: left - 8, y: y(v) + 4, "text-anchor": "end", class: "tick", text: zero ? "0" : tick(v)}));
    }
    root.append(s("text", {x: left, y: 13, text: "↑ tu es devant"}), s("text", {x: left, y: H - bottom + 14, text: "↓ tu es derrière"}));
    root.append(s("text", {x: W - right, y: 13, "text-anchor": "end", text: slot >= 12 ? "V : victoire, D : défaite" : ""}));
    const color = {ahead: cssVar("--accent"), behind: cssVar("--critical"), even: cssVar("--neutral")};
    rows.forEach((r, k) => {
      const g = G[r.i], x = left + slot * k + (slot - wide) / 2, v = up(r), tall = Math.abs(y(v) - y(0)), round = Math.min(4, wide / 2, tall);
      const y0 = y(0), y1 = y(v), d = v >= 0 ? -1 : 1;
      root.append(tall < 1 ? s("circle", {cx: x + wide / 2, cy: y0, r: Math.min(4, wide / 2), fill: color.even})
        : s("path", {fill: color[r.side], d: `M${x} ${y0}V${y1 - d * round}Q${x} ${y1} ${x + round} ${y1}H${x + wide - round}Q${x + wide} ${y1} ${x + wide} ${y1 - d * round}V${y0}Z`}));
      if (slot >= 12 && g.win !== null) root.append(s("text", {x: x + wide / 2, y: H - 4, "text-anchor": "middle", class: "st-vd", text: g.win ? "V" : "D"}));
      const tip = e => showTip(e.clientX, e.clientY, [h("div", {class: "t-head", text: versus(g)}),
        tipRow(color[r.side], h("strong", {text: r.text}), " · " + SIDE_TEXT[r.side]),
        h("div", {class: "t-note", text: [day(g.created), won(g)].filter(Boolean).join(" · ") + ". Clique pour ouvrir."})]);
      root.append(s("rect", {x: left + slot * k, y: 0, width: slot, height: H, class: "st-hit", onpointermove: tip, onpointerleave: hideTip, onclick: () => { location.hash = href(r.i).slice(1); }}));
    });
    put(box, root);
    if (onlyChart) return;
    put(about, h("strong", {text: a.label}), ", partie par partie, de la plus ancienne à la plus récente"
      + (a.games.length > LIMIT ? " (les " + LIMIT + " dernières)" : "") + "." + (a.even ? " En gris : à égalité." : ""));
    const cell = v => a.unit === "%" ? pct(v) : v.toLocaleString("fr-FR", {maximumFractionDigits: 2});
    const both = known(a.mine);
    put(twin, grid(["Partie", ...(both ? ["Toi", "En face"] : []), "Écart", "Tu es", "Résultat"], [...a.games].reverse().map(r =>
      [h("a", {class: "st-game", href: href(r.i)}, versus(G[r.i]), h("span", {class: "muted", text: " · " + day(G[r.i].created)})), ...(both ? [cell(r.a), cell(r.b)] : []), r.text, SIDE_TEXT[r.side], result(G[r.i])]), "st-table"));
  }

  // ---- habitudes et moments perdus
  const GROUPS = [["start", "Le début de partie"], ["lanes", "Tes passages en lane et en jungle adverse"], ["deaths", "Tes morts"], ["gold", "Ton or"], ["moments", "Les moments perdus"]];
  function habitsCard(kit) {
    const {S, link} = kit;
    const one = x => h("li", {}, h("details", {class: "st-habit"}, h("summary", {}, h("span", {}, ...emph(x.text))),
      h("div", {class: "st-links"}, ...x.games.slice().reverse().slice(0, 12).map(link), x.games.length > 12 ? h("span", {class: "small muted", text: "et " + plural(x.games.length - 12, "autre", "autres")}) : null)));
    const groups = GROUPS.map(([key, title]) => [title, S.habits.filter(x => x.group === key)]).filter(g => g[1].length);
    return h("section", {class: "card"}, h("div", {class: "row between"}, h("h2", {text: "Tes habitudes"}), ruleLink("style", "À partir de quand c'est une habitude ?")),
      h("div", {class: "st-habits"},
        h("div", {}, groups.length ? groups.map(([title, rows]) => h("div", {class: "st-group"}, h("h3", {text: title}), h("ul", {class: "st-list"}, ...rows.map(r => r.games.length ? one(r) : h("li", {class: "st-plain"}, ...emph(r.text))))))
          : h("p", {class: "muted", text: "Aucune habitude ne revient dans assez de parties pour être annoncée."}),
          S.varies.length ? h("div", {class: "st-group"}, h("h3", {text: "Ce qui change d'une partie à l'autre"}), h("ul", {class: "st-list st-varies"}, ...S.varies.map(v => h("li", {text: v.text})))) : null),
        lostBox(S.lost)));
  }
  function lostBox(L) {
    if (!L) return null;
    const most = Math.max(...L.rows.map(r => r.count));
    return h("div", {class: "st-lost"}, h("h3", {text: "Où tu es quand ton équipe perd un moment"}),
      h("p", {class: "small muted", text: plural(L.total, "moment perdu", "moments perdus") + " dans " + plural(L.n, "partie", "parties") + " : combats, objectifs et tourelles."}),
      h("ul", {}, ...L.rows.map(r => h("li", {}, h("span", {class: "st-lost-name", text: r.label}),
        h("span", {class: "st-lost-bar"}, h("i", {style: {width: "calc((100% - 92px) * " + (r.count / most).toFixed(4) + ")"}}), h("b", {}, String(r.count), h("span", {class: "muted", text: " (" + pct(r.share) + ")"})))))),
      L.won_total ? h("p", {class: "small", text: "À l'inverse, tu es dans le coup dans " + L.won_there + " des " + plural(L.won_total, "moment gagné", "moments gagnés") + " (" + pct(L.won_there / L.won_total) + ")."}) : null,
      ruleLink("moments", "Qu'est-ce qu'un moment ?"));
  }

  // ---- victoires et défaites, tendance
  const splitTable = (kit, heads, rows) => rows.length ? h("details", {class: "twin"}, h("summary", {text: "Tous les chiffres comparés"}),
    kit.grid(heads, rows.map(r => [r.label + (r.clear ? " *" : ""), r.a, r.b]), "st-table"), h("p", {class: "small muted", text: "Médianes. * La différence est assez nette pour être écrite plus haut."})) : null;
  function contrastCard(kit) {
    const C = kit.S.contrast;
    const head = h("h2", {text: "Quand tu perds, quand tu gagnes"});
    if (!C.enough) {
      return h("section", {class: "card"}, head, h("p", {text: "Il faut au moins " + C.least + " victoires et " + C.least + " défaites pour comparer. Ici : " + plural(C.wins, "victoire", "victoires") + " et " + plural(C.losses, "défaite", "défaites") + "."}));
    }
    return h("section", {class: "card"}, head,
      C.lines.length ? h("ul", {class: "st-list"}, ...C.lines.map(l => h("li", {class: "st-plain"}, ...emph(l.text))))
        : h("p", {text: "Aucun des chiffres suivis ne sépare nettement tes victoires de tes défaites."}),
      h("p", {class: "small muted st-note", text: plural(C.losses, "défaite", "défaites") + ", " + plural(C.wins, "victoire", "victoires") + ". Ça dit ce qui va avec tes défaites, pas ce qui les provoque."}),
      splitTable(kit, ["Chiffre", "Défaites", "Victoires"], C.rows));
  }
  function trendCard(kit) {
    const T = kit.S.trend, head = h("h2", {text: "En ce moment"});
    if (!T.enough) return h("section", {class: "card"}, head, h("p", {text: "Il faut au moins " + T.least + " parties pour comparer les dernières aux précédentes."}));
    const score = r => r[0] + " V, " + r[1] + " D";
    const word = l => l.better === null ? null : h("span", {class: "verdict"}, kit.mark(l.better ? "ok" : "bad", l.up ? "↑" : "↓"), l.better ? "mieux" : "moins bien");
    return h("section", {class: "card"}, head,
      T.lines.length ? h("ul", {class: "st-list"}, ...T.lines.map(l => h("li", {class: "st-plain"}, ...emph(l.text), " ", word(l))))
        : h("p", {text: "Rien n'a nettement bougé dans tes " + T.recent + " dernières parties par rapport aux " + T.before + " d'avant."}),
      h("p", {class: "small muted st-note", text: "Résultats : " + score(T.recent_result) + " sur les " + T.recent + " dernières ; " + score(T.before_result) + " sur les " + T.before + " d'avant."}),
      splitTable(kit, ["Chiffre", "Dernières", "Avant"], T.rows));
  }

  // ---- par champion, et la liste des parties
  function championCard(kit) {
    const {S, G, num, kda, grid} = kit;
    if (S.champions.length < 2) return null;
    return h("section", {class: "card"}, h("h2", {text: "Par champion"}),
      grid(["Champion", "Parties", "Victoires", "Défaites", "Score", "Participation", "Farm /min", "Or /min"], S.champions.map(c => [
        h("span", {class: "st-face"}, face(G[c.last].id, c.champion, c.champion_name, "tiny"), c.champion_name),
        String(c.games), String(c.wins), String(c.losses), kda(c.kda), known(c.kp) ? pct(c.kp) : "–", num(c.farm), known(c.gpm) ? num(Math.round(c.gpm)) : "–"]), "st-table"),
      h("p", {class: "small muted st-note", text: "Score, participation, farm et or : médianes. Sur deux ou trois parties, ces chiffres disent surtout comment ces parties-là se sont passées."}));
  }
  function gamesCard(kit) {
    const {G, day, versus, href, kda, result, grid} = kit;
    return h("details", {class: "card fold"}, h("summary", {}, h("h2", {text: "Les parties comptées"}), h("span", {class: "count", text: String(G.length)})),
      grid(["Partie", "Capturée le", "Durée", "Score", "Résultat"], G.map((g, i) => [h("a", {class: "st-game", href: href(i), text: versus(g)}), day(g.created) || "–", fmt(g.length), kda(g.kda), result(g)]).reverse(), "st-table"));
  }
}
