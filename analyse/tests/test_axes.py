"""L'axe choisi : une partie par étape et par cause, les seuils, puis ce qui se passe de partie en partie."""
from __future__ import annotations

import json
import random

import pytest
import resumes as R
from scenarios import ME, RIVAL, Scene, clear as clear_route

from analyse import axes, brief, conseils, style
from analyse.roles import JUNGLE, commun, jungle as jungle_role

STEPS = JUNGLE.STEPS


def rows(m: dict | None = None, **more) -> dict:
    d = R.digest(m, **more)
    return axes.states(d["mes"], d)


def sad(cause: str, *times, kind: str = "rendu") -> list:
    return [[t, "kill", kind, cause, -400, 0] for t in times]


def lost(state: str, us: int, them: int, *times) -> list:
    return [[t, "Dragon", 0, state, us, them, None] for t in times]


DEATHS = [[500, "river", False, False, False], [700, "river", False, False, False], [900, "mid", False, False, False],
          [1100, "top", False, False, False], [1300, "top", False, False, False], [1500, "bot", False, False, False]]


def deaths(col: int | None, n: int = 2) -> list:
    out = [list(d) for d in DEATHS]
    for d in out[:n]:
        if col is not None:
            d[col] = True
    return out


GANKS = [[300, "top", "sans", 0, 12], [420, "mid", "sans", 0, 12], [600, "bot", "sans", 0, 12], [700, "bot", "sans", 0, 12]]
SLOW, FAST = {"clear": R.lap(215, 6, 195, 6, 20, 24)}, {"clear": R.lap(180, 6, 205, 6, -25, 6)}
BEHIND_FARM = [0.4, 0.3, 40, 60, 15, 20, None]

#: étape, cause attendue, ce qui change dans une partie où tout est à égalité
CASES = [
    ("clear", "trou", {"clear": R.lap(215, 6, 195, 6, 20, 24)}, {}),
    ("clear", "interrompu", {"clear": R.lap(215, 4, 195, 4, 20, 8, "lane"), "ganks": GANKS[:1]}, {}),
    ("clear", "mort_avant", {"clear": R.lap(215, 4, 195, 4, 20, 24, "mort")}, {}),
    ("clear", "lent", {"clear": R.lap(215, 6, 195, 6, 20, 8, None, 22.0, 16.0)}, {}),
    ("clear", None, {"clear": R.lap(215, 6, 195, 6, 20)}, {}),
    ("camps", "creux", {"camps": BEHIND_FARM, "idle": [[400, 40, 2], [500, 35, 1]]}, {}),
    ("camps", "retour", {"camps": BEHIND_FARM, "backs": [[400, 900, 2], [600, 700, 3]]}, {}),
    ("camps", "ganks_trop", {"camps": BEHIND_FARM, "ganks": [g[:3] + [1] + g[4:] for g in GANKS[:3]] + [
        [650, "top", "elimination", 0, 9], [700, "top", "elimination", 0, 9], [760, "top", "elimination", 0, 9]]}, {}),
    ("camps", "cote", {"camps": BEHIND_FARM[:6] + ["bot"]}, {}),
    ("camps", None, {"camps": BEHIND_FARM}, {}),
    ("ganks", "camps_laisses", {"ganks": [g[:3] + [2] + g[4:] for g in GANKS[:3]]}, {}),
    ("ganks", "trop_longtemps", {"ganks": [g[:4] + [30] for g in GANKS[:3]]}, {}),
    ("ganks", "meme_lane", {"ganks": [[g[0], "top"] + g[2:] for g in GANKS[:3]]}, {}),
    ("ganks", "suivi", {"ganks": GANKS[:3], "behind": [[326, "reparti", 14], [445, "reparti", 13]]}, {}),
    ("ganks", "inconnue", {"ganks": GANKS[:3]}, {}),
    ("vie", "seul", {}, {"deaths": deaths(2), "axes": {"survival": [6, 3]}}),
    ("vie", "tourelle", {}, {"deaths": deaths(3), "axes": {"survival": [6, 3]}}),
    ("vie", "premier", {}, {"deaths": deaths(4), "axes": {"survival": [6, 3]}}),
    ("vie", "or", {}, {"deaths": deaths(None), "unspent": [500, 1100], "axes": {"survival": [6, 3]}}),
    ("vie", None, {}, {"deaths": deaths(None), "axes": {"survival": [6, 3]}}),
    ("objectif", "mort", {"obj": lost("mort", 4, 5, 500, 900)}, {}),
    ("objectif", "retard", {"obj": lost("retard", 5, 5, 500, 900)}, {}),
    ("objectif", "loin", {"obj": lost("loin", 5, 5, 500, 900)}, {}),
    ("pister", "reparti", {"behind": [[326, "reparti", 14], [445, "reparti", 13]]}, {}),
] + [("avance", c, {"adv": sad(c, 310, 800)}, {}) for c in JUNGLE.CONSEILS["avance"] if c not in ("inconnue", "chez_lui")]


