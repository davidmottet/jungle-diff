"""Des images capturées au débrief : détection, suivi, analyse."""
from __future__ import annotations

import csv
import os
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from analyse import buildings, economy, gamedata, geo, jungle, lineup, scoreboard, story, style
from . import __version__, ddragon, detect, settings, track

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
# Tables du jeu (objets, numéros de champion)
# ---------------------------------------------------------------------------

def _game_tables(meta: dict, version: str | None, log) -> tuple[dict, dict]:
    """(table des objets, numéro de champion → identifiant). Vides si on ne peut pas les obtenir."""
    if meta.get("simulated"):
        from . import sim
        return sim.ITEMS, {v: k for k, v in sim.CHAMPION_KEYS.items()}
    if not version:
        return {}, {}
    keys, items = {}, {}
    try:
        keys = ddragon.champion_keys(ddragon.champions(version))
        items = ddragon.items(version)
    except Exception as e:
        log(f"Table des objets indisponible ({type(e).__name__}) : les objets seront donnés sans leur nom.")
    return items, keys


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


def process(session_dir: str, progress=None, log=None) -> dict:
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

    camps = geo.load_camps()
    h_det = detect.DET_W
    centers = []
    for c in camps:
        u, v = geo.game_to_px(c["x"], c["y"], detect.DET_W, h_det)
        centers.append((int(round(u)), int(round(v))))
    half = max(3, int(detect.DET_W * 0.022))

    wins = buildings.windows(detect.DET_W)

    def work(i: int):
        det = load_det(i)
        cands = matcher.candidates(det, k=6, threshold=0.3)
        hsv = cv2.cvtColor(np.clip(det, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV)
        markers = _marker_counts(hsv, centers, half)
        structs = buildings.count_pixels(None, wins, hsv)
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
    fountains = {p["champion"]: geo.FOUNTAIN[p["team"]] for p in players}
    track.follow_occluders(tracks, fountains, geo.respawn_seconds)
    for p in players:
        tr = tracks[p["champion"]]
        bridged = track.bridge_gaps(tr["x"], tr["y"], fountains[p["champion"]])
        tr["inf"] = [1 if (a or b) else 0 for a, b in zip(tr["inf"], bridged)]
        tr["x"] = [None if x is None else int(round(x)) for x in tr["x"]]
        tr["y"] = [None if y is None else int(round(y)) for y in tr["y"]]

    detection_warnings = []
    if cal.quality < 0.6:
        detection_warnings.append(f"Les icônes des champions ont été mal reconnues (qualité {cal.quality:.2f} "
                                  "sur 1) : les trajets sont peu fiables.")
    weak = [p.get("champion_name", p["champion"]) for p in players if seen[p["champion"]] < 0.35]
    if weak:
        detection_warnings.append("Champions vus moins de 35 % du temps : " + ", ".join(weak) + ".")
    for note in (minimap_doubt(meta.get("minimap") or {}), still_warning(meta.get("still_spans"), length)):
        if note:
            detection_warnings.append(note)
    captured = meta.get("replay_length") or (meta.get("replay") or {}).get("game_length")
    if captured and length < float(captured) - 20:
        detection_warnings.append(f"Seul le début de la partie a été enregistré (jusqu'à {geo.fmt_time(length)}).")
    settings.write_json(os.path.join(session_dir, "markers.json"),
                        {"times": [round(t, 2) for t in times], "camps": [c["id"] for c in camps],
                         "counts": all_markers})
    settings.write_json(os.path.join(session_dir, "structs.json"),
                        {"times": [round(t, 2) for t in times], "counts": all_structs})
    if version:
        meta["ddragon_version"] = version
    base = {"seen": {k: round(v, 3) for k, v in seen.items()}, "calibration": cal.to_json(), "frames": n,
            "detection_warnings": detection_warnings}
    return _finish(session_dir, meta, players, tracks, length, version, base,
                   {"times": times, "counts": all_structs}, progress, log, t_start)


def minimap_doubt(located: dict) -> str | None:
    """Phrase d'avertissement quand la capture a démarré sans certitude de filmer la minimap du replay."""
    if not located.get("ambiguous"):
        return None
    if (located.get("candidates") or 0) > 1:
        return ("Plusieurs minimaps étaient visibles à l'écran au début de la capture (une vidéo, une image du jeu "
                "ou un autre débrief sur un autre écran ?) et l'appli n'a pas pu vérifier laquelle était celle du "
                "replay. Si ce débrief est incohérent, refais la capture sans autre image du jeu à l'écran.")
    return ("Au début de la capture, l'appli n'a pas pu vérifier que l'image filmée était bien la minimap du replay : "
            "le jeu disait avoir masqué la sienne et rien n'avait changé à l'écran. Si ce débrief est incohérent "
            "(champions immobiles, trajets absurdes), refais la capture avec le replay bien visible et sans autre "
            "image du jeu à l'écran.")


def still_warning(spans, length: float) -> str | None:
    """Phrase d'avertissement quand l'image filmée est restée figée alors que le replay avançait."""
    spans = [(float(a), float(b)) for a, b in (spans or []) if b > a]
    if not spans:
        return None
    total = sum(b - a for a, b in spans)
    if length and total >= 0.8 * max(1.0, length - 60.0):
        return ("L'image filmée n'a pas bougé pendant presque toute la capture alors que le replay avançait : "
                "l'appli a filmé une image fixe (capture d'écran, vidéo en pause, fenêtre du jeu figée en "
                "arrière-plan), pas le replay en train de se jouer. Ce débrief n'est pas fiable : refais la capture "
                "avec le jeu bien visible à l'écran.")
    parts = ", ".join("de %s à %s" % (geo.fmt_time(a), geo.fmt_time(b)) for a, b in spans[:6])
    if len(spans) > 6:
        parts += " et %d autres passages" % (len(spans) - 6)
    return ("L'image de la minimap est restée figée %s alors que le replay avançait : le jeu n'était sans doute plus "
            "affiché en direct à ce moment-là (fenêtre figée en arrière-plan ?). Les positions de ces passages sont "
            "fausses ; si ça se reproduit, garde le jeu au premier plan pendant la capture." % parts)


def _trace(e: BaseException) -> str:
    return "".join(traceback.format_exception(type(e), e, e.__traceback__))[-1800:].rstrip()


def _attempt(what: str, log, fn, fallback):
    """Lance une étape qui ne doit pas pouvoir faire échouer tout le débrief.

    Renvoie (résultat, None) ; ou (fallback, « TypeDErreur : message ») après avoir écrit le détail au journal.
    """
    try:
        return fn(), None
    except Exception as e:
        log("%s : échec, le débrief continue sans. %s" % (what, _trace(e)))
        return fallback, "%s : %s" % (type(e).__name__, str(e)[:200])


def reanalyse(session_dir: str, progress=None, log=None, keep_better: bool = False) -> dict:
    """Refait l'analyse à partir des trajets déjà reconstitués, sans relire les images.

    Sert quand de nouvelles données arrivent (chronologie du client) ou quand les images ont été supprimées.
    Si elle échoue, le débrief d'avant est remis en place. `keep_better` : aussi quand le nouveau perdrait une section.
    """
    progress = progress or (lambda f, label: None)
    log = log or (lambda m: None)
    t_start = time.time()
    meta = settings.read_json(os.path.join(session_dir, "meta.json"), {}) or {}
    old = settings.read_json(os.path.join(session_dir, "analysis.json"))
    saved = settings.read_json(os.path.join(session_dir, "tracks.json"))
    if not isinstance(old, dict) or not isinstance(saved, dict) or not old.get("players"):
        raise PipelineError("Cette capture n'a pas encore été analysée : relance l'analyse complète.")
    progress(0.3, "Données de la partie")
    base = {"seen": old.get("seen") or {}, "calibration": old.get("calibration") or {}, "frames": old.get("frames"),
            "detection_warnings": old.get("detection_warnings", old.get("warnings") or [])}
    before = _snapshot(session_dir)
    had = [k for k in ("story", "economy", "lineup", "scoreboard") if old.get(k)] if keep_better else []
    try:
        analysis = _finish(session_dir, meta, old["players"], saved["champions"], float(saved["length"]),
                           meta.get("ddragon_version"), base,
                           settings.read_json(os.path.join(session_dir, "structs.json")), progress, log, t_start)
        lost = [k for k in had if not analysis.get(k)]
        if lost:
            raise PipelineError("L'analyse refaite serait moins complète que celle que tu as (%s) : l'ancienne est gardée."
                                % ", ".join(lost))
        return analysis
    except BaseException:
        _restore(session_dir, before)
        raise


#: ce qu'une analyse réécrit ; les images et les données de la partie ne sont jamais modifiées
WRITTEN = ("facts.json", "tracks.json", "analysis.json", "meta.json")


def _snapshot(session_dir: str) -> dict[str, bytes | None]:
    out: dict[str, bytes | None] = {}
    for name in WRITTEN:
        try:
            with open(os.path.join(session_dir, name), "rb") as f:
                out[name] = f.read()
        except FileNotFoundError:
            out[name] = None
    return out


def _restore(session_dir: str, files: dict[str, bytes | None]) -> None:
    """Remet le débrief d'avant, fichier par fichier, sans jamais en laisser un à moitié écrit."""
    for name, data in files.items():
        path = os.path.join(session_dir, name)
        if data is None:
            if os.path.exists(path):
                os.remove(path)
            continue
        with open(path + ".tmp", "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)


def _finish(session_dir: str, meta: dict, players: list[dict], tracks: dict, length: float, version: str | None,
            base: dict, structs: dict | None, progress, log, t_start: float) -> dict:
    """Des trajets au débrief : données de la partie, analyse jungle, moments clés, or et objets."""
    progress(0.9, "Données de la partie")
    # Les étapes ajoutées depuis la première version (données de la partie, tourelles, moments clés, or)
    # ne doivent pas pouvoir empêcher le débrief d'aboutir : en cas d'erreur, on continue sans elles,
    # on le dit dans le débrief et le détail part dans le journal.
    problems: list[str] = []
    item_table, champion_keys = _game_tables(meta, version, log)
    probable = {p["champion"]: [d["t"] for d in jungle.probable_deaths(tracks[p["champion"]], p["team"])[0]]
                for p in players}
    facts, _err = _attempt("Lecture des données de la partie", log, lambda: gamedata.collect(
        session_dir, meta, players, item_table, champion_keys, probable, log), None)
    if facts is None:
        facts = gamedata.empty(item_table, players)
        problems.append("Les données de la partie (or, objets, événements du jeu) n'ont pas pu être lues à cause "
                        "d'une erreur : ce débrief s'appuie sur la minimap seule.")
    seen_falls, fall_detail = ([], {})
    structs_ok = isinstance(structs, dict) and bool(structs.get("counts"))
    if structs_ok:
        got, _err = _attempt("Lecture des tourelles sur la minimap", log, lambda: buildings.falls(
            structs["times"], structs["counts"], tracks), None)
        if got is None:
            structs_ok = False
            problems.append("Les tourelles n'ont pas pu être lues sur la minimap à cause d'une erreur.")
        else:
            seen_falls, fall_detail = got
    # Capture arrêtée avant la fin (replay fermé, partie suivante qui commence) : le client raconte toute la partie.
    whole = style.cut({**meta, "length": length}, {"length": length})
    lead = gamedata.trim(facts, {p["champion"]: p["team"] for p in players},
                         min((len(t["x"]) for t in tracks.values()), default=0) - 1, whole)
    buildings_source = "events"
    if facts["buildings"] is None:
        facts["buildings"] = seen_falls if structs_ok else None
        buildings_source = "minimap" if structs_ok else None
    kills, objectives = facts["kills"], facts["objectives"]
    if kills:
        snapped, _err = _attempt("Recalage des morts sur l'endroit donné par le jeu", log,
                                 lambda: track.snap_to_deaths(tracks, kills), 0)
        if snapped:
            log(f"{snapped} mort(s) recalée(s) sur l'endroit donné par le jeu (icône cachée à ce moment-là).")

    progress(0.93, "Analyse jungle")
    try:
        analysis = jungle.analyse(players, tracks, length, kills=kills, objectives=objectives)
    except Exception as e:
        if kills is None and objectives is None:
            raise
        # Les événements du jeu ont une forme inattendue : on retombe sur la lecture de la minimap seule.
        log("Analyse jungle avec les événements du jeu : échec, on recommence sans eux. " + _trace(e))
        problems.append("Les événements du jeu (éliminations, objectifs) n'ont pas pu être utilisés à cause "
                        "d'une erreur : les morts sont déduites de la minimap.")
        kills = objectives = None
        facts["kills"] = facts["objectives"] = None
        analysis = jungle.analyse(players, tracks, length)
    analysis.update(base)
    analysis.update({
        "players": players, "warnings": list(base["detection_warnings"]) + facts["notes"] + problems,
        "length": length,
        "sources": {"deaths": "events" if kills is not None else "minimap",
                    "players": meta.get("players_source") or "minimap",
                    "objectives": "events" if objectives is not None else None,
                    "buildings": buildings_source,
                    "client": facts["sources"]["client"], "live": facts["sources"]["live"],
                    "live_items": facts["sources"]["live_items"], "rofl": facts["sources"]["rofl"],
                    "items": facts["sources"]["items"], "gold": facts["minutes"] is not None,
                    "purchases": None if facts["purchases"] is None else
                    ("client" if facts["sources"]["client"] else "live")},
    })
    if whole:
        analysis["whole"] = {"length": whole, "lead": lead}
    me = next((p for p in players if p.get("me")), None)
    analysis["me"] = {"champion": me["champion"], "team": me["team"],
                      "source": "choice" if meta.get("me_source") == "choice" else "name"} if me else None

    progress(0.96, "Moments clés, or et objets")
    told, err = _attempt("Moments clés", log, lambda: story.build(
        players, tracks, length, analysis["deaths"], analysis["junglers"], facts, analysis["me"]), None)
    analysis["story"] = told
    if told is None:
        analysis["story_error"] = err
        analysis["warnings"].append("Les moments clés n'ont pas pu être calculés pour cette partie à cause "
                                    "d'une erreur. Le reste du débrief est complet.")
    heroes = told["heroes"] if told else story.heroes_for(players, tracks, analysis["junglers"], analysis["me"])
    eco, err = _attempt("Or, farm et objets", log, lambda: economy.build(
        players, tracks, length, analysis["deaths"], analysis["junglers"], facts, heroes), None)
    analysis["economy"] = eco
    if eco is None:
        analysis["economy_error"] = err
        analysis["warnings"].append("La partie « Or, farm et objets » n'a pas pu être calculée pour cette partie "
                                    "à cause d'une erreur. Le reste du débrief est complet.")
    line, err = _attempt("Les dix joueurs et la conclusion", log, lambda: lineup.build(
        players, tracks, length, analysis["deaths"], analysis["junglers"], facts, analysis["teams"], told, heroes), None)
    analysis["lineup"] = line
    if line is None:
        analysis["lineup_error"] = err
        analysis["warnings"].append("La conclusion et la comparaison des joueurs n'ont pas pu être calculées pour "
                                    "cette partie à cause d'une erreur. Le reste du débrief est complet.")
    board, err = _attempt("Bilan de fin de partie", log, lambda: scoreboard.build(
        players, tracks, length, analysis["deaths"], analysis["junglers"], facts, line, heroes) if line else None, None)
    analysis["scoreboard"] = board
    if board is None and line is not None:
        analysis["scoreboard_error"] = err
        analysis["warnings"].append("Le bilan de fin de partie n'a pas pu être calculé pour cette partie à cause d'une "
                                    "erreur. Le reste du débrief est complet.")
    analysis["app_version"] = __version__
    analysis["final_stats"] = {champ: {k: st.get(k) for k in ("kills", "deaths", "assists", "win")}
                               for champ, st in (facts["final"] or {}).items()}
    settings.write_json(os.path.join(session_dir, "facts.json"), {
        "sources": facts["sources"], "offset": facts["offset"], "kills": facts["kills"],
        "objectives": facts["objectives"], "buildings": facts["buildings"], "minutes": facts["minutes"],
        "purchases": facts["purchases"], "final": facts["final"],
        "buildings_seen": seen_falls, "buildings_detail": fall_detail})
    settings.write_json(os.path.join(session_dir, "tracks.json"),
                        {"step": 1.0, "length": length, "champions": tracks})
    settings.write_json(os.path.join(session_dir, "analysis.json"), analysis)
    meta.update({"status": "done", "players": players, "length": length, "processed": time.time(),
                 "summary": summarize(meta, analysis), "process_seconds": round(time.time() - t_start, 1)})
    settings.write_json(os.path.join(session_dir, "meta.json"), meta)
    progress(1.0, "Terminé")
    log(f"Analyse terminée en {time.time() - t_start:.0f} s")
    return analysis


def summarize(meta: dict, analysis: dict) -> dict:
    """Ce qu'on affiche dans la liste des débriefs."""
    players = analysis.get("players") or []
    me = analysis.get("me")
    team = me["team"] if me else "blue"
    jungler = (analysis.get("teams") or {}).get(team, {}).get("champion")
    shown = next((p for p in players if me and p["champion"] == me["champion"]), None) \
        or next((p for p in players if p["champion"] == jungler), None)
    out = {"length": analysis.get("length"), "team": team, "jungler": jungler, "quality":
           (analysis.get("calibration") or {}).get("quality")}
    if shown:
        # Résultat et score : ceux de la partie (fichier du replay, jeu ou client), sinon ceux du joueur tel qu'il est listé.
        stats = (analysis.get("final_stats") or {}).get(shown["champion"]) or {}
        pick = lambda k: stats.get(k) if stats.get(k) is not None else shown.get(k)     # noqa: E731
        out.update({"champion": shown["champion"], "champion_name": shown.get("champion_name", shown["champion"]),
                    "win": pick("win"), "kills": pick("kills"), "deaths": pick("deaths"),
                    "assists": pick("assists"), "name": shown.get("name")})
    return out
