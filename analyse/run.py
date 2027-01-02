"""L'entrée unique : un relevé (docs/RELEVE.md) → l'analyse de la partie.

`analyse(releve)` ne lit aucun fichier, n'appelle aucun réseau et ne regarde pas l'heure : le même relevé donne toujours
le même résultat. Elle rend quatre documents :

- `meta` : ce qui décrit la capture, avec la ligne de résumé de la liste (`summary`) ;
- `analysis` : tout ce que les pages du débrief affichent ;
- `tracks` : les trajets, morts recalées sur l'endroit donné par le jeu ;
- `facts` : le détail des données retenues, utile pour comprendre un résultat.
"""
from __future__ import annotations

import traceback

from . import (__version__, avance, buildings, economy, gamedata, geo, invasion, jungle, lane, lineup, mesures, releve as reader,
               saison, scenes, scoreboard, story, style, track)

LOW_QUALITY = 0.6          # en dessous, les icônes ont été mal reconnues
LOW_SEEN = 0.35            # un champion vu moins longtemps que ça a un trajet peu sûr
PARTIAL_S = 20.0           # une lecture arrêtée plus tôt que ça avant la fin est signalée
STILL_SHARE = 0.8          # image figée pendant presque toute la capture : le débrief n'est pas fiable
SECTIONS = ("story", "economy", "lineup", "scoreboard", "measures", "advantage", "invasions", "scenes")
#: ce que le site range de l'analyse
META_KEYS = ("length", "captured_until", "game_version", "sample_dt", "speed", "mode", "still_spans", "minimap")


def analyse(releve: dict, log=None) -> dict:
    """`releve` : ce que rendent `releve.read` ou `releve.check`. Lève une erreur si même l'analyse jungle échoue.

    Toute l'analyse lit la fiche de la saison où la partie s'est jouée (`saison`)."""
    with saison.playing(releve["capture"]["game_version"]):
        return _analyse(releve, log)


