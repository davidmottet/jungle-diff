"""Le duo bot : des lanes dont on connaît la vérité, et surtout les fausses accusations."""
from __future__ import annotations

import json
import os
import re

import pytest

from duogame import ADC, SUP, TEAM, Game, spot
from jungledebrief import duo, lineup, rules, sync
from test_lineup import run, set_me
from test_longgame import BAD_TEXT, base, strings      # noqa: F401  (base : fixture)

T = (150, 235, 330, 440)
PEOPLE = ("support", "adc", "both")


def view(game: Game, mode: str = "client", team: str = "blue", **kw) -> dict:
    return game.build().analyse(mode, **kw)["teams"][team]


def repeat(what: str, n: int = 3, team: str = "blue", extra: int = 1, seed: int = 2, hide: bool = False, **kw) -> Game:
    """`n` fois la même situation, puis `extra` combats perdus sans rien de particulier."""
    g = Game(seed, hide=hide)
    for i, t in enumerate(T[:n + extra]):
        getattr(g, what if i < n else "plain")(t, team, **(kw if i < n else {}))
    return g


# ------------------------------------------------------------------ la vérité est connue
@pytest.mark.parametrize("what,cause", [("support_ahead", "support"), ("adc_ahead", "adc"), ("gank", "gank"), ("plain", "open")])
@pytest.mark.parametrize("mode", ["client", "live"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_known_cause_is_found(what, cause, mode, seed):
    d = view(repeat(what, seed=seed), mode)["duo"]
    assert (d["state"], d["side"], d["cause"]) == ("lost", "blue", cause)
    assert d["caution"] == duo.CAUTION
    if cause != "open":
        assert d["evidence"][0]["times"] == [float(t) for t in T[:3]] and "3 des 4 combats perdus" in d["evidence"][0]["text"]
        assert "Pour l'autre duo : jamais" in d["evidence"][0]["text"] and d["why"] is None
    else:
        assert d["evidence"] == [] and "sans cause visible (4)" in d["why"]


@pytest.mark.parametrize("what,cause", [("support_ahead", "support"), ("adc_ahead", "adc"), ("gank", "gank")])
@pytest.mark.parametrize("mode", ["client", "live", "minimap"])
def test_when_icons_hide_each_other_it_finds_the_cause_or_keeps_quiet(what, cause, mode):
    got = [view(repeat(what, seed=s, hide=True), mode)["duo"]["cause"] for s in range(20, 28)]
    assert set(got) <= {cause, "open"} and got.count(cause) >= (7 if mode == "client" else 1), got


def test_when_the_lane_is_won_the_same_rules_read_the_other_duo():
    g = repeat("support_ahead", team="red").build()
    L = g.analyse()
    blue, red = L["teams"]["blue"]["duo"], L["teams"]["red"]["duo"]
    assert (blue["state"], blue["side"], blue["cause"]) == ("won", "red", "support")
    assert "leur support (Lulu)" in blue["headline"] and "ton support (Lulu)" in red["headline"]
    assert "combats gagnés" in blue["jungler"]["text"]


def test_the_support_under_the_enemy_tower_alone():
    d = view(repeat("support_ahead", 3, extra=0, tower=True))["duo"]
    assert d["cause"] == "support" and d["evidence"][0]["text"].startswith("Les 3 combats perdus")
    row = {c["key"]: c for c in d["counts"]}
    assert row["tower"]["a"] == row["support_ahead"]["a"] == 3 and row["tower"]["b"] == 0


def test_one_each_blames_the_pair_not_someone():
    g = Game(4, hide=False).support_ahead(T[0], "blue").adc_ahead(T[1], "blue").support_ahead(T[2], "blue")
    assert view(g)["duo"]["cause"] == "both"


def test_a_support_who_is_away_for_a_reason_is_not_blamed():
    alone = view(repeat("adc_left", 4, extra=0))["duo"]     # parti sans raison visible : le duo, jamais le support seul
    assert alone["cause"] == "both" and "pendant que Thresh est ailleurs" in alone["evidence"][0]["text"]
    away = view(repeat("adc_left", 4, extra=0, useful=True))["duo"]
    assert away["cause"] == "open" and {c["key"]: c["a"] for c in away["counts"]}["adc_apart"] == 4      # compté, sans accuser
    # Sans les éliminations, l'appli ne sait pas si le support a pris quelque chose ailleurs : elle se tait.
    assert view(repeat("adc_left", 4, extra=0), "minimap")["duo"]["cause"] == "open"


# ------------------------------------------------------------------ les accusations injustes
@pytest.mark.parametrize("mode", ["client", "live", "minimap"])
@pytest.mark.parametrize("what,kw", [("covers", {}), ("covers", {"who": "adc"}), ("back_from_base", {}), ("at_the_dragon", {}),
                                     ("with_jungler", {}), ("with_jungler", {"foe": True})])
def test_nobody_is_blamed_for_the_right_move(what, kw, mode):
    """Tenir pendant que l'autre recule, revenir de la base, aider ailleurs, avancer avec son jungler, ou tomber sur un jungler
    adverse dont l'icône est cachée : rien de tout ça ne désigne quelqu'un."""
    for seed in (2, 5):
        d = view(repeat(what, 4, extra=0, seed=seed, **kw), mode)["duo"]
        assert d["cause"] == "open", (d["cause"], [f["case"] for f in d["fights"]])
        assert not {c["key"]: c["a"] for c in d["counts"]}["support_ahead"]


def test_the_one_who_holds_is_told_apart_and_a_hidden_jungler_is_mentioned():
    d = view(repeat("covers", 4, extra=0))["duo"]
    assert [f["case"] for f in d["fights"]] == ["covered"] * 4 and "l'un tient pendant que l'autre recule (4)" in d["why"]
    side = view(repeat("covers", 4, extra=0))
    assert side["duo"]["excused"] == ["Thresh"] and side["conclusion"]["focus"] != ["Thresh"]
    assert view(repeat("support_ahead", 4, extra=0))["conclusion"]["focus"] == ["Thresh"]
    d = view(repeat("with_jungler", 4, extra=0, foe=True))["duo"]
    assert "peut-être aussi Lee Sin (icône cachée)" in d["fights"][0]["rows"][0]["text"]


def test_both_halves_are_counted_the_same_way():
    for what, key in (("support_ahead", "support_ahead"), ("adc_ahead", "adc_ahead")):
        counts = {c["key"]: c["a"] for c in view(repeat(what, 3))["duo"]["counts"]}
        assert counts[key] == 3 and counts[{"support_ahead": "adc_ahead", "adc_ahead": "support_ahead"}[key]] == 0


def test_when_minions_contradict_the_roles_nobody_is_named():
    g = repeat("support_ahead").build()
    full = g.facts

    def swapped(mode="client"):
        out = full(mode)
        out["final"]["Thresh"]["cs"], out["final"]["Jinx"]["cs"] = 170, 40
        return out
    g.facts = swapped
    d = g.analyse()["teams"]["blue"]["duo"]
    assert d["cause"] == "both" and any("peut-être inversés" in t for t in d["missing"])


def test_a_short_recording_says_so():
    g = Game(2, length=500, hide=False)
    for t in T[:3]:
        g.support_ahead(t, "blue")
    g.extra_gold["Jinx"] = -6000.0
    d = view(g)["duo"]
    assert d["state"] == "lost" and d["cause"] == "open" and "s'arrête avant 10:00" in d["why"]


def test_a_fight_near_ten_minutes_is_read_to_the_end():
    g = Game(6, hide=False).plain(596, "blue")
    g.fight(606, "red", ["Caitlyn", "Lulu"], g.fights[0]["at"], "Jinx")
    f = view(g)["duo"]["fights"]
    assert len(f) == 1 and f[0]["deaths"] == [1, 2] and f[0]["verdict"] == "good"


RIVER = {"Jinx": (11200.0, 3900.0), "Thresh": (11300.0, 3800.0), "Evelynn": (11100.0, 4000.0), "Caitlyn": (11500.0, 4100.0),
         "Lulu": (11600.0, 4000.0), "LeeSin": (11400.0, 4300.0)}


def test_a_fight_in_the_river_beside_the_lane_counts_for_the_lane_and_for_the_jungler():
    """Un combat à trois contre trois dans la rivière, à 2 400 unités de la lane, était oublié des deux côtés."""
    g = Game(6, hide=False).fight(391, "blue", ["Evelynn", "Jinx"], RIVER, "Lulu").fight(600, "red", ["Caitlyn"], RIVER, "Jinx")
    side = view(g)
    f = side["duo"]["fights"][0]
    assert "dans la rivière ou la jungle, côté bot" in f["title"] and f["deaths"] == [2, 0]
    g.extra_gold.update(Jinx=-4000.0)
    you = view(g)["conclusion"]["you"][0]
    assert you["text"].startswith("Avant 14:00, tu viens 2 fois au bot ou juste à côté") and you["times"] == [391.0, 600.0]


def test_someone_back_at_the_base_is_not_in_the_fight():
    g = Game(6, hide=False).plain(300, "blue").build()
    for k in range(297, 320):
        g.tracks["Thresh"]["x"][k], g.tracks["Thresh"]["y"][k] = 410, 470
    g.kills[0]["assisters"] = []
    f = g.analyse()["teams"]["blue"]["duo"]["fights"][0]
    rows = {r["label"]: r["text"] for r in f["rows"]}
    assert "Thresh" not in rows["Là au début"] and rows["Ton ADC et ton support"] == "Thresh est à la base"


def test_two_times_out_of_four_is_not_enough():
    assert view(repeat("support_ahead", 2, extra=2))["duo"]["cause"] == "open"


def test_the_same_fault_on_both_sides_explains_nothing():
    g = Game(3)
    for t in T[:3]:
        g.support_ahead(t, "blue").support_ahead(t + 40, "red")
    g.plain(500, "blue").plain(560, "blue")
    g.extra_gold["Jinx"] = -2500.0
    d = view(g)["duo"]
    assert d["state"] == "lost" and d["cause"] == "open"


def test_an_even_lane_asks_for_nobody():
    g = Game(1)
    for t, loser in zip(T, ("blue", "red", "blue", "red")):
        g.plain(t, loser)
    d = view(g)["duo"]
    assert (d["state"], d["cause"], d["evidence"], d["why"]) == ("even", "even", [], None) and len(d["fights"]) == 4


def test_a_lane_lost_after_the_laning_phase_is_not_pinned_on_the_lane():
    g = repeat("support_ahead", 2, extra=0)
    g.extra_gold.update(Jinx=2500.0, Thresh=900.0)
    g.build()
    facts = g._gold
    g._gold = lambda c, t: facts(c, t) - (int(max(0.0, t - 840) * 14) if c in ("Jinx", "Thresh") else 0)
    d = g.analyse()["teams"]["blue"]["duo"]
    assert d["state"] == "lost" and d["cause"] == "open" and "n'était pas encore perdue à 14:00" in d["why"]


# ------------------------------------------------------------------ ce qui manque
def test_a_hidden_icon_never_proves_anything():
    g = repeat("support_ahead", 3, extra=0).build()
    g.tracks["Jinx"]["inf"] = [1] * g.length
    d = g.analyse()["teams"]["blue"]["duo"]
    assert d["cause"] == "open" and {f["case"] for f in d["fights"]} == {"unknown"}
    assert any("Distance non lue" in r["text"] for f in d["fights"] for r in f["rows"])


def test_the_minimap_alone_needs_more_and_says_so():
    d = view(repeat("support_ahead", 2, extra=0), "minimap")["duo"]
    assert d["cause"] == "open"
    text = " ".join(d["missing"])
    assert "L'or minute par minute n'est pas connu" in text and "3 fois la même situation, au lieu de 2" in text
    assert "Les niveaux ne sont pas connus" in text
    assert view(repeat("support_ahead", 4, extra=0), "minimap")["duo"]["cause"] == "support"
    assert view(repeat("support_ahead", 3), "client")["duo"]["missing"] == []


def test_a_level_gap_read_each_minute_must_hold_before_and_after():
    g = repeat("plain", 1, extra=0).build()
    facts = g.facts()
    ctx = lineup.Ctx(g.players(), g.tracks, g.length, {}, {}, facts)
    lane = duo.Lane(ctx, lineup.assign_roles(ctx), {"blue": [], "red": []}, 950, {})
    level = facts["minutes"]["level"]
    for c in level:
        level[c] = [3] * len(level[c])
    assert lane.level_gap("blue", 200) == 0
    level["Jinx"][3] = 2                                    # derrière à 3:00, plus à 4:00 : peut-être déjà rattrapé à 3:20
    assert lane.level_gap("blue", 200) == 0
    level["Jinx"][4] = 2
    assert lane.level_gap("blue", 200) == -1 and lane.level_gap("red", 200) == 1


def test_unknown_roles_give_no_section(base, tmp_path):       # noqa: F811
    def forget(players):
        for p in players:
            p["position"] = ""
    a, _ = run(base, tmp_path, client=False, edit=forget, seed=4)
    assert a["lineup"]["teams"]["blue"]["duo"] is None


def test_missing_end_of_game_numbers_only_remove_their_lines():
    g = repeat("support_ahead").build()
    full = g.facts
    g.facts = lambda mode="client": dict(full(mode), final={}, buildings=None)
    d = g.analyse()["teams"]["blue"]["duo"]
    assert d["cause"] == "support" and {"damage", "protect", "mix"}.isdisjoint(i["key"] for i in d["draft"])


# ------------------------------------------------------------------ les combats, racontés
def test_a_fight_is_told_with_its_facts():
    g = Game(6, hide=False).support_ahead(150, "blue").gank(300, "blue")
    g.buildings.append({"t": 340.0, "team": "blue", "kind": "tower", "lane": "bot", "tier": "outer"})
    d = view(g)["duo"]
    first, second = d["fights"]
    rows = {r["label"]: r["text"] for r in first["rows"]}
    assert first["verdict"] == "bad" and first["tags"] == ["support seul devant"] and first["title"].startswith("1 contre 2")
    assert rows["Qui tombe"] == "Thresh à 2:30" and rows["Là au début"].startswith("Thresh contre Caitlyn et Lulu")
    assert rows["Ton ADC et ton support"].endswith("au début du combat")
    rows = {r["label"]: r["text"] for r in second["rows"]}
    assert second["title"].startswith("2 contre 3") and "Lee Sin" in rows["Là au début"] and second["tags"] == ["en infériorité"]
    assert rows["Ensuite"] == "L'équipe d'en face : tourelle extérieure bot, à 5:40"
    assert re.match(r"Jinx à 5:00", rows["Qui tombe"])


def test_who_steps_up_first_and_who_follows():
    g = Game(6, hide=False).plain(200, "blue").build()

    def walk(champ, start, still):                           # avance de 250 unités par seconde à partir de `start`
        for k in range(185, 200):
            x, y = spot(TEAM[champ], still + 250 * max(0, k - start))
            g.tracks[champ]["x"][k], g.tracks[champ]["y"][k] = x, y
    said = lambda: next(r["text"] for r in g.analyse()["teams"]["blue"]["duo"]["fights"][0]["rows"]       # noqa: E731
                        if r["label"] == "Qui s'avance")
    for c in ("Caitlyn", "Lulu", "Jinx"):
        walk(c, 999, -900)
    walk("Thresh", 192, -900)
    assert said() == "Thresh d'abord, à 3:14 ; Jinx ne suit pas"
    walk("Jinx", 194, -900)
    assert said() == "Thresh d'abord, à 3:14 ; Jinx suit"
    g.tracks["Jinx"]["inf"] = [1] * g.length
    assert said() == "Thresh d'abord, à 3:14 ; la suite n'est pas lisible"


def test_a_visit_without_a_death_is_counted():
    g = Game(6, hide=False).plain(200, "blue").build()
    for k in range(400, 412):                                # le jungler adverse passe au contact, personne ne meurt
        g.tracks["LeeSin"]["x"][k], g.tracks["LeeSin"]["y"][k] = g.tracks["Jinx"]["x"][k] - 400, g.tracks["Jinx"]["y"][k] + 700
    d = g.analyse()["teams"]["blue"]["duo"]
    row = next(c for c in d["counts"] if c["key"] == "avoided")
    assert row["a"] == 1 and row["times_a"] == [400.0] and row["b"] == 0


def test_what_the_jungler_did_is_counted():
    d = view(repeat("gank"))["duo"]
    assert re.match(r"Avant 10:00, .*\. Sur les 4 combats perdus, tu es là 0 fois et à moins de 18 s de trajet \d fois\.$",
                    d["jungler"]["text"])
    assert "Lee Sin, près du duo de ton équipe : 3 fois" in d["jungler"]["text"]      # le même compte que les ganks subis
    other = view(repeat("gank"), me="Jinx")["duo"]["jungler"]["text"]
    assert "Evelynn est là 0 fois" in other and "tu " not in other


# ------------------------------------------------------------------ la draft
def fragile(seed: int = 3) -> Game:
    """L'ADC fait peu de dégâts, son support protège peu, deux plongeurs le tuent ; la lane n'a pas de cause."""
    g = repeat("plain", 4, extra=0, seed=seed)
    g.stats["Jinx"]["per_gold"], g.stats["Caitlyn"]["per_gold"] = 0.9, 1.9
    g.stats["Thresh"].update(protect=1000, cc=10)
    g.stats["Lulu"].update(protect=8000, cc=30)
    for t in range(880, 1440, 80):
        g.fight(t, "blue", ["Jinx"], {"Jinx": (9000.0, 5000.0), "Zed": (9200.0, 5200.0), "LeeSin": (8900.0, 5100.0)}, "Zed")
    return g


def test_the_draft_can_come_out_but_only_with_several_signs(monkeypatch):
    d = view(fragile())["duo"]
    assert d["cause"] == "draft" and "sans désigner quelqu'un" in d["headline"] and len(d["evidence"]) >= duo.DRAFT_SIGNS
    g = fragile()
    g.stats["Jinx"]["per_gold"] = 1.8                       # l'ADC fait ses dégâts : la draft n'explique rien
    assert view(g)["duo"]["cause"] == "open"
    monkeypatch.setattr(duo, "profiles", dict)              # aucun profil : les chiffres seuls ne suffisent pas
    d = view(fragile())["duo"]
    assert d["cause"] == "open" and not any("profils" in i["text"] for i in d["draft"])


def test_an_unknown_champion_says_nothing(monkeypatch):
    rows = {k: v for k, v in duo.profiles().items() if k != "garen"}
    monkeypatch.setattr(duo, "profiles", lambda: rows)
    keys = {i["key"] for i in view(fragile())["duo"]["draft"]}
    assert "front" not in keys and "range" in keys          # « personne devant » demande les cinq profils


def test_an_adc_who_aims_at_solid_champions_gets_a_context_not_a_verdict(monkeypatch):
    rows = dict(duo.profiles(), jinx=frozenset({"portee_longue", "a_viser"}), leesin=frozenset({"devant"}))
    monkeypatch.setattr(duo, "profiles", lambda: rows)
    g = repeat("plain", 4, extra=0)
    g.extra_gold["Jinx"] = -4000.0
    for t in range(880, 1440, 90):
        g.fight(t, "blue", ["Jinx"], {"Jinx": (9000.0, 5000.0), "Darius": (9200.0, 5200.0)}, "Darius")
    side = view(g)
    items = {i["key"]: i for i in side["duo"]["draft"]}
    text = items["aim"]["text"]
    assert items["aim"]["sign"] and text.startswith("Selon nos profils") and "peuvent être plus difficiles" in text
    assert "ne voit pas les sorts ratés" in text and side["duo"]["cause"] == "open"
    c = side["conclusion"]
    assert set(c["focus"]) == {"Jinx", "Thresh"} and "Jinx" not in c["headline"]
    assert any(a["text"].startswith("Le rôle de l'ADC (Jinx) était peut-être plus difficile") for a in c["against"])


def test_no_draft_sentence_sounds_certain():
    for seed in range(6):
        for team in ("blue", "red"):
            for i in view(Game(seed).chance(), team=team)["duo"]["draft"]:
                assert i["key"] in ("damage", "protect", "mix") or i["text"].startswith("Selon nos profils"), i["text"]


def test_the_profile_file_is_sound():
    with open(duo.PROFILES, encoding="utf-8") as f:
        raw = json.load(f)
    assert len(duo.profiles()) == len(raw["champions"]) > 100
    for name, found in raw["champions"].items():
        assert set(found) <= set(raw["traits"]) and len(found) == len(set(found)), name
        assert sum(t.startswith("portee_") for t in found) <= 1 and not {"cible", "a_viser"} <= set(found), name
        assert "engage" in found or "engage_sur" not in found, name
    assert {t for v in raw["champions"].values() for t in v} == set(raw["traits"])
    assert duo.traits("LeeSin") == duo.traits("leesin") and duo.traits("ChampionInconnu") is None


# ------------------------------------------------------------------ la conclusion
def test_the_conclusion_quotes_the_lane():
    side = view(repeat("support_ahead", 4, extra=0))
    c = side["conclusion"]
    assert c["sector"] == "bot" and any(e["text"].startswith("En lane, c'est surtout ton support (Thresh)") for e in c["evidence"])
    c = view(repeat("plain", 4, extra=0))["conclusion"]
    assert c["sector"] == "bot" and "rien ne permet de trancher" in c["against"][0]["text"]


def test_the_conclusion_names_nobody_when_the_lane_says_otherwise(base, tmp_path, monkeypatch):       # noqa: F811
    a, _ = run(base, tmp_path, seed=3, diver=("blue", 6))
    assert a["lineup"]["teams"]["blue"]["conclusion"]["focus"] == ["Thresh"]
    monkeypatch.setattr(duo, "judge", lambda *a: "gank")
    b, _ = run(base, tmp_path, seed=3, diver=("blue", 6), name="t")
    c = b["lineup"]["teams"]["blue"]["conclusion"]
    assert c["sector"] == "bot" and set(c["focus"]) == {"Jinx", "Thresh"} and "support" not in c["headline"]


def test_the_conclusion_names_nobody_when_the_lane_cannot_tell(base, tmp_path, monkeypatch):       # noqa: F811
    a, _ = run(base, tmp_path, seed=3, diver=("blue", 6))
    named = a["lineup"]["teams"]["blue"]["conclusion"]
    monkeypatch.setattr(duo, "judge", lambda *a: "open")
    b, _ = run(base, tmp_path, seed=3, diver=("blue", 6), name="t")
    side = b["lineup"]["teams"]["blue"]
    c = side["conclusion"]
    assert named["focus"] == ["Thresh"] and side["duo"]["cause"] == "open"
    assert set(c["focus"]) == {"Jinx", "Thresh"}
    for text in (c["headline"], c["sub"]):
        assert not re.search("Thresh|Jinx|support|ADC", text)
    # les chiffres, eux, restent
    assert any("Thresh meurt 6 fois sous une tourelle adverse" in e["text"] for e in c["evidence"])
    assert "rien ne permet de trancher" in c["against"][0]["text"] and side["duo"].get("note") is None


# ------------------------------------------------------------------ aucune cause : aucune accusation
@pytest.mark.parametrize("mode,first,games,away", [("client", 0, 60, 0.22), ("live", 100, 40, 0.22), ("minimap", 200, 30, 0.22),
                                                   ("client", 300, 30, 0.45)])
def test_random_lanes_accuse_almost_nobody(mode, first, games, away):
    """Des combats tirés au sort, sans cause : le verdict doit rester « rien ne permet de trancher » presque toujours."""
    asked, people, any_cause = 0, 0, 0
    for seed in range(first, first + games):
        d = Game(seed).chance(away_rate=away).build().analyse(mode)["teams"]["blue"]["duo"]
        if d["state"] == "even":
            assert d["cause"] == "even"
            continue
        asked += 1
        people += d["cause"] in PEOPLE
        any_cause += d["cause"] != "open"
    assert asked >= games // 2
    assert people <= max(1, 0.04 * asked) and any_cause <= max(2, 0.1 * asked), (people, any_cause, asked)


# ------------------------------------------------------------------ tenue d'ensemble
@pytest.mark.parametrize("mode", ["client", "live", "minimap"])
def test_both_teams_tell_the_same_fights_and_the_sentences_are_clean(mode):
    for seed in (11, 12, 13):
        g = Game(seed).chance().build()
        for me in ("Evelynn", "Thresh", "Caitlyn"):
            L = g.analyse(mode, me=me)
            blue, red = L["teams"]["blue"]["duo"], L["teams"]["red"]["duo"]
            json.dumps(blue)
            assert [f["t"] for f in blue["fights"]] == [f["t"] for f in red["fights"]] and blue["fights"]
            flip = {"good": "bad", "bad": "good", "even": "even"}
            assert [flip[f["verdict"]] for f in blue["fights"]] == [f["verdict"] for f in red["fights"]]
            assert [f["deaths"][::-1] for f in blue["fights"]] == [f["deaths"] for f in red["fights"]]
            assert [(c["a"], c["b"]) for c in blue["counts"]] == [(c["b"], c["a"]) for c in red["counts"]]
            for d in (blue, red):
                assert d["cause"] in duo.CAUSES and all(90 <= f["t"] <= 600 for f in d["fights"])
                assert all(0 <= t <= g.length for c in d["counts"] for t in c["times_a"] + c["times_b"])
            for path, text in strings({"b": blue, "r": red}):
                if re.search(r"/(headline|why|text|lane|caution|title|label|tags|missing)\b", path):
                    assert not BAD_TEXT.search(text) and "—" not in text, (path, text)


def test_the_reader_is_addressed_directly():
    d = view(repeat("support_ahead"), me="Thresh")["duo"]
    assert d["headline"] == "En lane, c'est surtout ton poste de support qui coûte." and set(d["us"]) == {ADC["blue"], SUP["blue"]}
    assert "tu tombes devant" in d["evidence"][0]["text"] and "Thresh" not in d["evidence"][0]["text"]


def test_a_simulated_long_game_keeps_its_section(base, tmp_path):       # noqa: F811
    a, _ = run(base, tmp_path, edit=set_me("Evelynn"), seed=3, diver=("blue", 6))
    d = a["lineup"]["teams"]["blue"]["duo"]
    assert d["cause"] == "support" and " des 5 combats perdus" in d["evidence"][0]["text"]
    assert set(TEAM) == set(a["lineup"]["players"])


def test_changing_a_lane_threshold_changes_the_rules(monkeypatch):
    page = lambda: json.dumps(next(s for s in rules.build()["sections"] if s["id"] == "duobot"), ensure_ascii=False)     # noqa: E731
    for name, value, shown in (("APART", 2345.0, "2\u202f345 unités"), ("SHARE", 0.71, "71\u00a0%"), ("LANE_LOST", 777.0, "777 po"),
                               ("LEAST_APPROX", 7.0, "7 si les morts"), ("DAMAGE_PER_GOLD", 0.83, "83\u00a0%"),
                               ("DRAFT_SIGNS", 9, "demande 9 signes"), ("PRESENT", 2468.0, "2\u202f468 unités")):
        assert shown not in page()
        monkeypatch.setattr(duo, name, value)
        assert shown in page(), name


def test_the_site_image_holds_every_module_the_analysis_needs():
    """Un module oublié dans site/Dockerfile ne se verrait qu'une fois l'image construite."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "site", "Dockerfile"), encoding="utf-8") as f:
        copied = set(re.findall(r"jungledebrief/((?:data/)?\w+\.(?:py|json))", f.read()))
    assert {"duo.py", "data/profils.json", "data/camps.json"} <= copied
    for name in sorted(n for n in copied if n.endswith(".py")):
        with open(os.path.join(root, "jungledebrief", name), encoding="utf-8") as f:
            text = f.read()
        wanted = set()
        for line in re.findall(r"^from \. import \(?([\w, ]+(?:\n +[\w, ]+)*)", text, re.M):
            wanted |= {w.split(" as ")[0].strip() for w in line.replace("\n", " ").split(",") if w.strip()}
        wanted |= set(re.findall(r"^from \.(\w+) import", text, re.M))
        assert {w + ".py" for w in wanted if not w.startswith("__")} <= copied, name


def test_every_fixed_word_is_known_by_the_anonymizer():
    """Un mot fixe absent de sync.WORDS serait abîmé à l'envoi si quelqu'un portait ce pseudo."""
    found = set()

    def walk(o):
        if isinstance(o, dict):
            found.update(o)
        elif isinstance(o, str) and re.fullmatch("[a-z_0-9]+", o):
            found.add(o)
        for v in (o.values() if isinstance(o, dict) else o if isinstance(o, list) else []):
            walk(v)
    for g in [fragile()] + [repeat(w) for w in ("support_ahead", "adc_ahead", "adc_left", "gank", "dive", "plain", "covers")]:
        for team in ("blue", "red"):
            walk(g.build().analyse()["teams"][team]["duo"])
    assert {w for w in found | set(duo.CAUSES) if w.casefold() not in sync._vocabulary()} == set()
