"""Le relevé écrit par le plugin : ce qui y est, ce qui n'y est jamais, et la relecture avant l'envoi."""
from __future__ import annotations

import base64
import gzip
import json
import os
import re

import pytest

from faux_site import JPG, PNG, add_game, edit
from jungledebrief import releve, settings

SID = "20260101-100000"
TOP = {"format", "plugin", "uid", "created", "order", "simulated", "capture", "players", "me", "end", "tracks", "buildings",
       "live", "client", "items", "runes", "map", "portraits"}


def nothing(_meta):
    return {}, {}


def write(d, tables=nothing, portrait=None, my_name=None) -> tuple[dict, str]:
    """(le relevé, ce qui partirait vraiment sur le réseau)"""
    doc = releve.write(SID, d, tables, portrait)
    text = gzip.decompress(releve.pack(doc, releve.names_of(d, my_name))).decode("utf-8")
    assert "\\u" not in text                                               # rien de caché derrière un échappement
    return doc, text


def test_the_releve_holds_what_was_measured_and_nothing_else():
    d = add_game(SID)
    doc, text = write(d, portrait=lambda c: PNG)
    assert set(doc) == TOP and doc["format"] == 2 and re.fullmatch("[0-9a-f]{64}", doc["uid"])
    assert doc["created"] == 1767261600.0 and doc["simulated"] is False and doc["order"] == 7000000123
    assert doc["me"] == {"champion": "Evelynn", "source": "name"}
    assert set(doc["tracks"]["champions"]) == {"Evelynn", "LeeSin"}
    assert doc["tracks"]["champions"]["Evelynn"] == {"x": [1, None, 3], "y": [1, None, 3], "inf": [0, 1, 0]}
    assert base64.b64decode(doc["map"]) == JPG and set(doc["portraits"]) == {"Evelynn", "LeeSin"}
    raw = text.encode("utf-8")
    for secret in (b"CAPTURE-ECRAN", b"IMAGE-FILMEE", b"prenom.nom", b"x.rofl", b"screenshot", b"warnings", b"story"):
        assert secret not in raw and base64.b64encode(secret)[:-4] not in raw


def test_two_captures_of_one_game_share_an_identity_but_simulated_games_do_not():
    uid = [releve.uid_for(sid, {"replay": {"game_id": 7}}) for sid in ("a", "b")]
    assert uid[0] == uid[1]
    fake = [releve.uid_for(sid, {"simulated": True, "replay": {"game_id": 7}}) for sid in ("a", "b")]
    assert len({uid[0], *fake}) == 3 and releve.game_number({"simulated": True, "replay": {"game_id": 7}}) is None
    assert releve.uid_for("a", {}) != releve.uid_for("b", {})
    assert releve.game_number({"replay": {"file": "EUW1-7000000001.rofl"}}) == 7000000001


