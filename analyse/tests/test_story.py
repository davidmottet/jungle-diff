"""Les moments clés : des situations fabriquées à la main, dont on connaît la bonne lecture."""
from __future__ import annotations

from analyse import geo, story

BLUE = ["Garen", "Evelynn", "Ahri", "Jinx", "Thresh"]
RED = ["Darius", "LeeSin", "Zed", "Caitlyn", "Lulu"]
PLAYERS = [{"champion": c, "team": "blue", "position": pos} for c, pos in
           zip(BLUE, ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"])] + \
          [{"champion": c, "team": "red", "position": pos} for c, pos in
           zip(RED, ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"])]
JUNGLERS = {"blue": "Evelynn", "red": "LeeSin"}
ME = {"champion": "Evelynn", "team": "blue"}
LENGTH = 900

# Des endroits de la carte
TOP = (2300.0, 12800.0)
MID = (7400.0, 7400.0)
BOT = (12600.0, 2300.0)
DRAGON = (9866.0, 4414.0)
BLUE_BASE = (1500.0, 1500.0)
RED_BASE = (13300.0, 13300.0)
RED_RAPTORS = (7900.0, 9460.0)          # jungle rouge, côté top
BLUE_GROMP = (2100.0, 8400.0)
HOME = {"Garen": TOP, "Darius": TOP, "Ahri": MID, "Zed": MID, "Jinx": BOT, "Caitlyn": BOT, "Thresh": BOT,
        "Lulu": BOT, "Evelynn": BLUE_GROMP, "LeeSin": (12000.0, 6500.0)}


def world(moves=None):
    """Trajets : chacun reste à sa place, sauf `moves` = {champion: [(t0, t1, (x, y)), ...]}."""
    tracks = {}
    for champ, home in HOME.items():
        xs = [home[0]] * (LENGTH + 1)
        ys = [home[1]] * (LENGTH + 1)
        for t0, t1, p in (moves or {}).get(champ, []):
            for t in range(int(t0), int(t1) + 1):
                xs[t], ys[t] = (None, None) if p is None else p
        tracks[champ] = {"x": xs, "y": ys, "inf": [0] * (LENGTH + 1)}
    return tracks


def death(t, where, killer=None, assisters=()):
    return {"t": float(t), "x": where[0], "y": where[1], "zone": geo.zone(where), "killer": killer,
            "assisters": list(assisters), "exact": True}


def deaths(**by_champ):
    out = {p["champion"]: [] for p in PLAYERS}
    out.update(by_champ)
    return out


def tell(tracks, ds, facts=None, me=ME):
    return story.build(PLAYERS, tracks, LENGTH, ds, JUNGLERS, facts or {}, me)


def test_elision():
    assert story._que("Evelynn") == "qu'Evelynn" and story._que("LeeSin") == "que LeeSin"
    assert story._que("Ahri") == "qu'Ahri" and story._que("Udyr") == "qu'Udyr" and story._que("Zed") == "que Zed"
    assert story._que("Hecarim") == "qu'Hecarim"


def test_dying_first_and_alone_in_their_jungle_is_on_you():
    # Ahri est restée sous sa tourelle : personne à portée d'Evelynn quand elle entre chez l'adversaire.
    tracks = world({"Evelynn": [(300, 420, RED_RAPTORS)], "LeeSin": [(330, 500, RED_RAPTORS)],
                    "Zed": [(350, 500, (7700.0, 9200.0))], "Ahri": [(0, 404, (5800.0, 6400.0))]})
    ds = deaths(Evelynn=[death(400, RED_RAPTORS, "LeeSin", ["Zed"])], Ahri=[death(409, MID, "Zed")])
    facts = {"objectives": [{"t": 440.0, "type": "Dragon", "subtype": "Fire", "team": "red", "killer": "LeeSin",
                             "assisters": [], "x": DRAGON[0], "y": DRAGON[1]}], "buildings": []}
    out = tell(tracks, ds, facts)
    assert len(out["moments"]) == 1
    m = out["moments"][0]
    assert m["kills"] == {"blue": 0, "red": 2} and [k["kind"] for k in m["marks"]] == ["death", "death", "objective"]
    blue, red = m["views"]["blue"], m["views"]["red"]
    assert blue["verdict"] == "bad" and red["verdict"] == "good" and blue["swing"] == -red["swing"]
    assert blue["case"] == "died_first" and blue["agency"] == "toi"
    assert "Tu tombes en premier." in blue["you"] and "1 contre 2" in blue["answer"] and "territoire adverse" in blue["answer"]
    assert any("Dragon infernal" in p for p in blue["pistes"])
    assert "Dragon infernal" in blue["title"] and blue["title"].startswith("2 morts dans ton équipe")
    assert red["question"] == "Qu'est-ce qui a marché ?" and "qu'Evelynn" in red["answer"]
    s = out["summary"]["blue"]
    assert s["counts"] == {"good": 0, "bad": 1, "even": 0} and s["worst"] == [m["id"]] and s["best"] == []
    assert [l["type"] for l in s["lines"]][:1] == ["bad"]
    # Morte à 6:40, réapparue vers 6:56, à une trentaine de secondes de marche du dragon : il tombe à 7:20 sans elle.
    chain = [l for l in s["lines"] if l["type"] == "chain"]
    assert chain and "6:40" in chain[0]["texte"] and "Dragon infernal" in chain[0]["texte"]
    assert s["chains"][0]["cost"] == ["Dragon infernal"]
    # le même dragon deux minutes plus tard n'est plus « le prix de ta mort »
    facts["objectives"][0]["t"] = 520.0
    late = tell(tracks, ds, facts)
    assert late["summary"]["blue"]["chains"] == []


def test_far_from_a_lost_fight_there_is_little_you_could_do():
    tracks = world({"LeeSin": [(280, 360, TOP)]})
    ds = deaths(Garen=[death(340, TOP, "Darius", ["LeeSin"])])
    out = tell(tracks, ds)
    v = out["moments"][0]["views"]["blue"]
    # Evelynn est sur son Gromp, à ~4 400 unités de la top lane : un combat d'une seule mort est fini avant
    assert v["verdict"] == "bad" and v["case"] in ("absent_near", "absent_far") and v["agency"] == "peu"
    far = world({"LeeSin": [(280, 360, TOP)], "Evelynn": [(0, LENGTH, BOT)]})
    v = tell(far, ds)["moments"][0]["views"]["blue"]
    assert v["case"] == "absent_far" and v["agency"] == "peu" and "trajet" in v["you"]
    assert "LeeSin" in v["rival"] and "1 assistance" in v["rival"]
    assert any("Rien n'est pris en échange" in p or "côté" in p for p in v["pistes"])


def test_a_fight_lost_while_you_are_dead_points_back_to_your_death():
    # À 6:40, on réapparaît au bout d'environ 16 s : le combat du bot, 12 s plus tard, se joue sans elle.
    tracks = world({"Evelynn": [(380, 400, MID), (401, 440, None)]})
    ds = deaths(Evelynn=[death(400, MID, "Zed")], Jinx=[death(412, BOT, "Caitlyn", ["Lulu"])])
    out = tell(tracks, ds)
    assert len(out["moments"]) == 2
    first, second = out["moments"]
    v = second["views"]["blue"]
    assert v["case"] == "dead_before" and v["agency"] == "avant" and v["ref"] == first["id"]
    assert "6:40" in v["answer"] and "Tu attends de réapparaître depuis 12 s" in v["you"]
    # une fois réapparue (et de retour sur la carte), ce n'est plus « la suite de ta mort »
    tracks = world({"Evelynn": [(380, 400, MID), (401, 418, None), (419, 520, (1800.0, 1900.0))]})
    ds = deaths(Evelynn=[death(400, MID, "Zed")], Jinx=[death(450, BOT, "Caitlyn", ["Lulu"])])
    v = tell(tracks, ds)["moments"][1]["views"]["blue"]
    assert v["case"] == "absent_far" and v["agency"] == "peu"


def test_coming_back_in_the_second_before_a_fight_does_not_lose_the_story():
    """Vu dans une vraie partie : le récit entier disparaissait."""
    back = 400 + geo.respawn_seconds(400)
    for shift in (0.3, 0.55, 0.75, 0.95):
        tracks = world({"Evelynn": [(380, 400, MID), (401, int(back) + 1, None), (int(back) + 1, 520, geo.FOUNTAIN["blue"])]})
        ds = deaths(Evelynn=[death(400, MID, "Zed")], Jinx=[death(back + shift, BOT, "Caitlyn", ["Lulu"])])
        v = tell(tracks, ds)["moments"][1]["views"]["blue"]
        assert v["case"] == ("dead_before" if shift < 0.5 else "absent_far"), shift


def test_winning_while_their_jungler_is_far_is_explained():
    tracks = world({"Evelynn": [(180, 260, TOP)]})
    ds = deaths(Darius=[death(240, TOP, "Garen", ["Evelynn"])])
    out = tell(tracks, ds)
    v = out["moments"][0]["views"]["blue"]
    assert v["verdict"] == "good" and v["case"] == "present" and v["agency"] is None
    assert "1 assistance" in v["you"] and "surnombre" in v["answer"] and "trop loin" in v["answer"]
    assert "n'y est pas" in v["rival"]
    # vu d'en face : leur jungler est loin, il n'y pouvait presque rien
    r = out["moments"][0]["views"]["red"]
    assert r["verdict"] == "bad" and r["case"] == "absent_far" and r["agency"] == "peu"


def test_a_stolen_objective_without_a_fight_is_a_moment_of_its_own():
    tracks = world({"LeeSin": [(500, 560, DRAGON)], "Evelynn": [(0, LENGTH, TOP)]})
    facts = {"objectives": [{"t": 550.0, "type": "Dragon", "subtype": "Water", "team": "red", "killer": "LeeSin",
                             "assisters": [], "x": DRAGON[0], "y": DRAGON[1]}], "buildings": []}
    out = tell(tracks, deaths(), facts)
    assert len(out["moments"]) == 1 and out["moments"][0]["kind"] != "fight"
    v = out["moments"][0]["views"]["blue"]
    assert v["verdict"] == "bad" and v["case"] == "absent_far" and "Dragon de l'océan" in v["title"]
    assert any("Autour au moment où ça tombe" in f for f in v["facts"])
    assert out["moments"][0]["views"]["red"]["verdict"] == "good"


def test_even_trades_are_neither_won_nor_lost():
    ds = deaths(Garen=[death(300, TOP, "Darius")], Darius=[death(303, TOP, "Garen")])
    out = tell(world(), ds)
    assert len(out["moments"]) == 1
    assert out["moments"][0]["views"]["blue"]["verdict"] == "even"
    assert out["summary"]["blue"]["counts"] == {"good": 0, "bad": 0, "even": 1}
    assert "Aucun moment marquant" in out["summary"]["blue"]["headline"]


def test_two_deaths_far_apart_are_two_moments_and_close_ones_are_one():
    ds = deaths(Garen=[death(300, TOP, "Darius")], Jinx=[death(305, BOT, "Caitlyn")])
    assert len(tell(world(), ds)["moments"]) == 2
    ds = deaths(Jinx=[death(300, BOT, "Caitlyn")], Thresh=[death(312, (12200.0, 2600.0), "Caitlyn", ["Lulu"])])
    out = tell(world(), ds)
    assert len(out["moments"]) == 1 and out["moments"][0]["kills"] == {"blue": 0, "red": 2}
    ds = deaths(Jinx=[death(300, BOT, "Caitlyn")], Thresh=[death(340, BOT, "Caitlyn")])
    assert len(tell(world(), ds)["moments"]) == 2                         # 40 s d'écart : deux combats


def test_gold_and_levels_feed_the_reading():
    tracks = world({"Evelynn": [(380, 420, MID)], "LeeSin": [(380, 420, MID)]})
    ds = deaths(Evelynn=[death(400, MID, "LeeSin", ["Zed"])])
    champs = BLUE + RED
    minutes = {"t": [0.0, 300.0, 360.0, 420.0, 480.0, 540.0],
               "gold": {c: [500, 2000, 2400, 2800, 3200, 3600] for c in champs},
               "level": {c: [1, 5, 6, 6, 7, 8] for c in champs}}
    minutes["gold"]["LeeSin"] = [500, 2600, 3100, 4200, 5000, 5800]
    minutes["level"]["LeeSin"] = [1, 6, 7, 8, 8, 9]
    out = tell(tracks, ds, {"minutes": minutes})
    v = out["moments"][0]["views"]["blue"]
    assert v["gold"][0] < 0 and v["gold"][1] < v["gold"][0]            # l'écart se creuse après la mort
    assert any("Niveau" in f for f in v["facts"])
    assert any("de retard" in p for p in v["pistes"])
    turn = out["summary"]["blue"]["turn"]
    assert turn is not None and turn["good"] is False and "contre toi" in turn["text"]


def test_victory_or_defeat_comes_from_the_end_of_game_data():
    ds = deaths(Darius=[death(240, TOP, "Garen")])
    lost = tell(world(), ds, {"final": {c: {"win": c in RED} for c in BLUE + RED}})
    assert lost["summary"]["blue"]["headline"].startswith("Défaite de 15:00.")
    assert lost["summary"]["red"]["headline"].startswith("Victoire de 15:00.")
    unknown = tell(world(), ds)
    assert unknown["summary"]["blue"]["headline"].startswith("Partie de 15:00.")
    assert unknown["summary"]["blue"]["win"] is None


def test_the_hero_is_you_when_you_are_not_the_jungler():
    ds = deaths(Ahri=[death(300, MID, "Zed")])
    out = tell(world(), ds, me={"champion": "Ahri", "team": "blue"})
    assert out["heroes"] == {"blue": "Ahri", "red": "LeeSin"}
    v = out["moments"][0]["views"]["blue"]
    assert v["case"] in ("died", "died_first") and v["you"].startswith("Tu meurs à 5:00")
    # sans joueur désigné : on suit le jungler de chaque équipe
    out = tell(world(), ds, me=None)
    assert out["heroes"] == JUNGLERS
    assert out["moments"][0]["views"]["blue"]["case"] in ("absent_near", "absent_far")


def test_nothing_happens_and_nothing_breaks():
    out = tell(world(), deaths())
    assert out["moments"] == []
    s = out["summary"]["blue"]
    assert s["counts"] == {"good": 0, "bad": 0, "even": 0} and s["lines"] == [] and s["worst"] == []
    assert "Aucun moment marquant" in s["headline"]
    # des joueurs sans trajet (icône jamais reconnue) ne font pas échouer la lecture
    tracks = world()
    del tracks["Zed"]
    out = story.build(PLAYERS, tracks, LENGTH, deaths(Ahri=[death(300, MID, "Zed")]), JUNGLERS, {}, ME)
    assert len(out["moments"]) == 1


def test_deaths_without_a_position_still_make_a_moment():
    row = death(300, MID, None)
    row.update(x=None, y=None, zone=None)
    out = tell(world({"Ahri": [(0, LENGTH, None)]}), deaths(Ahri=[row]))
    assert len(out["moments"]) == 1
    m = out["moments"][0]
    assert m["x"] is None and m["views"]["blue"]["verdict"] == "bad"
    assert m["views"]["blue"]["case"] == "unknown" and m["views"]["blue"]["agency"] == "inconnu"


def test_the_same_objective_taken_three_times_is_counted_not_repeated():
    grubs = ["Larves du Néant"] * 3
    assert story._once(grubs) == ["3 larves du Néant"] and story._once(grubs[:1] + ["Héraut"]) == ["Larves du Néant", "Héraut"]
    assert story._once(["tourelle du Nexus"] * 2) == ["2 tourelles du Nexus"]