@pytest.mark.parametrize("step,cause,change,more", CASES, ids=lambda v: v if isinstance(v, str) else None)
def test_one_game_per_step_and_cause(step, cause, change, more):
    d = R.digest(R.mes(**change), **dict(more))
    found = axes.states(d["mes"], d)
    assert (found[step]["state"], found[step]["cause"]) == ("rate", cause)
    assert found[step]["severity"] >= 1
    block = axes.build({}, R.analysis(d), d, [], "")
    # « suivi » : les deux étapes sont à travailler, la plus basse passe devant et donne le conseil de l'autre.
    assert block["main"]["id"] == step or (step, cause) == ("pister", "reparti") and block["main"]["id"] == "ganks"
    main = block["main"]
    if main["id"] == step:
        # Un côté qui attend n'a pas d'heure sans l'analyse : le constat reste seul.
        assert main["cause"] == cause or cause == "cote"
        if cause and cause not in ("inconnue", "cote"):
            assert main["do"]["text"] == JUNGLE.advice(step, cause, "debuter")
            assert main["do"]["label"] == "La prochaine fois"
            assert main["moments"] and all(m["t"] > 0 for m in main["moments"])       # jamais une cause sans fait daté
        else:
            assert main["do"]["label"] == "À essayer"


def test_waiting_side_is_dated_by_the_analysis():
    d = R.digest(R.mes(camps=BEHIND_FARM[:6] + ["bot"]))
    a = R.analysis(d, measures={"camps": {"waits": [{"camp": "x", "name": "Golems", "side": "bot", "t0": 400, "t1": 520}]}})
    main = axes.build({}, a, d, [], "")["main"]
    assert (main["cause"], main["moments"][0]["text"]) == ("cote", "6:40, Golems en bas : environ 2 min d'attente.")


def test_same_symptom_five_advices():
    """Deux dragons perdus : le conseil dépend de ce que tu faisais, pas du dragon."""
    said = {}
    for cause, state, us, them in (("mort", "mort", 4, 5), ("retard", "retard", 5, 5), ("loin", "loin", 5, 5),
                                   ("inferieur", "place", 4, 5), ("place_perdu", "place", 5, 5)):
        d = R.held(obj=lost(state, us, them, 500, 900), win=False)
        main = axes.build({}, R.analysis(d), d, [], "")["main"]
        assert (main["id"], main["cause"]) == ("objectif", cause)
        said[cause] = main["do"]["text"]
        assert bool(main["note"]) == (cause == "place_perdu")     # les balises posées ne se voient pas : on le dit
    assert len(set(said.values())) == 5


# --- les seuils, juste au-dessous et juste au-dessus

def clear(gap, count=6, done=True, r_done=True, stopped=None):
    return R.mes(clear=R.lap(200, count, 200, 6, gap, 8, stopped, done=done, r_done=r_done))


@pytest.mark.parametrize("m,state", [
    (clear(14), "egal"), (clear(15), "rate"), (clear(9), "egal"), (clear(-9), "egal"), (clear(-10), "tenu"),
    (clear(-20, count=5, done=False), "tenu"), (clear(-20, count=4, done=False), "egal"),
    (clear(-20, count=5, done=False, stopped="mort"), "rate"), (clear(-12, count=5, done=False), "egal"),
    (clear(-5, count=5, done=False), "rate"), (clear(None, count=4, done=False), "rate"), (clear(None, r_done=False), "tenu"),
    (clear(None, count=4, done=False, r_done=False), "muet"), (clear(30, stopped="capture"), "muet"),
    (clear(-20, count=5, done=False, r_done=False), "tenu")])
def test_clear_thresholds(m, state):
    assert rows(m)["clear"]["state"] == state


@pytest.mark.parametrize("camps,idle,state", [
    ([0.46, 0.4, 85, 100, 0, 0, None], [], "rate"), ([0.46, 0.4, 86, 100, 0, 0, None], [], "egal"),
    ([0.45, 0.4, 85, 100, 0, 0, None], [], "egal"),                               # rien ne confirme
    ([0.4, 0.4, 85, 100, 0, 0, None], [[400, 25, 1], [500, 25, 1]], "rate"),      # deux creux confirment
    ([0.4, 0.4, 85, 100, 0, 0, None], [[400, 25, 1], [500, 24, 1]], "egal"),
    ([0.34, 0.4, 100, 100, 0, 0, None], [], "tenu"), ([0.35, 0.4, 100, 100, 0, 0, None], [], "egal"),
    ([0.4, 0.4, 100, 85, 0, 0, None], [], "tenu"), ([0.3, 0.4, 60, 100, 0, 0, None], [[400, 30, 1], [500, 30, 1]], "egal")])
def test_camps_thresholds(camps, idle, state):
    assert rows(R.mes(camps=camps, idle=idle))["camps"]["state"] == state


def test_an_unseen_rival_leaves_the_farm_alone_to_speak():
    row = rows(R.mes(camps=[0.4, None, 40, 80, 20, None, None], why={"rival": "rival_non_vu"}))["camps"]
    assert (row["state"], row["severity"], row["cause"]) == ("rate", jungle_role.ONE_SOURCE, None)
    assert JUNGLE.say("camps", row, "Vi") == "40 monstres à 14:00, contre 80 pour Vi."


def test_unseen_rival_at_the_first_clear():
    """Jamais vu : on dit tes six camps, rien de son tour. Et sans tes six camps, on se tait."""
    unseen = R.lap(200, 6, 200, 6, None)
    unseen[3:6] = [None] * 3
    m = R.mes(clear=unseen, src=["minutes", 0.0, True], why={"rival": "rival_non_vu", "clear": "rival_non_vu"})
    row = rows(m)["clear"]
    assert row["state"] == "tenu" and JUNGLE.say("clear", row, "Vi") == "Tu fais six camps avant 4:00."
    unseen[1:3] = [5, False]
    assert rows(m)["clear"]["why"] == "rival_non_vu"
    unseen[1:6] = [6, True, 200, 5, False]                        # à peine vu : son tour incomplet ne prouve rien
    assert "Vi" not in JUNGLE.say("clear", rows(m)["clear"], "Vi")


