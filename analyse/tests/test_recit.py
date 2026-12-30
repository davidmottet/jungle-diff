"""La story : bon ordre, rien en double, jamais bavarde, et rien d'inventé quand il manque des données."""
from __future__ import annotations

import copy
import re

import pytest

import partie
from analyse import brief, recit, style

KINDS = ("ouverture", "tour", "avantage", "sommet", "bascule", "travail", "objectif", "moment", "equilibre", "garder")
AXES = {"verdict": {"case": "avance_rendue", "title": "Tu étais devant jusqu'à 12:00.", "figures": []},
        "main": {"id": "avance", "title": "Après un avantage, retourne à tes camps", "more": False,
                 "do": {"text": "Être devant, c'est le moment de reprendre tous tes camps."}},
        "good": [{"id": "clear", "text": "Premier tour fini à 3:11."}], "bad": [], "even": [{"id": "vie", "text": "Autant de morts."}]}
FORBIDDEN = ("tu aurais", "raté", "clear", "matchup", "vis-à-vis", "faute", "erreur", "tempo", "—", "–")


def _with_scenes(a: dict) -> dict:
    """Une scène par élément, comme `scenes` les range."""
    team, ids = a["me"]["team"], ["clear", "pic"]
    ids += ["a%d" % g["id"] for g in a["advantage"]["teams"][team]["list"]]
    ids += ["o%d" % i for i in range(len(a["measures"]["teams"][team]["objectives"]))] + ["m%d" % m["id"] for m in a["story"]["moments"]]
    return dict(a, scenes={"v": 1, "team": team, "list": [{"id": i} for i in ids]})


@pytest.fixture(scope="module")
def games() -> list[tuple[dict, dict]]:
    out = []
    for seed in range(12):
        doc = partie.full(partie.releve(partie.LongGame(seed=seed, minutes=(24, 31)[seed % 2])))
        out.append((_with_scenes(doc["analysis"]), style.digest(doc["meta"], doc["analysis"])))
    return out


def _words(slide: dict) -> int:
    return len(re.findall(r"[^ ]*\w[^ ]*", "%s %s" % (slide["title"], slide["text"] or "")))


def test_the_slides_come_in_order_and_never_twice(games):
    seen = set()
    for a, d in games:
        for win in (True, False, None):
            out = recit.build(a, dict(d, win=win), AXES)
            kinds = [re.sub(r"\d+$", "", s["id"]) for s in out["slides"]]
            assert kinds[0] == "ouverture" and kinds[-1] == "garder" and "tour" not in kinds[2:]
            clock = [s["kicker"].split(" à ")[0] for s in out["slides"] if re.match(r"\d+:\d\d", s["kicker"] or "")]
            hours = [int(c.split(":")[0]) * 60 + int(c.split(":")[1]) for c in clock]
            assert hours == sorted(hours)              # la partie se raconte dans l'ordre du temps
            if "sommet" in kinds and "bascule" in kinds:
                assert kinds.index("bascule") > kinds.index("sommet")
            assert recit.LEAST <= len(kinds) <= recit.MOST and out["why"] is None and kinds.count("avantage") <= recit.ADVANTAGES
            shown = [s["scene"] for s in out["slides"] if s["scene"]]
            assert len(shown) == len(set(shown)) and len({s["id"] for s in out["slides"]}) == len(kinds)
            seen |= set(kinds)
            for s in out["slides"]:
                assert _words(s) <= 25, s
                assert not [w for w in FORBIDDEN if w in ("%s %s" % (s["title"], s["text"])).lower()], s
                assert (s["visual"] == "carte") <= bool(s["scene"]) and s["tone"] in ("good", "bad", "even")
    assert seen >= set(KINDS) - {"equilibre", "travail"}


def test_a_loss_shows_something_good_and_a_win_something_to_work_on(games):
    for a, d in games:
        last = recit.build(a, dict(d, win=False), AXES)["slides"][-1]["lines"]
        assert [r["label"] for r in last] == ["À garder", "À travailler", "La prochaine fois"] and last[2]["tone"] == "next"
        only_even = recit.build(a, d, dict(AXES, good=[]))["slides"][-1]["lines"]
        assert only_even[0] == {"tone": "even", "label": "À égalité", "text": "Autant de morts."}
        held = dict(AXES["main"], more=True, do={"text": "Refais tes camps.", "label": "Pour aller plus haut"})
        more = recit.build(a, dict(d, win=True), dict(AXES, main=held))["slides"][-1]["lines"]
        assert [r["label"] for r in more] == ["À garder", "Pour aller plus haut"]


