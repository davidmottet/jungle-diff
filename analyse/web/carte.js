"use strict";
// La carte filmée : la seule de toutes les pages. Script classique, chargé après app.js, dont il reprend les aides
// (h, put, fmt, known, cssVar, showTip…). Toujours la carte entière, jamais de zoom.
//
//   const carte = JD.carte(boite, {id, tracks, players, camps, me, rival, team, length});
//   carte.scene(scene)            un instant, le trajet qui y mène, ce qui suit en pointillé ; faux s'il n'y a rien à dessiner
//   carte.time(t)                 lecture libre
//   carte.play(from, to, speed)   lecture ; une seule à la fois dans la page, arrêtée hors écran
//   carte.stop()  carte.options({trail, others, marks, order, onTime, onStop})  carte.destroy()
//
// Une position absente reste absente : rien n'est deviné ici.
JD.carte = (() => {
  const MIN = [-120, -120], MAX = [14870, 14980];
  const NEXUS = {blue: [1000, 1100], red: [13800, 13850]}, HOME = 3200;      // les bases, et jusqu'où on y est
  // Fond de carte atténué : les couleurs vives sont réservées aux trajets et aux champions. Sans les couleurs
  // d'équipe de ses bâtiments, la carte ne peut pas non plus être prise pour la minimap du jeu par l'appli
  // quand cette page reste visible sur un autre écran pendant une capture.
  const MAP_COLOR = 0.45;          // part de la saturation d'origine qui est gardée ; avec ce voile, l'appli n'y voit aucun bâtiment
  const VEIL = "rgba(0,0,0,0.25)";
  const FRESH = 20, FAINT = 0.25;  // trajet : pleine couleur sur les 20 dernières secondes, un quart au début
  const FAR = 2500;                // un saut plus grand entre deux secondes : retour en base, le trait est coupé
  const ARROW = 30;                // une flèche toutes les 30 s
  const SMALL = 340;               // en dessous de cette largeur (en pixels) : portraits réduits, heures sous la carte
  const FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif";

  function toPx(x, y, size) {
    return [(x - MIN[0]) / (MAX[0] - MIN[0]) * size, (1 - (y - MIN[1]) / (MAX[1] - MIN[1])) * size];
  }

  function pill(ctx, x, y, w, round) {
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, w, 18, round); else ctx.rect(x, y, w, 18);
    ctx.fillStyle = "rgba(10,16,13,0.82)"; ctx.fill();
  }

  // ---------------------------------------------------------------- images, partagées entre les cartes d'une page
  let kept = null;
  function images(id) {
    if (kept && kept.id === id) return kept;
    const all = kept = {id, back: null, missing: false, faces: {}, live: new Set()};
    const tell = () => all.live.forEach(f => f());
    const map = new Image();
    map.onload = () => { all.back = muted(map) || map; tell(); };
    map.onerror = () => { all.missing = true; tell(); };
    map.src = "/api/session/" + id + "/map.jpg";
    all.face = champion => {
      if (!all.faces[champion]) {
        const img = all.faces[champion] = new Image();
        img.onload = img.onerror = tell;
        img.src = "/api/session/" + id + "/portrait/" + encodeURIComponent(champion) + ".png";
      }
      return all.faces[champion];
    };
    return all;
  }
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
  // Prépare un canevas carré à la densité de l'écran. Renvoie [contexte, côté], ou null s'il n'a pas de taille.
  function sheet(canvas) {
    const dpr = window.devicePixelRatio || 1, size = canvas.clientWidth;
    if (!size) return null;
    if (canvas.width !== Math.round(size * dpr) || canvas.height !== canvas.width) canvas.width = canvas.height = Math.round(size * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size, size);
    return [ctx, size];
  }
  function paintBack(ctx, size, all, veil) {
    if (all.back) ctx.drawImage(all.back, 0, 0, size, size);
    else if (all.missing) plain(ctx, size);
    ctx.fillStyle = all.back ? veil : "rgba(0,0,0,0)";
    ctx.fillRect(0, 0, size, size);
  }
  // Fond de carte absent de l'envoi : un fond uni, les deux bases, les trois lanes et la rivière, sans rien d'autre.
  function plain(ctx, size) {
    ctx.fillStyle = "#1b2420"; ctx.fillRect(0, 0, size, size);
    const line = (width, color, ...pts) => {
      ctx.beginPath();
      pts.forEach((p, i) => { const [u, v] = toPx(p[0], p[1], size); if (i) ctx.lineTo(u, v); else ctx.moveTo(u, v); });
      ctx.lineWidth = width; ctx.strokeStyle = color; ctx.lineJoin = ctx.lineCap = "round"; ctx.stroke();
    };
    line(size * 0.05, "#26383a", [2300, 12400], [5000, 9900], [9800, 4900], [12500, 2300]);
    const [b, r] = [NEXUS.blue, NEXUS.red], w = size * 0.022;
    line(w, "#35443b", b, [1300, 12300], [2600, 13500], r);
    line(w, "#35443b", b, r);
    line(w, "#35443b", b, [12300, 1300], [13500, 2600], r);
    for (const team of ["blue", "red"]) {
      const [u, v] = toPx(NEXUS[team][0], NEXUS[team][1], size);
      ctx.beginPath(); ctx.arc(u, v, size * 0.075, 0, Math.PI * 2);
      ctx.fillStyle = "#35443b"; ctx.fill();
      ctx.lineWidth = 2; ctx.strokeStyle = cssVar(team === "blue" ? "--team-blue" : "--team-red"); ctx.stroke();
    }
  }
  // Le fond seul, en gris : un repère pour poser des signes dessus. Renvoie [élément, fonction d'arrêt].
  function fond(id) {
    const all = images(id), canvas = h("canvas", {class: "gray", "aria-hidden": "true"});
    const draw = () => { const p = sheet(canvas); if (p) paintBack(p[0], p[1], all, "rgba(0,0,0,0.5)"); };
    const watch = new ResizeObserver(draw);
    watch.observe(canvas);
    all.live.add(draw);
    return [canvas, () => { watch.disconnect(); all.live.delete(draw); }];
  }

  // ---------------------------------------------------------------- lecture : une seule boucle pour toute la page
  let playing = null;              // {carte, stop}
  function run(owner, step, done) {
    if (playing) playing.stop();
    let raf = 0, last = performance.now();
    const mine = playing = {owner, stop: () => { cancelAnimationFrame(raf); if (playing === mine) playing = null; done(); }};
    const tick = now => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      if (!step(dt)) { mine.stop(); return; }
      if (playing === mine) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
  }

  // ================================================================= une carte
  function carte(box, o) {
    const all = images(o.id), tracks = o.tracks || {}, players = o.players || [];
    const team = Object.fromEntries(players.map(p => [p.champion, p.team]));
    const name = c => o.name ? o.name(c) : c;
    const color = t => cssVar(t === "blue" ? "--team-blue" : "--team-red");
    const opt = {trail: "all", others: true, marks: () => [], order: () => [], onTime: null, onStop: null};
    const canvas = h("canvas", {role: "img", "aria-label": "Carte de la partie vue de dessus"});
    const wrap = h("div", {class: "map-wrap"}, canvas);
    const road = h("p", {class: "carte-road small", hidden: true}), note = h("p", {class: "carte-note small muted", hidden: true});
    box.append(wrap, road, note);
    let now = 0, shown = null, moving = false, dead = false;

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
    const seen = (champ, from, to) => {
      const tr = tracks[champ];
      if (!tr) return false;
      for (let i = Math.max(0, Math.floor(from)); i <= to && i < tr.x.length; i++) if (tr.x[i] !== null) return true;
      return false;
    };

    // ---- le trajet : des morceaux d'un trait, coupés aux trous et aux sauts
    function pieces(champ, from, to) {
      const tr = tracks[champ], runs = [], homes = [];
      let cur = null, last = null;
      for (let i = Math.max(0, Math.floor(from)); i <= Math.floor(to) && i < tr.x.length; i++) {
        if (tr.x[i] === null) { cur = null; continue; }
        const p = [tr.x[i], tr.y[i], i], inf = !!(tr.inf && tr.inf[i]);
        const far = !!last && Math.hypot(p[0] - last[0], p[1] - last[1]) > FAR;
        if (far) {
          const base = NEXUS[team[champ]];
          if (base && Math.hypot(p[0] - base[0], p[1] - base[1]) < HOME) homes.push(p);
        }
        if (!cur || cur.inf !== inf || far) {
          cur = {inf, pts: cur && !far ? [last] : []};
          runs.push(cur);
        }
        cur.pts.push(p);
        last = p;
      }
      return {runs, homes};
    }
    // `fade` : le trajet s'efface en remontant le temps, avec des flèches ; sans lui, une seule teinte. `after` : la suite, en pointillé.
    function drawTrail(ctx, size, champ, from, to, width, {fade = false, after = false} = {}) {
      if (!tracks[champ]) return;
      const {runs, homes} = pieces(champ, from, to), tint = color(team[champ]), span = Math.max(1, to - from - FRESH);
      const bucket = t => (!fade || to - t <= FRESH ? 0 : Math.ceil(Math.min(1, (to - t - FRESH) / span) * 8));
      const lines = [];
      for (const r of runs) {
        let part = null;
        r.pts.forEach((p, i) => {
          const b = bucket(p[2]);
          if (!part || part.b !== b) { part = {b, inf: r.inf, pts: i ? [r.pts[i - 1]] : []}; lines.push(part); }
          part.pts.push(p);
        });
      }
      ctx.lineJoin = "round";
      for (const pass of after ? ["line"] : ["halo", "line"]) for (const l of lines) {
        if (l.pts.length < 2) continue;
        ctx.beginPath();
        l.pts.forEach((p, k) => { const [u, v] = toPx(p[0], p[1], size); if (k) ctx.lineTo(u, v); else ctx.moveTo(u, v); });
        ctx.lineCap = fade && !after ? "butt" : "round";
        ctx.setLineDash(after ? [1, 6] : l.inf ? [6, 5] : []);
        ctx.globalAlpha = after ? 0.9 : 1 - (1 - FAINT) * l.b / 8;
        ctx.lineWidth = pass === "halo" ? width + 2.5 : after ? Math.max(2, width * 0.75) : width;
        ctx.strokeStyle = pass === "halo" ? "rgba(255,255,255,0.85)" : tint;
        ctx.stroke();
      }
      ctx.setLineDash([]);
      if (fade && !after) for (let t = to - ARROW / 2; t > from + 4; t -= ARROW) {
        const a = posAt(champ, t - 2), b = posAt(champ, t + 2);
        if (!a || !b || Math.hypot(b.x - a.x, b.y - a.y) < 350 || Math.hypot(b.x - a.x, b.y - a.y) > FAR) continue;
        const [u0, v0] = toPx(a.x, a.y, size), [u1, v1] = toPx(b.x, b.y, size), w = width + 2;
        ctx.save();
        ctx.globalAlpha = 1 - (1 - FAINT) * bucket(t) / 8;
        ctx.translate((u0 + u1) / 2, (v0 + v1) / 2); ctx.rotate(Math.atan2(v1 - v0, u1 - u0));
        ctx.beginPath(); ctx.moveTo(w, 0); ctx.lineTo(-w * 0.7, -w * 0.85); ctx.lineTo(-w * 0.7, w * 0.85); ctx.closePath();
        ctx.fillStyle = "#ffffff"; ctx.fill(); ctx.lineWidth = 1; ctx.strokeStyle = "rgba(0,0,0,0.65)"; ctx.stroke();
        ctx.restore();
      }
      ctx.globalAlpha = 1;
      for (const p of homes) {                  // retour en base : une petite maison
        const [u, v] = toPx(p[0], p[1], size);
        ctx.beginPath(); ctx.moveTo(u - 7, v); ctx.lineTo(u, v - 7); ctx.lineTo(u + 7, v); ctx.lineTo(u + 5, v); ctx.lineTo(u + 5, v + 6);
        ctx.lineTo(u - 5, v + 6); ctx.lineTo(u - 5, v); ctx.closePath();
        ctx.fillStyle = tint; ctx.fill(); ctx.lineWidth = 1.5; ctx.strokeStyle = "#ffffff"; ctx.stroke();
      }
    }

    // ---- les champions
    const lead = () => (shown && shown.paths && shown.paths.length && !shown.paths.includes(o.me) ? shown.paths[0] : o.me);
    function people(size) {
      const small = size < SMALL, me = lead(), out = [];
      const weight = c => (c === me ? 2 : c === o.rival || (shown && (shown.paths || []).includes(c)) ? 1 : 0);
      for (const p of players) {
        const w = weight(p.champion), pos = !w && !opt.others ? null : posAt(p.champion, now);
        if (!pos) continue;
        const [u, v] = toPx(pos.x, pos.y, size);
        out.push({p, pos, u, v, w, r: (small ? [8, 12, 14] : [10, 13, 15])[w]});
      }
      return out.sort((a, b) => a.w - b.w);
    }
    function drawFace(ctx, q) {
      const {u, v, r, pos, p} = q, img = all.face(p.champion), tint = color(p.team);
      ctx.globalAlpha = pos.inferred ? 0.55 : 1;
      ctx.save();
      ctx.beginPath(); ctx.arc(u, v, r, 0, Math.PI * 2); ctx.clip();
      if (img.complete && img.naturalWidth) ctx.drawImage(img, u - r * 1.12, v - r * 1.12, r * 2.24, r * 2.24);
      else {
        ctx.fillStyle = tint; ctx.fillRect(u - r, v - r, 2 * r, 2 * r);
        ctx.fillStyle = "#ffffff"; ctx.font = "700 " + Math.round(r * 0.95) + "px " + FONT; ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText(name(p.champion).slice(0, 2), u, v + 0.5);
      }
      ctx.restore();
      ctx.beginPath(); ctx.arc(u, v, r, 0, Math.PI * 2);
      ctx.lineWidth = q.w ? 3 : 2;
      ctx.setLineDash(pos.inferred ? [4, 3] : []);
      ctx.strokeStyle = tint; ctx.stroke();
      ctx.setLineDash([]);
      if (q.w === 2) { ctx.beginPath(); ctx.arc(u, v, r + 2.5, 0, Math.PI * 2); ctx.lineWidth = 1.5; ctx.strokeStyle = "#ffffff"; ctx.stroke(); }
      ctx.globalAlpha = 1;
    }

    // ---- les repères : camps faits en route, morts, objectifs, tourelles
    function badge(ctx, u, v, n) {
      ctx.beginPath(); ctx.arc(u, v, 8, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff"; ctx.fill();
      ctx.lineWidth = 1; ctx.strokeStyle = "rgba(0,0,0,0.5)"; ctx.stroke();
      ctx.fillStyle = "#191919"; ctx.font = "600 11px " + FONT;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(String(n), u, v + 0.5);
    }
    // Chaque camp cherche une place libre autour de lui : au-dessus, à droite, à gauche, en dessous.
    function drawStops(ctx, size, stops, taken) {
      const small = size < SMALL;
      ctx.font = "600 11px " + FONT;
      for (const q of stops) {
        const [u, v] = toPx(q.x, q.y, size), text = small ? "" : fmt(q.t), w = 18 + (text ? ctx.measureText(text).width + 6 : 0);
        const spots = [[u - 9, v - 25], [u + 9, v - 9], [u - w - 9, v - 9], [u - 9, v + 8], [u + 6, v - 25], [u - w - 4, v + 8]]
          .map(([x, y]) => [Math.max(2, Math.min(size - w - 2, x)), Math.max(2, Math.min(size - 20, y))]);
        const free = ([x, y]) => !taken.some(b => x < b[2] && x + w > b[0] && y < b[3] && y + 18 > b[1]);
        const [x, y] = spots.find(free) || spots[0];
        taken.push([x, y, x + w, y + 18]);
        ctx.globalAlpha = q.t > now + 0.5 ? 0.45 : 1;
        if (text) {
          pill(ctx, x, y, w, 9);
          ctx.fillStyle = "#ffffff"; ctx.font = "600 11px " + FONT; ctx.textAlign = "left"; ctx.textBaseline = "middle"; ctx.fillText(text, x + 19, y + 9.5);
        }
        badge(ctx, x + 9, y + 9, q.n);
        ctx.globalAlpha = 1;
      }
    }
    // En lecture, ce qui n'est pas encore arrivé est estompé. Une scène à l'arrêt montre tout, avec l'heure.
    function drawMark(ctx, size, k, taken) {
      const [u, v] = toPx(k.x, k.y, size), tint = color(k.team), still = shown && !moving;
      ctx.globalAlpha = k.t > now + 0.5 && !still ? 0.45 : 1;
      ctx.lineCap = "round";
      if (k.kind === "death") {
        for (const [w, col] of [[5.5, "#ffffff"], [2.5, tint]]) {
          ctx.beginPath();
          ctx.moveTo(u - 6, v - 6); ctx.lineTo(u + 6, v + 6); ctx.moveTo(u + 6, v - 6); ctx.lineTo(u - 6, v + 6);
          ctx.lineWidth = w; ctx.strokeStyle = col; ctx.stroke();
        }
      } else {
        ctx.beginPath();
        if (k.kind === "objective") { ctx.moveTo(u, v - 8); ctx.lineTo(u + 8, v); ctx.lineTo(u, v + 8); ctx.lineTo(u - 8, v); ctx.closePath(); }
        else ctx.rect(u - 6, v - 6, 12, 12);
        ctx.fillStyle = tint; ctx.fill();
        ctx.lineWidth = 1.5; ctx.strokeStyle = "#ffffff"; ctx.stroke();
      }
      if (still && size >= SMALL && Math.abs(k.t - now) > 3) {
        ctx.font = "600 11px " + FONT;
        const text = fmt(k.t), w = ctx.measureText(text).width + 10;
        const spot = [[u + 9, v - 9], [u - w - 9, v - 9], [u - w / 2, v + 9], [u - w / 2, v - 27]].find(([x, y]) =>
          x > 0 && x + w < size && y > 0 && y + 18 < size && !taken.some(b => x < b[2] && x + w > b[0] && y < b[3] && y + 18 > b[1]));
        if (spot) {
          taken.push([spot[0], spot[1], spot[0] + w, spot[1] + 18]);
          pill(ctx, spot[0], spot[1], w, 5);
          ctx.fillStyle = "#ffffff"; ctx.textAlign = "left"; ctx.textBaseline = "middle"; ctx.fillText(text, spot[0] + 5, spot[1] + 9.5);
        }
      }
      ctx.globalAlpha = 1;
    }
    const marksNow = () => (shown ? shown.marks || [] : opt.marks(now)).filter(k => known(k.x) && known(k.y));

    // ---- le dessin
    function draw() {
      const p = dead ? null : sheet(canvas);
      if (!p) return;
      const [ctx, size] = p, me = lead(), small = size < SMALL;
      paintBack(ctx, size, all, VEIL);
      if (shown) {
        const paths = (shown.paths || []).slice().sort((a, b) => (a === me) - (b === me));
        const wide = c => (c === me ? 3.5 : 2);
        if (!moving) for (const c of paths) drawTrail(ctx, size, c, now, shown.to, wide(c), {after: true});
        for (const c of paths) drawTrail(ctx, size, c, shown.from, now, wide(c), {fade: true});
      } else if (opt.trail !== 0) {
        const from = opt.trail === "all" ? 0 : Math.max(0, now - opt.trail), fade = opt.trail !== "all";
        if (o.rival) drawTrail(ctx, size, o.rival, from, now, 2, {fade});
        if (me) drawTrail(ctx, size, me, from, now, 3, {fade});
      }
      const faces = people(size), taken = faces.map(q => [q.u - q.r, q.v - q.r, q.u + q.r, q.v + q.r]);
      faces.forEach(q => drawFace(ctx, q));
      const marks = marksNow();
      marks.forEach(k => { const [u, v] = toPx(k.x, k.y, size); taken.push([u - 7, v - 7, u + 7, v + 7]); });
      if (shown) drawStops(ctx, size, (shown.stops || []).filter(q => known(q.x) && known(q.y)), taken);
      else for (const c of opt.order(now)) {
        const [u, v] = toPx(c.x, c.y, size);
        badge(ctx, u, v - 15, c.n);
      }
      marks.forEach(k => drawMark(ctx, size, k, taken));
      if (!moving) tell(small);
    }
    // Ce que la carte montre, en mots : pour les lecteurs d'écran, et sous la carte quand la place manque.
    function where(x, y) {
      for (const t of ["blue", "red"]) if (Math.hypot(x - NEXUS[t][0], y - NEXUS[t][1]) < HOME) return t === o.team ? "dans ta base" : "dans la base adverse";
      const side = y - x;
      return side > 3200 ? "en haut" : side < -3200 ? "en bas" : "au milieu";
    }
    function tell(small) {
      const me = lead(), pos = me && posAt(me, now), stops = shown ? (shown.stops || []) : [];
      const before = stops.filter(q => q.t <= now + 0.5).length, you = me === o.me && o.you !== false;
      canvas.setAttribute("aria-label", "Carte à " + fmt(now) + (me ? " : " + (you ? "tu es " : name(me) + " est ") + (pos ? where(pos.x, pos.y) : "hors de vue") : "")
        + (before ? ", " + plural(before, "camp fait", "camps faits") + " avant" : "") + ".");
      road.hidden = !small || !stops.length;
      put(road, ...stops.map((q, i) => [i ? " · " : null, h("strong", {text: String(q.n)}), " " + q.label + " " + fmt(q.t)]).flat());
      const gone = shown ? (shown.paths || []).filter(c => team[c] && !posAt(c, now)) : [];
      const lines = [all.missing ? "Fond de carte absent de cet envoi." : null,
        gone.length ? gone.map(name).join(" et ") + (gone.length > 1 ? " ne sont pas visibles" : " n'est pas visible") + " à cet instant." : null].filter(Boolean);
      note.hidden = !lines.length;
      note.textContent = lines.join(" ");
    }

    // ---- au survol : qui est là, ce qui s'est passé
    const teamText = t => (t === "blue" ? "l'équipe bleue" : "l'équipe rouge");
    function markText(k) {
      if (k.kind === "death") return name(k.champion) + " meurt";
      if (!k.label) return "Pris par " + teamText(k.team);
      return (k.kind === "building" ? k.label.charAt(0).toUpperCase() + k.label.slice(1) + " détruite par " : k.label + " pour ") + teamText(k.team);
    }
    canvas.addEventListener("pointermove", e => {
      const rect = canvas.getBoundingClientRect(), size = rect.width, mx = e.clientX - rect.left, my = e.clientY - rect.top;
      const near = (rows, at, reach) => rows.map(q => [q, Math.hypot(at(q)[0] - mx, at(q)[1] - my)]).filter(q => q[1] < reach).sort((a, b) => a[1] - b[1]).map(q => q[0])[0];
      const mark = near(marksNow(), k => toPx(k.x, k.y, size), 13);
      if (mark) {
        return showTip(e.clientX, e.clientY, [h("div", {class: "t-head", text: fmt(mark.t)}),
          tipRow(color(mark.team), h("strong", {text: markText(mark)}), mark.t > now + 0.5 ? " · pas encore arrivé à l'instant affiché" : "")]);
      }
      const q = near(people(size), f => [f.u, f.v], 22);
      if (!q) return hideTip();
      showTip(e.clientX, e.clientY, [h("div", {class: "t-head", text: name(q.p.champion) + (q.p.name ? " · " + q.p.name : "")}),
        tipRow(color(q.p.team), q.p.team === "blue" ? "Équipe bleue" : "Équipe rouge", q.pos.inferred ? " · position déduite (icône cachée sous une autre)" : "")]);
    });
    canvas.addEventListener("pointerleave", hideTip);

    // ---- surveillance : taille, images, thème, sortie de l'écran
    const size = new ResizeObserver(draw), dark = matchMedia("(prefers-color-scheme: dark)");
    const eye = new IntersectionObserver(rows => { if (!rows[rows.length - 1].isIntersecting) stop(); });
    size.observe(wrap); eye.observe(wrap);
    dark.addEventListener("change", draw);
    all.live.add(draw);

    function stop() { if (playing && playing.owner === api) playing.stop(); }
    function set(t) {
      now = Math.max(0, Math.min(o.length || Infinity, t));
      draw();
      if (opt.onTime) opt.onTime(now);
    }
    const api = {
      get now() { return now; },
      get playing() { return !!playing && playing.owner === api; },
      get current() { return shown; },
      posAt,
      // Un instant, son trajet, ses repères. Sans aucune position ni repère, la carte s'efface : le texte de la scène suffit.
      scene(sc) {
        stop();
        shown = Object.assign({from: Math.max(0, sc.t - 90), to: sc.t + 30}, sc);
        moving = false;
        const some = (shown.paths || []).some(c => seen(c, shown.from, shown.to)) || (shown.marks || []).some(k => known(k.x));
        wrap.hidden = !some;
        if (!some) road.hidden = note.hidden = true;
        set(shown.t);
        return some;
      },
      time(t) {
        stop();
        shown = null; moving = false; wrap.hidden = false;
        set(t);
      },
      play(from, to, speed) {
        const pace = typeof speed === "function" ? speed : () => speed || 8;
        run(api, dt => {
          const t = now + dt * pace();
          set(Math.min(to, t));
          return t < to;
        }, () => {
          moving = false;
          if (dead) return;
          if (shown) set(shown.t); else draw();       // une scène lue revient à son instant, trajet entier
          if (opt.onStop) opt.onStop();
        });
        moving = true;
        set(from);
      },
      stop,
      options(more) { Object.assign(opt, more); draw(); },
      // Fait clignoter le bord : l'instant vient de changer.
      ping() { wrap.classList.remove("ping"); void wrap.offsetWidth; wrap.classList.add("ping"); },
      destroy() {
        dead = true;
        stop();
        size.disconnect(); eye.disconnect();
        dark.removeEventListener("change", draw);
        all.live.delete(draw);
        hideTip();
      },
    };
    return api;
  }
  carte.toPx = toPx;
  carte.fond = fond;
  return carte;
})();