def test_gains_taken_far_behind_are_not_a_lead_given_back():
    """L'autre jungler loin devant : l'écart grandit tout seul, et « rendu » ne dit plus rien de ton avance."""
    late = sad("camps", 900, 1100, 1300)
    behind = rows(R.mes(adv=late, lead=[-2500, -6000]))["avance"]
    assert (behind["state"], behind["why"]) == ("muet", "deja_derriere")
    assert rows(R.mes(adv=late, lead=[-499, -6000]))["avance"]["state"] == "rate"
    assert rows(R.mes(adv=late, lead=[-2500, -6000], peak=[1200, 800, 0, 0]))["avance"]["facts"]["lost"] == 2
    # Avec l'or de l'instant dans le résumé, on compare directement.
    assert rows(R.mes(adv=[r + [-500] for r in sad("camps", 300, 500)]))["avance"]["why"] == "deja_derriere"
    assert rows(R.mes(adv=[r + [-499] for r in sad("camps", 300, 500)]))["avance"]["state"] == "rate"


def test_given_back_without_a_cause_is_said_as_such():
    d = R.held(adv=sad(None, 300, 600, 900), win=False)
    main = axes.build({}, R.analysis(d), d, [], "")["main"]
    assert (main["id"], main["state"], main["cause"]) == ("avance", "egal", "inconnue")
    assert main["why"] == "Tes 3 avantages repartent dans les 3 minutes, sans cause nette."
    assert main["do"]["label"] == "À essayer" and conseils.HOLDS not in main["why"]


def test_the_made_up_summaries_have_the_real_form():
    rnd = random.Random(5)
    for m in [R.mes(), R.held()["mes"]] + [R.drawn(rnd, i)["mes"] for i in range(60)]:
        assert m is None or style._clean_measures(json.loads(json.dumps(m)), JUNGLE) == m


def test_farm_alone_is_never_a_big_gap():
    row = rows(R.mes(camps=[None] * 7), axes={"farm": [50, 200]})["camps"]
    assert (row["state"], row["severity"]) == ("rate", jungle_role.ONE_SOURCE)


@pytest.mark.parametrize("results,state", [
    (["sans", "sans"], "muet"), (["sans", "sans", "elimination"], "egal"), (["sans", "sans", "mort"], "rate"),
    (["sans"] * 3 + ["elimination"] * 2, "rate"), (["sans"] * 4 + ["elimination"] * 3, "egal"),       # 4 sur 7 : sous les 60 %
    (["elimination"] * 2 + ["sans"] * 2, "tenu"),
    (["elimination"] + ["sans"] * 2 + ["echange"], "egal")])
def test_ganks_thresholds(results, state):
    ganks = [[250 + 80 * i, ("top", "mid", "bot")[i % 3], r, 1, 10] for i, r in enumerate(results)]
    assert rows(R.mes(ganks=ganks))["ganks"]["state"] == state


@pytest.mark.parametrize("pair,state", [([5, 3], "rate"), ([4, 2], "rate"), ([3, 1], "egal"), ([4, 3], "egal"), ([3, 5], "tenu"),
                                        ([5, 7], "tenu"), ([6, 9], "egal"), (None, "muet")])
def test_deaths_thresholds(pair, state):
    assert rows(axes={"survival": pair}, exact=False)["vie"]["state"] == state


@pytest.mark.parametrize("change,state", [
    ({"adv": sad("mort", 300, 600)}, "rate"), ({"adv": sad("mort", 300, 600) + sad(None, 900, 1000, kind="garde")}, "rate"),
    ({"adv": sad("mort", 300, 600) + sad(None, 900, 1000, 1100, kind="garde")}, "egal"),
    ({"adv": sad(None, 300, 600)}, "egal"), ({"adv": sad("mort", 300)}, "muet"), ({"adv": []}, "muet"),
    ({"adv": sad(None, 300, 600, kind="creuse") + sad("mort", 900)}, "tenu"),
    ({"adv": [], "peak": [720, 1500, 0, 0], "descent": [720, 1000, 1500, 750, "camps"]}, "rate"),
    ({"adv": [], "peak": [720, 1500, 0, 0], "descent": [720, 1000, 1500, 751, "camps"]}, "muet"),
    ({"adv": [], "peak": [720, 499, 0, 0], "descent": [720, 1000, 499, 0, "camps"]}, "muet")])
def test_advantage_thresholds(change, state):
    assert rows(R.mes(**change))["avance"]["state"] == state


@pytest.mark.parametrize("n,state", [(0, "tenu"), (1, "egal"), (2, "rate")])
def test_tracking_thresholds(n, state):
    assert rows(R.mes(behind=[[640 + 60 * i, "reparti", 14] for i in range(n)]))["pister"]["state"] == state


def test_objective_thresholds():
    one = lost("mort", 4, 5, 500)
    good = [[t, "Dragon", 1, "place", 5, 5, None] for t in (900, 1300, 1700)]
    assert rows(R.mes(obj=one))["objectif"]["state"] == "muet"
    assert rows(R.mes(obj=one + good))["objectif"]["state"] == "tenu"
    assert rows(R.mes(obj=one + good[:1]))["objectif"]["state"] == "egal"
    assert rows(R.mes(obj=lost("mort", 4, 5, 500, 800) + good))["objectif"]["state"] == "rate"


