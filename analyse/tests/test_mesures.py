"""Les mesures de la jungle, sur des parties écrites à la main dont on connaît la réponse."""
from __future__ import annotations

import random
from types import SimpleNamespace

import pytest

import partie
from analyse import geo, mesures, story, style
from scenarios import BARON, DRAGON, ME, RIVAL, ROUTE, Scene, camp, clear

FAR = (5200.0, 6600.0)                             # ta jungle, loin des deux fosses
THEIRS = clear(90, "red")
TOP = (1600.0, 12300.0)


def test_the_first_clear_is_timed_against_the_other_jungler():
    m = Scene(me=clear(90, stay=12), rival=clear(90, "red", stay=16)).measures()["clear"]
    assert m["me"]["count"] == m["rival"]["count"] == 6 and m["me"]["done4"] and m["why"] is None
    assert abs(m["me"]["t1"] - 202) <= 5 and abs(m["rival"]["t1"] - 226) <= 5
    assert abs(m["gap"] + 24) <= 5 and m["at"] == 6


def test_a_skipped_camp_is_compared_at_the_same_camp():
    short = clear(90, route=[c for c in ROUTE if c != "raptors"])
    m = Scene(me=short, rival=clear(90, "red")).measures()["clear"]
    assert (m["me"]["count"], m["rival"]["count"], m["at"]) == (5, 6, 5)
    assert abs(m["gap"]) <= 8                      # le cinquième contre le cinquième : personne n'est devant


def test_camps_taken_on_the_other_side_count():
    """Une vraie partie : trois camps chez toi, trois chez l'autre jungler, qui a commencé par les tiens."""
    mine = clear(90, stay=12, route=("blue", "gromp", "wolves")) + clear(162, "red", stay=12, route=("raptors", "red", "krugs"))
    his = clear(90, stay=14, route=("krugs",)) + clear(137, "red", stay=14, route=("gromp", "blue", "wolves"))
    m = Scene(me=mine, rival=his).measures()["clear"]
    assert m["me"]["count"] == 6 and m["me"]["done4"] and "red_krugs" in m["me"]["camps"]
    assert m["rival"]["count"] == 4 and m["rival"]["camps"][0] == "blue_krugs"
    assert m["gap"] is None and m["why"] == "camps_differents"


def test_a_camp_visited_twice_counts_once_in_the_first_clear():
    """On compare le même nombre de camps différents : repasser sur un camp ne décale ni l'écart, ni les heures."""
    def tour(names):
        visits = [{"camp": n, "clear": True, "kind": "camp", "t_in": 90 + 22 * i, "t_out": 104 + 22 * i} for i, n in enumerate(names)]
        return mesures.clear_run(SimpleNamespace(deaths={}, facts={}, length=960), {"champion": ME, "visits": visits})
    straight, twice = tour("abcdef"), tour("abacdef")
    assert straight["ends"][-1] == straight["t1"] == 214 and straight["count"] == twice["count"] == 6
    assert twice["ends"] == [104, 126, 170, 192, 214, 236] and twice["t1"] == 236


def test_a_clear_cut_by_a_gank_says_so():
    route = clear(90, route=("gromp", "blue", "wolves", "raptors"))
    m = Scene(me=route + [(200, 225, (6900, 7100))], rival=THEIRS).measures()["clear"]
    assert m["me"]["count"] == 4 and m["me"]["stopped_by"] == "lane" and not m["me"]["done4"]
    assert m["gap"] is None and m["why"] == "camps_differents"


def test_an_unseen_rival_gives_no_verdict():
    m = Scene(me=clear(90), rival=THEIRS, hidden=[(RIVAL, 0, 960)]).measures()
    assert m["clear"]["why"] == "rival_non_vu" and m["clear"]["gap"] is None and m["seen"]["rival"] == 0
    assert m["camps"]["standing"]["rival"] is None and m["camps"]["standing"]["me"] is not None


def test_camps_wait_while_you_do_something_else():
    """Deux tours complets contre un seul : tes camps attendent moins, et les périodes sont les bonnes."""
    twice = clear(90) + clear(90 + 6 * 22 + 90) + clear(90 + 2 * (6 * 22 + 90))
    m = Scene(me=twice, rival=THEIRS).measures()
    assert m["camps"]["standing"]["me"] < m["camps"]["standing"]["rival"] and m["camps"]["done"]["me"] >= 14
    alone = Scene(me=clear(90) + [(230, 960, FAR)], rival=THEIRS).measures()
    wolves = next(w for w in alone["camps"]["waits"] if w["name"] == "Loups")
    assert abs(wolves["t0"] - (90 + 2 * 22 + 14 + 135)) <= 3 and wolves["t1"] == 840


