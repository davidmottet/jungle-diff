"use strict";

// La petite appli. L'ordinateur décide de l'écran (guide.py) ; ici, seulement les mots, les dessins et les clics.
// Un écran = une idée = un bouton au plus, et un lien discret. Aucun chiffre de la partie n'arrive jusqu'ici.
const EVERY = 1000, LOST = 3;
const CALM = 500;      // un bouton tout juste apparu ne prend pas le deuxième clic d'un double-clic, ni un clic parti avant lui
let shown = null, state = null, local = null, trouble = "", note = "", missed = 0, working = false, options = null, said = "", since = 0, buttons = "", told = "", sure = false;

// ---------------------------------------------------------------- dessins
function svg(tag, attrs, ...kids) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  el.append(...kids.flat().filter(Boolean));
  return el;
}
const line = (d, color, width, more) => svg("path", {d, fill: "none", stroke: `var(--${color})`, "stroke-width": width,
  "stroke-linecap": "round", "stroke-linejoin": "round", ...more});
const TEN = [[36, 72, "blue"], [38, 48, "red"], [96, 110, "blue"], [116, 92, "red"], [146, 172, "blue"], [130, 175, "blue"],
  [172, 148, "red"], [170, 128, "red"], [72, 120, "blue"], [140, 112, "red"]];
function map(...over) {
  return svg("svg", {width: 208, height: 208, viewBox: "0 0 208 208", "aria-hidden": "true"},
    svg("rect", {x: 4, y: 4, width: 200, height: 200, rx: 14, fill: "var(--map)"}),
    ["M34 174V34H174", "M34 174H174V34", "M34 174 174 34"].map(d => line(d, "lane", 13)),
    line("M46 62 146 162", "axis", 5, {"stroke-dasharray": "2 9"}), ...over);
}
const DRAW = {
  joueurs: () => map(TEN.map(([cx, cy, c]) => svg("circle", {cx, cy, r: 8, fill: `var(--team-${c})`, stroke: "var(--surface)", "stroke-width": 3}))),
  trajet: () => map(line("M56 146C84 150 70 116 92 128S120 158 150 160", "accent", 5)),
  croix: () => map(line("M70 70 138 138M138 70 70 138", "critical", 13)),
  pause: () => map(line("M84 70V138M124 70V138", "critical", 15)),
  calme: () => map(line("M84 70V138M124 70V138", "accent", 15)),
  garde: () => map(line("M56 146C84 150 70 116 92 128S120 158 150 160", "axis", 5), svg("circle", {cx: 158, cy: 50, r: 30, fill: "var(--surface)"}),
    svg("circle", {cx: 158, cy: 50, r: 24, fill: "none", stroke: "var(--accent)", "stroke-width": 5}), line("M158 37V51L167 57", "accent", 5)),
  client: () => svg("svg", {width: 330, height: 196, viewBox: "0 0 330 196", "aria-hidden": "true"},
    svg("rect", {x: 1, y: 1, width: 328, height: 194, rx: 12, fill: "var(--bar)", stroke: "var(--grid)"}),
    [18, 76, 134].map((y, i) => svg("g", {opacity: i ? 0.45 : 1},
      svg("rect", {x: 16, y, width: 298, height: 46, rx: 8, fill: "var(--surface)"}),
      svg("rect", {x: 16, y, width: 5, height: 46, rx: 2, fill: `var(--team-${i === 1 ? "blue" : "red"})`}),
      svg("circle", {cx: 46, cy: y + 23, r: 14, fill: "var(--map)"}),
      svg("rect", {x: 72, y: y + 13, width: 90 - i * 14, height: 7, rx: 3, fill: "var(--axis)"}),
      svg("rect", {x: 72, y: y + 27, width: 58 + i * 12, height: 6, rx: 3, fill: "var(--grid)"}))),
    svg("circle", {cx: 284, cy: 41, r: 17, fill: "var(--accent)"}), svg("path", {d: "M279 32.5v17l14-8.500z", fill: "var(--on-accent)"}),
    svg("circle", {cx: 284, cy: 41, r: 24, fill: "none", stroke: "var(--accent)", "stroke-width": 2.5, opacity: 0.4})),
  reglage: () => svg("svg", {width: 300, height: 180, viewBox: "0 0 300 180", "aria-hidden": "true"},
    svg("rect", {x: 1, y: 1, width: 298, height: 178, rx: 12, fill: "var(--bar)", stroke: "var(--grid)"}),
    [22, 72, 122].map((y, i) => svg("g", {opacity: i === 1 ? 1 : 0.45},
      svg("rect", {x: 16, y, width: 268, height: 38, rx: 8, fill: "var(--surface)"}),
      svg("rect", {x: 32, y: y + 15, width: [96, 124, 80][i], height: 8, rx: 4, fill: "var(--axis)"}),
      svg("rect", {x: 228, y: y + 8, width: 40, height: 22, rx: 11, fill: `var(--${i === 1 ? "accent" : "axis"})`}),
      svg("circle", {cx: i === 1 ? 257 : 239, cy: y + 19, r: 8, fill: "var(--surface)"})))),
};

