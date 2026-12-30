"""Ton style de jeu : ce qui revient d'une partie à l'autre, et ce que tu peux travailler en premier.

En deux temps :
- `digest` résume une partie analysée en quelques lignes de JSON (c'est ce que le site garde pour ses calculs) ;
- `build` met les résumés côte à côte.

Il n'existe ici aucune moyenne par rang : chaque chiffre est comparé à celui de la personne qui tient le même rôle
en face, dans la même partie. Un constat n'est écrit que s'il revient assez souvent (seuils ci-dessous), et ce qui
distingue tes victoires de tes défaites est dit comme un constat, jamais comme une cause.

Bibliothèque standard uniquement : ce module sert aussi au site, qui n'a ni NumPy ni OpenCV.
"""
from __future__ import annotations

import bisect
import json
import math
import os
import re
import statistics

from . import avance
from .economy import UNSPENT, UNSPENT_AT_DEATH
from .geo import fmt_time
from .jungle import EARLY_END
from .mesures import RIVAL_SEEN
from .scoreboard import SAME
from .story import _join, _pl, _po

FORMAT = 2                 # 2 : avec les mesures de la jungle (`mes`) ; un résumé au format 1 se lit encore, sans elles
MIN_LENGTH = 600.0         # une partie plus courte (abandon, remake) ne dit rien d'un style
CUT_S = 60.0               # une capture arrêtée plus d'une minute avant la fin est une capture incomplète
MIN_GAMES = 5              # en dessous, seuls les chiffres bruts sont montrés
OFTEN = 0.65               # « le plus souvent » : à peu près deux parties sur trois…
LEAST_HITS = 4             # … et au moins quatre parties
HALF = 0.5                 # pour des morts, des passages, des moments : au moins la moitié…
LEAST_EVENTS = 8           # … sur au moins huit
RARE = 0.1                 # une lane où tu passes moins d'une fois sur dix…
RARE_EVENTS = 20           # … sur au moins vingt passages
SIDE_MARGIN = 0.05         # temps par côté : entre 45 et 55 %, aucun côté ne l'emporte
EARLY_SAME = 200           # po d'écart à 14:00 : en dessous, égalité
REPEAT = 2                 # une erreur compte dans une partie si elle y arrive au moins deux fois
LEAST_LOST = 3             # moments perdus qu'il faut dans une partie pour dire où tu étais
SPLIT_GAMES = 5            # victoires et défaites (ou parties récentes et précédentes) : au moins cinq de chaque
SPLIT_SHARE = 0.75         # le chiffre est plus haut dans au moins trois comparaisons sur quatre…
SPLIT_Z = 2.0              # … et l'écart dépasse ce que le hasard produit d'habitude avec si peu de parties
RECENT_MAX = 10            # « dernières parties » : le tiers le plus récent, entre SPLIT_GAMES et dix
PROOFS = 3                 # parties à revoir données en preuve
MAX_BYTES = 8000           # taille d'un résumé de partie

ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
LANES = ("top", "mid", "bot")
CASES = ("died", "present", "absent_near", "absent_far", "dead_before", "unknown")
PLACES = ("own", "enemy", "river", "top", "mid", "bot", "base")
AXES = ("farm", "farm_all", "gold", "early", "kp", "objectives", "vision", "survival", "counter")
#: d'où vient chaque axe dans le bilan de fin de partie (clé de scoreboard)
AXIS_SOURCE = {"farm": "jungle_cs", "farm_all": "csm", "gold": "gpm", "kp": "kp", "objectives": "damage_objectives",
               "vision": "vpm", "survival": "deaths", "counter": "jungle_cs_enemy"}
REASONS = {
    "old": "Analysée avec une ancienne version : relance l'analyse pour la compter.",
    "failed": "L'analyse est incomplète : relance-la pour la compter.",
    "no_player": "Tu n'as pas dit quel joueur tu es dans cette partie.",
    "short": "Moins de %d minutes : trop court pour parler de style." % (MIN_LENGTH // 60),
}


# ---------------------------------------------------------------------------
# Le résumé d'une partie
# ---------------------------------------------------------------------------

def why_not(meta: dict, analysis: dict) -> str | None:
    """Pourquoi cette partie ne peut pas compter (clé de REASONS), ou None si elle peut."""
    if not isinstance(analysis, dict) or not analysis:
        return "failed"
    if any(key not in analysis for key in ("lineup", "story", "scoreboard")):
        return "old"
    if not isinstance(analysis.get("me"), dict):
        return "no_player"
    if any(not isinstance(analysis[key], dict) for key in ("lineup", "story", "scoreboard")):
        return "failed"
    length = _num(analysis.get("length"), 0, 36000)
    if length is None:
        return "failed"
    return "short" if length < MIN_LENGTH else None


def cut(meta: dict, analysis: dict) -> float | None:
    """La vraie durée de la partie si la capture s'est arrêtée avant la fin, sinon None."""
    meta = meta if isinstance(meta, dict) else {}
    told = analysis.get("whole") if isinstance(analysis.get("whole"), dict) else {}
    replay = meta.get("replay") if isinstance(meta.get("replay"), dict) else {}
    whole = next((v for v in (_num(x, 1, 36000) for x in (
        told.get("length"), replay.get("game_length"), meta.get("replay_length"))) if v), None)
    filmed = _num(analysis.get("length"), 0, 36000)
    return float(whole) if whole and filmed is not None and filmed < whole - CUT_S else None


def digest(meta: dict, analysis: dict) -> dict | None:
    """Le résumé compact d'une partie, vu du joueur désigné comme « toi ». None si elle ne peut pas compter.

    `meta["order"]` (numéro de la partie), s'il est donné, passe avant celui du replay.
    """
    meta = meta if isinstance(meta, dict) else {}
    if why_not(meta, analysis):
        return None
    try:
        out = _clean(_digest(meta, analysis))
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError):
        return None
    if out is None or len(json.dumps(out)) > MAX_BYTES:
        return None
    return out


def game_order(meta: dict) -> int | None:
    """Le numéro de la partie : lui suit l'ordre des parties, pas la date de capture."""
    replay = meta.get("replay") if isinstance(meta.get("replay"), dict) else {}
    for v in (meta.get("order"), replay.get("game_id")):
        if _int(v, 1, 10 ** 15) is not None:
            return _int(v, 1, 10 ** 15)
    m = re.search(r"(\d{6,15})", os.path.basename(str(replay.get("file") or "")))
    return int(m.group(1)) if m else None


def _place(zone: str | None, team: str) -> str | None:
    """Une zone de la carte, dite par rapport à toi : ta jungle, la jungle d'en face, la rivière, une lane, une base."""
    zone = zone or ""
    if zone.startswith("jungle_"):
        return "own" if zone.startswith("jungle_" + team) else "enemy"
    if zone.startswith("river"):
        return "river"
    return "base" if zone.startswith("base_") else (zone if zone in LANES else None)


