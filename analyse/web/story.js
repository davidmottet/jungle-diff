"use strict";
// La Story : la partie en plein écran, une idée par écran. Script classique, chargé après app.js et carte.js. Les textes et
// l'ordre viennent du serveur (`brief.story`) ; ici, seulement la mise en scène. On avance soi-même : rien ne défile tout seul.
//
//   const S = JD.story(boite, {id, slides, map, scenes, lead})
//     map : de quoi faire une JD.carte ; scenes : la liste de l'analyse ; lead : {t: [s…], gold: [po…]}, ton or moins celui d'en face
//   S.show(n)   ouvre à l'écran n (1 pour le premier)
//   S.stop()    ferme ; vrai si le bouton qui l'avait ouverte a repris la main
JD.story = (() => {
  const LAST = 5;                  // s : durée du trajet joué une fois à l'arrivée sur une carte
  const SWIPE = 48;                // px
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const nice = text => String(text || "").replace(/(\d) (?=[a-zà-ÿ%])/g, "$1\u00a0").replace(/ ([:;?!])/g, "\u00a0$1");

  function story(box, o) {
    const slides = o.slides, count = slides.length, home = "#/d/" + o.id;
    const byId = Object.fromEntries((o.scenes || []).map(q => [q.id, q]));
    let at = -1, carte = null, opener = null, tipHome = null;

    const bars = slides.map(() => h("span"));
    const stage = h("div", {class: "st-stage"});
    const before = h("button", {class: "st-btn", type: "button", onclick: () => go(at - 1)}, "Précédent");
    const after = h("button", {class: "st-btn st-main", type: "button", onclick: () => (at === count - 1 ? leaveStory() : go(at + 1))});
    const close = h("button", {class: "st-btn st-close", type: "button", "aria-label": "Fermer la story", onclick: () => leaveStory()}, "✕");
    const root = h("dialog", {class: "st", "aria-label": "La story de ta partie"},
      h("div", {class: "st-bars", "aria-hidden": "true"}, ...bars), close, stage, h("div", {class: "st-nav"}, before, after));
    put(box, root);

    function leaveStory() { location.hash = home; }
    function go(n) {
      n = Math.max(0, Math.min(count - 1, n));
      if (n === at) return;
      at = n;
      window.history.replaceState(null, "", home + "/story/" + (n + 1));
      draw();
    }

    // ---------------------------------------------------------------- les images
    function map(slide, art) {
      const scene = byId[slide.scene], q = o.map;
      if (!scene || !q) return false;
      const holder = h("div", {class: "st-map"});
      put(art, holder);
      carte = JD.carte(holder, q);
      if (!carte.scene(scene)) { carte.destroy(); carte = null; return false; }
      const from = known(scene.from) ? scene.from : Math.max(0, scene.t - 90), to = Math.max(scene.t, known(scene.to) ? scene.to : scene.t);
      const play = () => { if (carte) carte.play(from, to, Math.max(8, (to - from) / LAST)); };
      art.append(h("button", {class: "st-btn st-again", type: "button", onclick: play}, calm() ? "Voir le trajet" : "Revoir le trajet"));
      if (!calm()) requestAnimationFrame(play);
      return true;
    }
    function champion(art) {
      const q = o.map;
      put(art, h("div", {class: "st-faces"}, face(o.id, q.me, q.name && q.name(q.me), "st-me"),
        q.rival ? h("span", {class: "st-vs", text: "face à"}) : null, q.rival ? face(o.id, q.rival, q.name && q.name(q.rival), "st-foe") : null));
    }
    // Deux portraits posés sur la même échelle de temps, à l'heure où chacun finit.
    function race(slide, art) {
      const rows = slide.race || [], ends = rows.map(r => r.t), from = 60, to = Math.max(...ends) + 8;
      if (rows.length < 2 || !(to > from)) return false;
      put(art, h("div", {class: "st-race"}, ...rows.map(r => h("div", {class: "st-lane" + (r.me ? " me" : "")},
        h("p", {}, h("strong", {text: r.label}), " ", fmt(r.t)),
        h("div", {class: "st-track"}, h("div", {class: "st-run", style: {"--at": Math.max(0, 100 * (r.t - from) / (to - from)) + "%"}},
          face(o.id, r.me ? o.map.me : o.map.rival, r.label)))))));
      return true;
    }
    // Ton or moins celui de l'autre jungler, minute par minute ; le passage raconté est mis en avant.
    function curve(slide, art) {
      const L = o.lead, span = slide.span;
      if (!L || !L.t || L.t.length < 3 || !span) return false;
      const W = 520, H = 340, top = 34, low = 40, left = 14, right = 14;
      const max = Math.max(200, ...L.gold), min = Math.min(-200, ...L.gold), end = L.t[L.t.length - 1];
      const x = t => left + (W - left - right) * (t - L.t[0]) / (end - L.t[0]), y = v => top + (H - top - low) * (max - v) / (max - min);
      const path = pts => pts.map((p, i) => (i ? "L" : "M") + x(p[0]).toFixed(1) + " " + y(p[1]).toFixed(1)).join("");
      const all = L.t.map((t, i) => [t, L.gold[i]]), part = all.filter(p => p[0] >= span[0] - 1 && p[0] <= span[1] + 1);
      if (part.length < 2) return false;
      const first = part[0], last = part[part.length - 1];
      const point = (p, side) => [s("circle", {cx: x(p[0]), cy: y(p[1]), r: 6, class: "st-dot"}),
        s("text", {x: Math.max(30, Math.min(W - 30, x(p[0]) + side)), y: y(p[1]) + (p === first ? -14 : 26), "text-anchor": "middle", class: "st-num", text: signed(p[1])})];
      put(art, h("div", {class: "st-curve"},
        s("svg", {viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Ton or face à l'autre jungler : " + signed(first[1]) + " po à " + fmt(first[0]) + ", " + signed(last[1]) + " po à " + fmt(last[0]) + "."},
          s("rect", {x: x(first[0]), y: top - 26, width: Math.max(2, x(last[0]) - x(first[0])), height: H - top - low + 40, rx: 8, class: "st-span"}),
          s("line", {x1: left, x2: W - right, y1: y(0), y2: y(0), class: "st-zero"}),
          s("path", {d: path(all), class: "st-line"}), s("path", {d: path(part), class: "st-line on"}),
          ...point(first, -6), ...point(last, 6),
          s("text", {x: x(first[0]), y: H - 8, "text-anchor": "middle", class: "st-tick", text: fmt(first[0])}),
          s("text", {x: x(last[0]), y: H - 8, "text-anchor": "middle", class: "st-tick", text: fmt(last[0])})),
        h("p", {class: "st-cap", text: "Ton or moins celui de l'autre jungler. Au-dessus du trait, tu es devant."})));
      return true;
    }
    const SIGNS = {good: "✓", bad: "×", even: "=", next: "→"};
    function sheet(slide, art) {
      const lines = slide.lines || [], figures = slide.figures || [];
      if (!lines.length && !figures.length) return false;
      put(art, lines.length ? h("ul", {class: "st-lines"}, ...lines.map(l => h("li", {class: l.tone},
        h("span", {class: "st-sign", "aria-hidden": "true", text: SIGNS[l.tone] || "="}), h("div", {}, h("small", {text: l.label}), h("p", {text: nice(l.text)})))))
        : h("dl", {class: "st-figures"}, ...figures.map(f => h("div", {}, h("dt", {text: f.label}), h("dd", {text: f.value})))));
      return true;
    }
    const PICTURES = {carte: map, course: race, courbe: curve, bilan: sheet};

    // ---------------------------------------------------------------- un écran
    function clear() { if (carte) { carte.destroy(); carte = null; } }
    function draw() {
      const slide = slides[at], art = h("div", {class: "st-art"});
      clear();
      root.dataset.tone = slide.tone;
      bars.forEach((b, i) => b.classList.toggle("on", i <= at));
      const title = h("h2", {tabindex: "-1", text: nice(slide.title)});
      put(stage, h("article", {class: "st-slide st-" + slide.visual},
        h("div", {class: "st-words"}, h("p", {class: "sr", text: "Écran " + (at + 1) + " sur " + count}),
          slide.kicker ? h("p", {class: "st-kicker", text: slide.kicker}) : null, title, slide.text ? h("p", {class: "st-text", text: nice(slide.text)}) : null), art));
      const drawn = (PICTURES[slide.visual] || (() => false))(slide, art);
      if (!drawn) champion(art);
      before.disabled = at === 0;
      after.textContent = at === count - 1 ? "Voir le résumé" : "Suite";
      stage.scrollTop = 0;
      title.focus({preventScroll: true});
    }

    // ---------------------------------------------------------------- clavier, glissement
    root.addEventListener("cancel", e => { e.preventDefault(); leaveStory(); });
    root.addEventListener("keydown", e => {
      if (e.altKey || e.ctrlKey || e.metaKey) return;
      const to = {ArrowRight: at + 1, ArrowLeft: at - 1, PageDown: at + 1, PageUp: at - 1, Home: 0, End: count - 1}[e.key];
      if (to === undefined) return;
      e.preventDefault();
      go(to);
    });
    let touch = null;
    root.addEventListener("pointerdown", e => { touch = e.pointerType === "mouse" ? null : {x: e.clientX, y: e.clientY}; });
    root.addEventListener("pointercancel", () => { touch = null; });
    root.addEventListener("pointerup", e => {
      const from = touch;
      touch = null;
      if (!from) return;
      const dx = e.clientX - from.x, dy = e.clientY - from.y;
      if (Math.abs(dx) > SWIPE && Math.abs(dx) > 1.5 * Math.abs(dy)) go(at + (dx < 0 ? 1 : -1));
    });

    return {
      show(n) {
        const fresh = !root.open;
        if (fresh) {
          opener = document.activeElement;
          root.showModal();
          tipHome = $tip.parentNode;               // l'infobulle de la carte passe devant l'écran, elle aussi
          root.append($tip);
          document.documentElement.classList.add("st-open");
          at = -1;
        }
        go(n - 1);
      },
      stop() {
        clear();
        if (!root.open) return false;
        hideTip();
        tipHome.append($tip);
        document.documentElement.classList.remove("st-open");
        root.close();
        const back = opener && opener !== document.body && opener.isConnected && opener.getClientRects().length;
        if (back) opener.focus({preventScroll: true});
        return !!back;
      },
    };
  }
  return story;
})();
