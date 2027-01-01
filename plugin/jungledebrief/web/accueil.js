"use strict";

// L'accueil de l'appli : préparation, capture, « J'enchaîne », les parties et leur envoi.
// Il sert dans deux pages : index.html (le plugin seul, avec base.js) et complet.html (avec les pages du débrief : app.js).
const COMPLET = typeof renderDebrief === "function";

// ================================================================= j'enchaîne
// Un temps qu'on ne connaît qu'à peu près se dit à la minute.
function about(seconds) {
  if (!known(seconds)) return "";
  return seconds < 50 ? "moins d'une minute" : "environ " + Math.max(1, Math.round(seconds / 60)) + " min";
}
// Où en est le mode « J'enchaîne », en une phrase : la même sur l'accueil et dans la barre du haut.
function chainLine(c) {
  if (!c || !c.on) return null;
  const f = c.file, wait = c.eta === null ? "" : (COMPLET ? " Résumé dans " : " Prête dans ") + about(c.eta) + ".";
  const other = {
    old_replay: "Le replay ouvert était déjà là : je n'y touche pas. Pour l'enregistrer quand même, clique sur « Démarrer la capture ».",
    ambiguous: "Un replay est ouvert, mais plusieurs fichiers ont la même durée : je ne sais pas lequel c'est. Clique sur « Démarrer la capture » pour l'enregistrer.",
    api_disabled: "Un replay est ouvert, mais il ne me répond pas. Active l'API de replay dans « Préparation », puis relance-le.",
  }[c.note];
  if (c.phase === "game") return {text: "Partie en cours. Je ne fais plus de bruit jusqu'à ton retour."};
  if (c.phase === "busy") {
    if (c.state === "processing" && f && f.state === "ready") return {live: true, text: "Je finis la partie d'avant, puis je prends la suivante toute seule : ouvre son replay et laisse-le à l'écran."
      + (c.eta === null || !known(f.eta) ? "" : COMPLET ? " Son résumé dans " : " Prête dans " + about(c.eta + f.eta) + ".")};
    if (c.state === "processing") return {live: true, text: (c.interrupted ? "Replay arrêté à " + fmt(c.game_time) + (COMPLET ? " : je fais ton résumé avec ce que j'ai." : " : je garde ce que j'ai.") : "Partie enregistrée, tu peux fermer le replay.") + wait};
    if (c.state === "paused_hidden") return {warn: true, text: "En pause : je ne vois plus la minimap du replay. Remets-la à l'écran."};
    if (c.state === "waiting_screen" && c.hint) return {warn: true, text: "Je ne vois pas la minimap du replay. Affiche-la, sans rien par-dessus."};
    if (c.state === "choosing") return {warn: true, text: "Choisis ton champion dans la liste, en bas à gauche du replay. Sans réponse, je continue sans te suivre."};
    if (c.state === "recording") return {live: true, text: "J'enregistre : " + fmt(c.game_time) + (c.length ? " sur " + fmt(c.length) : "") + "." + wait};
    return {live: true, text: "Le replay est ouvert, l'enregistrement démarre." + wait};
  }
  if (other) return {warn: true, text: other};
  if (c.error) return {warn: true, text: c.error};
  if (c.phase === "writing") return {live: true, text: "Un replay arrive…"};
  if (c.phase === "unreadable") return {warn: true, text: "Ce replay ne se laisse pas lire (" + f.name + "). Télécharge-le à nouveau, ou lance la capture à la main."};
  if (c.phase === "ready") return {text: "Replay reçu. Lance-le dans le client : " + (COMPLET ? "le résumé arrive " : "la partie est prête ") + about(f.eta) + " après.", draft: COMPLET ? f.id : null};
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
    if (!COMPLET) return;              // le résumé se lit sur le site : ici, rien ne s'ouvre
    const o = c.open;
    if (seen === null) { seen = o ? o.seq : 0; return; }
    if (!o || o.seq <= seen || typing()) return;
    seen = o.seq;
    const to = "#/d/" + o.id, here = location.hash;
    if (here === to || here.startsWith(to + "/")) return;
    // Le premier jet de cette partie est sous les yeux : la page se complète sur place, sans remonter en haut.
    if (o.draft && here === "#/d/" + o.draft && gameSwitch) { gameSwitch(o.id); return; }
    if (/^#\/d\/r-/.test(here)) location.replace(to); else location.hash = to;
  }
  function take(c) { last = c; if (c.on) follow(c); else seen = seen || 0; draw(); }
  async function poll() {
    clearTimeout(timer);
    let c = null;
    try { c = await api("/api/chain"); } catch (e) { /* appli arrêtée : on réessaie plus tard */ }
    if (c) take(c);
    if (!c || c.on) timer = setTimeout(poll, c ? (c.in_game ? 10000 : 2000) : 10000);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && last && last.on) poll(); });
  return {draw, poll, get last() { return last; }};
})();
window.addEventListener("hashchange", Chain.draw);
Chain.poll();