def taken(*states) -> list:
    return [[400 + 200 * i, "Dragon", 1, s, 5, 5, None] for i, s in enumerate(states)]


def test_a_team_well_ahead_on_objectives_is_never_told_it_is_even():
    # Sept à un, en place cinq fois sur huit : c'est réussi, pas « à égalité ».
    d = R.digest(R.mes(obj=lost("place", 5, 5, 300) + taken("place", "retard", "place", "retard", "retard", "place", "place")))
    row = axes.states(d["mes"], d)["objectif"]
    assert row["state"] == "tenu" and row["facts"]["ahead"]
    assert JUNGLE.say("objectif", row, "Zed") == "7 objectifs pour ton équipe, 1 pour l'autre. Tu es en place à temps pour 5 sur 8."
    # Une larve chacun : ni pris ni perdu, mais dit.
    split = R.digest(R.mes(obj=[[300, "Horde", 2, "place", 5, 5, None]] + taken("place", "retard", "place", "retard", "retard", "place", "place")))
    row = axes.states(split["mes"], split)["objectif"]
    assert (row["state"], row["facts"]["taken"], row["facts"]["lost"]) == ("tenu", 7, 0)
    assert JUNGLE.say("objectif", row, "Zed").startswith("7 objectifs pour ton équipe, aucun pour l'autre, des larves partagées.")
    # Trois à zéro, toujours en retard : le titre dit les deux, et rien ne parle d'égalité.
    late = R.held(obj=taken("retard", "retard", "retard"))
    block = axes.build({}, R.analysis(late), late, [], "")
    assert block["main"]["id"] == "objectif" and block["main"]["title"] == JUNGLE.AHEAD_OBJECTIVES
    assert conseils.HOLDS not in block["main"]["why"] and "jamais en place" in block["main"]["why"]
    # Deux d'écart au moins : à trois contre deux, l'égalité reste.
    close = R.digest(R.mes(obj=lost("place", 5, 5, 300, 350) + taken("retard", "retard", "place")))
    assert not axes.states(close["mes"], close)["objectif"]["facts"]["ahead"]


# --- le choix

def fake(**state) -> dict:
    out = {s: {"state": "egal", "severity": 0.0, "times": [], "cause": None} for s in STEPS}
    for s, v in state.items():
        out[s] = {"state": "rate", "severity": v[0], "times": list(range(v[1])), "cause": None} if isinstance(v, tuple) else \
            {"state": v, "severity": 0.0, "times": [], "cause": None}
    return out


@pytest.mark.parametrize("state,job,main,second", [
    ({"camps": (1.0, 1), "objectif": (1.99, 5)}, None, "camps", "objectif"),
    ({"camps": (1.0, 1), "objectif": (2.0, 5)}, None, "objectif", "camps"),
    ({"camps": (1.0, 1), "objectif": (2.0, 1)}, None, "camps", "objectif"),          # un seul moment daté
    ({"camps": (1.5, 1), "objectif": (2.24, 5)}, None, "camps", "objectif"),
    ({"camps": (1.5, 1), "objectif": (2.25, 5)}, None, "objectif", "camps"),
    ({"clear": (1.0, 1), "objectif": (3.0, 9)}, None, "clear", "objectif"),          # le premier tour passe toujours avant
    ({"camps": (1.0, 1), "vie": (2.0, 2), "pister": (3.0, 3)}, None, "vie", "camps"),  # la plus basse des deux
    ({"camps": (1.0, 1), "vie": (1.0, 2)}, "vie", "vie", "camps"),                   # ton travail en cours
    ({"camps": (1.0, 1), "objectif": (2.0, 5), "vie": (1.0, 2)}, "vie", "objectif", "camps"),
    ({"clear": (1.0, 1)}, "vie", "clear", None)])
def test_choice(state, job, main, second):
    pick = axes.choose(fake(**state), {"id": job, "acquired": []})
    assert (pick["main"], pick["second"]) == (main, second)


def test_choice_when_nothing_is_to_work_on():
    assert axes.choose(fake(clear="tenu"), None)["main"] == "camps"
    held = fake(**dict.fromkeys(STEPS, "tenu"))
    assert axes.choose(held, None)["main"] == "clear"
    assert axes.choose(held, {"id": None, "acquired": ["clear", "camps"]})["main"] == "ganks"
    top = axes.choose(held, {"id": None, "acquired": list(STEPS)})
    assert top["main"] == "avance" and top["more"]
    assert axes.choose(fake(**dict.fromkeys(STEPS, "muet")), None)["main"] is None
    # Un seul passage de l'autre jungler ne devient pas le travail d'une partie où tout le reste est tenu.
    most = fake(**dict(dict.fromkeys(STEPS, "tenu"), pister="egal"))
    assert axes.choose(most, {"id": "avance", "acquired": []}) == {"main": "avance", "second": None, "rule": 6, "more": True}
    assert axes.choose(fake(**dict(dict.fromkeys(STEPS, "muet"), pister="egal")), None)["main"] == "pister"


def test_step_one_comes_before_a_huge_later_gap():
    d = R.digest(R.mes(clear=R.lap(215, 6, 200, 6, 15, 20), obj=lost("mort", 3, 5, 500, 800, 1100, 1400, 1700, 1750)))
    block = axes.build({}, R.analysis(d), d, [], "")
    assert (block["main"]["id"], block["second"]["id"]) == ("clear", "objectif")
    assert block["second"]["severity"] == commun.SEVERITY_MAX


# --- la page d'une partie