def _digest(meta: dict, a: dict) -> dict | None:
    me, team = a["me"]["champion"], a["me"]["team"]
    foe = "red" if team == "blue" else "blue"
    board = (a["scoreboard"].get("teams") or {}).get(team) or {}
    rows = a["lineup"]["players"]
    if board.get("hero") != me or me not in rows:
        return None
    rival, mine = board.get("rival"), rows[me]
    figures = {r["key"]: [r["a"], r["b"]] for g in board.get("groups") or [] for r in g["rows"]}
    axes = {key: figures.get(source) for key, source in AXIS_SOURCE.items()}
    if not (mine.get("deaths_exact") and (rows.get(rival) or {}).get("deaths_exact")):
        axes["survival"] = None                    # morts déduites de la minimap : pas assez sûres pour départager
    duel = next((d for d in a["lineup"]["teams"][team]["duels"] if d["us"] == me and d["them"] == rival), None)
    axes["early"] = [duel["gold_14"], 0] if duel and duel.get("gold_14") is not None else None
    told = a["story"]["summary"]
    summary = told.get(team) or {}
    follows_me = summary.get("hero") == me
    views = [(m["t0"], m["views"][team]) for m in a["story"]["moments"]] if follows_me else []
    other_side = told.get(foe) or {}
    other_side = other_side if rival and other_side.get("hero") == rival else None
    their_lost = [v for v in (m["views"][foe] for m in a["story"]["moments"])
                  if v["verdict"] == "bad"] if other_side else None
    eco = (a.get("economy") or {}).get(team) or {}
    unspent = None
    if (a.get("sources") or {}).get("gold") and eco.get("hero") == me:
        unspent = [n["t"] for n in eco.get("notes") or [] if n["type"] == "unspent"]
    win = summary.get("win")
    if win is None:
        win = ((a.get("final_stats") or {}).get(me) or {}).get("win")
    case = lambda v: "died" if (v.get("case") or "").startswith("died") else v.get("case")      # noqa: E731
    whole = cut(meta, a)                           # capture coupée : le détail des morts et des achats est incomplet
    return {
        "v": FORMAT, "order": game_order(meta), "created": meta.get("created"), "length": whole or a["length"],
        "champion": me, "champion_name": mine.get("label") or me, "role": mine.get("role"),
            "jungle": board.get("jungle"),
        "win": win, "rival": rival, "rival_name": (rows.get(rival) or {}).get("label"), "exact": a.get("exact_deaths"),
        "cut": bool(whole),
        "kda": [mine.get("kills"), mine.get("deaths"), mine.get("assists")], "axes": axes,
        "deaths": [[d["t"], _place(d.get("zone"), team), d.get("alone"), d.get("tower"), d.get("first")]
                   for d in mine.get("deaths_list") or []],
        "rival_deaths": [rows[rival].get("deaths_alone"), rows[rival].get("deaths_tower")] if rival in rows else None,
        "lost": [[t, case(v)] for t, v in views if v["verdict"] == "bad"] if follows_me else None,
        "won": [case(v) for t, v in views if v["verdict"] == "good"] if follows_me else None,
        "paid": [c["t"] for c in summary.get("chains") or []] if follows_me else None,
        "rival_paid": len(other_side.get("chains") or []) if other_side else None,
        "rival_lost": [sum(1 for v in their_lost if case(v) == "absent_far"), len(their_lost)] if other_side else None,
        "unspent": None if whole else unspent, "path": _path(a, me, team, foe) if board.get("jungle") else None,
        "mes": _measures(a, me, team) if board.get("jungle") else None,
    }


def _path(a: dict, me: str, team: str, foe: str) -> dict | None:
    """Ce qui ne concerne que la jungle : premier clear, passages en lane, camps, côté de la carte (avant 14:00)."""
    j, e = (a.get("teams") or {}).get(team) or {}, (a.get("teams") or {}).get(foe) or {}
    if j.get("champion") != me:
        return None
    clear, full = j.get("first_clear"), a["length"] >= EARLY_END
    lanes = [p for p in j.get("lanes") or [] if p["t_in"] < EARLY_END]
    contact = [p for p in lanes if p["gank"]]
    camps = [v for v in j.get("visits") or [] if v["clear"] and v["t_in"] < EARLY_END]
    zones = j.get("zones_early") or {}
    return {
        "clear": [clear["start_side"], clear["count"], clear["full"], clear["t_end"]] if clear else None,
        "first_lane": lanes[0]["lane"] if lanes else None, "early": full,
        "contacts": {lane: sum(1 for p in contact if p["lane"] == lane) for lane in LANES},
        "contact_kills": sum(1 for p in contact if p["kills"]),
        "rival_contacts": sum(1 for p in e["lanes"] if p["gank"] and p["t_in"] < EARLY_END)
            if e.get("lanes") is not None
        else None,
        "camps": len(camps), "enemy_camps": sum(1 for v in camps if v["enemy"]),
        "top_share": round(zones["side_share"]["top"], 3) if (zones.get("seen") or 0) > 120 else None,
    }


def _measures(a: dict, me: str, team: str) -> dict | None:
    """Les mesures de la jungle, réduites à ce qu'il faut pour choisir quoi travailler (voir `mesures` et `avance`)."""
    m = ((a.get("measures") or {}).get("teams") or {}).get(team) or {}
    v = ((a.get("advantage") or {}).get("teams") or {}).get(team) or {}
    if m.get("who") != me:
        return None
    clear, camps, series = m["clear"], m["camps"], v.get("series")
    run = lambda r: [r["t1"], r["count"], r["done4"]] if r else [None, None, None]                    # noqa: E731
    waits = {"top": 0.0, "bot": 0.0}
    for w in camps["waits"]:
        waits[w["side"]] += w["t1"] - w["t0"]
    side = max(waits, key=waits.get)
    farm = camps["cs14"] if None not in camps["cs14"].values() else camps["cs10"]
    lead = [None, None]
    if series:
        at = [g for t, g in zip(series["t"], series["gold"]) if t <= EARLY_END + 1]
        lead = [at[-1] if series["t"][-1] >= EARLY_END - 1 else None, series["gold"][-1]]
    peak, fall = v.get("peak"), v.get("descent")
    mine, theirs = clear["me"] or {}, clear["rival"] or {}
    gaps = (a["measures"]["rhythm"] != "normal", (m["seen"]["rival"] or 0) < RIVAL_SEEN)
    return {
        "v": 1, "src": [v.get("source") or "none", m["seen"]["rival"], bool(a.get("exact_deaths"))],
        "clear": run(mine) + run(theirs) + [clear["gap"], mine.get("gap_max"), mine.get("stopped_by"), clear["at"],
                                            mine.get("camp_time"), theirs.get("camp_time")],
        "camps": [camps["standing"]["me"], camps["standing"]["rival"], farm["me"], farm["rival"], camps["done"]["me"],
                  camps["done"]["rival"], side if waits[side] >= 2 * min(waits.values()) and waits[side] >= 180 else None],
        "idle": [[i["t0"], i["t1"] - i["t0"], len(i["up"])] for i in m["idle"] if i["t0"] < EARLY_END][:6],
        "backs": [[b["t"], b["gold"], b["missed"]] for b in m["backs"] if b["t"] < EARLY_END][:12],
        "ganks": [[g["t0"], g["lane"], g["result"], len(g["up"]), round(g["t1"] - g["t0"])]
                  for g in m["ganks"] if g["t0"] < EARLY_END][:16],
        "behind": [[b["t"], b["case"], b["left"]] for b in m["behind"]][:8],
        "obj": [[o["t"], o["type"], int(o["ours"]), o["me"]["state"], o["alive"]["us"], o["alive"]["them"], o["me"]["died"]]
                for o in m["objectives"]][:14],
        "adv": [[g["t1"], g["from"], g["verdict"], g["cause"], g["delta"], int(g["costly"])] for g in v.get("list") or []][:16],
        "peak": [peak["t"], peak["gold"], peak["team_gold"], int(peak["carry"])] if peak else None,
        "descent": [fall["t0"], fall["t1"], fall["gold0"], fall["gold1"], fall["cause"]] if fall else None,
        "lead": lead, "wards": [m["wards"]["control"]["me"], m["wards"]["control"]["rival"]],
        "why": {"camps": "rythme" if gaps[0] else camps["why"], "rival": "rival_non_vu" if gaps[1] else None, "or": v.get("why"),
                "clear": clear["why"]},
    }