def test_the_point_to_work_on_is_shown_on_the_map(games):
    """Ce que la fin demande de travailler, un écran l'a montré : le sien si aucun autre ne le fait."""
    a, d = next(g for g in games if len(g[0]["measures"]["teams"][g[0]["me"]["team"]]["objectives"]) >= 2)
    a = dict(a, scenes=dict(a["scenes"], list=a["scenes"]["list"] + [{"id": "d0"}]))
    main = dict(AXES["main"], id="vie", moments=[{"t": 95, "text": "1:35, tu meurs : sans allié à côté.", "scene": "d0", "tone": "bad"}])
    slides = recit.build(a, d, dict(AXES, main=main))["slides"]
    s = next(s for s in slides if s["id"] == "travail")
    assert (s["kicker"], s["title"], s["scene"], s["visual"]) == ("1:35", "Tu meurs.", "d0", "carte")
    assert s["text"] == "Sans allié à côté. C'est le point à travailler."
    already = next(x["scene"] for x in slides if x["scene"] and x["id"] != "travail")
    told = dict(main, moments=main["moments"] + [dict(main["moments"][0], scene=already)])
    ids = [[x["id"] for x in recit.build(a, d, dict(AXES, main=m))["slides"]] for m in (told, dict(main, more=True), dict(main, moments=[]))]
    assert not [i for row in ids for i in row if i == "travail"]


def _row(i, t, verdict="rendu", dead=None, costly=False, cause="mort"):
    return {"id": i, "t0": t, "t1": t, "from": "kill", "label": "élimination en haut", "where": "top", "gold0": 0, "gold1": 0,
            "delta": -500 if verdict == "rendu" else 100, "until": t + 180, "costly": costly, "verdict": verdict,
            "cause": cause if verdict == "rendu" else None, "causes": [], "took": [{"t": t + 60, "kind": "camp", "text": "3 camps"}],
            "left": [{"t": dead, "kind": "death", "text": "tu meurs"}] if dead else [], "camps": {"done": 0, "up": 0}}


def _told(games, rows, descent=None, axes=None):
    a, d = copy.deepcopy(games[0])
    adv = a["advantage"]["teams"][a["me"]["team"]]
    adv.update(list=rows, descent=descent, peak={"t": 590, "gold": 900, "team_gold": 0, "team_state": "devant", "carry": False} if descent else None)
    a["scenes"]["list"] = []
    return {s["id"]: s for s in recit.build(a, d, axes)["slides"]}


def test_one_death_is_told_on_one_slide(games):
    fall = {"t0": 590, "t1": 780, "gold0": 900, "gold1": 10, "cause": "mort", "cs": None, "deaths": 1}
    assert "avantage0" not in _told(games, [_row(0, 600, dead=700)], fall)              # la chute le dit déjà
    assert "avantage0" in _told(games, [_row(0, 600, dead=700)])
    assert "avantage0" in _told(games, [_row(0, 800, dead=900)], fall)                  # une autre mort
    main = dict(AXES["main"], cause="mort_or", moments=[])
    assert "avantage0" in _told(games, [_row(0, 600, dead=700, cause="mort_or")], dict(fall, cause="camps"), dict(AXES, main=main))
    both = _told(games, [_row(0, 600, dead=750), _row(1, 720, "creuse")])               # l'avantage suivant était déjà pris
    assert "avantage0" not in both and "avantage1" in both


def test_a_loss_without_a_reason_only_shows_when_there_is_nothing_else(games):
    vague = _row(0, 600, cause=None)
    assert "avantage0" in _told(games, [vague])
    both = _told(games, [vague, _row(1, 900, "creuse")])
    assert "avantage0" not in both and "avantage1" in both


def test_the_best_moment_is_only_called_so_when_it_is(games):
    a, d = copy.deepcopy(games[0])
    team = a["me"]["team"]
    a["advantage"]["teams"][team].update(list=[], peak=None, descent=None)
    a["measures"]["teams"][team]["objectives"] = []
    view = lambda swing: {team: {"verdict": "good", "case": "present", "swing": swing, "title": "Doublé"}}  # noqa: E731
    a["story"]["moments"] = [{"id": 0, "t0": 600, "views": view(9)}, {"id": 1, "t0": 900, "views": view(5)}]
    title = lambda: next(s for s in recit.build(a, d, None)["slides"] if s["id"] == "moment")["title"]      # noqa: E731
    assert title() == "Ton meilleur moment."
    a["advantage"]["teams"][team]["list"] = [_row(0, 610, "creuse")]                                       # le meilleur a déjà son écran
    assert title() == "Un autre bon moment."


def test_an_objective_your_team_takes_is_not_a_reproach(games):
    a, d = copy.deepcopy(games[0])
    row = {"t": 700, "type": "Dragon", "label": "Dragon des nuages", "ours": True, "me": {"state": "retard"}}
    a["measures"]["teams"][a["me"]["team"]]["objectives"] = [row]
    a["advantage"]["teams"][a["me"]["team"]].update(list=[], peak=None, descent=None)      # rien d'autre à la même minute
    a["story"]["moments"] = []
    say = lambda: next(s for s in recit.build(a, d, None)["slides"] if s["id"] == "objectif")["text"]        # noqa: E731
    assert say() == "Tu arrives pour la fin."
    row["ours"] = False
    assert say() == "Tu arrives, mais tard."


