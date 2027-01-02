"""Des images capturées aux trajets : détection, suivi, bâtiments. Ici on mesure ; c'est l'analyse qui juge."""
from __future__ import annotations

import csv
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from . import carte, ddragon, detect, pont, releve, settings, track
from .locate import _mask

MARKER_HSV = {"h": (10, 21), "s_min": 150, "v_min": 165}     # losanges orange des camps sur la minimap


class PipelineError(Exception):
    pass


def load_frames(session_dir: str) -> list[tuple[str, float]]:
    """Images utilisables, triées par heure de jeu, sans doublon."""
    rows = []
    path = os.path.join(session_dir, "frames.csv")
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                t = float(row["game_time"])
            except (KeyError, TypeError, ValueError):
                continue
            file = os.path.join(session_dir, "frames", os.path.basename(row["file"]))
            if os.path.exists(file):
                rows.append((file, t))
    rows.sort(key=lambda r: r[1])
    out: list[tuple[str, float]] = []
    for file, t in rows:
        if out and t - out[-1][1] < 0.2:
            out[-1] = (file, t)          # même instant : on garde la plus récente
        else:
            out.append((file, t))
    return out


def _cropper(inner):
    if not inner:
        return lambda img: img
    x, y, s = inner
    x0, y0, size = max(0, int(round(x))), max(0, int(round(y))), int(round(s))

    def crop(img: np.ndarray) -> np.ndarray:
        c = img[y0:y0 + size, x0:x0 + size]
        return c if c.size else img
    return crop


def _spread(n: int, count: int, lo: float = 0.0, hi: float = 1.0) -> list[int]:
    if n <= 0:
        return []
    idx = np.linspace(lo * (n - 1), hi * (n - 1), min(count, n)).astype(int)
    return sorted(set(int(i) for i in idx))


def _marker_counts(hsv: np.ndarray, centers: list[tuple[int, int]], half: int) -> list[int]:
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    mask = (h >= MARKER_HSV["h"][0]) & (h <= MARKER_HSV["h"][1]) & (s >= MARKER_HSV["s_min"]) \
        & (v >= MARKER_HSV["v_min"])
    out = []
    for cx, cy in centers:
        out.append(int(mask[max(0, cy - half):cy + half + 1, max(0, cx - half):cx + half + 1].sum()))
    return out


def count_pixels(hsv: np.ndarray, wins: list[tuple[str, int, int, int]]) -> list[int]:
    """Pixels à la couleur de l'équipe autour de chaque bâtiment (30 valeurs) ; l'analyse en déduit les chutes."""
    masks = {team: _mask(hsv, spec) for team, spec in carte.STRUCT_HSV.items()}
    half = carte.HALF
    return [int(masks[team][max(0, v - half):v + half + 1, max(0, u - half):u + half + 1].sum())
            for team, _k, u, v in wins]


# ---------------------------------------------------------------------------
# Champions de la partie
# ---------------------------------------------------------------------------

def _resolve_players(meta: dict, log) -> tuple[list[dict], dict, str | None]:
    """Renvoie (joueurs, portraits, version des images)."""
    players = [dict(p) for p in (meta.get("players") or [])]
    if meta.get("simulated"):
        from . import sim
        for p in players:
            p["champion_name"] = p["champion"]
        return players, {p["champion"]: sim.synthetic_portrait(p["champion"]) for p in players}, None
    version = ddragon.pick_version(meta.get("game_version"))
    champs = ddragon.champions(version)
    log(f"Portraits : Data Dragon {version}")
    if len(players) == 10:
        resolved = []
        for p in players:
            cid = ddragon.resolve(p.get("champion", ""), champs)
            if not cid:
                log(f"Champion inconnu de Data Dragon : {p.get('champion')!r}")
                resolved = []
                break
            q = dict(p)
            q["champion"], q["champion_name"] = cid, champs[cid]["name"]
            resolved.append(q)
        if len(resolved) == 10 and len({p["champion"] for p in resolved}) == 10:
            return resolved, ddragon.load_portraits(version, [p["champion"] for p in resolved]), version
    return [], ddragon.load_portraits(version, sorted(champs)), version