# ---------------------------------------------------------------------------
# Relecture d'un résumé : il peut venir d'une source qu'on ne maîtrise pas
# ---------------------------------------------------------------------------

def _num(v, lo: float, hi: float) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:      # NaN échoue aussi ici
        return None
    return v


def _int(v, lo: int, hi: int) -> int | None:
    v = _num(v, lo, hi)
    return None if v is None or v != int(v) else int(v)


def _flag(v) -> bool | None:
    return v if isinstance(v, bool) else None


def _text(v, cap: int = 40) -> str | None:
    if not isinstance(v, str):
        return None
    v = "".join(c for c in v if c.isprintable())[:cap].strip()
    return v or None


def _one_of(v, allowed) -> str | None:
    return v if isinstance(v, str) and v in allowed else None


def _list(v, cap: int = 60) -> list | None:
    return v[:cap] if isinstance(v, list) else None


def _times(v) -> list[float] | None:
    rows = _list(v)
    return None if rows is None else sorted(round(t, 1) for t in rows if _num(t, 0, 36000) is not None)


def _pair(v, lo: float, hi: float) -> list | None:
    """Deux chiffres comparables (toi, en face), ou None s'il en manque un."""
    if not isinstance(v, list) or len(v) != 2:
        return None
    pair = [_num(x, lo, hi) for x in v]
    return None if None in pair else pair


def _clean(d) -> dict | None:
    """Le résumé ramené à la forme attendue : absent ou incohérent devient None."""
    if not isinstance(d, dict) or d.get("v") not in (1, FORMAT) or isinstance(d.get("v"), bool):
        return None
    champion, length = _text(d.get("champion")), _num(d.get("length"), MIN_LENGTH, 36000)
    if not champion or length is None:
        return None
    jungle = d.get("jungle") is True
    axes = d.get("axes") if isinstance(d.get("axes"), dict) else {}
    kda = d.get("kda") if isinstance(d.get("kda"), list) and len(d["kda"]) == 3 else [None] * 3
    kda = [_int(v, 0, 500) for v in kda]
    deaths = []
    for r in _list(d.get("deaths")) or []:
        if isinstance(r, list) and len(r) == 5 and _num(r[0], 0, 36000) is not None:
            deaths.append([round(r[0], 1), _one_of(r[1], PLACES)] + [_flag(v) for v in r[2:]])
    lost = _list(d.get("lost"))
    if lost is not None:
        lost = [[round(r[0], 1), _one_of(r[1], CASES) or "unknown"] for r in lost
                if isinstance(r, list) and len(r) == 2 and _num(r[0], 0, 36000) is not None]
    won = _list(d.get("won"))
    counts = lambda v: _pair([_int(x, 0, 500) for x in v], 0, 500) if isinstance(v, list) else None       # noqa: E731
    out = {
        "v": FORMAT, "order": _int(d.get("order"), 1, 10 ** 15), "created": _num(d.get("created"), 0, 1e11),
           "length": length,
        "champion": champion, "champion_name": _text(d.get("champion_name")) or champion,
        "role": _one_of(d.get("role"), ROLES), "jungle": jungle, "win": _flag(d.get("win")),
           "rival": _text(d.get("rival")),
        "rival_name": _text(d.get("rival_name")) or _text(d.get("rival")), "exact": d.get("exact") is True,
        "cut": d.get("cut") is True,
        "kda": None if None in kda else kda,
        "axes": {k: _pair(axes.get(k), -1e6 if k == "early" else 0, 1e7) for k in AXES},
        "deaths": deaths, "rival_deaths": counts(d.get("rival_deaths")), "rival_lost": counts(d.get("rival_lost")),
        "lost": lost,
        "won": None if won is None else [_one_of(v, CASES) or "unknown" for v in won],
        "paid": _times(d.get("paid")), "rival_paid": _int(d.get("rival_paid"), 0, 500),
           "unspent": _times(d.get("unspent")),
        "path": _clean_path(d.get("path")) if jungle else None,
        "mes": _clean_measures(d.get("mes")) if jungle else None,
    }
    return out


def _clean_path(p) -> dict | None:
    if not isinstance(p, dict):
        return None
    c = p.get("clear") if isinstance(p.get("clear"), list) and len(p["clear"]) == 4 else None
    if c is not None:
        c = [_one_of(c[0], ("top", "bot")), _int(c[1], 1, 12), _flag(c[2]), _num(c[3], 0, 36000)]
    contacts = p.get("contacts") if isinstance(p.get("contacts"), dict) else {}
    contacts = {lane: _int(contacts.get(lane), 0, 200) for lane in LANES}
    return {"clear": c, "first_lane": _one_of(p.get("first_lane"), LANES), "early": p.get("early") is True,
            "contacts": None if None in contacts.values() else contacts,
            "contact_kills": _int(p.get("contact_kills"), 0, 500),
            "rival_contacts": _int(p.get("rival_contacts"), 0, 500), "camps": _int(p.get("camps"), 0, 500),
            "enemy_camps": _int(p.get("enemy_camps"), 0, 500), "top_share": _num(p.get("top_share"), 0, 1)}


_T = (0, 36000)
_CUTS = ("lane", "combat", "mort", "base", "capture")
_WHYS = ("rival_non_vu", "trop_peu_vu", "coupe", "camps_differents", "rythme", "trop_court", "sans_or", "sans_evenements")
_RUN = [_T, (1, 6), bool]
#: ce que chaque liste contient, case par case : des bornes, des mots permis ou un oui/non
_MES_ONE = {
    "src": [("minutes", "events", "none"), (0, 1), bool],
    "clear": _RUN + _RUN + [(-600, 600), _T, _CUTS, (1, 6), _T, _T],
    "camps": [(0, 1), (0, 1), (0, 1000), (0, 1000), (0, 200), (0, 200), ("top", "bot")],
    "peak": [_T, (0, 1e5), (-2e5, 2e5), (0, 1)], "descent": [_T, _T, (-1e5, 1e5), (-1e5, 1e5), avance.CAUSES],
    "lead": [(-1e5, 1e5), (-1e5, 1e5)], "wards": [(0, 200), (0, 200)],
}
#: les listes de listes : longueur la plus grande, cases, et celles sans lesquelles une ligne ne vaut rien
_MES_MANY = {
    "idle": (6, [_T, _T, (0, 6)], 2), "backs": (12, [_T, (0, 1e5), (0, 6)], 1),
    "ganks": (16, [_T, LANES, ("elimination", "assistance", "echange", "mort", "sans"), (0, 6), _T], 4),
    "behind": (8, [_T, ("reparti", "sur_place", "pas_venu", "mort", "inconnu"), _T], 2),
    "obj": (14, [_T, ("Dragon", "Horde", "Herald", "Baron", "Atakhan"), (0, 1), ("place", "retard", "loin", "mort", "inconnu"),
                 (0, 5), (0, 5), _T], 4),
    "adv": (16, [_T, avance.KINDS, ("creuse", "garde", "rendu", "inconnu"), avance.CAUSES, (-1e5, 1e5), (0, 1)], 3),
}


