"""L'autre jungler meurt : ce que tu en fais, sur des parties écrites à la main."""
from __future__ import annotations

import pytest

from analyse import axes, geo, invasion
from analyse.roles import JUNGLE
from scenarios import DRAGON, ME, RIVAL, Scene, camp, clear

DIED = (7000.0, 7000.0)
T = 420.0                                          # ses camps sont tous revenus depuis son premier tour
HIS = clear(90, "red") + [(300, 960, DIED)]
NEAR = (7300.0, 8300.0)                            # la rivière, à deux pas de ses raptors


def kill(t=T, victim=RIVAL, killer="Ahri", with_=(), at=DIED):
    return (t, victim, killer, with_, at)


def one(me, **more):
    more.setdefault("kills", [kill()])
    rows = Scene(me=clear(90) + me, rival=more.pop("rival", HIS), **more).invasions()
    return rows["list"][0], rows


def test_his_camp_taken_while_he_is_dead():
    r, all_ = one([(300, 421, NEAR), (425, 440, camp("raptors", "red")), (444, 960, NEAR)])
    assert r["case"] == "pris" and r["taken"] == ["red_raptors"] and all_["taken"] == 1 and all_["left"] == 0
    assert r["t"] == T and T + 10 <= r["back"] <= T + 30 and r["alive"] == {"us": 5, "them": 4}


def test_a_chance_left():
    r, all_ = one([(300, 960, NEAR)])
    assert r["case"] == "laisse" and r["near"][0] == "red_raptors" and not r["taken"] and all_["left"] == 1


@pytest.mark.parametrize("me,more,case", [
    ([(300, 960, (1500.0, 2500.0))], {}, "loin"),
    ([(300, 960, NEAR)], {"kills": [kill(), kill(424, ME, "Zed", at=NEAR)]}, "mort"),
    ([(300, 960, NEAR)], {"kills": [kill(415, "Garen", "Darius"), kill(416, "Ahri", "Zed"), kill()]}, "inferieur"),
    ([(300, 960, NEAR)], {"kills": [kill(), kill(440, "Zed", ME, at=NEAR)]}, "autre"),
    ([(300, 425, NEAR), (434, 960, geo.FOUNTAIN["blue"])], {}, "base"),
    ([(300, 400, NEAR), (415, 430, camp("raptors")), (440, 960, camp("raptors"))], {"kills": [kill(416)]}, "tes_camps"),
    ([(300, 960, NEAR)], {"hidden": [(ME, 380, 500)]}, "inconnu"),
])
def test_what_explains_it_is_never_a_chance_left(me, more, case):
    r, _all = one(me, **more)
    assert r["case"] == case


def test_an_objective_taken_instead():
    r, _ = one([(300, 400, NEAR), (415, 960, DRAGON)], objectives=[(450, "Dragon", "blue", ME)])
    assert r["case"] == "autre" and "dragon" in r["did"].lower()


def test_guarded_camps_are_left_alone():
    scene = Scene(me=clear(90) + [(300, 960, NEAR)], rival=HIS, kills=[kill()])
    for champ in ("Darius", "Zed", "Caitlyn"):
        for axis, v in zip("xy", camp("raptors", "red", 600, 300)):
            scene.tracks[champ][axis] = [v] * len(scene.tracks[champ][axis])
    row = scene.invasions()["list"][0]
    assert "red_raptors" not in row["near"] and row["case"] in ("risque", "laisse")


def test_an_unseen_rival_gives_no_reproach():
    r, all_ = one([(300, 960, NEAR)], hidden=[(RIVAL, 0, 400)])
    assert all_["why"] == "rival_non_vu" and r["case"] == "inconnu" and all_["left"] == 0


def test_without_events_nothing_is_said():
    assert Scene(me=clear(90), rival=HIS, events=False).invasions()["why"] == "sans_evenements"


def test_late_deaths_are_for_objectives():
    rows = Scene(minutes=30, me=clear(90) + [(300, 1700, NEAR)], rival=HIS + [(960, 1700, DIED)], kills=[kill(1600)]).invasions()
    assert invasion.LATE < 1600 and rows["list"] == []


# ------------------------------------------------------------------ le conseil
def _mes(inv, **more):
    import resumes as R
    return R.mes(inv=inv, **more)


def _state(m):
    import resumes as R
    d = R.digest(m)
    return axes.states(m, d), d


LEFT, TAKEN = [420, "laisse", 2, 0], [700, "pris", 2, 1]


def test_two_chances_left_become_the_way_ahead():
    rows, d = _state(_mes([LEFT, [800, "laisse", 1, 0], TAKEN]))
    assert rows["avance"]["state"] == "egal" and rows["avance"]["cause"] == "chez_lui"
    block = axes.build({}, {}, d, [], "silver")
    main = block["main"]
    assert main["id"] == "avance" and main["cause"] == "chez_lui" and "2 fois sur 3" in main["why"]
    assert main["do"]["text"] in JUNGLE.CONSEILS["avance"]["chez_lui"] and [m["t"] for m in main["moments"]][:2] == [420, 800]


@pytest.mark.parametrize("inv", [[], [LEFT], [LEFT, LEFT, TAKEN, TAKEN]])
def test_one_chance_or_as_many_taken_changes_nothing(inv):
    rows, _ = _state(_mes(inv))
    assert rows["avance"]["cause"] != "chez_lui"


def test_a_real_problem_stays_first():
    lost = [[300 + 200 * i, "kill", "rendu", "mort", -600, 0, 400] for i in range(3)]
    rows, _ = _state(_mes([LEFT, LEFT], adv=lost))
    assert rows["avance"]["state"] == "rate" and rows["avance"]["cause"] == "mort"
