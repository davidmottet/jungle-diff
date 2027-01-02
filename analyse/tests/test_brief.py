"""Le résumé à lire entre deux parties : court, chiffré, comparé à tes seules parties, sans rien d'inventé."""
from __future__ import annotations

import json
import random
import re

import pytest

from analyse import axes, brief, rules, style
import resumes
from test_longgame import BAD_TEXT, strings
from test_style import game

OUR, THEIR = "blue", "red"
#: ce qui accorderait « tu » au masculin ou au féminin, et ce qui accuserait un coéquipier
GENDERED = re.compile(r"\btu (?:es|étais|as été) (?:mort|morte|seul|seule|allé|allée|arrivé|arrivée|resté|restée|devenu|"
                      r"devenue|distancé|distancée|prêt|prête|bon|bonne)\b", re.I)
BLAME = re.compile(r"la faute|à cause de ton|foir|nul\b|boulet|Garen|Ahri|Jinx|Thresh")


UNKNOWN = ""                # une partie dont le fichier ne dit pas le rôle : aucun module ne la prend

# ---------------------------------------------------------------- une partie analysée, écrite à la main
def played(n: int = 100, win: bool | None = True, length: float = 1800.0, axes: dict | None = None, moments=None,
           gold=None, role: str = "JUNGLE", deaths=(), sector=None, exact: bool = True, **meta_more):
    """(meta, analysis) réduits à ce que lisent le résumé et `style.digest`. Neutre si rien n'est précisé.

    `moments` : (heure, verdict, cas, éliminations pour, contre, ce qui est pris) ; `gold` : l'écart d'or par minute.
    """
    ax = dict(game()["axes"], **(axes or {}))
    figures = {source: ax[key] for key, source in style.AXIS_SOURCE.items() if ax[key] is not None}
    me, rival, jungle = "Shyvana", "Vi", role == "JUNGLE"
    kills = ax["survival"] or [4, 4]
    player = lambda champ, k, r: {"champion": champ, "label": champ, "team": OUR if champ == me else THEIR, "role": r,  # noqa: E731
                                  "kills": 5, "deaths": kills[k], "assists": 6, "deaths_exact": exact, "deaths_alone": 0,
                                  "deaths_tower": 0, "deaths_list": []}
    rows = {me: player(me, 0, role), rival: player(rival, 1, role)}
    rows[me]["deaths_list"] = [{"t": t, "zone": "river_top", "alone": alone, "tower": False, "first": False}
                               for t, alone in deaths]
    told = []
    for i, (t, verdict, case, plus, minus, taken) in enumerate(moments or []):
        swing = {"good": 1, "bad": -1, "even": 0}[verdict] * (plus + minus + len(taken) + 1.0)
        view = {"verdict": verdict, "case": case, "swing": swing}
        flip = {"verdict": {"good": "bad", "bad": "good"}.get(verdict, "even"), "case": "present", "swing": -swing}
        side = OUR if verdict == "good" else THEIR
        told.append({"id": i, "t0": float(t), "exact": exact, "kills": {OUR: plus, THEIR: minus},
                     "views": {OUR: view, THEIR: flip},
                     "marks": [{"t": t, "kind": "building" if "tourelle" in w else "objective", "team": side, "label": w}
                               for w in taken]})
    rank = lambda v: [m["id"] for m in sorted(told, key=lambda m: -abs(m["views"][OUR]["swing"]))       # noqa: E731
                      if m["views"][OUR]["verdict"] == v][:3]
    summary = {"hero": me, "win": win, "chains": [], "worst": rank("bad"), "best": rank("good"), "turn": None}
    lead = {"gold": {"t": [60.0 * i for i in range(len(gold))], "v": list(gold)}} if gold else {}
    analysis = {
        "length": length, "me": {"champion": me, "team": OUR}, "exact_deaths": exact, "sources": {"gold": bool(gold)},
        "scoreboard": {"players": {me: {"gold": 11000, "kills": 5, "deaths": kills[0], "assists": 6}, rival: {"gold": 10000}},
                       "teams": {OUR: {"hero": me, "rival": rival, "jungle": jungle, "groups": [
                           {"rows": [{"key": k, "a": v[0], "b": v[1]} for k, v in figures.items()]}]}}},
        "lineup": {"players": rows, "teams": {OUR: {
            "duels": [{"us": me, "them": rival, "gold_14": ax["early"][0] - ax["early"][1] if ax["early"] else None}],
            "sectors": [{"key": "bot", "us": ["Jinx", "Thresh"], "gold_end": 4200}],
            "conclusion": {"sector": sector}}}},
        "story": {"moments": told, "summary": {OUR: summary, THEIR: {"hero": rival, "chains": []}}},
        "economy": {OUR: {"hero": me, "notes": [], "lead": lead}}, "teams": {}}
    return dict({"id": "partie-%d" % n, "order": 7000000000 + n, "created": 1.8e9 + n}, **meta_more), analysis


