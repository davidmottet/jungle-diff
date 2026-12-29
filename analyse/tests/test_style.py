"""Le style de jeu : ce qui est écrit se recompte à la main, et rien n'est affirmé sans assez de parties."""
from __future__ import annotations

import json
import random

import pytest

import partie
from analyse import style
from test_longgame import BAD_TEXT, strings


# ---------------------------------------------------------------- parties écrites à la main
def game(n: int = 0, **more) -> dict:
    """Un résumé de partie neutre : à égalité partout, sans rien de notable."""
    d = {"v": 1, "order": 7000000000 + n, "created": 1.8e9 + n, "length": 1800.0, "champion": "LeeSin",
         "champion_name": "Lee Sin", "role": "JUNGLE", "jungle": True, "win": n % 2 == 0, "rival": "Vi", "rival_name": "Vi",
         "exact": True, "kda": [4, 4, 6],
         "axes": {"farm": [150, 150], "farm_all": [5.0, 5.0], "gold": [350, 350], "early": [0, 0], "kp": [0.5, 0.5],
                  "objectives": [12000, 12000], "vision": [0.9, 0.9], "survival": [4, 4], "counter": [8, 8]},
         "deaths": [], "rival_deaths": [0, 0], "lost": [], "won": [], "paid": [], "rival_paid": 0, "rival_lost": [0, 0],
         "unspent": [],
         "path": {"clear": ["top" if n % 2 else "bot", 6, bool(n % 2), 190.0], "first_lane": ("top", "mid", "bot")[n % 3],
                  "early": True, "contacts": {"top": 1, "mid": 1, "bot": 1}, "contact_kills": 1, "rival_contacts": 3,
                  "camps": 18, "enemy_camps": n % 2, "top_share": 0.5}}
    axes = more.pop("axes", {})
    path = more.pop("path", {})
    d.update(more)
    d["axes"].update(axes)
    d["path"].update(path)
    return d


def axis(profile: dict, key: str) -> dict:
    return next(a for a in profile["axes"] if a["key"] == key)


def habit(profile: dict, key: str) -> dict | None:
    return next((h for h in profile["habits"] if h["key"] == key), None)


def test_an_even_player_gets_no_invented_style():
    p = style.build([game(i) for i in range(12)])
    assert p["enough"] and p["games"] == 12 and p["wins"] == 6 and p["losses"] == 6
    assert "aucun chiffre ne penche" in p["portrait"]["text"] and p["portrait"]["way"] is None
    assert {a["verdict"] for a in p["axes"]} == {"mixed"} and all(a["even"] == 12 for a in p["axes"])
    assert [h["key"] for h in p["habits"]] == ["time_side"] and p["priority"] == {"found": False, "followed": p["priority"]["followed"]}
    assert p["contrast"]["enough"] and p["contrast"]["lines"] == [] and p["trend"]["lines"] == []
    assert {v["key"] for v in p["varies"]} >= {"clear_side", "first_lane"}


def test_below_the_minimum_only_raw_figures_are_given():
    p = style.build([game(i, axes={"farm": [200, 100]}) for i in range(style.MIN_GAMES - 1)])
    assert not p["enough"] and p["figures"]["kda"] == [4, 4, 6] and p["champions"][0]["games"] == 4
    assert p["portrait"] is p["priority"] is p["contrast"] is p["trend"] is None and p["axes"] == p["habits"] == []
    empty = style.build([])
    assert empty["games"] == 0 and empty["figures"] is None and not empty["enough"]


def test_the_portrait_says_what_the_numbers_say():
    games = [game(i, axes={"farm": [180, 140] if i < 8 else [100, 140], "kp": [0.3, 0.6] if i > 2 else [0.6, 0.3]})
             for i in range(10)]
    p = style.build(games)
    assert p["portrait"]["text"] == "Tu farmes plus que l'autre jungler, mais tu participes moins aux éliminations."
    assert p["portrait"]["proof"] == ["Farm de jungle : devant dans 8 parties sur 10",
                                      "Participation aux éliminations : derrière dans 7 parties sur 10"]
    a = axis(p, "farm")
    assert (a["ahead"], a["behind"], a["even"], a["verdict"], a["gap_text"]) == (8, 2, 0, "ahead", "40 monstres de plus")
    assert axis(p, "kp")["gap_text"] == "30 points de moins"


