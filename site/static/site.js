"use strict";

// L'accueil du site : ton style de jeu en deux phrases, puis la liste de tes parties.
// Chargé après app.js, dont il réutilise les fonctions (h, put, api, face, fmt, known, plural…).
(() => {
const ROLES = {TOP: "top", JUNGLE: "jungle", MIDDLE: "mid", BOTTOM: "ADC", UTILITY: "support"};
const view = {champion: "", win: "", page: 1};       // gardé quand on revient d'un débrief

async function renderSiteHome() {
  let alive = true, turn = 0;
  stopView = () => { alive = false; };
  document.title = "Jungle Diff";
  const preview = h("section", {class: "card lead style-preview", hidden: true, "aria-label": "Ton style de jeu"});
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

  async function load(focusTitle) {
    const mine = ++turn;
    const query = new URLSearchParams({page: view.page});
    if (view.champion) query.set("champion", view.champion);
    if (view.win) query.set("win", view.win);
    let data;
    try { data = await api("/api/games?" + query); } catch (e) { data = null; }
    if (!alive || mine !== turn) return;
    if (!data || !data.games) {
      put($app, h("section", {class: "card"}, h("p", {text: "Tes parties n'ont pas pu être chargées."}),
        h("button", {text: "Réessayer", onclick: () => route()})));
      return;
    }
    if (!data.all) { put($app, welcome(data.devices)); return; }
    if (!shown) { put($app, h("div", {class: "stack site-home"}, preview, games)); shown = true; }
    if (view.champion && !data.champions.some(c => c.champion === view.champion)) {
      view.champion = "";
      load();
      return;
    }
    view.page = data.page;
    put(champion, h("option", {value: "", text: "Tous les champions"}),
      ...data.champions.map(c => h("option", {value: c.champion, text: c.champion_name + " (" + c.games + ")"})));
    champion.value = view.champion;
    status.textContent = view.champion || view.win ? plural(data.total, "partie", "parties") + " sur " + data.all
        : plural(data.all, "partie", "parties");
    put(list, ...(data.games.length ? data.games.map(row) : [h("p", {class: "empty",
        text: "Aucune partie ne correspond à ces filtres."})]));
    const go = step => { view.page += step; load(true); };
    pager.hidden = data.pages < 2;
    put(pager, h("button", {text: "← Récentes", disabled: data.page <= 1, onclick: () => go(-1)}),
      h("span", {class: "small muted", text: "Page " + data.page + " sur " + data.pages}),
      h("button", {text: "Anciennes →", disabled: data.page >= data.pages, onclick: () => go(1)}));
    if (focusTitle) { title.focus({preventScroll: true}); games.scrollIntoView({block: "start"}); }
  }

  function row(g) {
    const name = g.champion_name || "Partie sans joueur choisi";
    const result = g.win === true ? ["ok", "✓", "Victoire"] : g.win === false ? ["bad", "×", "Défaite"] : null;
    const bits = [fmtDate(g.created), "durée " + fmt(g.length)];
    if (ROLES[g.role]) bits.push(ROLES[g.role]);
    const m = g.moments;
    if (m && m.won + m.lost) {
      bits.push(m.won ? plural(m.won, "moment clé gagné", "moments clés gagnés") + (m.lost ? ", " + m.lost
          + (m.lost > 1 ? " perdus" : " perdu") : "") : plural(m.lost, "moment clé perdu", "moments clés perdus"));
    }
    return h("div", {class: "session"},
      g.champion ? face(g.id, g.champion, g.champion_name) : h("span", {class: "face", "aria-hidden": "true",
          text: "–"}),
      h("div", {}, h("div", {class: "session-title"}, h("a", {class: "game-link", href: "#/d/" + g.id, text: name}),
          result ? h("span", {class: "verdict"}, h("span", {class: "mark " + result[0], "aria-hidden": "true",
              text: result[1]}), result[2]) : null,
          known(g.kills) ? h("span", {class: "kda", title: "éliminations / morts / assistances",
              text: g.kills + " / " + g.deaths + " / " + g.assists}) : null,
          g.simulated ? h("span", {class: "tag", text: "partie simulée"}) : null),
        h("div", {class: "small muted", text: bits.join(" · ")})),
      h("div", {class: "row"},
        h("button", {class: "quiet", text: "Supprimer",
            "aria-label": "Supprimer la partie : " + name + ", " + fmtDate(g.created), onclick: async e => {
          if (!confirm("Supprimer cette partie du site ?\n\n"
              + "Le débrief reste sur ton Mac, qui pourra l'envoyer à nouveau.")) return;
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
    const pr = st.priority && st.priority.found ? st.priority : null;
    put(preview, h("h2", {text: "Ton style de jeu"}),
      st.portrait ? h("p", {class: "headline", text: st.portrait.text}) : null,
      st.portrait && st.portrait.way ? h("p", {text: st.portrait.way}) : null,
      pr ? h("p", {}, h("strong", {text: "À travailler en premier : "}),
          pr.title.charAt(0).toLowerCase() + pr.title.slice(1).replace(/\.$/, "") + ".") : null,
      h("p", {class: "small muted", text: "D'après " + plural(st.games, "partie", "parties")
          + " en jungle : " + plural(st.wins, "victoire", "victoires")
        + ", " + plural(st.losses, "défaite", "défaites")
        + (st.wins + st.losses < st.games ? ", " + (st.games - st.wins - st.losses) + " sans résultat connu." : ".")}),
      link("Voir tout ton style de jeu"));
  }

  load();
  loadStyle();
}

// Aucune partie : comment relier le Mac au site.
function welcome(devices) {
  const button = (cls, text) => h("a", {class: "button" + cls, href: "/appareils/", text});
  if (devices) return h("section", {class: "card lead site-welcome"}, h("h1", {text: "Aucune partie pour l'instant"}),
    h("p", {text: "Un code de connexion existe déjà. S'il est collé dans l'appli, ton prochain débrief "
        + "arrivera ici tout seul."}),
    h("p", {text: "Pour les débriefs que tu as déjà : sur l'accueil de l'appli, dans « Ton site », "
        + "clique sur « Tout envoyer »."}),
    h("p", {}, button("", "Voir tes appareils")));
  return h("section", {class: "card lead site-welcome"}, h("h1", {text: "Relie ton Mac à ce site"}),
    h("p", {text: "L'appli Jungle Diff analyse tes replays sur ton Mac, puis envoie les débriefs ici."}),
    h("ol", {class: "steps"},
      h("li", {text: "Crée un code de connexion sur la page « Appareils »."}),
      h("li", {text: "Sur ton Mac, ouvre l'appli et colle ce code dans « Ton site »."}),
      h("li", {text: "Clique sur « Tout envoyer » pour les débriefs que tu as déjà. "
          + "Les suivants partiront tout seuls."})),
    h("p", {}, button(" primary", "Créer un code de connexion")),
    h("p", {class: "small muted",
        text: "Le site reçoit le débrief, les trajets et le fond de carte. "
        + "Ni les images filmées ni les pseudos ne quittent ton Mac."}));
}

window.renderSiteHome = renderSiteHome;
})();