def identify_on_minimap(all_portraits: dict, dets: list[np.ndarray], names: dict | None = None,
                        log=lambda m: None) -> list[dict]:
    """Reconnaît les 10 champions de la partie parmi tous les portraits (secours quand la liste manque)."""
    w = dets[0].shape[1]
    diameter = 0.078 * w
    matcher = detect.IconMatcher(all_portraits, diameter, 0.9)
    rings = [matcher.ring_maps(d, radius=0.575 * diameter) for d in dets]
    scored = []
    for name in all_portraits:
        best = (0.0, "blue")
        for det, ring in zip(dets, rings):
            prepared = matcher.prepare(det)
            z = matcher.zncc_map(name, prepared)
            _, val, _, loc = cv2.minMaxLoc(z)
            x, y = loc
            blue, red = float(ring["blue"][y, x]), float(ring["red"][y, x])
            if max(blue, red) < 0.2:
                continue
            score = float(val) * (0.6 + 0.4 * min(1.0, max(blue, red) / 0.5))
            if score > best[0]:
                best = (score, "blue" if blue >= red else "red")
        scored.append((best[0], name, best[1]))
    scored.sort(reverse=True)
    players: list[dict] = []
    per_team = {"blue": 0, "red": 0}
    for score, name, team in scored:
        if per_team[team] >= 5 or score < 0.45:
            continue
        per_team[team] += 1
        players.append({"name": "", "champion": name, "champion_name": (names or {}).get(name, name),
                        "team": team, "position": "", "identified_score": round(score, 3)})
        if len(players) == 10:
            break
    log("Champions reconnus sur la minimap : "
        + ", ".join(f"{p['champion']} ({p['team']}, {p['identified_score']})" for p in players))
    return players


# ---------------------------------------------------------------------------
# Tables du jeu (objets, numéros de champion, runes)
# ---------------------------------------------------------------------------

def game_tables(meta: dict, log=lambda m: None, version: str | None = None) -> tuple[dict, dict, dict]:
    """(table des objets, numéro de champion → identifiant, nom des runes). Vides si on ne peut pas les obtenir."""
    if meta.get("simulated"):
        from . import sim
        return sim.ITEMS, {v: k for k, v in sim.CHAMPION_KEYS.items()}, sim.RUNES
    version = version or meta.get("ddragon_version")
    if not version:
        return {}, {}, {}
    keys, items, runes = {}, {}, {}
    try:
        keys = ddragon.champion_keys(ddragon.champions(version))
        items = ddragon.items(version)
    except Exception as e:
        log(f"Table des objets indisponible ({type(e).__name__}) : les objets seront donnés sans leur nom.")
    try:
        runes = ddragon.runes(version)
    except Exception as e:
        log(f"Nom des runes indisponible ({type(e).__name__}).")
    return items, keys, runes


# ---------------------------------------------------------------------------

def find_me(players: list[dict], pseudo: str | None) -> dict | None:
    """Le joueur dont le pseudo est celui qui a été retenu. Le « #tag » compte s'il est donné des deux côtés ; si
    deux joueurs correspondent, on ne devine pas."""
    def split(name):
        game_name, _, tag = str(name or "").partition("#")
        return "".join(game_name.split()).lower(), tag.strip().lower()
    name, tag = split(pseudo)
    if not name:
        return None
    found = []
    for p in players:
        n, t = split(p.get("name"))
        if n == name and (not tag or not t or t == tag):
            found.append(p)
    return found[0] if len(found) == 1 else None