def test_a_death_is_never_left_out(games):
    say = lambda *a, **k: _told(games, [_row(0, 600, *a, **k)])["avantage0"]["text"]                       # noqa: E731
    assert say("garde", dead=615) == "À 10:15, tu meurs. 3 camps : tu gardes cet avantage."
    assert say("garde", dead=700) == "3 camps : tu gardes cet avantage."                 # bien plus tard : une autre histoire
    assert say("garde", costly=True) == "Tu tombes dans l'action. 3 camps : tu gardes cet avantage."
    assert say(dead=700, costly=True) == "Tu tombes dans l'action. À 11:40, tu meurs : cet avantage est rendu."
    assert say(dead=700) == "À 11:40, tu meurs : cet avantage est rendu." and say("creuse") == "3 camps : cet avantage est creusé."


@pytest.mark.parametrize("left, said", ((400, "l'avance fond de moitié"), (300, "presque toute l'avance s'en va"), (14, "l'avance disparaît"),
                                        (-200, "l'avance disparaît")))
def test_the_lost_lead_is_told_at_its_real_size(games, left, said):
    a, d = copy.deepcopy(games[0])
    a["advantage"]["teams"][a["me"]["team"]]["descent"] = {"t0": 600, "t1": 780, "gold0": 900, "gold1": left, "cause": "mort", "cs": None, "deaths": 1}
    s = next(s for s in recit.build(a, d, AXES)["slides"] if s["id"] == "bascule")
    assert s["text"] == "1 mort, et %s." % said


def test_merged_scenes_are_found_and_not_repeated(games):
    a, d = next(g for g in games if len(g[0]["advantage"]["teams"][g[0]["me"]["team"]]["list"]) >= 2)
    a = copy.deepcopy(a)
    a["scenes"]["list"] = [{"id": "m0", "also": [s["id"] for s in a["scenes"]["list"] if s["id"] != "m0"]}]
    slides = recit.build(a, d, AXES)["slides"]
    assert [s["scene"] for s in slides if s["scene"]] == ["m0"]


def test_the_first_clear_is_told_at_the_same_camp(games):
    a, d = copy.deepcopy(games[0])
    c = a["measures"]["teams"][a["me"]["team"]]["clear"]
    c.update(gap=-26, at=5, why=None)
    c["me"].update(t1=162.0, count=5)
    c["rival"].update(t1=210.0, count=6)
    s = recit.build(a, d, AXES)["slides"][1]
    assert s["title"] == "Tu démarres plus vite." and s["text"].startswith("Cinquième camp fini à 2:42, environ 26 s avant ")
    assert [r["t"] for r in s["race"]] == [162, 188]
    c["gap"] = None
    assert recit.build(a, d, AXES)["slides"][1]["id"] != "tour"


def test_the_part_that_is_not_yours_names_nobody(games):
    a, d = games[0]
    axes = dict(AXES, verdict={"case": "ailleurs", "title": "Tu tiens tête à l'autre jungler. La partie se perd au bot.", "figures": []})
    s = next(s for s in recit.build(a, dict(d, win=False), axes)["slides"] if s["id"] == "equilibre")
    assert s["tone"] == "even" and not any(p["champion_name"] in s["title"] + s["text"] for p in a["players"])


def test_missing_data_removes_slides_and_invents_nothing(games):
    a, d = games[0]
    team = a["me"]["team"]
    no_gold = copy.deepcopy(a)
    no_gold["advantage"]["teams"][team].update(series=None, peak=None, descent=None)
    assert not {"sommet"} & {s["id"] for s in recit.build(no_gold, d, AXES)["slides"]}
    for gone in ("measures", "advantage", "story", "scenes"):
        slides = recit.build(dict(a, **{gone: None}), d, AXES)["slides"]
        assert slides[0]["id"] == "ouverture" and slides[-1]["id"] == "garder"
        assert gone != "scenes" or not [s for s in slides if s["visual"] == "carte"]
    bare = {"me": a["me"], "length": a["length"]}
    for args in ((bare, d, AXES), (bare, d, None), (None, d, AXES), (a, None, AXES), ({}, {}, {}), (dict(a, me=None), d, AXES)):
        assert recit.build(*args) == {"v": 1, "slides": [], "why": recit.NONE}


def test_another_role_gets_no_jungle_slide(games):
    a, d = games[0]
    other = next(p["champion"] for p in a["players"] if p["team"] == a["me"]["team"] and p["champion"] != a["me"]["champion"])
    ids = [s["id"] for s in recit.build(dict(a, me=dict(a["me"], champion=other)), d, None)["slides"]]
    assert not [i for i in ids if i.startswith(("tour", "avantage", "sommet", "objectif"))]


def test_the_summary_carries_the_story():
    """La réponse du résumé porte la story ; elle finit sur ce que le résumé dit de travailler."""
    doc = partie.full(partie.releve(partie.LongGame(seed=2, minutes=24)))
    b = brief.payload("a", dict(doc["meta"], status="done"), doc["analysis"], [])["brief"]
    last = b["story"]["slides"][-1]
    assert last["id"] == "garder" and b["axes"]["main"]["do"]["text"] in [q["text"] for q in last["lines"]]
    assert brief.payload("a", {"status": "recording"}, None, [])["brief"]["story"] is None