def test_no_player_name_ever_leaves_the_computer():
    """Des pseudos partout, y compris là où l'appli n'en met jamais : aucun ne doit partir."""
    names = ["MonPseudoSecret#EUW", "Rival Caché#1234", "김민수#KR1", "l'Été d'Ève#été", "x_DarkOne_x#EUW",
             "Lulu Fan 92#EUW", "Zoë#0001", "RegEx(.*)+[a]#EUW", "good#EUW", "Garen#EUW"]
    champs = ["Evelynn", "LeeSin", "Garen", "Darius", "Ahri", "Zed", "Jinx", "Caitlyn", "Thresh", "Lulu"]
    d = add_game(SID)
    players = [{"champion": c, "champion_name": names[1] if c == "Zed" else c, "name": n, "team": "blue" if i < 5 else "red",
                "me": i == 0, "tag": n.split("#")[1], "riotIdGameName": n.split("#")[0], "summonerName": n,
                "puuid": "puuid-secret", "kills": names[0], "position": names[2]}
               for i, (c, n) in enumerate(zip(champs, names))]
    others = ["AutreCompte#99", "NomDansLeJeu", "AncienPseudo"]
    still = {"x": [1.0], "y": [1.0], "inf": [0]}
    settings.write_json(os.path.join(d, "positions.json"), {
        "length": 60.0, "frames": 3, "champions": dict({c: still for c in champs}, **{names[0]: still}),
        "seen": dict({c: 1.0 for c in champs}, **{names[3]: 0.5}),
        "calibration": {"quality": 0.9, "note": names[4], "typical": {names[5]: 0.4, "Zed": 0.5}}})
    edit(d, "meta.json", lambda m: m.update({
        "players": players, "me": others[2], "mode": names[0], "game_version": names[1], "app_version": names[2],
        "players_source": names[3], "still_spans": [[1, 2], [names[0], 3]], "divers": names,
        "minimap": {"verified": True, "monitor": names[0], "candidates": names[1]}}))
    short = [n.split("#")[0] for n in names]
    settings.write_json(os.path.join(d, "live_final.json"), {
        "allPlayers": [{"riotIdGameName": others[1], "summonerName": others[1], "championName": "Zed", "level": 6,
                        "scores": {"kills": 1}},
                       {"riotIdGameName": short[1], "summonerName": names[1], "championName": "Lee Sin", "level": 5}],
        "events": {"Events": [
            {"EventName": "ChampionKill", "EventTime": 3.0, "KillerName": short[1], "VictimName": others[1],
             "Assisters": short, "KillerTeam": names[0]},
            {"EventName": "Ace", "EventTime": 4.0, "Acer": short[4], "AcingTeam": "ORDER"},
            {"EventName": "FirstBlood", "EventTime": 3.0, "Recipient": short[0]},
            {"EventName": "TurretKilled", "EventTime": 5.0, "KillerName": short[0], "TurretKilled": short[4]}]}})
    settings.write_json(os.path.join(d, "client_game.json"), {
        "participantIdentities": [{"participantId": 1, "player": {"gameName": "AutreCompte", "tagLine": "99"}}],
        "participants": [{"participantId": 1, "championId": 1, "stats": {"kills": 2, "kills2": names[0], "win": names[1]},
                          "summonerName": names[0]}]})
    settings.write_json(os.path.join(d, "client_timeline.json"), {"frames": [{
        "timestamp": 0, "participantFrames": {"1": {"participantId": 1, "name": names[0]}, names[1]: {"xp": 1}},
        "events": [{"timestamp": 1, "type": names[2], "killerName": names[3], "killerId": 1}]}]})
    doc, text = write(d, portrait=lambda c: PNG, my_name="MonAutreMoi#EUW")
    text = text.casefold()
    for n in names + others:
        assert n.casefold() not in text, n
        bare = n.split("#")[0].casefold()
        if bare != "garen":                                                # c'est aussi un champion
            assert bare not in text, bare
    assert "puuid" not in text and "monautremoi" not in text
    kill, _ace, _first, tower = doc["live"]["events"]
    assert kill["killer"] == "LeeSin" and kill["victim"] == "Zed" and "LeeSin" in kill["assisters"] and "target" not in tower
    assert [p["champion"] for p in doc["players"]] == champs and doc["players"][5]["champion_name"] == "Zed"


def test_a_champion_shown_under_a_players_name_goes_back_to_its_identifier():
    d = add_game(SID)
    edit(d, "analysis.json", lambda a: a["players"][1].update(champion_name="Rival Caché"))
    doc, text = write(d)
    assert doc["players"][1]["champion_name"] == "LeeSin" and "Rival" not in text


def test_nothing_leaves_if_a_name_is_still_there():
    d = add_game(SID)
    doc = releve.write(SID, d, nothing)
    doc["capture"]["oubli"] = "MonPseudoSecret"
    with pytest.raises(releve.ReleveError, match="rien n'a été envoyé"):
        releve.pack(doc, releve.names_of(d, None))