@pytest.mark.parametrize("wait,count", [(1, 0), (45, 1)])
def test_an_idle_moment_needs_time_and_nothing_around(wait, count):
    spot = (5600.0, 8700.0)
    quiet = clear(90) + [(226, 226 + wait, spot), (236 + wait, 960, camp("wolves"))]
    m = Scene(me=quiet, rival=THEIRS).measures()
    assert len([i for i in m["idle"] if i["t0"] < 330]) == count
    busy = Scene(me=quiet, rival=THEIRS[:-1] + [(222, 330, (6000, 9200))]).measures()
    assert not [i for i in busy["idle"] if i["t0"] < 330]        # un adversaire à côté : tu joues autour de lui


def test_every_gank_result():
    lane = clear(90) + [(300, 320, TOP), (400, 960, camp("wolves"))]
    dies = (315, ME, "Darius", (), TOP)
    kill, help_ = (310, "Darius", ME, (), TOP), (310, "Darius", "Garen", (ME,), TOP)
    for kills, result in (([], "sans"), ([kill], "elimination"), ([help_], "assistance"), ([dies], "mort"),
                          ([kill, dies], "echange")):
        ganks = Scene(me=lane, rival=THEIRS, kills=kills).measures()["ganks"]
        assert [(g["lane"], g["result"]) for g in ganks] == [("top", result)], result
    assert "blue_gromp" in ganks[0]["up"]          # fait vers 1:44, revenu à 3:59 : il attend à 5:00


def test_falling_next_to_a_lane_is_not_a_visit():
    spot = (3800.0, 10800.0)
    m = Scene(me=clear(90) + [(300, 330, spot)], rival=THEIRS, kills=[(320, ME, "Darius", (), spot)]).measures()
    assert m["ganks"] == [] and len(m["deaths"]) == 1
    # avec le laner à côté, en revanche, tu étais bien venu l'aider
    near = Scene(me=clear(90) + [(300, 330, (2500.0, 11800.0))], rival=THEIRS, kills=[(320, ME, "Darius", (), (2500.0, 11800.0))])
    assert [g["result"] for g in near.measures()["ganks"]] == ["mort"]


@pytest.mark.parametrize("leave,t,case,left", [(320, 332, "reparti", 12), (340, 330, "sur_place", None), (0, 332, "pas_venu", None)])
def test_the_other_jungler_comes_after_you_leave(leave, t, case, left):
    me = clear(90) + ([(290, leave, TOP), (leave + 1, 960, FAR)] if leave else [(290, 960, FAR)])
    rival = THEIRS + [(t - 6, t + 10, TOP)]
    m = Scene(me=me, rival=rival, kills=[(t, "Garen", RIVAL, (), TOP)]).measures()
    assert [(b["case"], b["victim"]) for b in m["behind"]] == [(case, "Garen")]
    if left:
        assert abs(m["behind"][0]["left"] - left) <= 2 and m["behind"][0]["gank"] == 0 and m["ganks"][0]["back"] == 0


def test_the_other_jungler_is_not_named_when_he_is_not_there():
    m = Scene(me=clear(90) + [(290, 320, TOP), (321, 960, FAR)], rival=THEIRS,
              kills=[(332, "Garen", "Darius", (), TOP)]).measures()
    assert m["behind"] == [] and m["ganks"][0]["back"] is None


def _near(pit, d):
    return pit[0] - d * 0.7071, pit[1] - d * 0.7071


@pytest.mark.parametrize("me,kills,state", [
    ([(400, 460, FAR), (480, 960, _near(DRAGON, 2200))], (), "place"),
    ([(400, 560, FAR), (590, 960, _near(DRAGON, 1500))], (), "retard"),
    ([(400, 960, FAR)], (), "loin"),
    ([(400, 960, FAR)], [(595, ME, "Zed", (), FAR)], "mort"),
    ([(400, 960, FAR)], [(500, ME, "Zed", (), FAR)], "inconnu"),
])
def test_where_you_are_when_the_dragon_falls(me, kills, state):
    hidden = [(ME, 540, 640)] if state == "inconnu" else []
    m = Scene(me=clear(90) + me, rival=THEIRS, kills=kills, objectives=[(600, "Dragon", "red", RIVAL)], hidden=hidden).measures()
    o = m["objectives"][0]
    assert (o["me"]["state"], o["ours"], o["alive"]) == (state, False, {"us": 5, "them": 5})
    if state == "mort":
        assert o["me"]["died"] == 595 and o["me"]["until"] > 600


def test_grubs_taken_together_are_one_objective():
    rows = [(500, "Horde", "red", RIVAL), (506, "Horde", "blue", ME), (512, "Horde", "red", RIVAL), (900, "Horde", "blue", ME)]
    m = Scene(me=clear(90) + [(400, 960, _near(BARON, 500))], rival=THEIRS, objectives=rows).measures()["objectives"]
    assert [(o["count"], o["ours"], o["taken"]) for o in m] == [(3, False, 1), (1, True, 1)]