def _analyse(releve: dict, log=None) -> dict:
    log = log or (lambda m: None)
    capture, me = releve["capture"], releve["me"]
    length = capture["length"]
    players = [dict(p, me=bool(me and p["champion"] == me["champion"])) for p in releve["players"]]
    tracks = {c: {axis: list(tr[axis]) for axis in ("x", "y", "inf")} for c, tr in releve["tracks"]["champions"].items()}
    teams = {p["champion"]: p["team"] for p in players}
    # Une étape secondaire (données de la partie, tourelles, moments clés, or) ne doit pas empêcher le débrief
    # d'aboutir : en cas d'erreur, on continue sans elle, on le dit dans le débrief et le détail part dans le journal.
    problems: list[str] = []
    probable = {p["champion"]: [d["t"] for d in jungle.probable_deaths(tracks[p["champion"]], p["team"])[0]]
                for p in players}
    facts, _err = _attempt("Lecture des données de la partie", log, lambda: gamedata.collect(releve, probable, log), None)
    if facts is None:
        facts = gamedata.empty(releve["items"], releve["players"])
        problems.append("Les données de la partie (or, objets, événements du jeu) n'ont pas pu être lues à cause "
                        "d'une erreur : ce débrief s'appuie sur la minimap seule.")
    seen_falls, fall_detail = [], {}
    read = releve["buildings"]
    structs_ok = bool(read and read["times"])
    if structs_ok:
        got, _err = _attempt("Lecture des tourelles sur la minimap", log, lambda: buildings.falls(
            read["times"], read["pixels"], tracks), None)
        if got is None:
            structs_ok = False
            problems.append("Les tourelles n'ont pas pu être lues sur la minimap à cause d'une erreur.")
        else:
            seen_falls, fall_detail = got
    # Capture arrêtée avant la fin (replay fermé, partie suivante qui commence) : le client raconte toute la partie.
    whole = style.cut({"replay": {"game_length": capture["game_length"]}, "replay_length": capture["replay_length"]},
                      {"length": length})
    lead = gamedata.trim(facts, teams, min((len(t["x"]) for t in tracks.values()), default=0) - 1, whole)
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

    try:
        out = jungle.analyse(players, tracks, length, kills=kills, objectives=objectives)
    except Exception as e:
        if kills is None and objectives is None:
            raise
        # Les événements du jeu ont une forme inattendue : on retombe sur la lecture de la minimap seule.
        log("Analyse jungle avec les événements du jeu : échec, on recommence sans eux. " + _trace(e))
        problems.append("Les événements du jeu (éliminations, objectifs) n'ont pas pu être utilisés à cause "
                        "d'une erreur : les morts sont déduites de la minimap.")
        kills = objectives = None
        facts["kills"] = facts["objectives"] = None
        out = jungle.analyse(players, tracks, length)
    doubts = capture_warnings(releve)
    out.update({
        "seen": capture["seen"], "calibration": capture["calibration"], "frames": capture["frames"],
        "detection_warnings": doubts, "players": players, "warnings": doubts + facts["notes"] + problems,
        "length": length, "runes": releve["runes"],
        "camps": geo.load_camps(),                 # ceux de la version de cette partie : la page les dessine
        "sources": {"deaths": "events" if kills is not None else "minimap",
                    "players": capture["players_source"] or "minimap",
                    "objectives": "events" if objectives is not None else None,
                    "buildings": buildings_source,
                    "client": facts["sources"]["client"], "live": facts["sources"]["live"],
                    "live_items": facts["sources"]["live_items"], "rofl": facts["sources"]["rofl"],
                    "items": facts["sources"]["items"], "gold": facts["minutes"] is not None,
                    "purchases": None if facts["purchases"] is None else
                    ("client" if facts["sources"]["client"] else "live")},
        "me": {"champion": me["champion"], "team": teams[me["champion"]], "source": me["source"]} if me else None})
    if whole:
        out["whole"] = {"length": whole, "lead": lead}

    told = _section(out, "story", log, "Moments clés", "Les moments clés n'ont pas pu être calculés",
                    lambda: story.build(players, tracks, length, out["deaths"], out["junglers"], facts, out["me"]))
    heroes = told["heroes"] if told else story.heroes_for(players, tracks, out["junglers"], out["me"])
    _section(out, "economy", log, "Or, farm et objets", "La partie « Or, farm et objets » n'a pas pu être calculée",
             lambda: economy.build(players, tracks, length, out["deaths"], out["junglers"], facts, heroes))
    line = _section(out, "lineup", log, "Les dix joueurs et la conclusion",
                    "La conclusion et la comparaison des joueurs n'ont pas pu être calculées", lambda: lineup.build(
                        players, tracks, length, out["deaths"], out["junglers"], facts, out["teams"], told, heroes))
    if line is None:
        out["scoreboard"] = None
    else:
        _section(out, "scoreboard", log, "Bilan de fin de partie", "Le bilan de fin de partie n'a pas pu être calculé",
                 lambda: scoreboard.build(players, tracks, length, out["deaths"], out["junglers"], facts, line, heroes))
    ctx = story.Ctx(players, tracks, length, out["deaths"], out["junglers"], facts)
    counted = _section(out, "measures", log, "Mesures de la jungle", "Les mesures de ta jungle n'ont pas pu être calculées",
                       lambda: mesures.build(ctx, out["teams"], line))
    out["advantage"] = out["invasions"] = None
    if counted is not None:
        _section(out, "advantage", log, "Avantages", "Le suivi de ton avance n'a pas pu être calculé",
                 lambda: avance.build(ctx, counted, out["teams"], told))
        _section(out, "invasions", log, "Morts de l'autre jungler", "Ce que tu fais quand l'autre jungler meurt n'a pas pu être regardé",
                 lambda: invasion.build(ctx, counted, out["teams"]))
    _section(out, "lanes", log, "Mesures des lanes", "Les mesures de ta lane n'ont pas pu être calculées", lambda: lane.build(ctx, line, told))
    _section(out, "scenes", log, "Scènes", "Les scènes n'ont pas pu être choisies", lambda: scenes.build(out, tracks))
    out["app_version"] = __version__
    out["final_stats"] = {champ: {k: st.get(k) for k in ("kills", "deaths", "assists", "win")}
                          for champ, st in (facts["final"] or {}).items()}
    meta = {k: capture[k] for k in META_KEYS}
    meta.update(created=releve["created"], app_version=releve["plugin"], simulated=releve["simulated"],
                minimap={k: capture["minimap"][k] for k in ("verified", "ambiguous")}, summary=summarize(out))
    return {"meta": meta, "analysis": out, "tracks": {"step": 1.0, "length": length, "champions": tracks},
            "facts": {**{k: facts[k] for k in ("sources", "offset", "kills", "objectives", "buildings", "minutes",
                                               "purchases", "final")},
                      "buildings_seen": seen_falls, "buildings_detail": fall_detail}}