def test_ahead_needs_the_share_and_dying_less_is_ahead():
    six = style.build([game(i, axes={"survival": [2, 6] if i < 6 else [6, 2]}) for i in range(10)])
    assert axis(six, "survival")["verdict"] == "mixed"                     # 6 sur 10 : pas assez
    seven = style.build([game(i, axes={"survival": [2, 6] if i < 7 else [6, 2]}) for i in range(10)])
    assert axis(seven, "survival")["verdict"] == "ahead" and seven["portrait"]["text"] == "Tu meurs moins que l'autre jungler."
    assert seven["portrait"]["rest"] == "Aucun chiffre suivi ne te met le plus souvent derrière."
    few = style.build([game(i, axes={} if i < 4 else {"gold": None}) for i in range(10)])
    assert axis(few, "gold")["n"] == 4 and axis(few, "gold")["verdict"] is None      # trop peu de parties connues


def test_habits_need_enough_games():
    side = lambda k, n: style.build([game(i, path={"clear": ["bot" if i < k else "top", 6, True, 190.0]})    # noqa: E731
                                     for i in range(n)])
    found = habit(side(7, 10), "clear_side")
    assert found["text"] == "Tu commences ton premier clear côté bot dans 7 parties sur 10." and found["games"] == list(range(7))
    assert habit(side(10, 10), "clear_side")["text"].endswith("côté bot dans tes 10 parties.")
    assert habit(side(6, 10), "clear_side") is None
    varies = next(v for v in side(6, 10)["varies"] if v["key"] == "clear_side")
    assert varies["text"] == "Côté de départ du premier clear : 6 fois au bot et 4 fois au top."


def test_shares_of_deaths_and_of_lost_moments():
    alone = [[300.0, "enemy", True, False, False], [900.0, "river", False, False, True]]
    lost = [[400.0, "absent_far"], [800.0, "absent_far"], [1200.0, "present"]]
    p = style.build([game(i, deaths=alone, lost=lost, won=["present", "absent_far"]) for i in range(6)])
    assert habit(p, "deaths_alone")["text"] == "6 de tes 12 morts arrivent sans allié à proximité (50 %)."
    assert habit(p, "lost_absent_far")["text"].startswith("Dans 12 des 18 moments que ton équipe perd, tu es trop loin")
    assert p["lost"]["total"] == 18 and [r["count"] for r in p["lost"]["rows"]] == [6, 12] and p["lost"]["won_there"] == 6
    few = style.build([game(i, deaths=alone[:1] if i < 5 else []) for i in range(6)])
    assert habit(few, "deaths_alone") is None                              # 5 morts en tout : trop peu
    guessed = style.build([game(i, deaths=alone, exact=False) for i in range(6)])
    assert "probables" in habit(guessed, "deaths_alone")["text"]


def test_the_priority_follows_its_rule():
    alone = [[300.0, "enemy", True, False, False], [900.0, "river", True, False, False]]
    games = [game(i, deaths=alone if i < 9 else [], axes={"vision": [0.4, 0.9] if i < 8 else [0.9, 0.9]}) for i in range(10)]
    p = style.build(games)["priority"]
    assert p["found"] and p["key"] == "deaths_alone" and p["hits"] == 9 and p["n"] == 10
    assert p["text"] == "Tu meurs au moins 2 fois sans allié à proximité, et plus souvent que l'autre jungler, dans 9 parties sur 10."
    assert [r["i"] for r in p["proofs"]] == [8, 7, 6] and p["proofs"][0]["times"] == [300.0, 900.0] and p["recent"] == [4, 5]
    same = [dict(g, rival_deaths=[2, 0]) for g in games]                   # l'autre jungler en fait autant : ça ne compte plus
    assert style.build(same)["priority"]["key"] == "vision"
    unknown = [dict(g, rival_deaths=None) for g in games]                  # rien en face pour comparer : on ne dit rien
    assert style.build(unknown)["priority"]["key"] == "vision"


def test_too_far_when_a_moment_is_lost():
    lost = [[400.0, "absent_far"], [800.0, "absent_far"], [1200.0, "present"]]
    p = style.build([game(i, lost=lost, rival_lost=[1, 4]) for i in range(8)])["priority"]
    assert p["key"] == "far" and p["proofs"][0]["note"] == "trop loin dans 2 des 3 moments perdus"
    assert not style.build([game(i, lost=lost, rival_lost=[3, 4]) for i in range(8)])["priority"]["found"]


def test_wins_and_losses_are_compared_only_with_enough_of_both():
    def games(wins, losses):
        return [game(i, win=i < wins, axes={"kp": [0.7 if i < wins else 0.3, 0.5]}) for i in range(wins + losses)]
    c = style.build(games(6, 6))["contrast"]
    assert [line["text"] for line in c["lines"]] == [
        "Dans tes défaites, tu participes à 30 % des éliminations de ton équipe ; dans tes victoires, 70 %."]
    c = style.build(games(8, 4))["contrast"]
    assert not c["enough"] and c["lines"] == [] and (c["wins"], c["losses"]) == (8, 4)