def test_dominated_win_still_gets_an_axis():
    d = R.held()
    block = axes.build({}, R.analysis(d), d, [], "")
    assert block["verdict"]["case"] == "gagne_devant"
    assert block["main"]["title"] in JUNGLE.HELD_TITLES.values() and block["main"]["do"]["label"] == conseils.MORE and block["main"]["more"]
    assert block["main"]["do"]["level"] == "pro" and block["main"]["do"]["text"]
    assert not block["bad"] and block["second"] is None and len(block["good"]) == 5


def test_everything_even_is_not_a_compliment():
    d = R.digest()
    block = axes.build({}, R.analysis(d), d, [], "")
    assert block["main"]["state"] == "egal" and block["main"]["why"].endswith(conseils.HOLDS)
    assert block["main"]["do"]["level"] == "consolider"            # un niveau au-dessus
    assert block["verdict"]["state"] == "egal"


def test_nothing_measured_says_why():
    for d, words in ((R.digest() | {"mes": None}, "ancienne version"), (R.digest() | {"jungle": False}, "que pour la jungle")):
        block = axes.build({}, R.analysis(d), d, [], "gold")
        assert block["main"] is None and block["second"] is None and block["level"] is None
        assert words in block["reason"]
        assert block["verdict"]["title"]
    assert axes.build({}, {}, None, [], "") is None


def test_rival_not_followed_mutes_only_that_step():
    d = R.digest(R.mes(src=["minutes", 0.3, True]), rival_name="Evelynn")
    block = axes.build({}, R.analysis(d), d, [], "")
    said = {s["id"]: s["text"] for s in block["silent"]}
    assert "pister" in said and "Evelynn n'est pas assez visible" in said["pister"]
    assert block["main"] is not None


def test_without_gold_nothing_is_said_about_the_lead():
    d = R.digest(R.mes(src=["none", 0.8, True], adv=[], lead=[None, None], why={"or": "sans_evenements"}),
                 axes={"gold": None, "early": None, "farm": None, "kp": None})
    block = axes.build({}, R.analysis(d), d, [], "")
    assert block["verdict"]["case"] == "inconnu" and block["verdict"]["figures"] == []
    assert "avance" in [s["id"] for s in block["silent"]]


@pytest.mark.parametrize("rank,level,source", [
    ("", "debuter", "defaut"), (None, "debuter", "defaut"), ("chaussette", "debuter", "defaut"), ("silver", "debuter", "rang"),
    ("gold", "consolider", "rang"), ("diamond", "pro", "rang")])
def test_level_from_the_rank(rank, level, source):
    d = R.digest(R.mes(**SLOW))
    block = axes.build({}, R.analysis(d), d, [], rank)
    assert block["level"] == {"id": level, "from": source}
    assert block["main"]["do"]["text"] == JUNGLE.advice("clear", "trou", level)


@pytest.mark.parametrize("slow,level", [(0, "pro"), (1, "pro"), (2, "consolider"), (3, "debuter")])
def test_level_from_the_games_beats_the_rank(slow, level):
    bad = R.mes(**SLOW)
    walk = axes._walk([R.digest(bad if i < slow else None, i) for i in range(5)])
    assert walk.level("clear", "silver") == {"id": level, "from": "mesure"}


def test_team_behind_you_ahead_gives_you_the_pace():
    d = R.digest(R.mes(peak=[720, 1500, -2500, 1]))
    carry = axes.build({}, R.analysis(d), d, [], "")["carry"]
    assert carry["text"] == "À 12:00, tu es devant et ton équipe est derrière : c'est toi qui donnes le rythme."
    d = R.digest(R.mes(peak=[720, 1500, 2500, 0]))
    assert axes.build({}, R.analysis(d), d, [], "")["carry"] is None


def test_a_death_counts_once():
    """Les morts qui font manquer un objectif ou rendent un avantage ne servent pas une deuxième fois dans « Rester en vie »."""
    d = R.digest(R.mes(obj=[[520, "Dragon", 0, "mort", 4, 5, 500], [920, "Dragon", 0, "mort", 4, 5, 900]],
                       adv=sad("mort", 650, 1050, 1250)), deaths=deaths(2, 6), axes={"survival": [6, 3]})
    found = axes.states(d["mes"], d)
    assert found["objectif"]["state"] == found["avance"]["state"] == "rate"
    assert found["vie"]["state"] == "egal" and found["vie"]["facts"]["elsewhere"]
    block = axes.build({}, R.analysis(d), d, [], "")               # l'écart de morts reste dit, du côté de ce qui coince
    assert "vie" in [p["id"] for p in block["bad"]] and "vie" not in [p["id"] for p in block["even"]]
    alone = R.digest(deaths=deaths(2, 6), axes={"survival": [6, 3]})
    assert axes.states(alone["mes"], alone)["vie"]["state"] == "rate"


# --- le verdict

FLAT, LED = [0, 200, -300, 400, 1200], [0, -200, -900, -2500, -4000]


@pytest.mark.parametrize("case,win,early,end,extra,sector,team", [
    ("ailleurs", False, 100, [350, 350], {}, "bot", FLAT), ("ailleurs", False, 900, [400, 350], {}, "top", FLAT),
    ("sans_lieu", False, 100, [350, 350], {}, "jungle", FLAT),
    ("avance_rendue", False, 700, [300, 350], {"peak": [720, 1500, 0, 0]}, "bot", FLAT),
    ("equipe_seule", False, 900, [400, 350], {}, None, LED),
    ("derriere", False, -900, [300, 350], {}, "bot", LED), ("derriere", False, 0, [300, 350], {}, "bot", LED),
    ("serree", False, 0, [350, 350], {}, None, [0, 200, -300, 400, 500]),
    ("gagne_devant", True, 900, [400, 350], {}, "bot", None), ("gagne_egal", True, 0, [350, 350], {}, "bot", None),
    ("gagne_derriere", True, -900, [300, 350], {}, "bot", None), ("inconnu", None, 900, [400, 350], {}, "bot", None)])