// ---------------------------------------------------------------- les écrans
const ask = (words, action, body) => ({words, action, body});
const clock = t => fmt(t);
// Ni guillemet ni point d'interrogation seul en début ou en fin de ligne.
const tidy = t => String(t || "").replace(/« /g, "«\u00a0").replace(/ ([»?!:])/g, "\u00a0$1");
function left(s) {
  if (!known(s)) return "";
  return s < 60 ? "Encore moins d'une minute" : "Encore " + plural(Math.round(s / 60), "minute", "minutes") + " environ";
}
// Une phrase écrite pour toi, sans répéter le titre ; un message technique, lui, n'est pas montré.
function reason(d) {
  const said = String(d.raison || "").replace(/^Le site n'a pas pris cette partie : |^Le site a refusé cette partie : /, "");
  return /[.!?]$/.test(said) ? said[0].toUpperCase() + said.slice(1) : "";
}
const home = ask("Filmer une autre partie", "accueil");

const SCREENS = {
  // --- relier
  adresse: d => ({art: "joueurs", title: "Quel est ton site ?", text: "C'est là que tu liras tes débriefs.",
    field: {label: "Adresse de ton site", hint: "https://", note: "Tu as un code de connexion ? Colle-le ici à la place."},
    button: ask("Continuer", "adresse"), link: d.retour && ask("Annuler", "revenir")}),
  confirmer: d => ({art: "joueurs", title: "Relier cet ordinateur à ce site ?", strong: d.hote,
    text: d.remplace ? `Tes parties iront là, et plus sur ${d.remplace}. Dis oui seulement si c'est bien ton site.`
      : "Tes parties iront là. Dis oui seulement si c'est bien ton site.",
    button: ask("Oui, c'est mon site", "confirmer", {oui: true, hote: d.hote}), link: ask("Non", "confirmer", {oui: false})}),
  connexion: d => ({art: "joueurs", title: "Relie cet ordinateur à ton compte", strong: d.hote, text: "Le site s'ouvre, tu te connectes, et c'est tout.",
    error: d.erreur, button: ask("Me connecter", "relier"),
    link: d.annuler ? ask("Annuler", "revenir") : ask("Utiliser un autre site ou un code", "autre_adresse")}),
  code: d => ({code: d.code, title: "Vérifie que le site montre ce code",
    text: "S'il est identique, clique sur « Autoriser » dans ton navigateur.",
    wait: d.muet ? "Le site ne répond pas, je réessaie" : "J'attends ton accord sur le site", link: ask("Annuler", "revenir")}),
  refus: () => ({art: "croix", title: "Le site a répondu non", text: "Tu as choisi « Refuser », ou quelqu'un l'a fait depuis ton compte. Rien n'est relié.",
    button: ask("Recommencer", "relier"), link: ask("Annuler", "revenir")}),
  expire: () => ({art: "garde", title: "Le code n'est plus valable", text: "Il ne sert que quelques minutes. Je peux en demander un nouveau.",
    button: ask("Recommencer", "relier"), link: ask("Annuler", "revenir")}),
  delie: d => ({art: "croix", title: "Cet ordinateur n'est plus relié", strong: d.hote, text: "L'accès a été retiré sur le site. Tes parties sont gardées ici et partiront dès que tu l'auras relié.",
    error: d.erreur, button: ask("Relier à nouveau", "relier"), link: ask("Utiliser un autre site ou un code", "autre_adresse")}),
  // --- préparer
  autorisation: d => d.demandee
    ? {art: "reglage", title: `Coche « ${d.sous} »`, text: "Dans Réglages Système : Confidentialité et sécurité, puis Enregistrement de l'écran.",
      button: ask("C'est fait", "verifier"), link: ask("Rouvrir les réglages", "autoriser")}
    : {art: "reglage", title: "Autorise-moi à voir l'écran", text: "macOS te demande ton accord. Je ne regarde que la minimap, et seulement pendant un replay.",
      button: ask("Autoriser", "autoriser")},
  anciennes: d => ({art: "trajet", title: d.combien > 1 ? `Tu as déjà ${d.combien} parties ici` : "Tu as déjà une partie ici",
    text: d.combien > 1 ? "Elles ont été filmées sur cet ordinateur avant. Veux-tu les mettre sur ton site ? Dans tous les cas, elles restent ici."
      : "Elle a été filmée sur cet ordinateur avant. Veux-tu la mettre sur ton site ? Dans tous les cas, elle reste ici.",
    button: ask(d.combien > 1 ? "Les envoyer" : "L'envoyer", "anciennes", {oui: true}), link: ask("Non merci", "anciennes", {oui: false})}),
  preparation: () => ({art: "reglage", title: "Prépare League of Legends", text: "J'ajoute une ligne à ses réglages pour piloter les replays. Une seule fois, et je garde une copie de l'original.",
    button: ask("Préparer le jeu", "preparer")}),
  jeu_protege: d => ({art: "reglage", title: "macOS protège les réglages du jeu", text: `Dans Confidentialité et sécurité, ouvre « Gestion des apps » et coche « ${d.sous} ». Puis reviens ici.`,
    button: ask("Ouvrir les réglages", "reglages_apps")}),
  jeu_introuvable: () => ({art: "croix", title: "Je ne trouve pas League of Legends", text: "Lance le jeu une fois sur cet ordinateur, puis réessaie.",
    button: ask("Réessayer", "chercher_jeu"), link: ask("Continuer quand même", "sans_jeu")}),
  relancer: () => ({art: "client", title: "Ferme ce replay, puis relance-le", text: "Il s'est ouvert avant que le jeu soit prêt : je ne peux pas le piloter.",
    wait: "J'attends que tu le relances"}),
  // --- attendre
  attente: d => ({art: "client", title: "Lance le replay de ta partie",
    text: d.deja_filme ? "Celui qui est ouvert est déjà filmé. Ouvres-en un autre quand tu veux."
      : "Dans League of Legends : ton profil, l'historique, puis la flèche à côté de la partie.",
    live: () => d.attendent ? plural(d.attendent, "partie attend", "parties attendent") + " de partir vers ton site" : "",
    wait: "J'attends le replay", link: {words: "Réglages", go: openOptions}}),
  en_partie: () => ({art: "calme", title: "Bonne partie", text: "Tant que tu joues, je ne regarde rien et je ne fais rien. Reviens avec ton replay.",
    live: d => d.a_lire ? "Je finis seulement de lire ce qui est déjà filmé, au ralenti." : ""}),
  trouve: d => ({art: "client", title: "J'ai trouvé ton replay", text: "Je le remets au début et je le lis en accéléré. Laisse-le à l'écran.",
    button: d.dans === null && ask("Filmer", "filmer"), live: d => d.dans === null ? "" : d.dans > 0 ? `Je commence dans ${plural(d.dans, "seconde", "secondes")}` : "C'est parti", link: ask("Pas celui-là", "pas_celui_la")}),
  laisse: () => ({art: "client", title: "D'accord, je le laisse", text: "Je ne filme pas ce replay. Ferme-le et ouvres-en un autre quand tu veux.",
    button: ask("Filmer finalement", "filmer")}),
  deja: () => ({art: "trajet", title: "Cette partie est déjà sur le site", text: "Pas besoin de la refilmer.",
    button: ask("Voir mon débrief", "voir"), link: ask("La refilmer", "filmer")}),
  // --- filmer
  prepare: () => ({art: "joueurs", title: "Je prépare le replay", text: "Laisse-le visible à l'écran. La minimap clignote une fois, c'est normal.",
    wait: "Encore quelques secondes", link: {words: "Arrêter", go: askStop}}),
  choisir: d => ({art: "joueurs", title: "Choisis ton champion dans le replay", strong: d.champion,
    text: "En bas à gauche du replay, ouvre la liste de la caméra et choisis-le. Elle te suivra, et je passe en accéléré.",
    live: x => known(x.dans) ? `Sinon, je continue sans te suivre dans ${plural(x.dans, "seconde", "secondes")}` : "",
    button: ask("Filmer sans me suivre", "sans_suivre"), link: {words: "Arrêter", go: askStop}}),
  capture: () => ({art: "joueurs", title: "Je filme la minimap", text: "Laisse le replay visible à l'écran. Tu peux aller chercher un café.",
    gauge: true, live: d => left(d.reste) + (d.a_lire ? " · " + plural(d.a_lire, "partie filmée à lire", "parties filmées à lire") : ""),
    link: {words: "Arrêter", go: askStop}}),
  lecture: d => ({art: "joueurs", title: "C'est filmé", text: (known(d.coupee)
      ? `Le replay s'est fermé à ${clock(d.coupee)} : je garde ce qui est filmé jusque-là. ` : "")
      + "Tu peux déjà ouvrir le replay suivant. Je lis les images en attendant : garde l'appli ouverte.",
    gauge: true, live: x => left(x.reste) + (x.a_lire > 1 ? ` · ${x.a_lire} parties à lire` : ""), link: {words: "Réglages", go: openOptions}}),
  pause: () => ({art: "pause", title: "Je ne vois plus la minimap", text: "Remets le jeu à l'écran, au même endroit. J'ai mis le replay en pause.",
    wait: "Je reprends dès que je la vois", link: {words: "Arrêter", go: askStop}}),
  minimap: () => ({art: "croix", title: "Je ne vois pas la minimap", text: "Le jeu est peut-être réduit ou caché par une autre fenêtre. Remets-le à l'écran.",
    wait: "Je commence dès que je la vois", link: ask("Changer de replay", "arreter")}),
  autre_image: () => ({art: "croix", title: "Ce n'est pas la bonne minimap", text: "Je vois une vidéo ou une image du jeu, mais pas ton replay. Mets le replay à l'écran.",
    wait: "Je commence dès que je le vois", link: ask("Changer de replay", "arreter")}),
  trop_court: d => ({art: "croix", title: "Le replay s'est fermé trop tôt", text: `Il me faut au moins ${d.minimum} minutes de jeu. Rouvre-le quand tu veux, je recommence tout seul.`,
    button: ask("D'accord", "accueil")}),
  partie_commencee: () => ({art: "calme", title: "Ta partie a commencé", text: "Je n'ai pas eu le temps de filmer ce replay. Rouvre-le après.",
    button: ask("D'accord", "accueil")}),
  echec: d => ({art: "croix", title: "La capture n'a pas abouti", text: reason(d) || "Un problème inattendu m'a arrêté. Le plus souvent, réessayer suffit.",
    button: ask("Réessayer", "filmer"), link: {words: "Enregistrer le fichier de diagnostic", go: diagnostic}}),
  // --- envoyer
  envoi: d => ({art: "trajet", title: "J'envoie ta partie", text: d.encore ? "Elle était déjà filmée : pas besoin de recommencer." : "Tu peux fermer le replay.",
    wait: "Quelques secondes"}),
  fini: d => ({art: "trajet", title: "Ta partie est sur le site", text: known(d.coupee)
      ? `Le replay s'est fermé à ${clock(d.coupee)} : ton débrief s'arrête là. L'analyse se termine sur le site.`
      : "L'analyse se termine là-bas. Une autre partie ? Ouvre son replay, je m'en occupe.",
    button: ask("Voir mon débrief", "voir"), link: home}),
  site_muet: () => ({art: "garde", title: "Ton site ne répond pas", text: "Ta partie est gardée ici. Elle partira toute seule dès qu'il répondra : rien n'est à refaire.",
    button: ask("Réessayer maintenant", "renvoyer"), link: home}),
  compte: d => ({art: "garde", title: "Ton compte t'attend", text: reason(d) || "Le site a besoin que tu termines quelque chose. Ta partie est gardée ici.",
    button: ask("Ouvrir le site", "ouvrir_site"), link: d.rappel ? ask("Plus tard", "accueil") : ask("C'est fait, envoyer", "renvoyer")}),
  appli_ancienne: () => ({art: "garde", title: "Mets l'appli à jour", text: "Ton site demande une version plus récente. Ta partie est gardée ici et partira ensuite.",
    button: ask("Ouvrir le site", "ouvrir_site"), link: home}),
  refusee: d => ({art: "croix", title: "Le site n'a pas pris cette partie", text: reason(d) || "Il n'a pas dit pourquoi. Elle est gardée ici.",
    button: ask("Réessayer", "renvoyer"), link: home}),
  simulee: () => ({art: "trajet", title: "C'était un essai", text: "Une partie simulée ne part que vers un site ouvert sur cet ordinateur.", button: ask("Recommencer", "accueil")}),
  arret: () => ({art: "croix", title: "L'appli s'est arrêtée", text: "Ferme cette fenêtre, puis rouvre Jungle Diff. Ce qui était filmé et lu est gardé."}),
};
// Les écrans ouverts d'ici, sans que l'ordinateur change d'avis. Ils se referment dès qu'il se passe autre chose.
const LOCAL = {
  stop: () => ({art: "pause", title: "Arrêter la capture ?", text: "Ce qui est déjà filmé ne partira pas. Il faudra recommencer.",
    button: {words: "Continuer à filmer", go: back}, link: ask("Oui, arrêter", "arreter")}),
  // Demandé par l'ordinateur : tu fermes la fenêtre alors qu'une capture est en cours.
  fermer: () => ({art: "pause", title: "Fermer maintenant ?", text: "Je n'ai pas fini. Si tu fermes, il faudra refilmer ce qui n'est pas encore lu.",
    button: ask("Continuer", "fermer", {oui: false}), link: ask("Fermer quand même", "fermer", {oui: true})}),
};
const KEEPS = {stop: ["prepare", "choisir", "capture", "pause"], options: ["attente", "lecture"]};

// ---------------------------------------------------------------- à l'écran
const tooSoon = () => performance.now() - since < CALM;
function fresh(...words) {                            // ce qui est écrit sur les boutons, et à propos de quoi
  const now = JSON.stringify(words);
  if (now !== buttons) { buttons = now; since = performance.now(); }
}
function control(what, cls) {
  if (!what) return null;
  return h("button", {type: cls ? "button" : "submit", class: cls, disabled: working,
    onclick: e => { e.preventDefault(); if (tooSoon()) return; if (what.go) what.go(); else act(what); }, text: what.words});
}
function live(d, s) {
  const pct = Math.round(100 * (d.avance || 0));
  return [s.gauge && h("div", {class: "jauge", role: "progressbar", "aria-label": s.title, "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": pct},
    h("b", {style: {width: pct + "%"}})), s.live && h("p", {class: "petit", text: s.live(d)})];
}
function draw() {
  if (state.fermer) local = "fermer";
  else if (local && !(KEEPS[local] || []).includes(state && state.ecran)) local = null;
  if (local === "options") return drawOptions();
  const name = local || state.ecran, s = (LOCAL[local] || SCREENS[state.ecran] || SCREENS.arret)(state);
  const error = trouble || s.error || "";
  const key = JSON.stringify([name, s.title, s.strong, s.text, s.code, s.wait, s.button && s.button.words, s.link && s.link.words, error, note, working]);
  if (key !== shown) {
    const place = name + (s.strong || ""), changed = said !== place, typed = $app.querySelector("input"), value = typed && !changed ? typed.value : "";
    shown = key;
    fresh(name, s.strong, s.button && s.button.words, s.link && s.link.words);
    put($app, h("div", {class: "dessin"}, s.code ? h("div", {class: "code", text: s.code, "aria-label": s.code.split("").join(" ")}) : DRAW[s.art]()),
      h("h1", {tabindex: -1, text: tidy(s.title)}), s.strong && h("p", {class: "hote"}, h("strong", {text: s.strong})), h("p", {text: tidy(s.text)}),
      s.field && h("label", {class: "champ"}, s.field.label, h("input", {type: "text", value, placeholder: s.field.hint, autocomplete: "off", autocapitalize: "off",
        spellcheck: "false", "aria-describedby": "aide", onkeydown: e => { if (e.key === "Enter") act(s.button); }}), h("span", {id: "aide", text: s.field.note})),
      error && h("p", {class: "erreur", role: "alert", text: tidy(error)}), note && h("p", {class: "petit note", role: "status", text: tidy(note)}),
      h("div", {class: "bas"}, h("div", {class: "vif"}), s.wait && h("div", {class: "attente", text: s.wait}), control(s.button), control(s.link, "lien")));
    if (changed) {                                    // un lecteur d'écran entend le nouvel écran, une fois
      said = place;
      document.title = s.title + " · Jungle Diff";
      document.getElementById("annonce").textContent = (s.code ? "Code : " + s.code.split("").join(" ") + ". " : "") + (s.strong ? s.strong + ". " : "") + s.text;
    }
    // Le titre d'abord : il est lu à voix haute, et une touche frappée par erreur n'appuie sur rien.
    $app.querySelector(s.field ? "input" : "h1").focus({preventScroll: true});
  }
  const spot = $app.querySelector(".vif"), now = live(state, s);
  spot.className = "vif";
  put(spot, ...now);
  points(state.etape);
}
function points(step) {
  [...document.getElementById("points").children].forEach((dot, i) => { dot.className = i === step ? "on" : ""; });
}

// ---------------------------------------------------------------- réglages
function openOptions() { local = "options"; options = null; shown = null; told = ""; sure = false; drawOptions(); refreshOptions(); }
function refreshOptions(words) {
  return api("/api/petite/reglages").then(o => { options = o; told = words || ""; if (local === "options") drawOptions(); });
}
function back() { local = null; trouble = ""; shown = null; draw(); }
function change(body) {
  return api("/api/petite/reglages", body).then(out => refreshOptions(out.ok ? "" : out.error));
}
// « told » et « sure » restent d'une nouvelle à l'autre : cette page est redessinée à chaque seconde.
function drawOptions() {
  const o = options, key = JSON.stringify(["options", o, told, sure]);
  if (key === shown) return;
  const was = document.activeElement && document.activeElement.id;
  shown = key;
  fresh("options", sure);
  const row = (title, text, el) => h("li", {}, h("div", {}, h("strong", {text: title}), text && h("small", {text})), el);
  const tick = (name, title, text) => row(title, text, h("input", {type: "checkbox", id: "o-" + name, "aria-label": title, checked: o[name],
    onchange: e => change({[name]: e.target.checked})}));
  const pick = (name, title, text, choices, read) => row(title, text, h("select", {id: "o-" + name, "aria-label": title,
    onchange: e => change({[name]: read(e.target.value)})}, choices.map(([value, words]) => h("option", {value, selected: value === o[name], text: words}))));
  const numbers = (known, now) => [...new Set([...known, now])].sort((a, b) => a - b);
  put($app, h("h1", {tabindex: -1, text: "Réglages"}), o && h("ul", {class: "lignes"},
    h("li", {class: "groupe"}, h("h2", {text: "Le replay"})),
    pick("vitesse", "Vitesse", "Plus vite, c'est plus court. Si ton ordinateur ne suit pas, je ralentis tout seul.",
      numbers(o.choix_vitesse, o.vitesse).map(n => [n, "×" + n]), Number),
    tick("suivre", "Suivre mon champion", "Au début, je te laisse choisir ton champion dans le replay. La caméra reste alors sur lui."),
    row("Ton nom en jeu", "Pour savoir lequel des dix tu es. Vide, je le cherche dans tes replays. Il ne part jamais sur le site.",
      h("input", {type: "text", id: "o-nom", "aria-label": "Ton nom en jeu", value: o.nom, maxlength: 60, autocomplete: "off", autocapitalize: "off",
        spellcheck: "false", placeholder: "nom#tag", onchange: e => change({nom: e.target.value.trim()})})),
    tick("tout_seul", "Filmer sans attendre", "Un replay s'ouvre : je commence après quelques secondes. Sinon, j'attends ton clic."),
    tick("revoir", "Revenir au début après", "Une fois filmé, le replay revient au début, en pause, pour que tu le regardes."),
    h("li", {class: "groupe"}, h("h2", {text: "Cet ordinateur"})),
    pick("annonces", "M'avertir", "Quand un replay est filmé, et quand la partie est prête.",
      [["voix", "Avec la voix"], ["texte", "Sans la voix"], ["rien", "Jamais"]], String),
    tick("client", "Lire le client LoL", "L'or et les achats minute par minute, et ton nom en jeu. Il doit être ouvert, et rien n'y est changé."),
    pick("jours", "Images gardées", "Elles restent sur cet ordinateur, puis s'effacent.", numbers(o.choix_jours, o.jours).map(n => [n, plural(n, "jour", "jours")]), Number),
    o.relie && row(sure ? "Délier cet ordinateur ?" : "Ordinateur relié",
      sure ? "Tes parties restent sur le site et ici." : [o.relie.user, o.relie.device, o.relie.host].filter(Boolean).join(" · "),
      h("button", {type: "button", id: "o-delier", text: sure ? "Oui, délier" : "Délier",
        onclick: () => tooSoon() ? null : sure ? (told = "Je préviens ton site…", act(ask("", "delier")).then(back)) : (sure = true, drawOptions())})),
    row("Fichier de diagnostic", o.capture ? "Pour demander de l'aide. Regarde-le avant de le donner : il contient une image de ton écran." : "Pour demander de l'aide.",
      h("button", {type: "button", id: "o-diagnostic", text: "Enregistrer", onclick: diagnostic})),
    row("Version", o.version)), told && h("p", {class: "petit", role: "status", text: told}),
    h("div", {class: "bas"}, control({words: "Retour", go: back}, "lien")));
  said = "options";
  document.title = "Réglages · Jungle Diff";
  ((was && document.getElementById(was)) || $app.querySelector("h1")).focus({preventScroll: true});
  points(-1);
}
async function diagnostic() {
  const out = await api("/api/petite/diagnostic", {}).catch(() => ({ok: false, error: "Le fichier n'a pas pu être enregistré."}));
  const words = out.ok ? "Enregistré dans tes Téléchargements : " + out.fichier : out.error;
  if (local === "options") { told = words; return drawOptions(); }
  [trouble, note] = out.ok ? ["", words] : [words, ""];
  draw();
}

// ---------------------------------------------------------------- clics et nouvelles
function askStop() { local = "stop"; trouble = ""; draw(); }
async function act(what) {
  if (working) return;
  const field = $app.querySelector(".champ input");
  working = true; trouble = note = "";
  const from = state.ecran;
  draw();
  const out = await api("/api/petite/" + what.action, what.action === "adresse" ? {texte: field.value} : what.body || {})
    .catch(() => ({ok: false, error: "L'appli n'a pas répondu. Réessaie."}));
  working = false;
  if (local === "stop") local = null;
  await news().catch(() => {});
  trouble = out.ok || state.ecran !== from && state.erreur ? "" : out.error || "";
  if (out.ok && out.mot) note = out.mot;                // reste jusqu'au prochain écran
  draw();
}
async function news() {
  const next = await api("/api/petite");
  missed = 0;
  if (state && next.ecran !== state.ecran) trouble = note = "";
  state = next;
}
async function watch() {
  if (!working) {
    try { await news(); if (!working) draw(); }
    catch (e) { if (++missed >= LOST) { state = {ecran: "arret", etape: -1}; local = null; draw(); } }
  }
  setTimeout(watch, EVERY);
}
function renderHome() { watch(); }                    // appelée par base.js une fois la page prête
addEventListener("keydown", e => { if (e.key === "Escape" && local && local !== "fermer") back(); });
// Fermer pendant une capture la perdrait. Dans un onglet, le navigateur demande confirmation ; dans sa fenêtre, l'appli
// refuse d'abord, puis pose la question ici (fenetre.py).
addEventListener("beforeunload", e => { if (state && state.occupe) { e.preventDefault(); e.returnValue = ""; } });