def test_random_figures_rarely_look_like_a_difference():
    rnd = random.Random(3)
    lines = 0
    for _ in range(40):
        lines += len(style.build([game(i, win=rnd.random() < 0.5, kda=[1, rnd.randint(0, 9), 1], axes={
            "kp": [rnd.random(), 0.5], "vision": [rnd.random(), 0.5], "farm": [rnd.randint(80, 200), 150]})
            for i in range(16)])["contrast"]["lines"])
    assert lines <= 12                                                    # 4 chiffres × 40 tirages : moins d'un sur treize


def test_the_trend_compares_the_last_games():
    games = [game(i, axes={"kp": [0.3 if i < 10 else 0.7, 0.5]}) for i in range(15)]
    t = style.build(list(reversed(games)))["trend"]                       # l'ordre d'arrivée ne compte pas
    assert t["enough"] and (t["recent"], t["before"]) == (5, 10) and t["games"] == [4, 3, 2, 1, 0]
    assert t["lines"][0]["text"] == "Sur tes 5 dernières parties, tu participes à 70 % des éliminations de ton équipe ; avant, 30 %."
    assert t["lines"][0]["better"] is True
    assert not style.build(games[:9])["trend"]["enough"]


def test_games_are_sorted_by_game_number_then_by_date():
    games = [game(0, order=9000000002, created=1.0), game(1, order=9000000001, created=2.0)]
    assert style.build(games)["order"] == [1, 0]
    assert style.build([dict(games[0]), dict(games[1], order=None)])["order"] == [0, 1]


def test_other_roles_never_get_jungle_statements():
    mid = [game(i, jungle=False, role="MIDDLE", axes={"farm": [0, 0], "farm_all": [7.0, 6.0], "counter": [9, 0]}) for i in range(8)]
    p = style.build(mid)
    assert p["rival"] == "ton vis-à-vis" and axis(p, "farm")["label"] == "Farm" and "jungl" not in json.dumps(p, ensure_ascii=False).replace(
        '"jungle": 0', "").lower()
    assert "Tu farmes plus que ton vis-à-vis" in p["portrait"]["text"]
    mixed = style.build(mid + [game(20 + i, path={"clear": ["bot", 6, True, 190.0]}) for i in range(6)])
    assert habit(mixed, "clear_side")["n"] == 6 and axis(mixed, "counter")["n"] == 6


def test_report_filters_and_keeps_the_numbers_aligned():
    rows = [{"id": "g%d" % i, "digest": game(i, champion="Vi" if i % 3 == 0 else "LeeSin", jungle=i != 1)} for i in range(12)]
    random.Random(1).shuffle(rows)
    r = style.report(rows + [{"id": "bad", "digest": {"v": 1}}, {"id": "none", "digest": None}])
    assert r["filters"]["total"] == 12 and r["filters"]["jungle"] == 11 and r["filters"]["role"] == "jungle"
    assert [g["id"] for g in r["games"]] == ["g%d" % i for i in range(12) if i != 1] and r["style"]["order"] == list(range(11))
    only = style.report(rows, champion="Vi", role="all")
    assert {g["champion"] for g in only["games"]} == {"Vi"} and only["style"]["games"] == 4 and not only["style"]["enough"]
    assert len(only["filters"]["champions"]) == 2 and style.report(rows, role="n'importe quoi")["filters"]["role"] == "jungle"
    assert style.report(rows, champion="Inconnu")["style"]["games"] == 0
    json.dumps(r, allow_nan=False)


# ---------------------------------------------------------------- résumés non fiables
def test_a_hostile_digest_never_breaks_the_profile():
    junk = [None, True, -1, 0, 3.7, float("nan"), float("inf"), 10 ** 400, "", "x" * 5000, "\x00<b>", [], [[]], {}, [None] * 5,
            [1] * 3, {"a": 1}, [{"t": 1}], [[1, 2, 3, 4, 5]] * 90, [[1e9, "top", 1, 0, "oui"]]]
    good = [game(i) for i in range(8)]
    for key in list(good[0]):
        for bad in junk:
            json.dumps(style.build(good[:6] + [dict(good[6], **{key: bad}), dict(good[7], **{key: bad})]), allow_nan=False)
    for block in ("axes", "path"):
        for key in good[0][block]:
            for bad in junk:
                rows = [dict(g, **{block: dict(g[block], **{key: bad})}) for g in good]
                json.dumps(style.build(rows), allow_nan=False)
    for bad in junk:
        p = style.build(good[:5] + [bad])
        assert p["games"] == 5 and p["ignored"] == 1
    assert style.build("pas une liste")["games"] == 0
    assert all(style.digest(a, b) is None for a in junk for b in junk)