#: six parties où tes camps attendent bien plus que les siens
WAITING = [resumes.digest(resumes.mes(camps=[0.8, 0.3, 40, 70, 12, 21, None], idle=[[400, 460, 3], [700, 790, 4]]), i,
                          axes={"farm": [100, 160]}) for i in range(6)]


def past(count: int, **more) -> list[dict]:
    """`count` parties précédentes identiques."""
    return [dict(game(i, **json.loads(json.dumps(more))), id="avant-%d" % i) for i in range(count)]


def payload(meta: dict, analysis: dict | None, history: list[dict]) -> dict:
    return brief.payload(meta["id"], meta, analysis, history)


def check(b: dict) -> str:
    """Ce qui vaut pour tout résumé : 120 mots, des phrases propres, pas d'accord de genre, personne d'accablé."""
    json.dumps(b)
    said = brief.spoken(b)
    assert b["title"] and b["words"] == sum(brief._words(t) for t in said) <= brief.MAX_WORDS, said
    assert 5 <= b["seconds"] <= 45
    for path, text in strings(b):
        assert not BAD_TEXT.search(text), (path, text)
        assert not GENDERED.search(text), (path, text)
        assert not BLAME.search(text), (path, text)
    return "\n".join(said)


FAR = {"lost": [[300.0, "absent_far"], [900.0, "absent_far"], [1300.0, "absent_far"]], "won": ["present"]}
CLOSE = {"lost": [[300.0, "present"]], "won": ["present", "present", "present"]}
LOST_FAR = [(400, "bad", "absent_far", 0, 2, []), (900, "bad", "absent_far", 1, 3, ["Dragon infernal"]),
            (1400, "bad", "absent_far", 0, 4, ["Baron", "tourelle intérieure mid"]), (1600, "good", "present", 2, 0, [])]
WON_THERE = [(400, "good", "present", 2, 0, []), (900, "good", "present", 2, 1, ["Dragon infernal"]),
             (1400, "good", "present", 4, 0, ["Baron"]), (1600, "bad", "absent_near", 0, 1, [])]


# ---------------------------------------------------------------- les scénarios
def test_a_loss_where_a_usual_strength_gave_way():
    b = brief.build(*played(win=False, moments=LOST_FAR, gold=[0] * 9 + [-1200 - 300 * i for i in range(22)]),
                    past(8, **CLOSE))
    text = check(b)
    assert b["case"] == "fort_lache" and b["result"] == "defaite" and b["title"] == "Défaite : ton point fort a lâché."
    assert b["bad"]["domain"] == "macro" and b["bad"]["text"] == "Trop loin dans 3 des 4 moments clés, dont celui de 23:20."
    assert b["bad"]["habit"]["text"] == "D'habitude, c'est ton point fort : réussi dans tes 8 parties précédentes."
    assert "se fait distancer : 1\u202f200 po de retard dès 9:00" in text
    assert "23:20, 4 morts dans ton équipe, puis le baron et une tourelle pour eux" in text
    assert b["made"]["moment"] == 2 and b["made"]["tab"] == "moments" and b["bad"]["moment"] == 2


def test_a_loss_on_a_known_weakness():
    b = brief.build(*played(win=False, axes={"survival": [8, 3]}, deaths=[(500.0, True), (800.0, True), (1300.0, False)]),
                    past(8, axes={"survival": [7, 3]}))
    check(b)
    assert b["case"] == "faiblesse" and b["bad"]["domain"] == "deaths"
    assert b["bad"]["text"] == "8 morts, dont 2 sans allié à côté, contre 3 pour Vi." and b["bad"]["times"] == [500.0, 800.0]
    assert b["bad"]["habit"]["text"] == "Ça revient : raté dans tes 8 parties précédentes."


def test_a_loss_where_you_did_your_part():
    b = brief.build(*played(win=False, axes={"farm": [200, 130], "kp": [0.8, 0.5], "vision": [1.4, 0.7]},
                            moments=[(1500, "bad", "present", 0, 3, ["Baron"])]), past(6))
    text = check(b)
    assert b["case"] == "bien_joue" and b["title"] == "Défaite, mais tu as fait ta part."
    assert b["good"]["domain"] and b["bad"]["domain"] is None and "À revoir" in text


def test_a_win_with_a_lead_taken_and_kept():
    b = brief.build(*played(win=True, moments=WON_THERE, gold=[0] * 10 + [1500 + 200 * i for i in range(21)]), past(6))
    text = check(b)
    assert b["case"] == "gardee" and b["good"]["domain"] == "macro"
    assert "Ton équipe a 1\u202f500 po d'avance dès 10:00 et reste devant jusqu'au bout." in text
    assert "23:20, 4 éliminations, puis le baron pour ton équipe" in text
    assert b["bad"] and b["bad"]["domain"] is None          # une victoire laisse un moment à revoir


def test_a_win_in_spite_of_a_weak_point():
    b = brief.build(*played(win=True, axes={"farm": [100, 160]}, moments=WON_THERE), past(8, axes={"farm": [100, 160]}))
    check(b)
    assert b["case"] == "malgre" and b["bad"]["domain"] == "farm" and b["bad"]["habit"]["kind"] == "faible"
    assert b["bad"]["text"] == "100 monstres de jungle, contre 160 pour Vi."