// ================================================================= accueil
const HINTS = {
  api_disabled: "Le jeu tourne, mais son API de replay ne répond pas. Elle doit être activée avant le lancement du replay : vérifie la ligne « API de replay » plus haut, puis ferme le replay et relance-le depuis le client. Si rien n'y fait, annule et essaie le mode manuel.",
  screen_permission: "macOS n'autorise pas encore cette appli à voir l'écran. Ouvre Réglages Système → Confidentialité et sécurité → Enregistrement de l'écran (ou « Enregistrement de l'écran et audio système »), active « Terminal », puis quitte complètement le Terminal (Cmd+Q) et relance l'appli.",
  minimap_not_found: "Je ne vois la minimap du jeu sur aucun écran. Affiche le replay et vérifie que sa minimap est affichée et que rien ne la recouvre. Si le jeu disparaît dès que tu cliques ailleurs, règle-le en « Sans bordure » ou « Fenêtré » (options vidéo du jeu). Si le test de capture ne montre que ton fond d'écran, c'est l'autorisation d'enregistrement de l'écran qui manque.",
  minimap_other: "Il y a bien une image du jeu à l'écran, mais ce n'est pas la minimap du replay : quand l'appli demande au jeu de masquer la sienne, cette image ne change pas (vidéo, capture d'écran, autre débrief ?). Affiche la fenêtre du replay : elle est peut-être réduite ou cachée. Si rien ne change, l'appli reprendra dans quelques secondes avec ce qu'elle voit, et le débrief le signalera.",
};