TOWER = "Turret_TChaos_L0_P3_511845594_0_1073742040"           # la forme des noms dans une vraie partie


def tower_kills_then_falls(d, tower, **player) -> None:
    """Une tourelle tue un champion, puis un joueur la détruit."""
    told = {"allPlayers": [{"summonerName": "Rival Caché", "championName": "Zed", "team": "CHAOS", **player}], "events": {"Events": [
        {"EventName": "ChampionKill", "EventTime": 1.0, "KillerName": tower, "VictimName": "Rival Caché", "Assisters": [tower]},
        {"EventName": "TurretKilled", "EventTime": 2.0, "KillerName": "Rival Caché", "TurretKilled": tower, "Assisters": []}]}}
    with open(os.path.join(d, "live_final.json"), "w", encoding="utf-8") as f:
        json.dump(told, f)


def test_a_tower_that_kills_then_falls_does_not_block_the_game():
    d = add_game(SID)
    tower_kills_then_falls(d, TOWER)
    assert TOWER not in releve.names_of(d, None) and "Rival Caché" in releve.names_of(d, None)
    doc, text = write(d)
    kill, fall = doc["live"]["events"]
    assert kill["killer"] is None and fall["target"] == TOWER and "Rival" not in text


def test_a_player_named_like_a_tower_is_still_protected():
    d = add_game(SID)
    tower_kills_then_falls(d, "Turret_Bob", summonerName="Turret_Bob")
    with pytest.raises(releve.ReleveError, match="rien n'a été envoyé"):
        write(d)


def test_a_name_made_of_digits_does_not_block_the_game():
    doc = {"players": [], "items": None, "tracks": {"gold": 12345}}
    assert releve.pack(doc, {"12345"})
    with pytest.raises(releve.ReleveError):
        releve.pack(dict(doc, mot="Mort de 12345."), {"12345"})


def test_a_capture_that_was_never_read_says_what_to_do():
    d = add_game(SID)
    os.remove(os.path.join(d, "tracks.json"))
    with pytest.raises(releve.ReleveError, match="relance l'analyse complète"):
        releve.write(SID, d, nothing)


def test_a_capture_of_the_very_first_version_still_leaves():
    """Ni durée, ni source du joueur choisi, ni version : on part de ce qui existe."""
    d = add_game(SID)
    edit(d, "tracks.json", lambda t: t.pop("length"))
    edit(d, "meta.json", lambda m: [m.pop(k) for k in ("length", "summary", "processed")])
    doc, _text = write(d)
    assert doc["capture"]["length"] == 2.0 and doc["players"][0]["champion"] == "Evelynn"


def test_the_file_is_the_same_every_time():
    d = add_game(SID)
    names = releve.names_of(d, None)
    assert releve.pack(releve.write(SID, d, nothing), names) == releve.pack(releve.write(SID, d, nothing), names)
    json.loads(gzip.decompress(releve.pack(releve.write(SID, d, nothing), names)))


# --------------------------------------------------------------------- runes
NAMES = {9923: {"name": "Déluge de lames", "key": "HailOfBlades"}, 8100: {"name": "Domination", "key": "Domination"},
         8000: {"name": "Précision", "key": "Precision"}, 8021: {"name": "Jeu de jambes", "key": "FleetFootwork"}}
RUNES = {"picks": [9923, 8143, 8140, 8106, 9104, 9111], "trees": [8100, 8000], "shards": [5005, 5008, 5001]}


def named(_meta):
    return {}, {}, NAMES


def test_runes_come_with_their_names():
    d = add_game(SID)
    edit(d, "analysis.json", lambda m: m["players"][0].update(runes=RUNES))
    doc, _text = write(d, named)
    assert doc["players"][0]["runes"] == RUNES and "runes" not in doc["players"][1]
    assert set(doc["runes"]) == {"9923", "8100", "8000"} and doc["runes"]["9923"]["key"] == "HailOfBlades"