def test_a_win_carried_by_the_others():
    b = brief.build(*played(win=True, axes={"farm": [100, 160], "kp": [0.2, 0.6], "survival": [9, 2]}, sector="bot",
                            moments=WON_THERE[:1]), past(6))
    text = check(b)
    assert b["case"] == "portee" and "C'est au bot que ton équipe s'est le plus détachée : 4\u202f200 po d'avance" in text and b["good"]


@pytest.mark.parametrize("win", [True, False])
def test_a_game_that_turned(win):
    sign = 1 if win else -1
    gold = [0, 0] + [-sign * 300 * i for i in range(1, 13)] + [sign * (400 * i - 3200) for i in range(1, 17)]
    b = brief.build(*played(win=win, length=1740.0, gold=gold, moments=WON_THERE if win else LOST_FAR), past(6))
    text = check(b)
    assert b["case"] == ("retournee" if win else "avance_perdue")
    assert "3\u202f600 po %s à 13:00" % ("de retard" if win else "d'avance") in text and "22:00" in text
    assert b["made"]["t"] == 900.0             # un plus gros existe à 23:20, mais celui-ci est dans le retournement


def test_the_course_without_gold_counts_the_key_moments():
    turned = [(200 * i, "bad" if i < 5 else "good", "present", 1, 1, []) for i in range(1, 9)]
    b = brief.build(*played(win=True, moments=turned + [(1700, "good", "present", 2, 0, [])]), [])
    assert "perd 4 des 4 premiers moments clés, puis en gagne 5 des 5 suivants, à partir de 16:40" in check(b)
    assert b["case"] == "retournee"
    b = brief.build(*played(win=False, moments=LOST_FAR + [(1700, "bad", "present", 0, 1, [])]), [])
    assert "perd 4 des 5 moments clés et court après à partir de 6:40" in check(b)


@pytest.mark.parametrize("length", [240.0, 599.0])
def test_a_remake_teaches_nothing_and_changes_nothing(length):
    history = [dict(d, id="avant-%d" % i) for i, d in enumerate(WAITING)]
    b = brief.build(*played(win=False, length=length), history)
    check(b)
    assert b["case"] == "courte" and b["good"] is b["bad"] is b["last"] is None and "ne compte pas" in b["made"]["text"]
    assert b["goal"]["step"] == axes.follow(WAITING)["id"] == "camps" and b["goal"]["head"] == "Travail en cours"
    quick = brief.build(*played(win=False, length=960.0, axes={"farm": [40, 80]}), [])
    assert quick["case"] == "rapide" and quick["title"] == "Défaite rapide, en 16 minutes."


def test_too_few_games_means_no_comparison():
    for n in range(style.MIN_GAMES):
        b = brief.build(*played(win=False, axes={"farm": [100, 160]}), past(n, axes={"farm": [100, 160]}))
        text = check(b)
        assert b["bad"]["habit"] is None and "habitude :" not in text and "Ça revient" not in text
        assert b["note"] and ("Encore %d" % (style.MIN_GAMES - 1 - n) in b["note"] or n == style.MIN_GAMES - 1)
    assert brief.build(*played(win=False, axes={"farm": [100, 160]}), past(5, axes={"farm": [100, 160]}))["bad"]["habit"]


def test_another_role_is_not_judged_like_a_jungler():
    meta, a = played(win=False, role="TOP", moments=LOST_FAR, axes={"farm_all": [5.0, 7.5]})
    b = brief.build(meta, a, past(8, **CLOSE))                             # l'historique est en jungle : il ne compte pas
    text = check(b)
    assert b["bad"]["domain"] == "farm" and "5 sbires par minute, contre 7,5" in text and "jungler" not in text
    assert b["bad"]["habit"] is None and b["note"].startswith("Encore 4")
    macro = next(p for p in b["details"]["points"] if p["domain"] == "macro")
    assert macro["mark"] is None                                          # deux moments perdus après 14:00 : trop peu
    sup = brief.build(*played(win=False, role="UTILITY", axes={"farm_all": [1.0, 2.0], "early": [-900, 0]}), [])
    assert all(p["mark"] is None for p in sup["details"]["points"] if p["domain"] in ("farm", "gold"))
    check(sup)


def test_incomplete_data_is_said_and_never_guessed():
    none = {k: None for k in style.AXES}
    b = brief.build(*played(win=None, axes=none, exact=False, moments=LOST_FAR), past(6))
    text = check(b)
    assert b["result"] is None and "vers 26:40" in text or "vers 23:20" in text
    assert b["missing"] == "Les chiffres de fin manquent : seule la minimap a parlé." and b["bad"]["domain"] == "macro"
    b = brief.build(*played(win=None, axes=none, exact=False), [])
    check(b)
    assert b["good"] is b["bad"] is b["goal"] is None
    for broken in ({}, {"length": 1800.0}, {"lineup": None, "story": None, "scoreboard": None, "me": {}, "length": 1800.0}):
        b = brief.build({"id": "x"}, broken, past(6))
        check(b)
        assert b["case"] == "incomplet" and b["missing"] and b["action"]
    meta, a = played()
    b = brief.build(meta, dict(a, me=None), past(3))
    check(b)
    assert b["case"] == "qui" and b["action"]["tab"] == "conclusion"
    assert brief.build(None, None, None)["case"] == "incomplet"