def _cells(row, shape: list) -> list | None:
    if not isinstance(row, list) or len(row) != len(shape):
        return None
    out = []
    for v, want in zip(row, shape):
        v = _flag(v) if want is bool else _one_of(v, want) if isinstance(want[0], str) else _num(v, *want)
        out.append(round(v, 2) if isinstance(v, float) else v)
    return out


def _clean_measures(m) -> dict | None:
    if not isinstance(m, dict) or m.get("v") != 1 or isinstance(m.get("v"), bool):
        return None
    out: dict = {"v": 1}
    for key, shape in _MES_ONE.items():
        out[key] = _cells(m.get(key), shape)
    if out["src"] is None or out["clear"] is None or out["camps"] is None:
        return None
    for key, (most, shape, least) in _MES_MANY.items():
        rows = [_cells(r, shape) for r in _list(m.get(key), most) or []]
        out[key] = [r for r in rows if r is not None and None not in r[:least]]
    for key in ("peak", "descent"):
        if out[key] is not None and None in out[key][:4]:
            out[key] = None
    for key in ("lead", "wards"):
        out[key] = out[key] or [None, None]
    why = m.get("why") if isinstance(m.get("why"), dict) else {}
    out["why"] = {key: _one_of(why.get(key), _WHYS) for key in ("camps", "rival", "or", "clear")}
    return out


# ---------------------------------------------------------------------------
# Petits outils de comptage et d'écriture
# ---------------------------------------------------------------------------

def _often(hits: int, n: int) -> bool:
    return n >= MIN_GAMES and hits >= LEAST_HITS and hits >= OFTEN * n - 1e-9


def _games(hits: int, n: int) -> str:
    """« dans 12 parties sur 15 », « dans tes 15 parties »."""
    return "dans tes %d parties" % n if hits == n else "dans %s sur %d" % (_pl(hits, "partie", "parties"), n)


def _dec(v: float, digits: int = 1) -> str:
    text = "%.*f" % (digits, abs(v))
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return ("−" if v < 0 and float(text) else "") + text.replace(".", ",")


def _pct(v: float) -> str:
    return "%d %%" % round(100 * v)