def test_a_mangled_analysis_gives_no_digest(games):
    meta, a = games[0]["meta"], games[0]["analysis"]
    assert style.digest(meta, a)
    rnd = random.Random(5)
    for key in ("lineup", "story", "scoreboard", "teams", "economy", "me", "final_stats", "sources", "length"):
        for bad in (None, [], {}, "x", 3, [1, 2]):
            d = style.digest(meta, dict(a, **{key: bad}))
            assert d is None or len(json.dumps(d)) <= style.MAX_BYTES
    for _ in range(150):                                                   # une valeur cassée au hasard, en profondeur
        broken = json.loads(json.dumps(a))
        node = broken[rnd.choice(["lineup", "story", "scoreboard", "teams"])]
        while True:
            key = rnd.choice(list(node) if isinstance(node, dict) else range(len(node)))
            if not isinstance(node[key], (dict, list)) or not node[key] or rnd.random() < 0.25:
                node[key] = rnd.choice([None, "x", -5, [], {}, 1e308])
                break
            node = node[key]
        style.build([style.digest(meta, broken)] * 6)


# ---------------------------------------------------------------- parties analysées
@pytest.fixture(scope="module")
def games():
    """Douze longues parties fabriquées, dont deux jouées au mid."""
    out = []
    for i in range(12):
        game = partie.LongGame(seed=60 + i, minutes=20 + 2 * (i % 7), blue_win_rate=0.3 + 0.1 * (i % 5))
        me = "Ahri" if i in (3, 8) else "LeeSin" if i % 4 == 1 else "Evelynn"
        doc = partie.releve(game, client=i != 5, me=me, created=1.8e9 + 1000 * i)
        # un passage par le JSON, comme une analyse rangée puis relue
        out.append(dict(json.loads(json.dumps(partie.full(doc))), id="s%02d" % i, raw=doc["client"], champion=me))
    return out


def rows_of(games, **meta) -> list[dict]:
    return [style.row(g["id"], dict(g["meta"], **meta), g["analysis"]) for g in games]


def test_the_profile_matches_a_recount_of_the_raw_numbers(games):
    """Recompte à part, à partir des chiffres bruts du client, sans passer par style.py."""
    r = style.from_rows(rows_of(games))
    p, ids = r["style"], [g["id"] for g in r["games"]]
    assert ids == ["s%02d" % i for i in range(12) if i not in (3, 8)] and p["wins"] + p["losses"] == 9
    farm = {"ahead": 0, "behind": 0, "even": 0}
    dying = {"ahead": 0, "behind": 0, "even": 0}
    wins = 0
    for g in games:
        if g["id"] not in ids or not g["raw"]:
            continue
        raw = {g["raw"]["champions"][str(q["participantId"])]: q["stats"] for q in g["raw"]["participants"]}
        us, foe = raw[g["champion"]], raw["LeeSin" if g["champion"] == "Evelynn" else "Evelynn"]
        wins += us["win"]
        for box, a, b in ((farm, us["neutralMinionsKilled"], foe["neutralMinionsKilled"]), (dying, foe["deaths"], us["deaths"])):
            close = abs(a - b) <= 0.05 * max(a, b)
            box["even" if close else "ahead" if a > b else "behind"] += 1
    assert p["wins"] == wins
    assert {k: axis(p, "farm")[k] for k in farm} == farm and {k: axis(p, "survival")[k] for k in dying} == dying
    assert sum(r["count"] for r in p["lost"]["rows"]) == p["lost"]["total"]


def test_digests_survive_json_and_sentences_are_clean(games):
    for role in ("jungle", "all"):
        r = style.from_rows(rows_of(games), role=role)
        assert len(r["games"]) == (10 if role == "jungle" else 12) and r["style"]["enough"]
        for path, text in strings(r["style"]):
            assert not BAD_TEXT.search(text), (path, text)
    for g in games:
        one = style.digest(g["meta"], g["analysis"])
        assert one == json.loads(json.dumps(one)) == style._clean(one) and len(json.dumps(one)) < style.MAX_BYTES
        assert "#" not in json.dumps(one)                                  # aucun pseudo


def test_a_game_captured_twice_counts_once(games):
    rows = rows_of(games[:2], simulated=False, replay={"game_id": 7000000001})
    rows += rows_of(games[2:3], simulated=False, replay={"game_id": 7000000002})
    assert [g["id"] for g in style.from_rows(rows)["games"]] == ["s01", "s02"]
    old = dict(games[2], analysis={k: v for k, v in games[2]["analysis"].items() if k != "scoreboard"})
    r = style.from_rows(rows[:2] + rows_of([old], simulated=False, replay={"game_id": 7000000002}))
    assert [g["id"] for g in r["games"]] == ["s01"]
    assert [(k["id"], k["reason"]) for k in r["skipped"]] == [("s02", "old")] and r["skipped"][0]["text"]