def test_a_capture_stopped_early_is_said():
    meta, a = played(length=900.0, status="done", replay={"game_length": 1800.0})
    out = payload(meta, a, [])
    assert out["brief"]["missing"] == (
        "Seules les 15 premières minutes sont enregistrées ; les chiffres de fin portent sur toute la partie.")
    assert "15:00" not in out["brief"]["sub"] and "30:00" in out["brief"]["sub"]     # la durée de la partie, pas du film
    a["length"], a["whole"] = 500.0, {"length": 1800.0, "lead": None}
    short = payload(dict(meta, id="courte"), a, [])["brief"]
    check(short)
    assert short["good"] is short["bad"] is short["last"] is None and "ne compte pas dans tes habitudes" in short["missing"]


# ---------------------------------------------------------------- l'objectif
def goals(rows: list[dict]) -> list[dict]:
    """L'objectif donné après chaque partie."""
    clean = brief._past(rows, None)
    return [brief._follow(clean[:i + 1], None)[0] for i in range(len(clean))]


def test_in_the_jungle_the_work_comes_from_axes_alone(monkeypatch):
    meta, a = played(win=False, status="done", axes={"farm": [100, 160]})
    history = [dict(d, id="avant-%d" % i) for i, d in enumerate(WAITING)]
    full, plain = style.digest, payload(meta, a, history)["brief"]
    assert plain["goal"]["step"] == "camps" and plain["goal"]["head"] == "Travail en cours"       # rien de mesuré ici
    monkeypatch.setattr(style, "digest", lambda *args: dict(full(*args), mes=WAITING[0]["mes"]))
    said = [brief.payload(meta["id"], meta, a, history, rank)["brief"] for rank in ("", "silver", "diamond")]
    b, main = said[0], said[0]["axes"]["main"]
    assert b["axes"]["follow"]["id"] == main["id"] == "camps" and b["last"] is None
    assert b["goal"]["step"] == main["id"] and b["goal"]["text"] == main["do"]["text"] and b["goal"]["domain"] in brief.DOMAINS
    assert all(x["axes"]["main"] == main for x in said)                    # tes parties disent déjà ton niveau
    alone = [brief.payload(meta["id"], meta, a, [], rank)["brief"]["axes"]["main"] for rank in ("", "silver", "diamond")]
    assert [x["do"]["level"] for x in alone] == ["debuter", "debuter", "pro"] and len({x["id"] for x in alone}) == 1
    report = style.report([{"id": d["id"], "digest": d} for d in history])["axes"]
    assert report["follow"]["id"] == axes.follow(WAITING)["id"] == "camps"
    assert axes.mains(WAITING)[-1]["id"] == "camps" and report["again"] == ["avant-5", "avant-4", "avant-3"]
    top = payload(*played(role=UNKNOWN, status="done"), past(3, jungle=False, role=UNKNOWN))["brief"]
    assert top["goal"] and "step" not in top["goal"]


def test_the_goal_stays_until_there_is_a_reason():
    farm, deaths = {"axes": {"farm": [100, 160]}}, {"axes": {"survival": [9, 2]}, "kda": [1, 9, 1]}
    rows = [dict(game(i, **json.loads(json.dumps(farm if i == 0 else deaths))), id=str(i)) for i in range(3)]
    assert [g["domain"] for g in goals(rows)] == ["farm"] * 3             # mourir plus deux fois ne suffit pas à en changer
    kept = goals([dict(r, id=str(i)) for i, r in enumerate(
        [game(0, axes={"farm": [100, 160]})] + [game(i, axes={"farm": [160, 160], "survival": [9, 2]}) for i in range(1, 4)])])
    assert [g["domain"] for g in kept] == ["farm"] * 3 + ["deaths"]        # tenu trois fois de suite : au suivant
    worn = goals([dict(game(i, axes={"farm": [100, 160]}), id=str(i)) for i in range(brief.GOAL_TRIES + 1)])
    assert [g["domain"] for g in worn[:-1]] == ["farm"] * brief.GOAL_TRIES and worn[-1]["domain"] != "farm"
    blind = goals([dict(game(0, axes={"farm": [100, 160]}), id="0")] + [
        dict(game(i, axes={"farm": None}), id=str(i)) for i in range(1, 1 + brief.GOAL_BLIND)])
    assert blind[-2]["domain"] == "farm" and blind[-1]["domain"] != "farm"


