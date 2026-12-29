"""Les tables tirées d'un débrief : les dix joueurs et les moments clés.

Tout vient du débrief fait par l'analyse. Un chiffre absent, d'une forme inattendue ou hors limites est nul :
il n'est ni deviné, ni ramené de force dans les clous.
"""
from __future__ import annotations

from . import style
from .models import CASES, KINDS, MAX_LENGTH, MAX_LEVEL, ROLES, VERDICTS, Game, Moment, PlayerStat

MAX_COUNT = 2_000_000_000           # ce que tient une colonne « integer »
MAX_MOMENTS = 500
#: colonne → noms du même chiffre dans le bilan de fin de partie, puis dans le tableau des dix joueurs
COUNTS = {
    "kills": ("kills", "kills"), "deaths": ("deaths", "deaths"), "assists": ("assists", "assists"),
    "gold": ("gold", "gold"), "cs": ("cs", "cs"), "jungle_cs": ("jungle_cs", None),
    "jungle_cs_enemy": ("jungle_cs_enemy", None), "damage_champions": ("damage_champions", "damage"),
    "damage_objectives": ("damage_objectives", "damage_objectives"), "damage_turrets": ("damage_turrets", None),
    "damage_taken": ("damage_taken", "taken"), "cc_time": ("cc_time", "cc"), "vision": ("vision", "vision"),
    "wards_placed": ("wards_placed", "wards"), "wards_killed": ("wards_killed", None),
    "control_wards": ("control_wards", "control_wards"), "time_dead": ("time_dead", "dead_s"),
}
KDA = ("kills", "deaths", "assists")


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _get(obj, *path):
    """La valeur au bout du chemin, ou None dès qu'une étape manque."""
    for key in path:
        obj = _dict(obj).get(key)
    return obj


def _number(value, low: float, high: float) -> float | None:
    return value if type(value) in (int, float) and low <= value <= high else None


def _count(value, high: int = MAX_COUNT) -> int | None:
    value = _number(value, 0, high)
    return None if value is None else round(value)


def _first(*values):
    return next((v for v in values if v is not None), None)


def role(analysis: dict, player: dict) -> str:
    found = _get(analysis, "lineup", "roles", player["champion"]) or player.get("position")
    return found if isinstance(found, str) and found in ROLES else ""


def players(game: Game, analysis: dict) -> list[PlayerStat]:
    me = _get(analysis, "me", "champion")
    out = {}
    for p in analysis["players"]:
        champion = p["champion"]
        board = _dict(_get(analysis, "scoreboard", "players", champion))
        line = _dict(_get(analysis, "lineup", "players", champion))
        final = _dict(_get(analysis, "final_stats", champion))
        values = {}
        for column, (in_board, in_line) in COUNTS.items():
            high = MAX_LENGTH if column == "time_dead" else MAX_COUNT
            sources = [board.get(in_board), line.get(in_line) if in_line else None]
            if column in KDA:                   # comme la liste de l'appli : les chiffres de fin d'abord
                sources = [final.get(column)] + sources + [p.get(column)]
            values[column] = _first(*(_count(v, high) for v in sources))
        level = _count(_first(board.get("level"), line.get("level")), MAX_LEVEL)
        name = p.get("champion_name")
        out[champion] = PlayerStat(
            game=game, champion=champion, champion_name=(name if isinstance(name, str) and name else champion)[:60],
            team=p["team"], role=role(analysis, p), is_me=champion == me, level=level or None,
            kp=_number(_first(board.get("kp"), line.get("kp")), 0, 1),
            deaths_exact=values["deaths"] is not None and (_count(final.get("deaths")) is not None
                                                           or line.get("deaths_exact") is True),
            time_dead_exact=_count(board.get("time_dead"), MAX_LENGTH) is not None
            and board.get("dead_approx") is not True, **values)
    return list(out.values())


def moments(game: Game, analysis: dict) -> list[Moment]:
    """Les moments clés vus par l'équipe du joueur ; aucun si personne n'a été désigné."""
    team, told = _get(analysis, "me", "team"), _get(analysis, "story", "moments")
    out = []
    for m in told[:MAX_MOMENTS] if isinstance(told, list) and team in ("blue", "red") else []:
        view = _dict(_get(m, "views", team))
        t0, t1 = _number(_get(m, "t0"), 0, MAX_LENGTH), _number(_get(m, "t1"), 0, MAX_LENGTH)
        case, kind, verdict = view.get("case"), _get(m, "kind"), view.get("verdict")
        if t0 is None or t1 is None or t1 < t0 or kind not in KINDS or verdict not in VERDICTS:
            continue
        swing = _number(view.get("swing"), -1000, 1000)
        out.append(Moment(game=game, rank=len(out), t0=t0, t1=t1, kind=kind, verdict=verdict,
                          case=case if case in CASES else "", weight=None if swing is None else abs(swing)))
    return out


def fill(game: Game, meta: dict, analysis: dict, version: str) -> None:
    """(Re)fait tout ce qui se calcule à partir du débrief. À appeler dans la transaction qui écrit la partie."""
    game.digest, game.skipped = style.digest(meta, analysis, game.order, game.created.timestamp())
    _replace(game, version, players(game, analysis), moments(game, analysis))


def wait(game: Game, rows: list[dict], me: str) -> None:
    """Avant la première analyse : les joueurs et leurs chiffres de fin, pour que la liste des parties soit déjà juste."""
    game.digest, game.skipped = None, style.WAITING
    known = {"players": rows, "me": {"champion": me}}
    known["final_stats"] = {p["champion"]: p for p in rows}
    _replace(game, "", players(game, known), [])


def _replace(game: Game, version: str, stats: list[PlayerStat], key_moments: list[Moment]) -> None:
    game.computed_version = version
    game.save(update_fields=["digest", "skipped", "computed_version"])
    game.players.all().delete()
    game.moments.all().delete()
    PlayerStat.objects.bulk_create(stats)
    Moment.objects.bulk_create(key_moments)
