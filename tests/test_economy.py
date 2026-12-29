"""Or, farm et objets : ce que le débrief en dit, à partir de données fabriquées à la main."""
from __future__ import annotations

from analyse import economy
from jungledebrief import sim

from test_story import BLUE, JUNGLERS, LENGTH, MID, PLAYERS, RED, death, deaths, world

CHAMPS = BLUE + RED
HEROES = {"blue": "Evelynn", "red": "LeeSin"}


def minutes(step=60.0, upto=LENGTH, lee_bonus=10.0, eve_pocket=None):
    ts = [i * step for i in range(int(upto / step) + 1)]
    gold = {c: [500 + round(6.0 * t) for t in ts] for c in CHAMPS}
    gold["LeeSin"] = [500 + round((6.0 + lee_bonus / 10.0) * t) for t in ts]
    out = {"t": ts, "gold": gold,
           "gold_now": {c: [300] * len(ts) for c in CHAMPS},
           "xp": {c: [round(8.0 * t) for t in ts] for c in CHAMPS},
           "cs": {c: [round(t / 12.0) for t in ts] for c in CHAMPS},
           "jungle_cs": {c: [0] * len(ts) for c in CHAMPS},
           "level": {c: [1 + int(t // 100) for t in ts] for c in CHAMPS}}
    if eve_pocket:
        out["gold_now"]["Evelynn"] = [eve_pocket.get(t, 300) for t in ts]
    return out


def purchase(t, item_id, approx=False):
    info = sim.ITEMS[item_id]
    return {"t": float(t), "id": item_id, "approx": approx, "name": info["name"], "total": info["total"],
            "completed": info["completed"], "boots_done": info["boots_done"],
            "minor": info["trinket"] or info["consumable"]}


def plain(obj):
    """Les milliers sont séparés par une espace fine insécable : on la remplace pour comparer des phrases."""
    if isinstance(obj, str):
        return obj.replace("\u202f", " ")
    if isinstance(obj, list):
        return [plain(v) for v in obj]
    if isinstance(obj, dict):
        return {k: plain(v) for k, v in obj.items()}
    return obj


def build(facts, ds=None):
    return plain(economy.build(PLAYERS, world(), LENGTH, ds or deaths(), JUNGLERS, facts, HEROES))


def test_without_any_game_data_the_section_stays_honest():
    out = build({})
    blue = out["blue"]
    assert blue["hero"] == "Evelynn" and blue["rival"] == "LeeSin"
    assert blue["lead"] == {} and blue["duel"] == {} and blue["tally"] is None and blue["notes"] == []
    assert blue["items"]["hero"]["trips"] is None and blue["items"]["hero"]["final"] is None
    assert blue["checkpoints"] == []                       # rien d'inventé quand on n'a aucun chiffre


def test_kills_alone_give_a_lead_curve():
    ds = deaths(Darius=[death(200, MID, "Garen")], Garen=[death(400, MID, "Darius")],
                Ahri=[death(410, MID, "Zed")])
    out = build({}, ds)
    lead = out["blue"]["lead"]["kills"]
    assert lead["t"] == [0.0, 200.0, 400.0, 410.0, 900.0] and lead["v"] == [0, 1, 0, -1, -1] and lead["step"] is True
    assert out["red"]["lead"]["kills"]["v"] == [0, -1, 0, 1, 1]
    assert lead["label"] == "Éliminations"
    probable = deaths(Darius=[dict(death(200, MID), exact=False)])
    assert build({}, probable)["blue"]["lead"]["kills"]["label"].startswith("Morts probables")


def test_gold_series_and_checkpoints():
    out = build({"minutes": minutes()})
    blue, red = out["blue"], out["red"]
    lead = blue["lead"]["gold"]
    assert lead["t"][0] == 0.0 and lead["v"][0] == 0 and lead["v"][-1] == -900        # LeeSin gagne 1 po/s de plus
    assert red["lead"]["gold"]["v"][-1] == 900 and lead["unit"] == "po"
    duel = blue["duel"]
    assert set(duel) == {"gold", "cs", "xp"} and duel["gold"]["hero"][-1] == 5900 and duel["gold"]["rival"][-1] == 6800
    cps = blue["checkpoints"]
    assert [c["label"] for c in cps] == ["5:00", "10:00", "14:00", "Fin"]
    assert cps[0]["hero"]["gold"] == 2300 and cps[0]["rival"]["gold"] == 2600 and cps[0]["team_gold"] == -300
    assert cps[-1]["end"] is True and cps[-1]["team_gold"] == -900
    duel_note = [n for n in blue["notes"] if n["type"] == "duel"][0]
    assert duel_note["t"] == 840.0 and "5 540 po contre 6 380 pour LeeSin (−840)" in duel_note["texte"]


def test_unspent_gold_is_flagged_only_when_it_lasts():
    pocket = {300.0: 1500, 360.0: 1900, 420.0: 1400, 600.0: 2000}          # trois relevés de suite, puis un seul
    facts = {"minutes": minutes(eve_pocket=pocket)}
    notes = [n for n in build(facts)["blue"]["notes"] if n["type"] == "unspent"]
    assert len(notes) == 1 and notes[0]["t"] == 300.0
    assert "de 5:00 à 7:00" in notes[0]["texte"] and "1 900 po" in notes[0]["texte"]
    # mourir avec de l'or en poche est signalé à part
    ds = deaths(Evelynn=[death(615, MID, "LeeSin")])
    notes = [n for n in build(facts, ds)["blue"]["notes"] if n["type"] == "unspent"]
    assert any("À ta mort de 10:15" in n["texte"] and "2 000 po" in n["texte"] for n in notes)


def test_item_milestones_compare_you_with_their_jungler():
    facts = {"purchases": {
        "Evelynn": [purchase(4, 3340), purchase(4, 1101), purchase(300, 1001), purchase(310, 1052),
                    purchase(700, 3020), purchase(850, 3142)],
        "LeeSin": [purchase(4, 1102), purchase(280, 1001), purchase(500, 3020), purchase(640, 3142)]}}
    out = build(facts)
    hero, rival = out["blue"]["items"]["hero"], out["blue"]["items"]["rival"]
    assert [t["t"] for t in hero["trips"]] == [4.0, 300.0, 700.0, 850.0]             # la balise n'est pas un achat
    assert [i["name"] for i in hero["trips"][1]["items"]] == ["Bottes", "Tome d'amplification"]
    assert hero["trips"][2]["items"][0]["completed"] is True
    assert hero["milestones"] == {"first_item": {"t": 850.0, "name": "Lame spectrale de Youmuu"},
                                  "boots": {"t": 700.0, "name": "Chaussures du sorcier"}}
    assert rival["milestones"]["first_item"]["t"] == 640.0
    notes = {n["texte"] for n in out["blue"]["notes"] if n["type"] == "item"}
    assert any("Premier objet terminé" in n and "3 min 30 plus tard pour toi" in n for n in notes)
    assert any("Bottes améliorées" in n and "3 min 20 plus tard pour toi" in n for n in notes)
    # vu d'en face, les mêmes écarts sont « plus tôt »
    red_notes = {n["texte"] for n in out["red"]["notes"] if n["type"] == "item"}
    assert any("3 min 30 plus tôt pour toi" in n for n in red_notes)
    assert hero["approx"] is False


def test_item_the_other_has_and_you_do_not():
    facts = {"purchases": {"Evelynn": [purchase(4, 1101)], "LeeSin": [purchase(4, 1102), purchase(640, 3142)]}}
    notes = [n["texte"] for n in build(facts)["blue"]["notes"] if n["type"] == "item"]
    assert notes == ["Premier objet terminé : LeeSin l'a à 10:40 (Lame spectrale de Youmuu) ; toi, pas pendant "
                     "cette partie."]
    notes = [n["texte"] for n in build(facts)["red"]["notes"] if n["type"] == "item"]
    assert notes == ["Premier objet terminé : Lame spectrale de Youmuu à 10:40 ; Evelynn n'en a pas terminé."]


def test_end_of_game_notes():
    final = {c: {"gold": 9000, "cs": 150, "kills": 2, "deaths": 3, "assists": 4, "damage_objectives": 1000,
                 "win": c in BLUE} for c in CHAMPS}
    final["Evelynn"].update(gold=6000, cs=90, kills=1, assists=2, jungle_cs_enemy=4, time_dead=120)
    final["LeeSin"].update(gold=12000, cs=180, damage_objectives=25000, jungle_cs_enemy=22)
    out = build({"final": final})
    notes = {n["type"]: n["texte"] for n in out["blue"]["notes"]}
    assert notes["share"] == ("Tu termines avec 6 000 po gagnés, soit 14 % de l'or de ton équipe "
                              "(LeeSin : 12 000 po, 25 % de la sienne).")
    assert notes["farm"] == ("Farm : 90 sbires, soit 6,0 par minute (LeeSin : 180, soit 12,0) ; 4 pris dans la "
                             "jungle d'en face (LeeSin : 22 dans la tienne).")
    assert notes["kp"] == "Tu participes à 3 des 9 éliminations de ton équipe (33 %)."
    assert notes["dead"] == "Temps passé mort : 2 min, soit 13 % de la partie."
    assert notes["objectives"] == "Dégâts aux objectifs : 1 000 pour toi, 25 000 pour LeeSin."
    table = {r["key"]: r for r in out["blue"]["final"]}
    assert table["kda"]["hero"] == "1 / 3 / 2" and table["gold"]["rival"] == 12000
    assert "damage_taken" not in table                        # une ligne sans aucune valeur n'est pas affichée


def test_objective_tally_counts_for_and_against():
    facts = {"objectives": [{"t": 300.0, "type": "Dragon", "team": "red"}, {"t": 600.0, "type": "Dragon", "team": "red"},
                            {"t": 700.0, "type": "Herald", "team": "blue"}, {"t": 800.0, "type": "Baron", "team": None}],
             "buildings": [{"t": 500.0, "team": "blue", "kind": "tower"}, {"t": 650.0, "team": "red", "kind": "tower"},
                           {"t": 880.0, "team": "red", "kind": "inhibitor"}]}
    out = build(facts)
    assert out["blue"]["tally"] == {"for": {"Herald": 1, "Tourelles": 1, "Inhibiteurs": 1},
                                    "against": {"Dragon": 2, "Tourelles": 1}}
    assert out["red"]["tally"]["for"] == {"Dragon": 2, "Tourelles": 1}


def test_live_samples_give_item_value_and_farm_curves():
    ts = [float(t) for t in range(0, LENGTH + 1, 5)]
    samples = {"t": ts, "level": {c: [1 + int(t // 100) for t in ts] for c in CHAMPS},
               "cs": {c: [int(t // 10) for t in ts] for c in CHAMPS},
               "items_value": {c: [450 + 10 * int(t // 5) for t in ts] for c in CHAMPS}}
    samples["items_value"]["LeeSin"] = [450 + 14 * int(t // 5) for t in ts]
    out = build({"samples": samples})
    blue = out["blue"]
    assert set(blue["lead"]) == {"items"} and blue["lead"]["items"]["v"][-1] == -4 * 180
    assert set(blue["duel"]) == {"items", "cs"}
    assert blue["checkpoints"][0]["hero"]["items_value"] == 450 + 600 and blue["checkpoints"][0]["hero"]["gold"] is None
    note = [n for n in blue["notes"] if n["type"] == "duel"][0]["texte"]
    assert "po d'objets contre" in note and "niveau 9 contre 9" in note and "po contre" not in note.split("po d'objets")[0]


def test_a_missing_value_does_not_break_the_team_curve():
    m = minutes()
    m["gold"]["Jinx"][3] = None                                  # un relevé manquant pour un joueur
    lead = build({"minutes": m})["blue"]["lead"]["gold"]
    assert lead["v"][3] is None and lead["v"][2] is not None and lead["v"][4] is not None