def test_the_previous_goal_is_followed():
    top = {"jungle": False, "role": UNKNOWN}
    history = past(1, axes={"farm_all": [5.0, 8.0]}, **top)
    for farm, status, shown in (([8.5, 8.0], "tenu", "Tenu : 8,5 sbires par minute contre 8 en face."),
                                ([4.5, 8.0], "rate", "Pas tenu."),      # le chiffre est déjà dans « Raté »
                                (None, "inconnu", "Pas mesurable cette fois.")):
        b = brief.build(*played(role=UNKNOWN, axes={"farm_all": farm}), history)
        check(b)
        assert (b["last"]["status"], b["last"]["text"]) == (status, shown) and b["goal"]["domain"] == "farm"
    held = past(1, axes={"farm_all": [5.0, 8.0]}, **top) + [dict(game(i, **top), id=str(i)) for i in (1, 2)]
    b = brief.build(*played(role=UNKNOWN, axes={"kp": [0.2, 0.6]}), held)
    assert b["last"]["text"] == "Acquis : tenu 3 fois de suite."
    assert b["goal"]["domain"] == "presence" and b["goal"]["follow"] == "Nouvel objectif."


def test_the_same_games_give_the_same_goal_whatever_the_order_received():
    rnd = random.Random(5)
    rows = [dict(game(i, axes={"farm": [rnd.randint(90, 200), 150], "kp": [rnd.random(), 0.5]}, kda=[1, rnd.randint(0, 9), 2]),
                 id=str(i)) for i in range(25)]
    mixed = list(rows)
    rnd.shuffle(mixed)
    meta, a = played()
    assert brief.build(meta, a, rows) == brief.build(meta, a, mixed)


def test_every_goal_is_an_action_that_can_be_checked():
    d = dict(game(), marks=None)
    for key, target in (("farm", None), ("objectives", None), ("vision", None), ("ganks", 3), ("kp", 0.5), ("deaths", 4),
                        ("alone", 1), ("tower", 0), ("unspent", 0), ("macro", None)):
        g = {"key": key, "target": target}
        for jungle in (True, False):
            text = brief.goal_text(g, jungle)
            assert text.endswith(".") and not BAD_TEXT.search(text) and brief._words(text) <= 22, text
        full = dict(d, lost=[[900.0, "present"]] * 5, won=["present"] * 5)
        assert brief._measure(key, target, full)[0] is not None, key
        blank = dict(d, axes={k: None for k in style.AXES}, kda=None, lost=None, won=None, unspent=None, path=None, deaths=None)
        assert brief._measure(key, target, blank)[0] is None, key


# ---------------------------------------------------------------- les domaines
def test_macro_is_what_the_rules_say():
    kind = lambda lost, won, **more: brief.marks(dict(game(**more), lost=[[900.0, c] for c in lost], won=won))["macro"][0]  # noqa: E731
    assert kind(["absent_far"] * 2, ["present"] * 2) == "bad"
    assert kind(["absent_far"], ["present", "died", "absent_near"]) == "even"
    assert kind(["absent_near"], ["present", "died", "present"]) == "good"
    assert kind(["absent_far"] * 3, []) is None                           # trois moments : trop peu
    assert kind(["dead_before"] * 6 + ["unknown"] * 6, ["present"] * 3) is None      # ni les attentes ni l'inconnu ne comptent
    laner = game(role="TOP", jungle=False, path={})
    early = dict(laner, lost=[[300.0, "absent_far"]] * 8, won=[])
    assert brief.marks(early)["macro"][0] is None and brief.marks(
        dict(laner, lost=[[900.0, "absent_far"]] * 4, won=[]))["macro"][0] == "bad"


def test_habits_need_a_clear_majority():
    kind = lambda values: (brief.habit("farm", brief._past([dict(game(i, axes={"farm": [v, 150]}), id=str(i))           # noqa: E731
                                                            for i, v in enumerate(values)], None)) or {}).get("kind")
    assert kind([200] * 4) is None and kind([200] * 5) == "fort" and kind([100] * 5) == "faible"
    assert kind([150] * 5) == "egal" and kind([200, 100, 150, 200, 100]) == "varie"
    assert kind([100] * 20 + [200] * brief.WINDOW) == "fort"               # seules les dernières comptent


def test_small_gaps_are_neither_good_nor_bad():
    d = dict(game(axes={"farm": [140, 150], "kp": [0.5, 0.6], "survival": [5, 4], "vision": [0.8, 0.9], "early": [300, 0]}))
    assert {brief.marks(d)[k][0] for k in ("farm", "presence", "deaths", "vision", "gold", "objectives")} == {"even"}
    d = dict(game(axes={"farm": [110, 150], "survival": [6, 4], "early": [-600, 0]}))
    assert [brief.marks(d)[k][0] for k in ("farm", "deaths", "gold")] == ["bad"] * 3
    assert brief._tally(brief.marks(d)) == (0, 2)                          # farm et or ne comptent qu'une fois


def test_a_gap_alone_does_not_make_a_failure_or_a_success():
    kind = lambda k, **axes: brief.marks(dict(game(axes=axes)))[k][0]                                       # noqa: E731
    assert kind("presence", kp=[0.7, 1.0]) == "even" and kind("presence", kp=[0.5, 0.8]) == "bad"
    assert kind("presence", kp=[0.3, 0.1]) == "even" and kind("presence", kp=[0.4, 0.1]) == "good"
    assert kind("deaths", survival=[3, 0]) == "even" and kind("deaths", survival=[4, 0]) == "bad"
    assert kind("deaths", survival=[6, 12]) == "even" and kind("deaths", survival=[5, 12]) == "good"