def test_verdict(case, win, early, end, extra, sector, team):
    d = R.digest(R.mes(lead=[early, end[0] - end[1]], **extra), win=win, axes={"gold": end, "early": [early, 0]})
    v = axes.verdict({}, R.analysis(d, sector, team_gold=team), d, "clear")
    assert v["case"] == case
    if case == "avance_rendue":
        assert v["title"] == "Tu étais devant à 12:00. Après, l'avance s'en va." and "au bot" in v["sub"]
    if case == "ailleurs":
        assert v["sub"] == "Ça n'explique pas tout, mais voilà ce qui dépend de toi :"
    if (early >= 500) != (end[0] > end[1]) and win is not None and case in ("derriere", "gagne_devant"):
        assert "À 14:00" in v["sub"]                               # les deux heures ne disent pas la même chose


def phases(*rows) -> dict:
    return {"phases": [{"t0": a, "t1": b, "state": s, "move": None} for a, b, s in rows]}


@pytest.mark.parametrize("rows,case,title", [
    # Devant deux minutes à la fin d'une partie jouée derrière : ce n'est pas une avance rendue.
    ([(0, 900, "egal"), (900, 1500, "derriere"), (1500, 1620, "devant"), (1620, 1800, "egal")], "derriere", None),
    # Le plus long passage devant, pas le dernier.
    ([(0, 420, "egal"), (420, 1020, "devant"), (1020, 1260, "egal"), (1260, 1500, "devant"), (1500, 1800, "derriere")],
     "avance_rendue", "Tu étais devant jusqu'à 17:00. Après, l'avance s'en va."),
    ([(0, 420, "egal"), (420, 1750, "devant"), (1750, 1800, "derriere")], "derriere", None)])
def test_the_lead_must_have_lasted(rows, case, title):
    d = R.digest(R.mes(lead=[-900, -2000], peak=[720, 1500, 0, 0]), win=False, axes={"gold": [300, 350], "early": [0, 900]})
    v = axes.verdict({}, R.analysis(d, "bot", advantage=phases(*rows)), d, "clear")
    assert v["case"] == case and (title is None or v["title"] == title)


def test_the_other_jungler_leads_from_a_known_hour():
    d = R.digest(R.mes(lead=[-600, -2400]), win=False, axes={"gold": [300, 350], "early": [0, 600]})
    v = axes.verdict({}, R.analysis(d, advantage=phases((0, 1260, "egal"), (1260, 1800, "derriere"))), d, "vie")
    assert v["title"] == "L'autre jungler a pris l'avantage vers 21:00."


def test_two_objectives_two_reasons_no_single_blame():
    obj = [[590, "Horde", 0, "retard", 4, 5, None], [900, "Dragon", 0, "place", 5, 5, None], [1025, "Herald", 0, "mort", 4, 5, 1000]]
    d = R.held(obj=obj, win=False)
    main = axes.build({}, R.analysis(d), d, [], "")["main"]
    assert (main["id"], main["cause"], main["title"]) == ("objectif", None, "Sois là pour l'objectif")
    assert "chaque fois pour une autre raison" in main["why"] and main["do"]["label"] == "À essayer"
    assert [m["t"] for m in main["moments"]] == [590, 1025]


def test_a_win_shared_between_the_junglers():
    d = R.digest(R.mes(lead=[900, -500]), win=True, axes={"gold": [300, 350], "early": [900, 0]})
    v = axes.verdict({}, R.analysis(d), d, "avance")
    assert v["case"] == "gagne_partage" and v["title"].startswith("Victoire. Tu étais devant")
    assert v["sub"] == "À 14:00, tu es devant ; à la fin, derrière."


def test_gold_unknown_at_a_death_blames_nothing():
    """Passage par la base entre le relevé et la mort : l'oubli d'or du résumé ne compte plus pour cette mort."""
    dead = [[t, None, False, False, False] for t in (500, 1100, 1300)]
    more = {"deaths": dead, "unspent": [500, 1100], "axes": {"survival": [6, 3]}, "win": False}
    said = lambda pocket: axes.build({}, None, R.digest(R.mes(deaths=pocket), **more), [], "")["main"]       # noqa: E731
    assert said([[500, 1200], [1100, 1300], [1300, 0]])["cause"] == "or"
    assert said([[500, 1200], [1100, None], [1300, 0]])["cause"] is None


def test_the_trend_counts_every_advantage():
    adv = [[300, "kill", "creuse", None, 500, 0, 0], [600, "kill", "inconnu", None, None, 0, 0], [900, "kill", "rendu", None, -400, 0, 0]]
    assert "3 avantages pris, 1 creusé, 0 gardé, 1 rendu (et 1 dont on ne voit pas la suite)" in axes.trend(games({"adv": adv}))["text"]
    assert axes.trend(games({"adv": adv}))["short"] == "3 avantages sur 1 partie : 1 creusé, 0 gardé, 1 rendu."


def test_verdict_needs_a_sure_place():
    d = R.digest()
    assert axes.verdict({}, R.analysis(d, "bot", "low", FLAT), d)["case"] == "sans_lieu"