def _section(out: dict, key: str, log, what: str, failed: str, fn):
    """Range une section du débrief ; si elle échoue, la section vaut None et le débrief dit pourquoi."""
    out[key], err = _attempt(what, log, fn, None)
    if out[key] is None:
        out[key + "_error"] = err
        out["warnings"].append("%s pour cette partie à cause d'une erreur. Le reste du débrief est complet." % failed)
    return out[key]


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


# ------------------------------------------------------ doutes sur la capture
def capture_warnings(releve: dict) -> list[str]:
    """Ce que la qualité de la capture oblige à dire avant tout le reste."""
    capture, out = releve["capture"], []
    length, quality = capture["length"], capture["calibration"].get("quality")
    if quality is not None and quality < LOW_QUALITY:
        out.append(f"Les icônes des champions ont été mal reconnues (qualité {quality:.2f} "
                   "sur 1) : les trajets sont peu fiables.")
    weak = [p["champion_name"] for p in releve["players"] if capture["seen"].get(p["champion"], 1.0) < LOW_SEEN]
    if weak:
        out.append("Champions vus moins de %d %% du temps : " % round(100 * LOW_SEEN) + ", ".join(weak) + ".")
    out += [note for note in (minimap_doubt(capture["minimap"]), still_warning(capture["still_spans"], length)) if note]
    if not releve["simulated"] and saison.undescribed(capture["game_version"]):
        out.append(saison.undescribed(capture["game_version"]))
    whole = capture["replay_length"] or capture["game_length"]
    if whole and length < float(whole) - PARTIAL_S:
        out.append(f"Seul le début de la partie a été enregistré (jusqu'à {geo.fmt_time(length)}).")
    return out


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
    if length and total >= STILL_SHARE * max(1.0, length - 60.0):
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


# ------------------------------------------------------------------- résumé
def summarize(analysis: dict) -> dict:
    """La ligne qui représente la partie dans une liste."""
    players, me = analysis["players"], analysis.get("me")
    team = me["team"] if me else "blue"
    jungler = (analysis.get("teams") or {}).get(team, {}).get("champion")
    shown = next((p for p in players if me and p["champion"] == me["champion"]), None) \
        or next((p for p in players if p["champion"] == jungler), None)
    out = {"length": analysis.get("length"), "team": team, "jungler": jungler,
           "quality": (analysis.get("calibration") or {}).get("quality")}
    if shown:
        # Résultat et score : ceux de la partie (fichier du replay, jeu ou client), sinon ceux du joueur tel qu'il est listé.
        stats = (analysis.get("final_stats") or {}).get(shown["champion"]) or {}
        pick = lambda k: stats.get(k) if stats.get(k) is not None else shown.get(k)     # noqa: E731
        out.update({"champion": shown["champion"], "champion_name": shown["champion_name"], "win": pick("win"),
                    "kills": pick("kills"), "deaths": pick("deaths"), "assists": pick("assists")})
    return out


def missing(analysis: dict) -> list[str]:
    """Les sections que cette analyse n'a pas pu calculer."""
    return [k for k in SECTIONS if not analysis.get(k)]


#: raccourcis pour qui reçoit des octets : un import suffit
read, Refused = reader.read, reader.Refused