def test_macro_and_presence_never_contradict_each_other():
    b = brief.build(*played(win=False, axes={"kp": [0.1, 0.6]}, moments=[
        (300 * i, "good", "present", 1, 0, []) for i in range(1, 6)]), past(6))
    check(b)
    assert {(b["good"] or {}).get("domain"), (b["bad"] or {}).get("domain")} != {"macro", "presence"}


@pytest.mark.parametrize("win", [True, False])
def test_a_close_game_and_a_late_gap_are_told_as_such(win):
    sign = 1 if win else -1
    b = brief.build(*played(win=win, gold=[300 * (-1) ** i for i in range(31)]), past(6))
    assert "jamais 1\u202f000 po d'écart" in check(b) and "serrée" in b["title"]
    b = brief.build(*played(win=win, gold=[0] * 27 + [sign * 2500] * 4), past(6))
    assert "sur la fin" in check(b) and "à 27:00" in b["made"]["text"]


def test_the_same_goal_does_not_come_back_under_another_name():
    rows = [dict(game(i, unspent=[600.0, 900.0, 1200.0, 1500.0], axes={"early": [0, 0]}), id=str(i))
            for i in range(brief.GOAL_TRIES + 1)]
    given = goals(rows)
    assert given[0]["key"] == "unspent" and given[0]["target"] >= 1 and given[-1]["domain"] != given[0]["domain"]


def _with_gold(meta: dict, ours: int, theirs: int) -> dict:
    row = lambda team, i, g: {"champion": "%s%d" % (team, i), "team": team, "gold": g, "kills": 2}         # noqa: E731
    return dict(meta, players=[row(t, i, g) for t, g in ((OUR, ours), (THEIR, theirs)) for i in range(5)])


def test_without_gold_by_the_minute_the_final_gold_has_the_last_word():
    ups, downs = [(150 * i, "good", "present", 1, 0, []) for i in range(1, 8)], [(1700, "bad", "present", 0, 1, [])]
    meta, a = played(win=False, moments=ups + downs)
    b = brief.build(_with_gold(meta, 12000, 11000), a, [])
    assert b["case"] == "devant" and "encore 5\u202f000 po d'avance à la fin" in check(b)     # et pas « une avance perdue »
    meta, a = played(win=False, moments=ups[:4] + [(1200 + 100 * i, "bad", "present", 0, 1, []) for i in range(4)])
    b = brief.build(_with_gold(meta, 10000, 12000), a, [])
    assert "gagne 4 des 4 premiers moments clés, puis en perd 4 des 4 suivants" in check(b)
    meta, a = played(win=False, moments=ups[:3] + [(1200 + 100 * i, "bad", "present", 0, 1, []) for i in range(4)][:2])
    b = brief.build(_with_gold(meta, 10000, 12000), a, [])
    assert "Ton équipe finit avec 10\u202f000 po de retard, 10 à 10 aux éliminations." in check(b) and "serrée" not in b["title"]


def test_one_lonely_kill_did_not_make_the_game():
    b = brief.build(*played(win=True, moments=[(300, "good", "present", 1, 0, [])]), [])
    assert "Le moment qui pèse" not in check(b)


def test_the_only_measured_point_stays_the_goal_and_it_is_said():
    old = {"domain": "macro", "key": "macro", "target": None, "tries": 3, "kept": 3, "streak": 3, "blind": 0}
    same, other = dict(old, tries=0, kept=0, streak=0), dict(old, domain="farm", key="farm", tries=0, kept=0, streak=0)
    follow = lambda goal: brief._goal_block(goal, {"end": "done", "goal": old}, True)["follow"]                # noqa: E731
    assert follow(same) == "On garde le même : c'est le seul point mesuré." and follow(other) == "Nouvel objectif."


def test_a_goal_held_by_the_margin_is_said_so():
    b = brief.build(*played(role=UNKNOWN, axes={"farm_all": [7.8, 8.0]}),
                    past(1, axes={"farm_all": [5.0, 8.0]}, jungle=False, role=UNKNOWN))
    check(b)
    assert b["last"]["status"] == "tenu" and b["last"]["text"].startswith("Tenu, à peu de chose près")


# ---------------------------------------------------------------- le premier jet
#: pseudo, champion, nom affiché, équipe, rôle : ce que dit le fichier du replay
IN_FILE = [("Zed le Vrai", "Garen", "Garen", "blue", "TOP"), ("Moi", "Volibear", "Volibear", "blue", "JUNGLE"),
           ("Mid", "Ahri", "Ahri", "blue", "MIDDLE"), ("Adc", "Jinx", "Jinx", "blue", "BOTTOM"),
           ("Sup", "Thresh", "Thresh", "blue", "UTILITY"), ("Top2", "Darius", "Darius", "red", "TOP"),
           ("Jgl2", "LeeSin", "Lee Sin", "red", "JUNGLE"), ("Mid2", "Zed", "Zed", "red", "MIDDLE"),
           ("Adc2", "Caitlyn", "Caitlyn", "red", "BOTTOM"), ("Sup2", "Lulu", "Lulu", "red", "UTILITY")]