# --- de partie en partie



def games(*changes, **more) -> list[dict]:
    return [R.digest(None if c == "vieille" else R.mes(**c), i, **more) | ({"mes": None} if c == "vieille" else {})
            for i, c in enumerate(changes)]


def test_job_needs_three_games_two_times_and_a_share():
    assert axes.follow(games(SLOW, SLOW))["id"] is None
    assert axes.follow(games(SLOW, {}, SLOW))["id"] == "clear"
    assert axes.follow(games(SLOW, {}, {}, {}, {}, SLOW))["id"] is None                 # 2 sur 6 : sous les 40 %
    assert axes.follow(games(SLOW, {}, {}, {}, SLOW))["id"] == "clear"
    assert axes.follow([])["id"] is None


def test_a_later_step_leads_only_if_missed_much_more():
    late = {"obj": lost("mort", 4, 5, 500, 900)}
    both = dict(SLOW, **late)
    assert axes.follow(games(both, both, both, {}))["id"] == "clear"                    # autant l'une que l'autre
    assert axes.follow(games(both, late, both, late, late))["id"] == "objectif"         # 2 sur 5 contre 5 sur 5


def test_job_is_acquired_after_three_in_a_row():
    f = axes.follow(games(SLOW, SLOW, SLOW, FAST, FAST))
    assert (f["id"], f["kept"], f["of"]) == ("clear", 2, 2)
    f = axes.follow(games(SLOW, SLOW, SLOW, FAST, FAST, FAST))
    assert f["id"] is None and f["acquired"] == ["clear"] and f["last"]["end"] == "acquis"
    step = axes.overview(games(SLOW, SLOW, SLOW, FAST, FAST, FAST))["ladder"][0]
    assert (step["state"], step["text"]) == ("acquis", "tenu 3 fois de suite")
    # À égalité, ce n'est pas tenu : la suite repart de zéro.
    assert axes.follow(games(SLOW, SLOW, SLOW, FAST, FAST, {}, FAST))["acquired"] == []
    # Pas mesurable : la suite attend.
    assert axes.follow(games(SLOW, SLOW, SLOW, FAST, FAST, "vieille", FAST))["acquired"] == ["clear"]


def test_job_changes_advice_after_six_tries():
    past = games(*[SLOW] * 9)
    f = axes.follow(past)
    assert (f["id"], f["angle"], f["of"]) == ("clear", 1, 0)
    assert "on change de conseil" in axes.overview(past)["follow"]["text"]
    today = R.digest(R.mes(**SLOW), 9)
    before = axes.build({}, R.analysis(today), today, past[:6], "")["main"]
    after = axes.build({}, R.analysis(today), today, past, "")["main"]
    assert before["cause"] == after["cause"] == "trou"
    twice = dict(SLOW, camps=BEHIND_FARM, idle=[[400, 40, 2], [500, 35, 1]], backs=[[400, 900, 2], [600, 700, 3]],
                 clear=FAST["clear"])
    past = games(*[twice] * 9)
    today = R.digest(R.mes(**twice), 9)
    first, later = (axes.build({}, R.analysis(today), today, p, "")["main"] for p in (past[:4], past))
    assert (first["cause"], later["cause"]) == ("creux", "retour") and first["do"]["text"] != later["do"]["text"]


def test_job_moves_on_when_blind():
    f = axes.follow(games(SLOW, SLOW, SLOW, "vieille", "vieille", "vieille"))
    assert f["id"] is None and f["last"]["end"] == "aveugle"


def test_other_roles_are_skipped():
    past = games(SLOW, SLOW, SLOW)
    support = R.digest(None, 1) | {"jungle": False}
    assert axes.follow([past[0], support, past[1], support, past[2]]) == axes.follow(past)
    assert axes.mains([past[0], support, None]) == [{"id": "clear", "name": "Ton premier tour"}, None, None]


def test_the_list_and_the_page_show_the_same_axis():
    """Un seul moteur : l'axe de la liste, celui de la page et le travail en cours sont les mêmes."""
    rnd = random.Random(4)
    past = [R.drawn(rnd, i) for i in range(40)]
    listed = axes.mains(past)
    for i, d in enumerate(past):
        block = axes.build({}, R.analysis(d), d, past[:i], "")
        assert (block["main"] or {}).get("id") == (listed[i] or {}).get("id")
    last = axes.build({}, R.analysis(past[-1]), past[-1], past[:-1], "")
    seen = axes.overview(past)
    assert (last["follow"] or {}).get("id") == (seen["follow"] or {}).get("id")
    assert last["trend"] == seen["trend"] and last["streak"] == seen["streak"]
    assert [r["state"] for r in last["ladder"]] == [r["state"] for r in seen["ladder"]]


def test_ladder_words():
    rows_ = {r["id"]: r for r in axes.ladder(games(SLOW, SLOW, SLOW, FAST), current=True)}
    assert rows_["clear"] | {} == {"id": "clear", "n": 1, "name": "Ton premier tour", "state": "en_cours",
                                   "text": "tenu 1 fois sur 4", "game": "tenu"}
    assert rows_["camps"]["state"] == "presque"
    assert {r["state"] for r in axes.ladder([])} == {"non_mesure"}