def _median(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def _side(a: float, b: float, sense: int, margin: float | None = None) -> str:
    """« ahead », « behind » ou « even », avec la même marge que le bilan d'une partie."""
    if a == b or abs(a - b) <= (SAME * max(abs(a), abs(b)) if margin is None else margin):
        return "even"
    return "ahead" if (a > b) == (sense > 0) else "behind"


def _signed_gap(v: float, one: str, many: str, digits: int = 0) -> str:
    """« 14 monstres de plus », « 2 morts de moins », « aucun écart »."""
    size = round(abs(v), digits)
    if not size:
        return "aucun écart"
    return "%s %s de %s" % (_dec(size, digits) if digits else _po(size), one if size < 2 else many, "plus" if v > 0
                            else "moins")


#: clé, libellé, sens, écart en toutes lettres, « tu fais plus », « tu fais moins » ({q} : « que l'autre jungler »)
AXIS = {
    "farm": ("Farm de jungle", 1, lambda v: _signed_gap(v, "monstre", "monstres", 1),
             "tu farmes plus{q}", "tu farmes moins{q}"),
    "farm_all": ("Farm", 1, lambda v: _signed_gap(v, "sbire par minute", "sbires par minute", 1),
                 "tu farmes plus{q}", "tu farmes moins{q}"),
    "gold": ("Or gagné", 1, lambda v: _signed_gap(v, "po par minute", "po par minute"),
             "tu gagnes plus d'or{q}", "tu gagnes moins d'or{q}"),
    "early": ("Or à %s" % fmt_time(EARLY_END), 1, lambda v: _signed_gap(v, "po", "po"),
              "tu as plus d'or à %s{q}" % fmt_time(EARLY_END), "tu as moins d'or à %s{q}" % fmt_time(EARLY_END)),
    "kp": ("Participation aux éliminations", 1, lambda v: _signed_gap(100 * v, "point", "points"),
           "tu participes plus aux éliminations{q}", "tu participes moins aux éliminations{q}"),
    "objectives": ("Dégâts aux objectifs", 1, lambda v: _signed_gap(v, "dégât", "dégâts"),
                   "tu tapes plus les objectifs{q}", "tu tapes moins les objectifs{q}"),
    "vision": ("Vision", 1, lambda v: _signed_gap(v, "point par minute", "points par minute", 2),
               "tu donnes plus de vision{q}", "tu donnes moins de vision{q}"),
    "survival": ("Morts", -1, lambda v: _signed_gap(v, "mort", "morts", 1), "tu meurs moins{q}", "tu meurs plus{q}"),
    "counter": ("Farm dans la jungle d'en face", 1, lambda v: _signed_gap(v, "monstre", "monstres", 1),
                "tu prends plus de monstres en jungle adverse{q}", "tu prends moins de monstres en jungle adverse{q}"),
}
#: une seule façon de parler d'argent dans le portrait : ces trois chiffres disent presque la même chose
MONEY = ("farm", "farm_all", "early", "gold")


def _axes(games: list[dict], all_jungle: bool) -> list[dict]:
    out = []
    for key in AXES:
        if key == ("farm_all" if all_jungle else "farm"):
            continue
        label, sense, gap_text, _more, _less = AXIS[key]
        rows = []
        for g in games:
            pair = g["axes"][key]
            if pair is None or (key == "counter" and not g["jungle"]):
                continue
            rows.append({"i": g["i"], "a": pair[0], "b": pair[1], "gap": round(pair[0] - pair[1], 3),
                         "text": gap_text(pair[0] - pair[1]),
                         "side": _side(pair[0], pair[1], sense, EARLY_SAME if key == "early" else None)})
        if not rows:
            continue
        n, count = len(rows), {s: sum(1 for r in rows if r["side"] == s) for s in ("ahead", "behind", "even")}
        verdict = None
        if n >= MIN_GAMES:
            verdict = "ahead" if _often(count["ahead"], n) else "behind" if _often(count["behind"], n) else "mixed"
        gap = statistics.median([r["gap"] for r in rows])
        only_gap = key == "early"
        out.append(dict(count, key="farm" if key == "farm_all" else key, label=label, n=n, verdict=verdict,
                        lower=sense < 0, gap=round(gap, 3), gap_text=gap_text(gap), games=rows,
                        mine=None if only_gap else _median([r["a"] for r in rows]),
                        theirs=None if only_gap else _median([r["b"] for r in rows]),
                        unit={"farm_all": "/min", "gold": "po/min", "early": "po", "kp": "%",
                              "vision": "/min"}.get(key, "")))
    return out


# ---------------------------------------------------------------------------
# Les habitudes
# ---------------------------------------------------------------------------

SIDE_NAME = {"top": "côté top", "bot": "côté bot"}
LANE_AT = {"top": "au top", "mid": "au mid", "bot": "au bot"}
PLACE_AT = {"own": "dans ta propre jungle", "enemy": "dans la jungle d'en face", "river": "dans la rivière",
            "top": "sur la top lane", "mid": "sur la mid lane", "bot": "sur la bot lane", "base": "dans une base"}
CASE_LABEL = {"present": "Tu es sur place", "died": "Tu y meurs", "absent_near": "Assez près pour venir, mais pas là",
              "absent_far": "Trop loin pour intervenir", "dead_before": "En attente de réapparition",
              "unknown": "Position non connue"}
CASE_SAY = {"present": "tu es sur place", "died": "tu y meurs",
            "absent_near": "tu es assez près pour venir, sans y être",
            "absent_far": "tu es trop loin pour intervenir", "dead_before": "tu attends de réapparaître"}


class _Habits:
    """Range chaque question soit dans les habitudes (assez fréquent), soit dans « ça varie »."""

    def __init__(self) -> None:
        self.found: list[dict] = []
        self.varies: list[dict] = []

    def _add(self, key: str, group: str, text: str, hits: list[int], n: int, **more) -> None:
        self.found.append(dict(more, key=key, group=group, text=text, hits=len(hits), n=n, games=hits))

    def choice(self, key: str, group: str, answers: list[tuple[int, str]], say: dict[str, str], question: str,
               short: dict[str, str]) -> None:
        """Une réponse par partie (un côté, une lane…) : l'habitude est la réponse qui revient."""
        n = len(answers)
        if n < MIN_GAMES:
            return
        tally = {v: [i for i, a in answers if a == v] for v in say}
        best = max(tally, key=lambda v: len(tally[v]))
        if _often(len(tally[best]), n):
            self._add(key, group, "%s %s." % (say[best], _games(len(tally[best]), n)), tally[best], n, value=best)
        else:
            parts = ["%d %s" % (len(tally[v]), short[v]) for v in sorted(tally, key=lambda v: -len(tally[v]))
                     if tally[v]]
            self.varies.append({"key": key, "group": group, "text": "%s : %s." % (question, _join(parts))})

    def yes(self, key: str, group: str, answers: list[tuple[int, bool]], text: str) -> None:
        """Quelque chose qui arrive, ou pas, dans chaque partie. `text` finit par la fréquence."""
        hits = [i for i, v in answers if v]
        if _often(len(hits), len(answers)):
            self._add(key, group, "%s %s." % (text, _games(len(hits), len(answers))), hits, len(answers))

    def events(self, key: str, group: str, hits: list[int], total: int, text: str) -> None:
        """Une part des morts, des passages… `hits` : la partie de chaque événement concerné (avec répétitions)."""
        if total >= LEAST_EVENTS and len(hits) >= HALF * total and len(set(hits)) >= LEAST_HITS:
            self._add(key, group, text, sorted(set(hits), key=hits.index), total, events=len(hits))


def _habits(games: list[dict]) -> _Habits:
    out = _Habits()
    paths = [(g["i"], g["path"]) for g in games if g["path"]]
    # --- la jungle
    clears = [(i, p["clear"]) for i, p in paths if p["clear"]]
    out.choice("clear_side", "start", [(i, c[0]) for i, c in clears if c[0]],
               {s: "Tu commences ton premier clear %s" % SIDE_NAME[s] for s in SIDE_NAME},
               "Côté de départ du premier clear",
               {"top": "fois au top", "bot": "fois au bot"})
    out.choice("clear_full", "start", [(i, "full" if c[2] else "short") for i, c in clears if c[2] is not None],
               {"full": "Tu enchaînes tes six camps avant de passer à autre chose",
                "short": "Tu coupes ton premier clear avant les six camps"}, "Premier clear",
               {"full": "fois les six camps", "short": "fois coupé avant"})
    out.choice("first_lane", "start", [(i, p["first_lane"]) for i, p in paths if p["first_lane"]],
               {lane: "Ton premier passage en lane est %s" % LANE_AT[lane] for lane in LANES},
               "Premier passage en lane",
               {lane: LANE_AT[lane] for lane in LANES})
    early = [(i, p) for i, p in paths if p["early"]]
    sides = []
    for i, p in early:
        if p["top_share"] is not None:
            top = p["top_share"]
            sides.append((i, "top" if top > 0.5 + SIDE_MARGIN else "bot" if top < 0.5 - SIDE_MARGIN else "none"))
    until = fmt_time(EARLY_END)
    out.choice("time_side", "start", sides, {
        "top": "Avant %s, tu passes plus de temps côté top" % until,
                                             "bot": "Avant %s, tu passes plus de temps côté bot" % until,
        "none": "Avant %s, ton temps se partage entre les deux côtés" % until},
               "Côté où tu passes le plus de temps avant %s" % until,
        {"top": "fois le top", "bot": "fois le bot", "none": "fois ni l'un ni l'autre"})
    # Les passages au contact, tous confondus
    seen = [(i, lane) for i, p in early if p["contacts"] for lane in LANES for _ in range(p["contacts"][lane])]
    for lane in LANES:
        hits = [i for i, v in seen if v == lane]
        out.events("contact_" + lane, "lanes", hits, len(seen),
                   "Avant %s, %d de tes %d passages au contact d'un adversaire "
                   "sont %s (%s)." % (until, len(hits), len(seen), LANE_AT[lane], _pct(len(hits) / max(1, len(seen)))))
        if len(seen) >= RARE_EVENTS and len(early) >= MIN_GAMES and len(hits) <= RARE * len(seen):
            out._add("rare_" + lane, "lanes",
                     "Avant %s, tu ne passes presque jamais %s au contact d'un adversaire : %d sur %d "
                     "passages." % (until, LANE_AT[lane], len(hits), len(seen)), list(dict.fromkeys(hits)), len(seen),
                     events=len(hits))
    pace = [(i, sum(p["contacts"].values()), p["rival_contacts"]) for i, p in early
            if p["contacts"] and p["rival_contacts"] is not None]
    if pace:
        mid = "(médiane : %s contre %s)" % (_dec(_median([a for _i, a, _b in pace])),
                                            _dec(_median([b for _i, _a, b in pace])))
        for key, word, test in (("pace_more", "plus", lambda a, b: a > b), ("pace_less", "moins", lambda a, b: a < b)):
            hits = [i for i, a, b in pace if test(a, b)]
            if _often(len(hits), len(pace)):
                out._add(key, "lanes",
                         "Avant %s, tu passes %s en lane au contact d'un adversaire que l'autre jungler %s %s." % (
                    until, word, _games(len(hits), len(pace)), mid), hits, len(pace))
    camps = [(i, p["enemy_camps"]) for i, p in early if p["enemy_camps"] is not None]
    out.yes("invade", "lanes", [(i, v > 0) for i, v in camps],
            "Avant %s, tu fais au moins un camp de la jungle d'en face" % until)
    out.yes("no_invade", "lanes", [(i, v == 0) for i, v in camps],
            "Avant %s, la minimap ne te montre sur aucun camp de la jungle d'en face" % until)
    # --- les morts
    dead = [(g["i"], d) for g in games for d in g["deaths"]]
    guess = "" if all(g["exact"] for g in games
                      if g["deaths"]) else " Certaines morts sont lues sur la minimap, donc probables."
    for key, k, what in (("alone", 2, "sans allié à proximité"), ("tower", 3, "sous une tourelle adverse"),
                         ("first", 4, "en premier dans un combat")):
        known = [(i, d[k]) for i, d in dead if d[k] is not None]
        hits = [i for i, v in known if v]
        out.events("deaths_" + key, "deaths", hits, len(known), "%d de tes %d morts arrivent %s (%s).%s" % (
            len(hits), len(known), what, _pct(len(hits) / max(1, len(known))), guess))
    placed = [(i, d[1]) for i, d in dead if d[1]]
    for place in PLACES:
        hits = [i for i, v in placed if v == place]
        out.events("deaths_in_" + place, "deaths", hits, len(placed), "%d de tes %d morts arrivent %s (%s).%s" % (
            len(hits), len(placed), PLACE_AT[place], _pct(len(hits) / max(1, len(placed))), guess))
    out.yes("paid", "deaths", [(g["i"], bool(g["paid"])) for g in games if g["paid"] is not None],
            "L'équipe adverse prend un objectif ou une tourelle pendant que tu attends de réapparaître, "
            "au moins une fois,")
    # --- l'or
    out.yes("unspent", "gold", [(g["i"], bool(g["unspent"])) for g in games if g["unspent"] is not None],
            "Tu gardes beaucoup d'or sans le dépenser (%s po ou plus sur deux relevés, ou %s po à ta mort)" % (
                _po(UNSPENT), _po(UNSPENT_AT_DEATH)))
    # --- les moments perdus
    lost = [(g["i"], case) for g in games for _t, case in g["lost"] or []]
    for case, say in CASE_SAY.items():
        hits = [i for i, v in lost if v == case]
        out.events("lost_" + case, "moments", hits, len(lost),
                   "Dans %d des %d moments que ton équipe perd, %s (%s)." % (
            len(hits), len(lost), say, _pct(len(hits) / max(1, len(lost)))))
    return out


def _lost_moments(games: list[dict]) -> dict | None:
    """Où tu es quand ton équipe perd un moment, toutes parties confondues."""
    known = [g for g in games if g["lost"] is not None]
    cases = [case for g in known for _t, case in g["lost"]]
    if not cases:
        return None
    won = [case for g in known for case in g["won"] or []]
    return {"total": len(cases), "n": len(known), "won_total": len(won),
            "won_there": sum(1 for c in won if c in ("present", "died")),
            "rows": [{"key": c, "label": CASE_LABEL[c], "count": cases.count(c),
                      "share": round(cases.count(c) / len(cases), 3)}
                     for c in CASES if c in cases]}


# ---------------------------------------------------------------------------
# Deux paquets de parties : victoires et défaites, récentes et précédentes
# ---------------------------------------------------------------------------

def _per_minute(g: dict) -> float:
    return g["length"] / 60.0


def _own(key: str):
    return lambda g: None if g["axes"][key] is None else g["axes"][key][0]


def _contacts(g: dict) -> int | None:
    p = g["path"]
    return sum(p["contacts"].values()) if p and p["early"] and p["contacts"] else None


#: clé, libellé, valeur dans une partie, valeur écrite, phrase, sens (1 plus haut vaut mieux, 0 sans jugement)
def _metrics(all_jungle: bool, rival: str) -> list[tuple]:
    until = fmt_time(EARLY_END)
    farm = ("farm", "Monstres de jungle par minute",
            lambda g: None if g["axes"]["farm"] is None else g["axes"]["farm"][0] / _per_minute(g), _dec,
            "tu tues {v} monstres de jungle par minute", 1) if all_jungle else (
        "farm", "Sbires et monstres par minute", _own("farm_all"), _dec, "tu fais {v} sbires et monstres par minute", 1)
    rows = [
        ("kp", "Participation aux éliminations", _own("kp"), _pct, "tu participes à {v} des éliminations de ton équipe",
         1),
        farm,
        ("early", "Écart d'or à %s" % until, lambda g: None if g["axes"]["early"] is None else
         g["axes"]["early"][0] - g["axes"]["early"][1], lambda v: ("+" if round(v) > 0 else "") + _po(v) + " po",
         "ton écart d'or à %s face à %s est de {v}" % (until, rival), 1),
        ("deaths_early", "Morts avant %s" % until, lambda g: sum(1 for d in g["deaths"] if d[0] < EARLY_END)
         if g["length"] >= EARLY_END else None, _dec, "tu comptes {v} mort(s) avant %s" % until, -1),
        ("deaths", "Morts toutes les 10 minutes", lambda g: None if g["kda"] is None
         else g["kda"][1] / g["length"] * 600,
         _dec, "tu comptes {v} mort(s) toutes les 10 minutes", -1),
        ("vision", "Vision par minute", _own("vision"), lambda v: _dec(v, 2),
         "ton score de vision est de {v} par minute", 1)]
    if all_jungle:
        rows += [("contacts", "Passages au contact avant %s" % until, _contacts, _dec,
                  "tu fais {v} passage(s) au contact avant %s" % until, 0),
                 ("counter", "Monstres pris en jungle adverse", _own("counter"), _dec,
                  "tu prends {v} monstre(s) dans la jungle d'en face", 0)]
    return rows


def _say(template: str, shown: str, value: float) -> str:
    """Remplit la phrase et accorde « mort(s) », « passage(s) », « monstre(s) »."""
    return template.replace("{v}", shown).replace("(s)", "s" if abs(value) >= 2 else "")


def _apart(xs: list[float], ys: list[float]) -> bool:
    """Les deux paquets sont-ils nettement séparés ? On compare chaque partie de l'un à chaque partie de l'autre."""
    n, m = len(xs), len(ys)
    if min(n, m) < SPLIT_GAMES:
        return False
    ys = sorted(ys)
    wins = sum(bisect.bisect_left(ys, x) + bisect.bisect_right(ys, x)
               for x in xs) / 2.0      # égalité : une demi-victoire
    top = max(wins, n * m - wins)
    spread = math.sqrt(n * m * (n + m + 1) / 12.0)
    return top >= SPLIT_SHARE * n * m - 1e-9 and (top - n * m / 2.0) / spread >= SPLIT_Z


def _split(first: list[dict], second: list[dict], metrics: list[tuple], heads: tuple[str, str]) -> tuple[list, list]:
    """(toutes les lignes du tableau, celles qui ressortent). `heads` : le nom de chaque paquet."""
    rows, lines = [], []
    for key, label, value, write, phrase, sense in metrics:
        xs = [v for v in map(value, first) if v is not None]
        ys = [v for v in map(value, second) if v is not None]
        if min(len(xs), len(ys)) < SPLIT_GAMES:
            continue
        a, b = _median(xs), _median(ys)
        clear = _apart(xs, ys) and write(a) != write(b)
        rows.append({"key": key, "label": label, "a": write(a), "b": write(b), "na": len(xs), "nb": len(ys),
                     "clear": clear})
        if clear:
            lines.append({"key": key, "up": a > b, "better": None if not sense else (a > b) == (sense > 0),
                          "text": "%s, %s ; %s, %s." % (heads[0], _say(phrase, write(a), a), heads[1], write(b))})
    return rows, lines


def _contrast(games: list[dict], metrics: list[tuple]) -> dict:
    lost, won = [g for g in games if g["win"] is False], [g for g in games if g["win"] is True]
    enough = min(len(lost), len(won)) >= SPLIT_GAMES
    rows, lines = _split(lost, won, metrics, ("Dans tes défaites", "dans tes victoires")) if enough else ([], [])
    return {"enough": enough, "least": SPLIT_GAMES, "losses": len(lost), "wins": len(won), "rows": rows, "lines": lines}


def _trend(games: list[dict], metrics: list[tuple]) -> dict:
    n = len(games)
    recent = min(RECENT_MAX, max(SPLIT_GAMES, n // 3))
    enough = n - recent >= SPLIT_GAMES
    if not enough:
        return {"enough": False, "least": 2 * SPLIT_GAMES, "rows": [], "lines": []}
    new, old = games[-recent:], games[:-recent]
    rows, lines = _split(new, old, metrics, ("Sur tes %d dernières parties" % recent, "avant"))
    tally = lambda gs: [sum(1 for g in gs if g["win"] is w) for w in (True, False)]       # noqa: E731
    return {"enough": True, "least": 2 * SPLIT_GAMES, "recent": recent, "before": n - recent, "rows": rows,
            "lines": lines,
            "recent_result": tally(new), "before_result": tally(old), "games": [g["i"] for g in new]}


# ---------------------------------------------------------------------------
# À travailler en premier
# ---------------------------------------------------------------------------

def _candidates(games: list[dict], axes: list[dict], rival: str) -> list[dict]:
    """Les points suivis. Pour chacun, les parties où on peut le voir, et celles où il arrive (avec les heures).

    Tous se comparent à la personne d'en face. L'or gardé reste donc une simple habitude : le débrief ne dit pas si
    l'autre en fait autant.
    """
    out = []

    def add(key, title, text, look, rows):
        """rows : (partie, concernée ?, ampleur, heures, note)"""
        hits = [r for r in rows if r[1]]
        out.append({"key": key, "title": title, "text": text, "look": look, "n": len(rows), "rows": rows, "hits": hits})
    by = {g["i"]: g for g in games}
    for key, k, r, title, what, look in (
            ("deaths_alone", 2, 0, "Tes morts sans allié à côté", "sans allié à proximité",
             "Juste avant chaque mort : qui pouvait venir t'aider, et qu'est-ce que tu allais chercher là ?"),
            ("deaths_tower", 3, 1, "Tes morts sous la tourelle adverse", "sous une tourelle adverse",
             "Juste avant chaque mort : combien de temps restes-tu sous la tourelle, et pour quoi faire ?")):
        rows = []
        for g in games:
            if g["rival_deaths"] is None or any(d[k] is None for d in g["deaths"]):
                continue
            times = [d[0] for d in g["deaths"] if d[k]]
            rows.append((g["i"], len(times) >= REPEAT and len(times) > g["rival_deaths"][r], len(times), times,
                         _pl(len(times), "mort", "morts") + " " + what))
        add(key, title, "Tu meurs au moins %d fois %s, et plus souvent que %s," % (REPEAT, what, rival), look, rows)
    add("paid", "Tes morts qui coûtent un objectif",
        "Au moins %d de tes morts sont suivies d'un objectif ou d'une tourelle perdus avant ton retour, "
        "plus que pour %s," % (REPEAT, rival),
        "Avant chaque mort : quel objectif ou quelle tourelle pouvait tomber juste après ?",
        [(g["i"], len(g["paid"]) >= REPEAT and len(g["paid"]) > g["rival_paid"], len(g["paid"]),
          g["paid"], _pl(len(g["paid"]), "mort suivie d'une perte", "morts suivies d'une perte"))
         for g in games if g["paid"] is not None and g["rival_paid"] is not None])
    rows = []
    for g in games:
        if min(len(g["lost"] or []), (g["rival_lost"] or [0, 0])[1]) < LEAST_LOST:
            continue
        far = [t for t, case in g["lost"] if case == "absent_far"]
        share, theirs = len(far) / len(g["lost"]), g["rival_lost"][0] / g["rival_lost"][1]
        rows.append((g["i"], share >= HALF and share > theirs, share, far,
                     "trop loin dans %d des %d moments perdus" % (len(far), len(g["lost"]))))
    add("far", "Être plus près quand ça se joue",
        "Tu es trop loin pour intervenir dans au moins la moitié des moments que ton équipe perd, plus souvent que %s "
        "dans les siens," % rival,
        "Dans la minute qui précède chaque moment : de quel côté de la carte es-tu, et est-ce que quelque chose "
        "l'annonçait ?", rows)
    looks = {
        "survival": ("Mourir moins", "Tu meurs plus que %s" % rival,
                     "Prends tes morts une par une : combien d'adversaires autour de toi, combien d'alliés ?"),
        "kp": ("Être plus souvent dans les éliminations", "Tu participes moins aux éliminations que %s" % rival,
               "Regarde les éliminations de ton équipe sans toi : où étais-tu trente secondes plus tôt ?"),
        "farm": ("Ton farm", "Tu farmes moins que %s" % rival,
                 "Cherche les minutes où ton farm ne bouge pas : que fais-tu à la place ?"),
        "objectives": ("Tes dégâts aux objectifs", "Tu fais moins de dégâts aux objectifs que %s" % rival,
                       "Regarde chaque dragon, héraut, baron et tourelle : où es-tu quand il tombe ?"),
        "vision": ("Ta vision", "Ton score de vision est plus bas que celui de %s" % rival,
                   "Regarde où tu es une minute avant chaque objectif, et si une balise y est posée.")}
    scale = {a["key"]: a for a in axes}
    for key, (title, text, look) in looks.items():
        if key in scale:
            add(key, title, text, look, [
                (r["i"], r["side"] == "behind", abs(r["gap"]), [d[0] for d in by[r["i"]]["deaths"]]
                 if key == "survival" else [],
                 r["text"]) for r in scale[key]["games"]])
    return out


def _priority(games: list[dict], axes: list[dict], rival: str) -> dict:
    """UNE priorité : le point qui revient dans la plus grande part des parties. À égalité, l'ordre de _candidates."""
    followed = [c for c in _candidates(games, axes, rival) if c["n"] >= max(MIN_GAMES, HALF * len(games))]
    solid = [c for c in followed if _often(len(c["hits"]), c["n"])]
    if not solid:
        return {"found": False, "followed": len(followed)}
    best = max(solid, key=lambda c: len(c["hits"]) / c["n"])          # max garde le premier en cas d'égalité
    place = {g["i"]: k for k, g in enumerate(games)}
    proofs = sorted(best["hits"], key=lambda r: (-r[2], -place[r[0]]))[:PROOFS]
    last = best["rows"][-SPLIT_GAMES:]
    return {"found": True, "followed": len(followed), "key": best["key"], "title": best["title"],
            "text": "%s %s." % (best["text"], _games(len(best["hits"]), best["n"])), "look": best["look"],
            "hits": len(best["hits"]), "n": best["n"], "games": [r[0] for r in best["hits"]],
            "recent": [sum(1 for r in last if r[1]), len(last)] if best["n"] > len(last) else None,
            "proofs": [{"i": r[0], "note": r[4], "times": r[3][:6]} for r in proofs]}


# ---------------------------------------------------------------------------
# Le portrait
# ---------------------------------------------------------------------------

def _portrait(axes: list[dict], habits: _Habits, rival: str) -> dict:
    judged = [a for a in axes if a["verdict"]]
    picks = {}
    for side in ("ahead", "behind"):
        rows = sorted((a for a in judged if a["verdict"] == side), key=lambda a: -a[side] / a["n"])
        money = [a for k in MONEY for a in rows if a["key"] == k][:1]
        picks[side] = [a for a in rows if a["key"] not in MONEY or a in money][:2]
    first = [True]

    def clause(a: dict, side: str) -> str:
        text = AXIS[a["key"]][3 if side == "ahead" else 4].format(q=" que " + rival if first[0] else "")
        first[0] = False
        return text
    ahead = [clause(a, "ahead") for a in picks["ahead"]]
    behind = [clause(a, "behind") for a in picks["behind"]]
    rest = None
    if ahead and behind:
        text = "%s, mais %s." % (_join(ahead), _join(behind))
    elif ahead or behind:
        text = "%s." % _join(ahead or behind)
        rest = "Aucun chiffre suivi ne te met le plus souvent %s." % ("derrière" if ahead else "devant")
    elif judged:
        text = "Face à %s, aucun chiffre ne penche nettement d'un côté." % rival
    else:
        text = "Il manque les chiffres de fin de partie pour te comparer à %s." % rival
    proof = ["%s : %s %s" % (a["label"], "devant" if side == "ahead" else "derrière", _games(a[side], a["n"]))
             for side in ("ahead", "behind") for a in picks[side]]
    kept = {h["key"]: h for h in habits.found}
    start = []
    if "clear_side" in kept:
        start.append("tu commences ton clear %s" % SIDE_NAME[kept["clear_side"]["value"]])
    if "first_lane" in kept:
        start.append("ton premier passage en lane est %s" % LANE_AT[kept["first_lane"]["value"]])
    way = "Le plus souvent, %s." % _join(start) if start else None
    return {"text": text[0].upper() + text[1:], "rest": rest, "proof": proof, "way": way,
            "ahead": [a["key"] for a in picks["ahead"]],
            "behind": [a["key"] for a in picks["behind"]]}


# ---------------------------------------------------------------------------
# Le profil
# ---------------------------------------------------------------------------

def _figures(games: list[dict], all_jungle: bool) -> dict:
    """Les chiffres bruts (médianes), montrés même quand il y a trop peu de parties pour parler de style."""
    kda = [g["kda"] for g in games if g["kda"]]
    pick = lambda key: _median([g["axes"][key][0] for g in games if g["axes"][key]])       # noqa: E731
    farm = [g["axes"]["farm"][0] / _per_minute(g) for g in games if g["axes"]["farm"]] if all_jungle else \
        [g["axes"]["farm_all"][0] for g in games if g["axes"]["farm_all"]]
    farm = _median(farm)
    return {"kda": [_median([k[i] for k in kda]) for i in range(3)] if kda else None, "kp": pick("kp"),
            "gpm": pick("gold"),
            "farm": None if farm is None else round(farm, 2), "vision": pick("vision"),
            "length": _median([g["length"] for g in games])}


def _tally(games: list[dict]) -> dict:
    return {"games": len(games), "wins": sum(1 for g in games if g["win"] is True),
            "losses": sum(1 for g in games if g["win"] is False)}


def _by_champion(games: list[dict], all_jungle: bool) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for g in games:
        groups.setdefault(g["champion"], []).append(g)
    rows = [dict(_tally(gs), champion=c, champion_name=gs[-1]["champion_name"], last=gs[-1]["i"],
                 **_figures(gs, all_jungle))
            for c, gs in groups.items()]
    return sorted(rows, key=lambda r: (-r["games"], r["champion_name"]))


def _sorted(rows: list[dict]) -> list[dict]:
    """Du plus ancien au plus récent : par numéro de partie si toutes en ont un, sinon par date de capture."""
    if all(g["order"] is not None for g in rows):
        return sorted(rows, key=lambda g: (g["order"], g["created"] or 0))
    return sorted(rows, key=lambda g: g["created"] or 0)


def build(digests: list[dict]) -> dict:
    """Le profil. Partout, une partie est désignée par sa place dans `digests` (« i », « games », « last »).

    Un résumé illisible est ignoré (et compté dans « ignored »).
    """
    rows = digests if isinstance(digests, (list, tuple)) else []
    games = _sorted([dict(d, i=i) for i, d in ((i, _clean(d)) for i, d in enumerate(rows)) if d])
    jungle = sum(1 for g in games if g["jungle"])
    all_jungle = jungle == len(games)
    rival = "l'autre jungler" if all_jungle else "ton vis-à-vis"
    out = dict(_tally(games), v=FORMAT, ignored=len(rows) - len(games), jungle=jungle, rival=rival, least=MIN_GAMES,
               enough=len(games) >= MIN_GAMES, order=[g["i"] for g in games], figures=_figures(games, all_jungle)
               if games else None,
               champions=_by_champion(games, all_jungle), portrait=None, axes=[], habits=[], varies=[], lost=None,
               contrast=None, trend=None, priority=None)
    if not out["enough"]:
        return out
    axes, habits, metrics = _axes(games, all_jungle), _habits(games), _metrics(all_jungle, rival)
    out.update(portrait=_portrait(axes, habits, rival), axes=axes, habits=habits.found, varies=habits.varies,
               lost=_lost_moments(games), contrast=_contrast(games, metrics), trend=_trend(games, metrics),
               priority=_priority(games, axes, rival))
    return out


def report(rows: list[dict], champion: str | None = None, role: str = "jungle",
           skipped: list[dict] | None = None) -> dict:
    """La réponse complète de /api/style, à partir de lignes {"id", "digest"} dans n'importe quel ordre.

    « games » est dans le même ordre que ce qu'a reçu build : les numéros du profil y renvoient.
    `skipped` : parties qui ne peuvent pas compter ({"id", "reason", …}), reprises telles quelles.
    """
    known = [dict(d, id=r["id"]) for r, d in ((r, _clean(r.get("digest"))) for r in rows) if d]
    role = "all" if role == "all" else "jungle"
    in_role = [d for d in known if role == "all" or d["jungle"]]
    champions: dict[str, dict] = {}
    for d in in_role:
        c = champions.setdefault(d["champion"], {"champion": d["champion"], "champion_name": d["champion_name"],
                                                 "games": 0})
        c["games"] += 1
    kept = _sorted([d for d in in_role if not champion or d["champion"] == champion])
    return {
        "style": build([{k: v for k, v in d.items() if k != "id"} for d in kept]),
        "games": [{"id": d["id"], "champion": d["champion"], "champion_name": d["champion_name"], "win": d["win"],
                   "created": d["created"], "length": d["length"], "rival": d["rival"], "rival_name": d["rival_name"],
                   "role": d["role"], "kda": d["kda"]} for d in kept],
        "filters": {"champion": champion or None, "role": role, "total": len(known),
                    "jungle": sum(1 for d in known if d["jungle"]),
                    "champions": sorted(champions.values(), key=lambda c: (-c["games"], c["champion_name"]))},
        "skipped": skipped or []}


# ---------------------------------------------------------------------------
# Plusieurs parties : une ligne par débrief
# ---------------------------------------------------------------------------

def row(sid: str, meta: dict, analysis: dict | None) -> dict:
    """La ligne d'un débrief : son résumé, ou la raison pour laquelle il ne compte pas."""
    out = {"id": sid, "simulated": bool(meta.get("simulated")), "order": game_order(meta),
           "created": _num(meta.get("created"), 0, 1e11), "digest": digest(meta, analysis), "reason": None}
    if out["digest"] is None:
        summary = meta.get("summary") if isinstance(meta.get("summary"), dict) else {}
        out.update(reason=why_not(meta, analysis) or "failed", champion=_text(summary.get("champion")),
                   champion_name=_text(summary.get("champion_name")))
    return out


def from_rows(rows: list[dict], champion: str | None = None, role: str = "jungle") -> dict:
    """La réponse de /api/style. Une partie capturée plusieurs fois ne compte qu'une fois : la capture la plus récente."""
    latest: dict = {}
    for row in sorted(rows, key=lambda r: (r["digest"] is not None, r["created"] or 0)):
        same = ("game", row["order"]) if row["order"] is not None and not row["simulated"] else ("id", row["id"])
        latest[same] = row
    rows = list(latest.values())
    skipped = [{"id": r["id"], "champion": r["champion"], "champion_name": r["champion_name"], "created": r["created"],
                "reason": r["reason"], "text": REASONS[r["reason"]]} for r in rows if r["digest"] is None]
    skipped.sort(key=lambda r: -(r["created"] or 0))
    return report([r for r in rows if r["digest"]], champion, role, skipped)