def _file(blue_wins=True, me="Moi", **stats) -> dict:
    """Le meta.json d'une capture qui commence : ce que le plugin a lu dans le fichier du replay."""
    players = []
    for i, (name, champion, shown, team, role) in enumerate(IN_FILE):
        p = {"name": name, "champion": champion, "champion_name": shown, "team": team, "position": role,
             "win": (team == "blue") == blue_wins, "kills": i, "deaths": i + 1, "assists": 2 * i, "cs": 150, "jungle_cs": 30,
             "gold": 9000, "level": 13}
        if role == "JUNGLE":
            p.update({k: v[0 if team == "blue" else 1] for k, v in stats.items()})
        players.append(p)
    return {"id": "20260101-100000", "created": 1.9e9, "status": "recording", "me": me, "players": players,
            "replay": {"game_length": 1777.0, "game_id": 7000000500, "game_version": "16.24.123.4567"}}


def test_the_first_draft_comes_from_the_replay_file_alone():
    meta = _file(blue_wins=False, gold=[8000, 11000], jungle_cs=[90, 150], vision=[40, 20], deaths=[7, 2],
                 damage_objectives=[9000, 21000])
    b = brief.first(meta)
    text = check(b)
    assert b["stage"] == "premier" and b["result"] == "defaite" and "Volibear contre Lee Sin, 29:37" in text
    assert "Ton équipe finit avec 4\u202f000 po de retard" in text or "po de retard" in b["made"]["text"]
    assert b["good"]["domain"] == "vision" and b["bad"]["domain"] in ("deaths", "farm", "objectives")
    assert b["missing"].startswith("Il manque encore le déroulé") and b["goal"] is None
    assert "Il manque encore" in text and all(p["mark"] is None for p in b["details"]["points"] if p["domain"] == "macro")
    assert b["details"]["duel"]["rival"] == "Lee Sin" and len(b["details"]["duel"]["rows"]) >= 5


def test_the_first_draft_shows_the_running_goal_without_changing_it():
    history = [dict(d, id="avant-%d" % i) for i, d in enumerate(WAITING)]
    b = brief.first(_file(jungle_cs=[90, 150]), history)
    check(b)
    assert b["goal"]["step"] == "camps" and b["goal"]["head"] == "Travail en cours" and b["last"] is None
    assert b["bad"]["habit"]["kind"] == "faible"


def test_the_first_draft_of_a_very_short_game_promises_nothing():
    meta = _file()
    meta["replay"]["game_length"] = 360.0
    b = brief.first(meta, past(6, axes={"farm": [100, 160]}))
    check(b)
    assert b["case"] == "courte" and b["good"] is b["bad"] is None and not b["missing"]


def test_the_first_draft_without_knowing_who_you_are():
    for me in (None, "Quelqu'un", ""):
        b = brief.first(_file(me=me))
        check(b)
        assert b["case"] == "qui" and b["result"] is None
    assert brief.first({}) is None and brief.first({"players": [{"champion": "Vi", "team": "blue"}]}) is None
    twins = _file()
    twins["players"][0]["name"] = "Moi"                                   # deux joueurs possibles : on ne devine pas
    assert brief.first(twins)["case"] == "qui"


# ---------------------------------------------------------------- la réponse de la route
def test_the_payload_goes_from_waiting_to_first_to_complete():
    history = past(6, axes={"farm": [100, 160]})
    file_meta = _file()
    out = payload({"id": "20260101-100000", "created": 1.9e9, "status": "recording"}, None, history)
    assert out["stage"] == "attente" and out["brief"]["pending"] and out["progress"]["games"][-1]["id"] == "avant-5"
    out = payload(file_meta, None, history)
    assert out["stage"] == "premier" and out["brief"]["pending"] and out["progress"]["games"][-1]["now"]
    out = payload(dict(file_meta, status="error"), None, history)
    assert out["stage"] == "premier" and not out["brief"]["pending"] and out["brief"]["missing"].startswith("Premier jet seulement")
    meta, a = played(win=False, status="done")
    out = payload(dict(meta, id="20260101-100000"), a, history)
    assert out["stage"] == "complet" and not out["brief"]["pending"] and out["brief"]["id"] == "20260101-100000"
    empty = brief.payload("20260101-100001", None, None, [])               # dossier tout juste créé
    assert empty["stage"] == "attente"
    for x in (out, empty):
        check(x["brief"])


def test_a_closed_first_draft_points_to_the_recorded_game():
    draft = dict(_file(), id="r-7000000500", status="cancelled")
    number = style.game_order(draft)
    assert number == 7000000500
    done = [{"id": "20260101-101500", "digest": dict(game(1), order=number)}]
    assert payload(draft, None, done)["brief"]["full"] == "20260101-101500"
    assert payload(draft, None, past(3))["brief"]["full"] is None