def test_a_capture_made_before_runes_still_gets_the_keystone():
    """Le fichier du replay n'est plus là : il reste ce que le jeu en a dit, sans les pseudos."""
    d = add_game(SID)
    tree = lambda i: {"id": i, "displayName": "?"}                                            # noqa: E731
    settings.write_json(os.path.join(d, "live_final.json"), {"allPlayers": [
        {"championName": "Evelynn", "riotId": "MonPseudoSecret#EUW", "team": "ORDER",
         "runes": {"keystone": tree(9923), "primaryRuneTree": tree(8100), "secondaryRuneTree": tree(8000)}}]})
    doc, text = write(d, named)
    assert doc["players"][0]["runes"] == {"picks": [9923], "trees": [8100, 8000], "shards": []} and "MonPseudo" not in text


def test_a_player_named_like_a_rune_does_not_block_the_game():
    d = add_game(SID)
    edit(d, "analysis.json", lambda m: m["players"][0].update(runes=RUNES, name="Domination#EUW"))
    assert write(d, named)[0]["runes"]["8100"]["name"] == "Domination"


def test_a_disguised_champion_does_not_take_the_numbers_of_another():
    """Le jeu affiche Neeko déguisée, ou Viego dans un corps, sous le champion copié : le pseudo dit qui est qui."""
    names = {"Evelynn": "Une Ombre#EUW", "LeeSin": "Le Moine#1", "Neeko": "Cam Éléon#FR", "Tristana": "Petit Canon#EUW"}
    players = [{"champion": c, "name": n, "team": "blue" if i < 2 else "red", "me": not i} for i, (c, n) in enumerate(names.items())]

    def row(champ, cs, shown=None, **more):
        return dict({"rawChampionName": "game_character_displayname_%s" % (shown or champ), "riotIdGameName": names[champ].split("#")[0],
                     "level": 9, "scores": {"creepScore": cs, "kills": cs // 10}, "items": []}, **more)

    def live(t, shown, order=1):
        rows = [row("Evelynn", 20), row("LeeSin", 30), row("Neeko", 40, shown), row("Tristana", 90)]
        return {"t": t, "players": [{"champion": (r["rawChampionName"]).rsplit("_", 1)[-1], "name": r["riotIdGameName"], "level": r["level"],
                                     "scores": r["scores"], "items": []} for r in rows[::order]]}

    d = add_game(SID)
    edit(d, "meta.json", lambda m: m.update({"players": players, "me": names["Evelynn"]}))
    settings.write_json(os.path.join(d, "positions.json"), {"length": 60.0, "frames": 1, "seen": {}, "calibration": {},
                                                          "champions": {c: {"x": [1.0], "y": [1.0], "inf": [0]} for c in names}})
    with open(os.path.join(d, "live.jsonl"), "w", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(x) for x in (live(5, None), live(10, "Tristana"), live(15, "Tristana", -1), live(20, None))))
    settings.write_json(os.path.join(d, "live_final.json"), {
        "allPlayers": [row("Evelynn", 20), row("LeeSin", 30), row("Tristana", 90), row("Neeko", 40, "Tristana")],
        "events": {"Events": [{"EventName": "ChampionKill", "EventTime": 12.0, "KillerName": "Cam Éléon", "VictimName": "Petit Canon",
                               "Assisters": []}]}})
    told = releve.write(SID, d, nothing)["live"]
    assert {c: told["samples"]["champions"][c]["cs"] for c in names} == {
        "Evelynn": [20] * 4, "LeeSin": [30] * 4, "Neeko": [40] * 4, "Tristana": [90] * 4}
    assert (told["final"]["Neeko"]["cs"], told["final"]["Tristana"]["cs"]) == (40, 90)
    assert (told["events"][0]["killer"], told["events"][0]["victim"]) == ("Neeko", "Tristana")