def test_grubs_split_evenly_belong_to_nobody():
    """Une larve chacun, même si l'autre équipe prend la dernière : ni pris, ni perdu, et rien à travailler."""
    rows = [(500, "Horde", "blue", ME), (506, "Horde", "red", RIVAL), (900, "Dragon", "blue", ME)]
    run = Scene(me=clear(90) + [(400, 960, _near(BARON, 500))], rival=THEIRS, objectives=rows).run()
    m = run["measures"]["teams"]["blue"]["objectives"]
    assert [(o["ours"], o["shared"]) for o in m] == [(False, True), (True, False)]
    scene = next(s for s in run["scenes"]["list"] if s["id"] == "o0") if any(s["id"] == "o0" for s in run["scenes"]["list"]) else None
    assert scene is None or (scene["title"] == "Larves du Néant partagées" and scene["tone"] != "bad")


def test_a_faster_game_mode_silences_the_camps():
    run = Scene(me=clear(90), rival=THEIRS, objectives=[(700, "Baron", "red", RIVAL)]).run()
    assert run["measures"]["rhythm"] == "rapide"
    assert run["measures"]["teams"]["blue"]["camps"]["why"] == "rythme"


def test_gold_in_the_pocket_is_forgotten_after_a_return_to_base():
    fountain = geo.FOUNTAIN["blue"]
    stay = Scene(me=clear(90) + [(300, 960, FAR)], rival=THEIRS, kills=[(650, ME, "Zed", (), FAR)], pocket=lambda i: 1400)
    assert stay.measures()["deaths"][0]["gold"] == 1400
    back = Scene(me=clear(90) + [(300, 600, FAR), (601, 612, fountain), (640, 960, FAR)], rival=THEIRS,
                 kills=[(650, ME, "Zed", (), FAR)], pocket=lambda i: 1400)
    assert back.measures()["deaths"][0]["gold"] is None


def test_both_teams_are_counted_the_same_way():
    """La même partie, vue de l'équipe rouge : chaque jungler reçoit exactement ce que l'autre disait de lui."""
    run = Scene(me=clear(90, stay=12) + [(300, 330, TOP)], rival=THEIRS, kills=[(320, "Darius", ME, (), TOP)]).run()
    blue, red = run["measures"]["teams"]["blue"], run["measures"]["teams"]["red"]
    assert blue["clear"]["me"] == red["clear"]["rival"] and blue["clear"]["gap"] == -red["clear"]["gap"]
    assert blue["camps"]["standing"]["me"] == red["camps"]["standing"]["rival"] and blue["seen"]["me"] == red["seen"]["rival"]


def test_the_visits_told_by_the_conclusion_are_the_same_list():
    for seed in range(4):
        game = partie.full(partie.releve(partie.LongGame(seed=seed, minutes=20)))["analysis"]
        mine = game["measures"]["teams"]["blue"]
        early = [g["t0"] for g in mine["ganks"] if g["t0"] < mesures.EARLY_END]
        told = sorted(t for sec in game["lineup"]["teams"]["blue"].get("sectors") or [] for t in sec.get("visits") or [])
        assert not told or told == early


def test_random_games_never_break_and_stay_small():
    rnd = random.Random(4)
    for _ in range(8):
        doc = partie.full(partie.releve(partie.LongGame(seed=rnd.randrange(999), minutes=rnd.choice((11, 24, 45)))))
        a = doc["analysis"]
        assert a["warnings"] == [] and a["measures"] and a["advantage"]
        kept = style.digest(doc["meta"], a)
        assert kept["mes"]["v"] == 1 and style._clean(kept) == kept
        for m in a["measures"]["teams"].values():
            assert all(g["t1"] >= g["t0"] for g in m["ganks"]) and all(0 <= len(w["camp"]) for w in m["camps"]["waits"])
            assert m["camps"]["standing"]["me"] is None or 0 <= m["camps"]["standing"]["me"] <= 1


def test_the_kept_summary_refuses_nonsense_and_reads_the_old_one():
    doc = partie.full(partie.releve(partie.LongGame(seed=6, minutes=60)))
    kept = style.digest(doc["meta"], doc["analysis"])
    assert len(str(kept)) < style.MAX_BYTES
    old = {k: v for k, v in kept.items() if k != "mes"}
    assert style._clean(dict(old, v=1))["mes"] is None and style._clean(dict(old, v=3)) is None
    for key, value in (("clear", ["x"] * 12), ("camps", None), ("src", ["<b>", 0.5, True]), ("v", True)):
        got = style._clean(dict(kept, mes=dict(kept["mes"], **{key: value})))["mes"]
        assert got is None or "<b>" not in str(got) and "x" not in got["clear"]
    bad = dict(kept["mes"], ganks=[[1, "<b>", "sans", 0, 1], [float("nan"), "top", "sans", 0, 1], 5] * 30, adv="rien")
    got = style._clean(dict(kept, mes=bad))["mes"]
    assert got["ganks"] == [] and got["adv"] == []


def test_the_word_for_an_objective_is_the_one_used_elsewhere():
    m = Scene(me=clear(90), rival=THEIRS, objectives=[(600, "Dragon", "red", RIVAL)]).measures()
    assert m["objectives"][0]["label"] == story.objective_label({"type": "Dragon"})