def process(session_dir: str, progress=None, log=None, calm=None) -> dict:
    """`calm()` vrai : un autre replay est filmé en même temps. On lit alors une image à la fois, pour lui laisser le Mac."""
    progress = progress or (lambda f, label: None)
    log = log or (lambda m: None)
    t_start = time.time()
    meta_path = os.path.join(session_dir, "meta.json")
    meta = settings.read_json(meta_path, {}) or {}
    frames = load_frames(session_dir)
    if len(frames) < 20:
        raise PipelineError("Pas assez d'images enregistrées pour analyser la partie.")
    crop = _cropper((meta.get("minimap") or {}).get("inner"))
    times = [t for _, t in frames]
    length = float(times[-1])

    def load_det(i: int) -> np.ndarray:
        img = cv2.imread(frames[i][0], cv2.IMREAD_COLOR)
        if img is None:
            raise PipelineError(f"image illisible : {os.path.basename(frames[i][0])}")
        return detect.to_det(crop(img))

    progress(0.02, "Portraits des champions")
    players, portraits, version = _resolve_players(meta, log)
    n = len(frames)
    if not players:
        progress(0.05, "Reconnaissance des champions sur la minimap")
        sample = [load_det(i) for i in _spread(n, 6, 0.2, 0.9)]
        names = {cid: c["name"] for cid, c in ddragon.champions(version).items()} if version else None
        players = identify_on_minimap(portraits, sample, names, log)
        if len(players) != 10:
            raise PipelineError("Les 10 champions n'ont pas pu être reconnus sur la minimap.")
        portraits = {p["champion"]: portraits[p["champion"]] for p in players}
    teams = {p["champion"]: p["team"] for p in players}
    who = find_me(players, meta.get("me"))
    for p in players:
        if "me" not in p:
            p["me"] = p is who

    progress(0.08, "Réglage de la détection")
    cal_dets = [load_det(i) for i in _spread(n, 24, 0.12, 0.95)]
    cal = detect.calibrate(portraits, cal_dets, teams)
    log(f"Icônes : {cal.diameter:.1f} px sur {detect.DET_W}, cadrage {cal.zoom}, "
        f"anneau {cal.ring_radius}, qualité {cal.quality:.2f}")
    matcher = detect.matcher_from(portraits, teams, cal)
    bg_idx = _spread(n, 40)
    bg_dets = [load_det(i) for i in bg_idx]
    matcher.learn_background(bg_dets)
    map_img = np.median(np.stack([np.clip(d, 0, 255).astype(np.uint8) for d in bg_dets[::2]]), axis=0)
    cv2.imwrite(os.path.join(session_dir, "map.jpg"),
                cv2.resize(map_img.astype(np.uint8), (640, 640), interpolation=cv2.INTER_CUBIC),
                [cv2.IMWRITE_JPEG_QUALITY, 88])
    del cal_dets, bg_dets

    camps = carte.load_camps()
    h_det = detect.DET_W
    centers = []
    for c in camps:
        u, v = carte.game_to_px(c["x"], c["y"], detect.DET_W, h_det)
        centers.append((int(round(u)), int(round(v))))
    half = max(3, int(detect.DET_W * 0.022))

    wins = carte.windows(detect.DET_W)

    alone = threading.Lock()

    def work(i: int):
        if calm is not None and calm():
            with alone:
                return read(i)
        return read(i)

    def read(i: int):
        det = load_det(i)
        cands = matcher.candidates(det, k=6, threshold=0.3)
        hsv = cv2.cvtColor(np.clip(det, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV)
        markers = _marker_counts(hsv, centers, half)
        structs = count_pixels(hsv, wins)
        return {name: [(c.x, c.y, c.score) for c in v] for name, v in cands.items()}, markers, structs

    all_cands: list = [None] * n
    all_markers: list = [None] * n
    all_structs: list = [None] * n
    workers = max(1, min(4, (os.cpu_count() or 2)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, (cands, markers, structs) in enumerate(pool.map(work, range(n))):
            all_cands[i], all_markers[i], all_structs[i] = cands, markers, structs
            if i % 20 == 0:
                progress(0.12 + 0.72 * (i / n), f"Lecture de la minimap ({i}/{n} images)")

    progress(0.86, "Reconstitution des trajets")
    tracks: dict[str, dict] = {}
    seen: dict[str, float] = {}
    for p in players:
        name = p["champion"]
        thr = detect.threshold_for(cal, name)
        cands = [[(*track.to_game(x, y), s) for (x, y, s) in fc[name]] for fc in all_cands]
        tr = track.resample(track.fill_short_gaps(track.viterbi(times, cands, thr)), step=1.0, end=length)
        xs, ys = list(tr.xs), list(tr.ys)
        seen[name] = sum(1 for x in xs if x is not None) / max(1, len(xs))
        tracks[name] = {"x": xs, "y": ys, "inf": [0] * len(xs)}
    # Icônes recouvertes par une autre : on suit le champion qui les recouvre, puis on comble le reste.
    fountains = {p["champion"]: carte.FOUNTAIN[p["team"]] for p in players}
    track.follow_occluders(tracks, fountains, carte.respawn_seconds)
    for p in players:
        tr = tracks[p["champion"]]
        bridged = track.bridge_gaps(tr["x"], tr["y"], fountains[p["champion"]])
        tr["inf"] = [1 if (a or b) else 0 for a, b in zip(tr["inf"], bridged)]
        tr["x"] = [None if x is None else int(round(x)) for x in tr["x"]]
        tr["y"] = [None if y is None else int(round(y)) for y in tr["y"]]

    settings.write_json(os.path.join(session_dir, "markers.json"),
                        {"times": [round(t, 2) for t in times], "camps": [c["id"] for c in camps],
                         "counts": all_markers})
    settings.write_json(os.path.join(session_dir, "structs.json"),
                        {"times": [round(t, 2) for t in times], "counts": all_structs})
    settings.write_json(os.path.join(session_dir, releve.POSITIONS), {
        "step": 1.0, "length": length, "frames": n, "champions": tracks,
        "seen": {k: round(v, 3) for k, v in seen.items()}, "calibration": cal.to_json()})
    if version:
        meta["ddragon_version"] = version
    meta.update({"players": players, "length": length})
    settings.write_json(meta_path, meta)
    return finish(session_dir, progress, log, t_start)


def reanalyse(session_dir: str, progress=None, log=None) -> dict | None:
    """Refait le débrief à partir des trajets déjà reconstitués, sans relire les images.

    Sert quand de nouvelles données arrivent (chronologie du client), quand tu changes de joueur, ou quand les images
    ont été effacées. Si l'analyse échoue, le débrief d'avant est remis en place.
    """
    if releve.recognised(session_dir) is None:
        raise PipelineError("Cette capture n'a pas encore été analysée : relance l'analyse complète.")
    return finish(session_dir, progress or (lambda f, label: None), log or (lambda m: None), time.time())


def finish(session_dir: str, progress, log, t_start: float) -> dict | None:
    """La capture est lue. Si l'analyse est sur cet ordinateur, elle fait le débrief ; sinon c'est ton site."""
    progress(0.9, "Données de la partie")
    path = os.path.join(session_dir, "meta.json")
    analysis = None
    if pont.present():
        progress(0.93, "Analyse de la partie")
        try:
            analysis = pont.debrief(session_dir, lambda meta: game_tables(meta, log), log)
        except releve.ReleveError as e:
            raise PipelineError(str(e)) from None
        meta = settings.read_json(path, {}) or {}
    else:
        meta = settings.read_json(path, {}) or {}
        base = releve.recognised(session_dir)
        meta.update(status="done", players=base["players"], length=base["length"])
        meta["summary"] = summarize(session_dir, meta, base)
    meta.update(processed=time.time(), process_seconds=round(time.time() - t_start, 1))
    settings.write_json(path, meta)
    progress(1.0, "Terminé")
    log(f"{'Analyse' if analysis else 'Lecture'} terminée en {time.time() - t_start:.0f} s")
    return analysis


def summarize(session_dir: str, meta: dict, base: dict) -> dict:
    """La ligne de la liste quand l'analyse n'est pas là : ton champion (sinon le jungler bleu) et ses chiffres de fin."""
    players = meta.get("players") or []
    me = next((p for p in players if p.get("me")), None)
    team = me["team"] if me else "blue"
    jungler = next((p for p in players if p.get("team") == team and p.get("position") == "JUNGLE"), None)
    shown = me or jungler
    out = {"length": base["length"], "team": team, "jungler": jungler["champion"] if jungler else None,
           "quality": (base.get("calibration") or {}).get("quality")}
    if shown:
        told = releve.score_of(session_dir, shown["champion"], players, game_tables(meta)[1])
        out.update({"champion": shown["champion"], "champion_name": shown.get("champion_name", shown["champion"]),
                    "name": shown.get("name")})
        out.update({k: told.get(k) if told.get(k) is not None else shown.get(k) for k in ("win", "kills", "deaths", "assists")})
    return out