def test_only_earlier_games_count_and_each_once():
    meta, a = played(n=3, status="done")
    rows = past(8)                                                        # 0 à 7 : seules 0, 1 et 2 sont avant celle-ci
    again = dict(rows[1], id="refaite", created=1.9e9)
    out = payload(meta, a, [{"id": r["id"], "digest": r} for r in rows + [again]])
    assert [g["id"] for g in out["progress"]["games"]] == ["avant-0", "refaite", "avant-2", "partie-3"]
    junk = [None, 3, {}, {"digest": None}, {"id": "x", "digest": {"v": 1}}, dict(rows[0], length=-1)]
    assert payload(meta, a, junk)["progress"] is None


def test_progress_counts_the_games_shown():
    rows = [dict(game(i, axes={"farm": [100 if i < 6 else 200, 150]}), id=str(i)) for i in range(9)]
    p = brief.progress(brief._past(rows, None), None, None, "farm")
    assert p["text"] == "Sur 9 parties : 3 réussies et 6 ratées. Les 3 dernières : 3 réussies."
    assert [g["marks"]["farm"] for g in p["games"]] == ["bad"] * 6 + ["good"] * 3 and p["weak"] == ["Farm"]
    assert brief.progress([], None, None, None) is None


# ---------------------------------------------------------------- en vrac, et les garde-fous
def _random_game(rnd, i):
    cases = list(style.CASES)
    return dict(length=rnd.choice([700.0, 1500.0, 2400.0]), kda=[rnd.randint(0, 9), rnd.randint(0, 12), rnd.randint(0, 20)],
                axes={"farm": [rnd.randint(0, 250), rnd.randint(0, 250)], "kp": [rnd.random(), rnd.random()],
                      "early": rnd.choice([None, [rnd.randint(-3000, 3000), 0]]), "vision": [rnd.random() * 2, rnd.random() * 2],
                      "survival": rnd.choice([None, [rnd.randint(0, 12), rnd.randint(0, 12)]]),
                      "objectives": [rnd.randint(0, 40000), rnd.randint(0, 40000)]},
                lost=[[rnd.uniform(60, 1400), rnd.choice(cases)] for _ in range(rnd.randint(0, 14))],
                won=[rnd.choice(cases) for _ in range(rnd.randint(0, 14))],
                unspent=rnd.choice([None, [], [600.0, 900.0, 1200.0]]))


def test_hundreds_of_random_games_stay_short_and_clean():
    rnd = random.Random(11)
    labels = ["Dragon infernal", "Dragon ancestral", "Baron", "Héraut", "Larves du Néant", "Atakhan", "inhibiteur mid",
              "tourelle extérieure top", "tourelle du nexus"]
    seen = set()
    for i in range(400):
        now = _random_game(rnd, i)
        moments = [(rnd.uniform(60, now["length"]), rnd.choice(["good", "bad", "even"]), rnd.choice(style.CASES),
                    rnd.randint(0, 4), rnd.randint(0, 4), rnd.sample(labels, rnd.randint(0, 3))) for _ in range(rnd.randint(0, 20))]
        moments.sort(key=lambda m: m[0])
        drift = rnd.randint(-500, 500)
        gold = rnd.choice([None, [drift * k + rnd.randint(-1500, 1500) for k in range(int(now["length"] // 60))]])
        b = brief.build(*played(win=rnd.choice([True, False, None]), length=now["length"], axes=now["axes"], moments=moments,
                                gold=gold, role=rnd.choice(["JUNGLE", "JUNGLE", "TOP", "UTILITY"]),
                                exact=rnd.random() < 0.8, sector=rnd.choice([None, "bot"]),
                                deaths=[(rnd.uniform(60, 600), rnd.random() < 0.5) for _ in range(rnd.randint(0, 5))]),
                        [dict(game(k, **_random_game(rnd, k)), id=str(k)) for k in range(rnd.randint(0, 14))])
        check(b)
        seen.add(b["case"])
    assert len(seen) >= 9, seen


def test_the_rules_page_explains_the_applied_thresholds(monkeypatch):
    section = lambda: json.dumps(next(s for s in rules.build()["sections"] if s["id"] == "bref"), ensure_ascii=False)  # noqa: E731
    assert "Macro" in section() or "macro" in section()
    for name, value, shown in (("FARM_GAP", 0.37, "37\u00a0%"), ("GOAL_STREAK", 7, "7 fois de suite"), ("MAX_WORDS", 133, "133"),
                               ("WINDOW", 17, "17 dernières"), ("GOLD_GAP", 777, "777 po"), ("MACRO_LEAST", 9, "9 moments")):
        assert shown not in section(), name
        monkeypatch.setattr(brief, name, value)
        assert shown in section(), name


def test_no_other_players_are_named_beyond_the_opponent():
    names = [p[0] for p in IN_FILE]
    text = json.dumps(brief.first(_file()), ensure_ascii=False)
    assert not any('"%s"' % n in text for n in names)                     # aucun pseudo dans la réponse
