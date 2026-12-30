"use strict";

// L'accueil du site : ton style de jeu en deux phrases, puis la liste de tes parties.
// Chargé après app.js, dont il réutilise les fonctions (h, put, api, face, fmt, known, plural…).
(() => {
const ROLES = {TOP: "top", JUNGLE: "jungle", MIDDLE: "mid", BOTTOM: "ADC", UTILITY: "support"};
const TAGS = {waiting: "Analyse en cours", running: "Analyse en cours", failed: "Analyse ratée"};
const SOON = 3000, LATER = 20000;                    // ms entre deux regards sur la liste
const view = {champion: "", win: "", page: 1};       // gardé quand on revient d'un débrief
const notNow = new Set();                            // parties pour lesquelles « Qui étais-tu ? » attendra

async function renderSiteHome() {
  let alive = true, turn = 0, timer = null, last = "", listed = "", waiting = 0;
  stopView = () => { alive = false; clearTimeout(timer); };
  document.title = "Jungle Diff";
  const preview = h("section", {class: "card lead style-preview", hidden: true, "aria-label": "Ton style de jeu"});
  const who = h("div", {hidden: true});
  const trend = h("p", {class: "site-trend", hidden: true});
  const list = h("div", {class: "sessions"});
  const status = h("p", {class: "small muted", role: "status"});
  const champion = h("select", {"aria-label": "Champion",
      onchange: () => { view.champion = champion.value; view.page = 1; load(); }});
  const win = h("select", {"aria-label": "Résultat", onchange: () => { view.win = win.value; view.page = 1; load(); }},
    h("option", {value: "", text: "Victoires et défaites"}), h("option", {value: "1",
        text: "Victoires"}), h("option", {value: "0", text: "Défaites"}));
  win.value = view.win;
  const filters = h("div", {class: "row site-filters"}, champion, win);
  const pager = h("nav", {class: "row pager", "aria-label": "Pages de la liste"});
  const title = h("h1", {tabindex: "-1", text: "Tes parties"});
  const games = h("section", {class: "card"}, h("div", {class: "row between site-list-head"}, title, filters),
      status, list, pager);
  put($app, h("p", {class: "muted", text: "Chargement de tes parties…"}));
  let shown = false;

  // La liste se tient à jour seule : vite tant qu'une analyse est en route ou qu'on attend la première partie.
  function later(data) {
    clearTimeout(timer);
    timer = setTimeout(() => (document.hidden ? later(data) : load(false, true)),
        data && data.pending ? SOON : data && data.all ? LATER : SOON);
  }

  async function load(focusTitle, quiet) {
    const mine = ++turn;
    const query = new URLSearchParams({page: view.page});
    if (view.champion) query.set("champion", view.champion);
    if (view.win) query.set("win", view.win);
    let data;
    try { data = await api("/api/games?" + query); } catch (e) { data = null; }
    if (!alive || mine !== turn) return;
    later(data && data.games ? data : null);
    if (quiet) {                                   // rien de neuf, ou un trou de réseau : on ne touche à rien
      if (!data || !data.games || JSON.stringify(data) === last) return;
    }
    if (!data || !data.games) {
      clearTimeout(timer);
      put($app, h("section", {class: "card"}, h("p", {text: "Tes parties n'ont pas pu être chargées."}),
        h("button", {text: "Réessayer", onclick: () => route()})));
      return;
    }
    last = JSON.stringify(data);
    if (!data.all) { put($app, welcome(data.devices)); return; }
    if (waiting > data.pending) loadStyle();       // une analyse vient de finir : ton style de jeu a pu changer
    waiting = data.pending;
    if (!shown) { put($app, h("div", {class: "stack site-home"}, who, trend, preview, games)); shown = true; }
    if (view.champion && !data.champions.some(c => c.champion === view.champion)) {
      view.champion = "";
      load();
      return;
    }
    view.page = data.page;
    askWho(data.games);
    const names = JSON.stringify(data.champions);
    if (names !== listed) {                        // refaire un menu ouvert le fermerait
      put(champion, h("option", {value: "", text: "Tous les champions"}),
        ...data.champions.map(c => h("option", {value: c.champion, text: c.champion_name + " (" + c.games + ")"})));
      listed = names;
    }
    champion.value = view.champion;
    // Ce qui revient d'une partie à l'autre : la phrase vient du serveur.
    trend.hidden = !(data.trend && data.trend.text);
    trend.textContent = trend.hidden ? "" : (data.trend.short || data.trend.text).replace(/(\d) /g, "$1\u00a0");
    status.textContent = view.champion || view.win ? plural(data.total, "partie", "parties") + " sur " + data.all
        : plural(data.all, "partie", "parties");
    if (data.pending) status.append(" · " + plural(data.pending, "analyse en cours", "analyses en cours"));
    const held = quiet && list.contains(document.activeElement) ? document.activeElement : null;
    put(list, ...(data.games.length ? data.games.map(row) : [h("p", {class: "empty",
        text: "Aucune partie ne correspond à ces filtres."})]));
    if (held) {                                    // le clavier reste où il était
      const same = [...list.querySelectorAll("a, button")].find(el => el.textContent === held.textContent
          && el.getAttribute("href") === held.getAttribute("href")
          && el.getAttribute("aria-label") === held.getAttribute("aria-label"));
      if (same) same.focus({preventScroll: true});
    }
    const go = step => { view.page += step; load(true); };
    pager.hidden = data.pages < 2;
    put(pager, h("button", {text: "← Récentes", disabled: data.page <= 1, onclick: () => go(-1)}),
      h("span", {class: "small muted", text: "Page " + data.page + " sur " + data.pages}),
      h("button", {text: "Anciennes →", disabled: data.page >= data.pages, onclick: () => go(1)}));
    if (focusTitle) { title.focus({preventScroll: true}); games.scrollIntoView({block: "start"}); }
  }

  // Une seule question à la fois : la partie la plus récente où personne n'est désigné.
  let asked = null;
  function askWho(rows) {
    const g = rows.find(x => x.who && !notNow.has(x.id));
    if (asked === (g ? g.id : null)) return;        // la même question reste en place, sans perdre le clavier
    // Le bouton qui vient de répondre est désactivé, et a donc déjà perdu le clavier.
    const held = who.contains(document.activeElement) || !!(who.firstElementChild && who.firstElementChild.busy);
    asked = g ? g.id : null;
    who.hidden = !g;
    put(who, g ? whoAsk(g.id, g.who, "Partie du " + fmtDate(g.created) + ", durée " + fmt(g.length)
        + ". Choisis ton champion : le débrief se fait de ton point de vue.", () => load(),
      h("p", {}, h("button", {class: "quiet", text: "Plus tard", onclick: () => { notNow.add(g.id); askWho(rows); }}))) : null);
    if (held) (g ? who.querySelector("h1") : title).focus({preventScroll: !g});
  }

  function row(g) {
    const name = g.champion_name || (g.who ? "Qui étais-tu ?" : "Partie sans joueur choisi");
    const result = g.win === true ? ["ok", "✓", "Victoire"] : g.win === false ? ["bad", "×", "Défaite"] : null;
    const bits = [fmtDate(g.created), "durée " + fmt(g.length)];
    if (ROLES[g.role]) bits.push(ROLES[g.role]);
    const m = g.moments;
    if (m && m.won + m.lost) {
      bits.push(m.won ? plural(m.won, "moment clé gagné", "moments clés gagnés") + (m.lost ? ", " + m.lost
          + (m.lost > 1 ? " perdus" : " perdu") : "") : plural(m.lost, "moment clé perdu", "moments clés perdus"));
    }
    return h("div", {class: "session" + (g.win === true ? " won" : g.win === false ? " lost" : "")},
      g.champion ? face(g.id, g.champion, g.champion_name) : h("span", {class: "face", "aria-hidden": "true",
          text: "–"}),
      h("div", {}, h("div", {class: "session-title"}, h("a", {class: "game-link", href: "#/d/" + g.id, text: name}),
          result ? h("span", {class: "verdict"}, h("span", {class: "mark " + result[0], "aria-hidden": "true",
              text: result[1]}), result[2]) : null,
          known(g.kills) ? h("span", {class: "kda", title: "éliminations / morts / assistances",
              "aria-label": g.kills + " éliminations, " + g.deaths + " morts, " + g.assists + " assistances", role: "img"},
              h("span", {class: "k", text: g.kills}), " / ", h("span", {class: "d", text: g.deaths}), " / ",
              h("span", {class: "a", text: g.assists})) : null,
          TAGS[g.analysis] ? h("span", {class: "tag" + (g.analysis === "failed" ? "" : " br-live"),
              text: TAGS[g.analysis]}) : null,
          g.simulated ? h("span", {class: "tag", text: "partie simulée"}) : null),
        h("div", {class: "small muted", text: bits.join(" · ")}),
        g.axis && g.axis.name ? h("p", {class: "session-axis small"}, "À travailler : ", h("strong", {text: g.axis.name})) : null),
      h("div", {class: "row"},
        h("button", {class: "quiet", text: "Supprimer",
            "aria-label": "Supprimer la partie : " + name + ", " + fmtDate(g.created), onclick: async e => {
          if (!confirm("Supprimer cette partie du site ?\n\n"
              + "L'appli la garde sur ton Mac et pourra l'envoyer à nouveau.")) return;
          e.target.disabled = true;
          let r;
          try { r = await api("/api/games/" + g.id + "/delete", {}); } catch (err) { r = null; }
          if (!alive) return;
          if (!r || !r.ok) {
            e.target.disabled = false;
            alert("La partie n'a pas pu être supprimée. Réessaie dans un instant.");
            return;
          }
          load(true);
          loadStyle();
        }})));
  }

  async function loadStyle() {
    let data;
    try { data = await api("/api/style"); } catch (e) { data = null; }
    if (!alive) return;
    const st = data && data.style;
    preview.hidden = !st || !st.games;
    if (preview.hidden) return;
    const link = text => h("p", {}, h("a", {class: "button", href: "#/style", text}));
    if (!st.enough) {
      const left = st.least - st.games;
      put(preview, h("h2", {text: "Ton style de jeu"}),
        h("p", {text: "Encore " + plural(left, "partie", "parties")
            + " en jungle et le site pourra dire ce qui revient d'une partie à l'autre."}),
        link("Voir les premiers chiffres"));
      return;
    }
    const work = data.axes && data.axes.follow;
    put(preview, h("h2", {text: "Ton style de jeu"}),
      st.portrait ? h("p", {class: "headline", text: st.portrait.text}) : null,
      st.portrait && st.portrait.way ? h("p", {text: st.portrait.way}) : null,
      work ? h("p", {}, h("strong", {text: "À travailler en premier : "}),
          work.name.charAt(0).toLowerCase() + work.name.slice(1) + ".") : null,
      h("p", {class: "small muted", text: "D'après " + plural(st.games, "partie", "parties")
          + " en jungle : " + plural(st.wins, "victoire", "victoires")
        + ", " + plural(st.losses, "défaite", "défaites")
        + (st.wins + st.losses < st.games ? ", " + (st.games - st.wins - st.losses) + " sans résultat connu." : ".")}),
      link("Voir tout ton style de jeu"));
  }

  load();
  loadStyle();
}

// Aucune partie : installer l'appli, puis ouvrir un replay. Une seule chose à faire à la fois.
function welcome(linked) {
  if (linked) return h("section", {class: "card lead site-welcome"}, h("h1", {text: "Ouvre un replay"}),
    h("p", {text: "Ton ordinateur est relié. Garde l'appli ouverte, puis lance le replay d'une partie dans League of Legends : "
        + "ton profil, l'historique, puis la flèche à côté de la partie."}),
    h("p", {text: "L'appli le filme et l'envoie toute seule. Ton débrief arrivera ici."}),
    h("p", {class: "muted"}, h("span", {class: "br-live"}), "J'attends ta première partie"),
    h("p", {class: "small"}, h("a", {href: "/appareils/", text: "Voir tes appareils"})));
  return h("section", {class: "card lead site-welcome"}, h("h1", {text: "Tes débriefs s'afficheront ici"}),
    h("p", {text: "Une petite appli filme tes replays sur ton ordinateur. Ce site les analyse et t'explique tes parties."}),
    h("ol", {class: "steps"},
      h("li", {text: "Installe l'appli."}),
      h("li", {text: "Relie-la à ton compte, en un clic."}),
      h("li", {text: "Ouvre un replay. Le reste se fait tout seul."})),
    h("p", {}, h("a", {class: "button primary", href: "/appli/", text: "Installer l'appli"})),
    h("p", {class: "small muted", text: "Ni les images filmées ni les pseudos ne quittent ton ordinateur."}));
}

window.renderSiteHome = renderSiteHome;
})();