const CLIENT_NOTICE = "L'appli lira, dans le client League of Legends ouvert sur ce Mac, l'historique de la partie : l'or, l'expérience et les sbires de chaque joueur minute par minute, les achats, les éliminations et les objectifs (les chiffres de l'onglet « Graphiques » de ton historique).\n\nElle ne fait que lire et ne modifie rien dans le client. Ces chiffres restent sur ton Mac, sauf si tu envoies tes parties à ton propre site : ils en font alors partie. Cette lecture passe par l'interface locale du client, que Riot ne documente pas officiellement pour les applis tierces : c'est pour cela qu'elle est désactivée par défaut, et tu peux la couper à tout moment.";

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
      h("p", {class: "muted", text: COMPLET ? "Ton résumé, à lire pendant la file et la draft." : "Tes parties se préparent toutes seules, l'une après l'autre."})), chainSwitch),
    chainNow,
    h("ol", {class: "gestures"},
      h("li", {}, h("strong", {text: "Télécharge"}), " le replay depuis l'écran de fin de partie."),
      h("li", {}, h("strong", {text: "Lance-le"}), " dans le client. Je l'enregistre tout seul, en accéléré."),
      h("li", {}, h("strong", {text: "Laisse la minimap visible"}), " jusqu'à «\u00a0Capture terminée\u00a0». " + (COMPLET ? "Ton résumé s'ouvre ici." : "Ta partie part ensuite sur ton site."))),
    chainTime, chainTodo,
    h("details", {}, h("summary", {text: "Ce qui n'est pas garanti"}),
      h("ul", {class: "small chain-limits"},
        h("li", {text: "Relancer une recherche pendant que le replay tourne : je ne sais pas si le client te laisse faire. Essaie une fois. Sinon, attends la fin de l'enregistrement et ferme le replay."}),
        h("li", {text: "Si ta partie démarre avant la fin, je garde ce qui est enregistré et je me tais. " + (COMPLET ? "Le résumé t'attend au retour, et il dit jusqu'où il va." : "L'envoi attend ton retour, et le débrief dit jusqu'où il va.")}),
        h("li", {text: "Seul un replay téléchargé après avoir allumé ce mode démarre tout seul. Un vieux replay ne déclenche rien, une vraie partie non plus."}),
        h("li", {text: "Je ne lis ni tes picks ni ceux des autres : " + (COMPLET ? "le résumé ne parle que de tes parties finies." : "je ne touche qu'aux parties finies.")}),
        COMPLET ? null : h("li", {text: "Sans site relié, rien ne part : la partie t'attend ici, dans « Mes parties »."}))));

  const prep = h("section", {class: "card"}, h("h2", {text: "Préparation"}), checks, testOut);
  put($app, h("div", {class: "home"},
    h("div", {class: "stack home-main"}, lastCard, chainCard, captureCard,
      h("section", {class: "card"}, h("h2", {text: COMPLET ? "Mes débriefs" : "Mes parties"}), sessions)),
    h("div", {class: "stack home-side"},
      ...(COMPLET ? [prep, siteCard] : [siteCard, prep]))));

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
    put(chainNow, state.demo && c.on ? h("p", {text: "Mode test : clique sur « Démarrer la capture »" + (COMPLET ? ", le résumé s'ouvrira à la fin." : ", la partie arrivera dans « Mes parties ».")})
      : line ? h("p", {}, h("span", {class: "chain-dot" + (line.live ? " live" : line.warn ? " warn" : ""), "aria-hidden": "true"}), h("span", {}, line.text,
          line.draft ? [" ", h("a", {href: "#/d/" + line.draft, text: "Lire le premier jet"})] : null)) : null,
      c.offer ? h("div", {class: "row small"}, h("span", {text: "Un replay est déjà là, téléchargé " + ago(c.offer.mtime) + "."}),
        h("button", {text: "Prendre aussi celui-là", onclick: async e => {
          e.target.disabled = true;
          const r = await api("/api/chain/take", {name: c.offer.name});
          if (!r.ok) alert(r.error);
          chainSig = null;
          poll();
        }})) : null);
    chainTime.textContent = "Du lancement du replay " + (COMPLET ? "au résumé" : "à l'envoi") + ", en ×" + c.speed.toLocaleString("fr-FR") + " : " + list(c.usual.map((u, i) =>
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
    lastCard.hidden = !COMPLET || !se;          // sans l'analyse, « Mes parties » dit déjà tout
    if (lastCard.hidden) return;
    const su = se.summary || {};
    const result = su.win === true ? ["ok", "✓", "Victoire"] : su.win === false ? ["bad", "×", "Défaite"] : null;
    put(lastCard, su.champion ? face(se.id, su.champion, su.champion_name, "big") : null,
      h("div", {class: "last-what"}, h("h2", {text: "Ta dernière partie"}),
        h("p", {class: "session-title"}, h("strong", {text: su.champion_name || "Partie"}),
          result ? h("span", {class: "verdict"}, h("span", {class: "mark " + result[0], "aria-hidden": "true", text: result[1]}), result[2]) : null,
          known(su.kills) ? h("span", {class: "kda", title: "éliminations / morts / assistances", text: su.kills + " / " + su.deaths + " / " + su.assists}) : null,
          h("span", {class: "small muted", text: fmtDate(se.created)}))),
      h("div", {class: "row"}, h("a", {class: "button primary", href: "#/d/" + se.id, text: "Lire le résumé"}),
        h("a", {class: "button", href: "#/d/" + se.id + "/avance", text: "Voir tout le détail"})));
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
      return "Connecté. Tes prochaines parties partiront toutes seules." + (r.to_send ? " Tu en as déjà " + r.to_send
        + " sur ce Mac : « Tout envoyer » les met aussi sur le site." : "");
    });
  }}, h("label", {}, "Code de connexion", codeInput), h("button", {type: "submit", text: "Connecter"}));
  const autoBox = h("input", {type: "checkbox", onchange: () => siteCall(null, "", "/api/site/auto", {auto: autoBox.checked}, () => "")});
  const noMe = r => (r.no_me ? " " + plural(r.no_me, "partie attend", "parties attendent") + " que tu choisisses ton joueur." : "");
  const sendAllBtn = h("button", {class: "primary", text: "Tout envoyer", onclick: e => siteCall(e.target, "Je regarde…", "/api/site/send-all", {},
    r => (r.queued ? plural(r.queued, "partie part", "parties partent") + " vers le site." : r.no_me ? "Rien d'autre à envoyer." : "Le site est à jour, rien à envoyer.") + noMe(r))});
  const leaveBtn = h("button", {class: "quiet", text: "Déconnecter", onclick: e => {
    if (!confirm("Déconnecter ce Mac du site ?\n\nLes parties déjà envoyées restent sur le site.")) return;
    siteCall(e.target, "…", "/api/site/disconnect", {}, r => "Ce Mac n'est plus connecté au site."
      + (r.told ? "" : " Le site n'a pas confirmé : retire aussi ce Mac sur sa page « Appareils »."));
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
      siteSay.textContent = plural(sending.queued, "partie envoyée.", "parties envoyées.") + noMe(sending);
      sending = null;
    }
    if (!st.connected) {
      put(siteBox,
        h("p", {class: "small", text: COMPLET ? "Tu peux envoyer tes parties vers ton propre site Jungle Diff, pour relire tes débriefs ailleurs que sur ce Mac."
          : "Ici, l'appli filme et mesure. C'est ton site Jungle Diff qui explique : relie-les une fois, et chaque partie y part toute seule."}),
        h("p", {class: "small muted", text: "Il reçoit les trajets, les chiffres de la partie, le fond de carte et les portraits. Il ne reçoit ni les images filmées, ni ta capture d'écran, ni aucun pseudo."}),
        codeForm,
        h("p", {class: "small muted", text: "Le code se crée sur ton site, page « Appareils ». Il vaut un mot de passe : ne le montre à personne."}));
      return;
    }
    autoBox.checked = !!st.auto;
    const wait = !st.waiting ? null : st.retry_in ? plural(st.waiting, "partie attend", "parties attendent") + " : nouvel essai dans " + (st.retry_in > 90 ? Math.round(st.retry_in / 60) + " minutes." : st.retry_in + " s.")
      : "Envoi en cours : " + plural(st.waiting, "partie", "parties") + ".";
    const left = !st.left || st.waiting ? null : plural(st.left, "partie n'est pas encore sur le site.", "parties ne sont pas encore sur le site.");
    sendAllBtn.classList.toggle("primary", !!left);
    const who = [st.user ? "compte " + st.user : null, st.device ? "appareil " + st.device : null].filter(Boolean).join(" · ");
    put(siteBox, h("ul", {class: "checks"}, check(st.error ? "bad" : "ok", h("span", {}, "Connecté à ", h("a", {href: st.url + "/", target: "_blank", rel: "noopener noreferrer", text: st.host})),
        h("div", {}, who ? h("div", {text: who}) : null,
          h("div", {text: st.last_sent ? "Dernier envoi : " + fmtDate(st.last_sent) : "Rien n'a encore été envoyé."}),
          wait || left ? h("div", {text: wait || left}) : null))),
      st.error ? h("div", {class: "hint error", text: st.error}) : null,
      h("label", {class: "row small auto-send"}, autoBox, "Envoyer chaque partie dès qu'elle est prête"),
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
          h("div", {}, ...st.replays.slice(0, 4).map(r => h("div", {text: replayLabel(r) + (r.error ? " · fichier illisible : " + r.error : "")}))))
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
        : check(mine ? "ok" : "unknown", "Ton pseudo en jeu", h("div", {}, "Le replay ne dit pas quel joueur est toi. Écris ton pseudo, ou choisis-toi dans ta première partie.", nameForm)));
    }
    const days = st.config.frames_days, keep = (st.images || {}).keep;
    const daysText = "Elles restent sur ce Mac, et seules les " + keep + " dernières parties en gardent. Une fois effacées, le débrief se refait encore depuis les trajets ; pour refaire la reconnaissance, il faut relancer le replay et le capturer à nouveau.";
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
      if (!r.ok) alert(r.error || "Impossible d'envoyer cette partie.");
      sessionSig = null;
      poll();
    }});
    const on = w.sent_at ? "Sur le site depuis le " + fmtDate(w.sent_at) : "";
    const body = {
      sent: () => [w.url ? h("a", {href: w.url, target: "_blank", rel: "noopener noreferrer", text: "Ouvrir sur le site"}) : "Sur le site", " · envoyée le " + fmtDate(w.sent_at)],
      changed: () => ["Modifiée depuis l'envoi. ", send("Renvoyer")],
      new: () => ["Pas encore envoyée. ", send("Envoyer")],
      waiting: () => ["En attente d'envoi"],
      sending: () => ["Envoi en cours…"],
      older: () => ["Tu as capturé cette partie à nouveau : c'est la dernière qui va sur le site."],
      no_me: () => COMPLET ? ["Pas envoyée : ", h("a", {href: "#/d/" + se.id, text: "choisis d'abord ton joueur"})] : ["Pas envoyée : choisis ton joueur."],
      error: () => ["Envoi raté. " + w.error + " ", send("Réessayer")],
    }[w.state];
    return body ? h("div", {class: "small muted send-line" + (w.state === "error" ? " wrong" : ""), title: w.state === "changed" ? on : null}, ...body()) : null;
  }
  // Sans les pages du débrief, tout ce qui concerne une partie se règle dans sa ligne.
  const opened = new Set();             // parties dont le choix du joueur est ouvert : un nouveau tracé ne le referme pas
  function more(se) {
    const act = (label, path, bad) => h("button", {class: "jump", text: label, onclick: async e => {
      e.target.disabled = true;
      const r = await api("/api/session/" + se.id + path, {}).catch(() => ({ok: false, error: NO_ANSWER}));
      if (!r.ok) alert(r.error || bad);
      sessionSig = null;
      poll();
    }});
    const job = se.job || {}, recording = se.status === "recording" || se.status === "processing";
    if (recording) return null;
    if (job.running) return h("div", {class: "small muted", role: "status", text: "Lecture en cours : " + Math.round(100 * (job.progress || 0)) + " %."});
    const box = h("div", {class: "small muted more"});
    const wrong = job.error || (se.status === "error" ? se.error : null);
    put(box, wrong ? h("p", {class: "wrong", text: wrong}) : null,
      se.status === "done" ? (opened.has(se.id) || (se.site && se.site.state === "no_me") || !se.summary.name ? whoForm(se)
        : [h("button", {class: "jump", text: "Ce n'était pas toi ?", onclick: () => { opened.add(se.id); sessionSig = null; renderSessions(); }}), " · "]) : null,
      se.has_frames ? [act("Relire les images", "/reprocess", "La lecture n'a pas pu démarrer."), " · "] : null,
      h("a", {href: "/api/session/" + se.id + "/diagnostic.zip", text: "Fichier de diagnostic"}));
    return box;
  }
  // Le joueur que tu étais : la liste n'est demandée qu'au besoin, et les pseudos restent sur ce Mac.
  const lists = {};
  function whoForm(se) {
    const pick = h("select", {"aria-label": "Ton joueur dans cette partie"}, h("option", {value: "", text: "Tu jouais…"}));
    const fill = players => {
      pick.append(...players.map(p => h("option", {value: p.champion, text: (p.champion_name || p.champion) + (p.name ? " · " + p.name : "")})));
      const mine = players.find(p => p.me);
      if (mine) pick.value = mine.champion;
    };
    if (lists[se.id]) fill(lists[se.id]);
    else api("/api/session/" + se.id).then(d => { lists[se.id] = (d.meta || {}).players || []; fill(lists[se.id]); }).catch(() => {});
    pick.addEventListener("change", async () => {
      if (!pick.value) return;
      pick.disabled = true;
      const r = await api("/api/session/" + se.id + "/me", {champion: pick.value}).catch(() => ({ok: false, error: NO_ANSWER}));
      if (!r.ok) { alert(r.error || "Ce choix n'a pas pu être enregistré."); pick.disabled = false; return; }
      delete lists[se.id];
      opened.delete(se.id);
      sessionSig = null;
      pick.blur();
      poll();
    });
    return h("div", {class: "row who-line"}, pick);
  }
  function renderSessions() {
    if (sessions.contains(document.activeElement) && document.activeElement.matches("select")) return;      // un choix est en cours
    const seen = JSON.stringify(state.sessions);
    if (seen === sessionSig) return;
    sessionSig = seen;
    const rows = state.sessions.map(se => {
      const su = se.summary || {};
      const title = su.champion_name ? su.champion_name + (su.name ? " · " + su.name : "") : (se.replay || "Capture");
      const bits = [fmtDate(se.created)];
      if (se.length) bits.push("jusqu'à " + fmt(se.length));
      const status = {done: null, error: "échec", cancelled: "annulée", captured: COMPLET ? "à analyser" : "à lire", recording: "en cours"}[se.status];
      const result = su.win === true ? ["ok", "✓", "Victoire"] : su.win === false ? ["bad", "×", "Défaite"] : null;
      return h("div", {class: "session"},
        se.status === "done" && su.champion ? face(se.id, su.champion, su.champion_name) : h("span", {class: "face", "aria-hidden": "true", text: "–"}),
        h("div", {}, h("div", {class: "session-title"}, h("strong", {text: title}),
            result ? h("span", {class: "verdict"}, h("span", {class: "mark " + result[0], "aria-hidden": "true", text: result[1]}), result[2]) : null,
            known(su.kills) ? h("span", {class: "kda", title: "éliminations / morts / assistances", text: su.kills + " / " + su.deaths + " / " + su.assists}) : null,
            se.simulated ? h("span", {class: "tag", text: "partie simulée"}) : null,
            status ? h("span", {class: "tag", text: status}) : null),
          h("div", {class: "small muted", text: bits.join(" · ")}), sendLine(se), COMPLET ? null : more(se)),
        h("div", {class: "row"},
          COMPLET ? h("a", {class: "button", href: "#/d/" + se.id, text: "Ouvrir"}) : null,
          h("button", {class: "quiet", text: "Supprimer", onclick: async () => {
            if (!confirm((COMPLET ? "Supprimer ce débrief et ses images ?" : "Supprimer cette partie et ses images ?") + (se.site && se.site.sent_at ? "\n\nSa copie sur le site n'est pas touchée : supprime-la sur le site si tu n'en veux plus." : ""))) return;
            await api("/api/session/" + se.id + "/delete", {});
            poll();
          }})));
    });
    put(sessions, ...(rows.length ? rows : [h("p", {class: "empty", text: COMPLET ? "Aucun débrief pour l'instant." : "Aucune partie pour l'instant."})]));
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
        known(st.eta) ? h("p", {class: "eta", text: (!COMPLET ? "Prête dans " : st.brief ? "Résumé dans " : "Débrief dans ") + about(st.eta) + "."}) : null,
        st.hint && HINTS[st.hint] ? h("div", {class: "hint", text: HINTS[st.hint]}) : null,
        st.state === "error" ? h("div", {class: "hint error", text: "La capture s'est arrêtée : " + (st.error || "erreur inconnue")}) : null,
        h("div", {class: "row", style: {marginTop: "12px"}},
          st.state === "recording" || st.state === "paused_hidden" ? h("button", {text: st.mode === "manual" ? "Terminer" : COMPLET ? "Arrêter et analyser maintenant" : "Arrêter et garder ce qui est filmé",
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
    if (COMPLET && st && st.state === "done" && !st.brief && lastRecState && lastRecState !== "done") {
      location.hash = "#/d/" + st.session;
      return;
    }
    if (st && lastRecState !== "closed") renderLive(st);
    if (st && lastRecState !== "closed") lastRecState = st.state;
    if (st && st.running) recTimer = setTimeout(pollRec, 700);
    else if (st && (st.state === "cancelled" || (!COMPLET && st.state === "done"))) { form.hidden = false; live.hidden = true; poll(); }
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