def test_trend_counts_and_compares():
    dug = {"adv": sad(None, 300, 500, 700, 900, 1100, kind="creuse")}
    lost_ = {"adv": sad("mort", 300, 500, 700, 900, 1100)}
    t = axes.trend(games(*[dug] * 4))
    assert (t["taken"], t["creuse"], t["games"], t["way"]) == (20, 20, 4, None)
    assert t["text"].endswith("Pas assez de parties pour dire si ça bouge.")
    assert axes.trend(games(*[lost_] * 10 + [dug] * 10))["way"] == "monte"
    assert axes.trend(games(*[dug] * 10 + [lost_] * 10))["way"] == "baisse"
    assert axes.trend(games(*[lost_] * 4 + [dug] * 10))["way"] is None                  # moins de cinq parties avant
    assert axes.trend([]) is None


def test_three_defeats_at_equality():
    lost_ = games(SLOW, SLOW, SLOW, win=False)
    text = axes.streak(lost_)["text"]
    assert text == ("Trois défaites de suite, et dans trois tu tiens tête à l'autre jungler. Ce n'est pas ton niveau qui baisse. "
                    "Ce qui revient : « Ton premier tour ».")
    assert axes.streak(lost_[:2]) is None
    assert axes.streak(lost_ + games(SLOW, win=True)) is None
    behind = games(*[dict(SLOW, lead=[-900, -900])] * 3, win=False)
    assert "ton niveau" not in axes.streak(behind)["text"]


# --- ce qui casse

def test_broken_summaries_never_raise():
    rnd = random.Random(2)
    for i in range(300):
        d = R.drawn(rnd, i)
        m = d["mes"] or R.mes()
        for key in rnd.sample(sorted(m), 3):
            m[key] = rnd.choice([None, [], {}, "x", [None], [[None, None]], 3, [[1]]])
        assert len(axes.states(m, d)) == 7                        # tel quel, puis relu comme le site le relit
        d["mes"] = style._clean_measures(m, JUNGLE)
        block = axes.build({}, rnd.choice([None, {}, R.analysis(d), {"scenes": 3, "advantage": [], "me": 1}]), d, [d], "")
        json.dumps(block, ensure_ascii=False)
        assert axes.follow([d])


def test_constants_match_the_ones_still_in_brief():
    """Le temps du passage : ce que `brief.py` tient encore à lui vaut la même chose."""
    for name in ("FARM_GAP", "DEATHS_GAP", "DEATHS_FEW", "DEATHS_MANY", "GOLD_GAP", "GOAL_STREAK", "GOAL_TRIES", "GOAL_BLIND"):
        here = next(getattr(m, name) for m in (axes, commun, jungle_role) if hasattr(m, name))
        assert getattr(brief, name, here) == here


# --- depuis les mesures : des parties écrites à la main, dont on connaît la réponse

TOP, FAR = (1600.0, 12300.0), (5200.0, 6600.0)
EVEN = clear_route(90, "red")
HOLE = clear_route(90)[:3] + [(a + 30, b + 30, p) for a, b, p in clear_route(90)[3:]]      # trente secondes perdues au milieu
AWAY = [(500, 940, (2600, 11800))]


def measured(scene: Scene) -> tuple[dict, dict]:
    """Le résumé tel que le site le garde, à partir des trajets : aucune mesure n'est écrite à la main."""
    run = scene.run()
    m = style._clean_measures(JUNGLE.measures(run, ME, "blue"), JUNGLE)
    d = R.digest(m, length=scene.length, axes={"farm": None})
    return axes.states(m, d), axes.build({}, dict(R.analysis(d), **{k: run[k] for k in ("measures", "advantage")}), d, [], "")


@pytest.mark.parametrize("step,cause,scene", [
    ("clear", "lent", Scene(me=clear_route(90, stay=17), rival=clear_route(90, "red", stay=13))),
    ("clear", "trou", Scene(me=HOLE, rival=EVEN)),
    ("objectif", "loin", Scene(me=clear_route(90) + AWAY, rival=EVEN,
                               objectives=[(560, "Dragon", "red", RIVAL), (900, "Dragon", "red", RIVAL)])),
    ("pister", "reparti", Scene(me=clear_route(90) + [(290, 320, TOP), (321, 400, FAR), (420, 450, TOP), (451, 900, FAR)],
                                rival=EVEN + [(326, 342, TOP), (456, 472, TOP)],
                                kills=[(332, "Garen", RIVAL, (), TOP), (462, "Garen", RIVAL, (), TOP)])),
    ("avance", "camps", Scene(20, me=clear_route(90) + clear_route(480) + [(700, 1200, (5600, 8700))],
                              rival=EVEN + clear_route(800, "red") + clear_route(1000, "red"),
                              lead=lambda i: min(1500, 150 * i) if i <= 12 else max(0, 1500 - 300 * (i - 12)),
                              jungle_cs=lambda i: (min(6 * i, 72), 6 * i if i < 12 else 72 + 12 * (i - 12)))),
], ids=lambda v: v if isinstance(v, str) else "")
def test_from_the_paths_to_the_advice(step, cause, scene):
    found, block = measured(scene)
    assert (found[step]["state"], found[step]["cause"]) == ("rate", cause), found[step]
    picked = [x for x in (block["main"], block["second"]) if x and x["id"] == step]
    if picked:
        assert picked[0]["do"]["text"] == JUNGLE.advice(step, cause, "debuter") and picked[0]["moments"]


def test_a_rival_never_seen_from_the_paths():
    found, block = measured(Scene(me=clear_route(90), rival=EVEN, hidden=[(RIVAL, 0, 960)]))
    assert found["pister"]["why"] == "rival_non_vu" and found["clear"]["state"] == "tenu"
    assert found["clear"]["facts"]["gap"] is None and block["main"]
