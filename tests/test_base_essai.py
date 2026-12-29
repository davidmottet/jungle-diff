"""La base d'essai : deux points de vue par partie, aucun pseudo, et les débriefs d'origine jamais modifiés."""
from __future__ import annotations

import collections
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys

import pytest

from simulation import fake_ddragon
from analyse import releve as reader, run
from jungledebrief import releve, settings, sim

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "outils"))
import base_essai                                                   # noqa: E402

SECRET = "Zorglub"                      # présent dans tous les pseudos des débriefs « réels » de ces tests
ME, RIVAL, OTHER_RIVAL = SECRET + "Moi", SECRET + " Rivâl", SECRET + "Autre"


def rows(path) -> list[tuple[str, dict]]:
    with gzip.open(str(path)) as f:
        return [(r["compte"], r["partie"]) for r in map(json.loads, f)]


_read: dict = {}


def told(package: dict) -> dict:
    """Ce relevé une fois analysé, comme le fera le site : {releve, meta, analysis, tracks…}."""
    key = (package["uid"], json.dumps(package["me"]))
    if key not in _read:
        _read[key] = run.analyse(reader.check(json.loads(json.dumps(package))))
    return dict(_read[key], releve=package)


def views_of(path) -> list[tuple[str, dict]]:
    return [(account, told(p)) for account, p in rows(path) if p]


def by_game(path) -> dict[str, dict[str, dict]]:
    out: dict = collections.defaultdict(dict)
    for account, package in rows(path):
        if package:
            out[package["uid"]][account] = told(package)
    return out


def check_mirror(mine: dict, theirs: dict) -> None:
    """La même partie racontée par les deux junglers : tout ce qui dépend du point de vue est inversé."""
    a, b = mine["analysis"], theirs["analysis"]
    ta, tb = a["me"]["team"], b["me"]["team"]
    same = [{k: v for k, v in view["releve"].items() if k != "me"} for view in (mine, theirs)]
    assert same[0] == same[1] and mine["tracks"] == theirs["tracks"]         # le même relevé, vu par deux joueurs
    assert {ta, tb} == {"blue", "red"} and b["me"]["champion"] == a["scoreboard"]["teams"][ta]["rival"]
    assert [p["champion"] for p in b["players"] if p["me"]] == [b["me"]["champion"]]
    assert a["me"]["champion"] == b["scoreboard"]["teams"][tb]["rival"] == b["scoreboard"]["teams"][ta]["hero"]
    assert mine["meta"]["summary"]["champion"] == a["me"]["champion"]
    assert theirs["meta"]["summary"]["champion"] == b["me"]["champion"]
    won, lost = mine["meta"]["summary"]["win"], theirs["meta"]["summary"]["win"]
    assert {won, lost} == {True, False}
    lead_a, lead_b = a["economy"][ta]["lead"]["gold"]["v"], b["economy"][tb]["lead"]["gold"]["v"]
    assert lead_a == [-v for v in lead_b] and any(lead_a)
    duel_a, duel_b = a["economy"][ta]["duel"]["gold"], b["economy"][tb]["duel"]["gold"]
    assert (duel_a["hero"], duel_a["rival"]) == (duel_b["rival"], duel_b["hero"])
    jungle_a, jungle_b = ([d for d in x["lineup"]["teams"][t]["duels"] if d["role"] == "JUNGLE"][0]
                          for x, t in ((a, ta), (b, tb)))
    assert (jungle_a["us"], jungle_a["them"]) == (jungle_b["them"], jungle_b["us"])
    assert len(a["story"]["moments"]) == len(b["story"]["moments"]) > 0
    flip = {"good": "bad", "bad": "good", "even": "even"}
    for m, n in zip(a["story"]["moments"], b["story"]["moments"]):
        assert m["t0"] == n["t0"] and n["views"][tb]["verdict"] == flip[m["views"][ta]["verdict"]]
        assert n["views"][tb]["swing"] == -m["views"][ta]["swing"]


def tree(folder) -> dict:
    """Tout ce qu'il y a dans un dossier : contenu, date et droits de chaque fichier."""
    out = {}
    for d, _dirs, files in os.walk(str(folder)):
        for name in files + ["."]:
            path = os.path.join(d, name)
            s = os.stat(path)
            data = b"" if name == "." else open(path, "rb").read()
            out[path] = (hashlib.sha256(data).hexdigest(), s.st_mtime_ns, s.st_mode)
    return out


# ------------------------------------------------------------ parties fabriquées
@pytest.fixture(scope="module")
def made(tmp_path_factory):
    out = tmp_path_factory.mktemp("essai")
    old, os.environ["JUNGLEDEBRIEF_HOME"] = os.environ.get("JUNGLEDEBRIEF_HOME"), str(out / "home")
    try:
        code = base_essai.main(["--fabriquees", "8", "--sortie", str(out / "essai.jsonl.gz"), "--copies",
                                str(out / "copies")])
    finally:
        os.environ.pop("JUNGLEDEBRIEF_HOME")
        if old is not None:
            os.environ["JUNGLEDEBRIEF_HOME"] = old
    assert code == 0
    return out


def test_made_accounts(made):
    found = collections.Counter(account for account, _ in rows(made / "essai.jsonl.gz"))
    assert found == {"joueur": 8, "adverse-01": 4, "adverse-02": 2, "adverse-03": 1, "adverse-04": 1, "autre-role": 2,
                     "vide": 1}
    assert [p for account, p in rows(made / "essai.jsonl.gz") if account == "vide"] == [None]
    # avec 20 parties : un adversaire croisé 8 fois, un autre 3 fois
    assert sorted(collections.Counter(base_essai.RIVALS).values())[-2:] == [3, 8] and len(base_essai.RIVALS) == 20


def test_made_games_are_varied(made):
    mine = [p for account, p in views_of(made / "essai.jsonl.gz") if account == "joueur"]
    assert len({p["analysis"]["me"]["champion"] for p in mine}) >= 3
    assert {p["meta"]["summary"]["win"] for p in mine} == {True, False, None}
    assert {p["analysis"]["me"]["team"] for p in mine} == {"blue", "red"}
    assert len({p["analysis"]["length"] for p in mine}) == 8
    roles = [p["analysis"]["lineup"]["roles"][p["analysis"]["me"]["champion"]] for p in mine]
    assert collections.Counter(roles) == {"JUNGLE": 7, "MIDDLE": 1}
    others = [p for account, p in views_of(made / "essai.jsonl.gz") if account == "autre-role"]
    assert {p["analysis"]["lineup"]["roles"][p["analysis"]["me"]["champion"]] for p in others} == {"BOTTOM"}
    assert all(p["releve"]["simulated"] and p["releve"]["map"] and len(p["releve"]["portraits"]) == 10 for p in mine + others)


def test_both_junglers_tell_opposite_stories(made):
    checked = 0
    for views in by_game(made / "essai.jsonl.gz").values():
        foe = [p for account, p in views.items() if account.startswith("adverse-")]
        assert "joueur" in views and len(foe) == 1
        me = views["joueur"]["analysis"]["me"]["champion"]
        if views["joueur"]["analysis"]["sources"]["client"] and \
                views["joueur"]["analysis"]["lineup"]["roles"][me] == "JUNGLE":
            check_mirror(views["joueur"], foe[0])
            checked += 1
    assert checked == 6                 # huit parties, dont une sans données du client et une jouée au mid


def test_made_games_are_always_the_same(tmp_path):
    for name in "ab":
        assert base_essai.main(["--fabriquees", "2", "--sortie", str(tmp_path / name)]) == 0
    assert (tmp_path / "a").read_bytes() == (tmp_path / "b").read_bytes()


# ------------------------------------------------------------ vrais débriefs
def real(sids: list[str], rivals: list[str], my_role: str = "JUNGLE") -> str:
    """Des débriefs « réels » dans le dossier de l'appli : pas simulés, avec des pseudos partout et des images."""
    fake_ddragon(portraits=True, names={"LeeSin": "Lee Sin"})
    root = settings.sessions_dir()
    for i, (sid, rival) in enumerate(zip(sids, rivals)):
        made = os.path.join(root, ".fabrique")
        os.makedirs(made)
        base_essai.fabricate(made, 1)
        d = os.path.join(root, sid)
        shutil.move(glob.glob(made + "/2*")[0], d)
        shutil.rmtree(made)
        analysis, meta = (settings.read_json(os.path.join(d, n)) for n in ("analysis.json", "meta.json"))
        team = analysis["me"]["team"]
        me = [p for p in analysis["players"] if p["team"] == team and p["position"] == my_role][0]
        for k, p in enumerate(analysis["players"]):
            p.pop("champion_name", None)
            p["champion_name"] = "Lee Sin" if p["champion"] == "LeeSin" else p["champion"]
            p.update(name="%sInvite%d%d" % (SECRET, i, k), tag="ZTAG", me=p is me, puuid=SECRET + "-puuid-%d" % k)
            if p["position"] == "JUNGLE" and p["team"] != team:
                p["name"] = rival
        me["name"] = ME
        analysis["me"].update(champion=me["champion"], team=team)
        meta.update(simulated=False, me=ME, ddragon_version="16.24.1", players=analysis["players"], id=sid, replay={
            "game_id": 5000000000 + i, "file": "EUW1-%d.rofl" % (5000000000 + i),
            "path": "/Users/%s/EUW1.rofl" % SECRET, "players": analysis["players"]})
        meta["summary"]["name"] = ME
        analysis["warnings"].append("Une phrase qui cite %s et %s#ZTAG." % (rival, ME))
        analysis["detection_warnings"] = ["Une phrase qui cite %s." % rival]
        game = settings.read_json(os.path.join(d, "client_game.json"))
        for who, p in zip(game["participantIdentities"], analysis["players"]):
            who["player"] = {"gameName": p["name"], "tagLine": "ZTAG", "summonerName": p["name"]}
        settings.write_json(os.path.join(d, "client_game.json"), game)
        settings.write_json(os.path.join(d, "live_final.json"), {"allPlayers": [
            {"riotId": p["name"] + "#ZTAG", "championName": p["champion"]} for p in analysis["players"]]})
        settings.write_json(os.path.join(d, "analysis.json"), analysis)
        settings.write_json(os.path.join(d, "meta.json"), meta)
        settings.write_json(os.path.join(d, "sent.json"), {"site": "https://exemple.org", "id": SECRET})
        with open(os.path.join(d, "log.txt"), "w", encoding="utf-8") as f:
            f.write("Bonjour " + ME)
        for name in ("screenshot.jpg", "frames/000001.jpg"):
            os.makedirs(os.path.dirname(os.path.join(d, name)), exist_ok=True)
            with open(os.path.join(d, name), "wb") as f:
                f.write(b"\xff\xd8\xffIMAGE")
    settings.save_config({"me": ME})
    return root


def test_real_debriefs(app_home, tmp_path, capsys):
    sids = ["20260301-200000", "20260302-200000", "20260303-200000"]
    root = real(sids, [RIVAL, OTHER_RIVAL, RIVAL.upper()])
    shutil.copytree(os.path.join(root, sids[1]), os.path.join(root, "20260304-200000"))       # capturée à nouveau
    shutil.copytree(os.path.join(root, sids[0]), os.path.join(root, "20260305-200000"))       # personne n'est choisi
    settings.write_json(os.path.join(root, "20260305-200000", "meta.json"), dict(
        settings.read_json(os.path.join(root, sids[0], "meta.json")), replay={"game_id": 42},
        players=[dict(p, me=False) for p in settings.read_json(os.path.join(root, sids[0], "meta.json"))["players"]]))
    os.makedirs(os.path.join(root, "20260306-200000"))
    shutil.copytree(os.path.join(root, sids[0]), os.path.join(root, "20260307-200000"))       # analyse abîmée
    settings.write_json(os.path.join(root, "20260307-200000", "meta.json"), dict(
        settings.read_json(os.path.join(root, sids[0], "meta.json")), replay={"game_id": 43}))
    with open(os.path.join(root, "20260307-200000", "analysis.json"), "w") as f:
        f.write('{"players": [')
    before = tree(app_home)
    out = tmp_path / "essai.jsonl.gz"
    assert base_essai.main(["--sortie", str(out), "--copies", str(tmp_path / "copies")]) == 0
    assert tree(app_home) == before                             # ni débrief, ni réglage, ni image touchés

    assert stat.S_IMODE(os.stat(str(out)).st_mode) == 0o600
    found = collections.Counter(account for account, _ in rows(out))
    assert found == {"joueur": 3, "adverse-01": 2, "adverse-02": 1}          # le même pseudo deux fois : un compte
    text = gzip.decompress(out.read_bytes()).decode("utf-8")
    assert SECRET.casefold() not in text.casefold() and "ZTAG" not in text and "Users" not in text
    assert "Une phrase qui cite" not in text                    # aucune phrase ne part : rien que des mesures
    # le numéro de la partie chez Riot mène aux dix joueurs : il n'y est ni en clair, ni sous une empreinte devinable
    assert not re.search(r"(?<!\d)500000000\d", text) and [p["order"] for _, p in rows(out)] == [2, 2, 4, 4, 3, 3]
    assert not {releve.uid_for("", {"replay": {"game_id": 5000000000 + i}}) for i in range(3)} & set(by_game(out))
    for views in by_game(out).values():
        assert all(not p["releve"]["simulated"] and len(p["releve"]["portraits"]) == 10 for p in views.values())
        check_mirror(views["joueur"], [p for account, p in views.items() if account != "joueur"][0])

    said = capsys.readouterr()
    assert SECRET.casefold() not in (said.out + said.err).casefold()
    for sid, why in ((sids[1], "capturée à nouveau"), ("20260305-200000", "personne n'est choisi"),
                     ("20260306-200000", "illisible"), ("20260307-200000", "illisible")):
        assert any(sid in line and why in line for line in said.out.splitlines()), (sid, why)

    copies = sorted(os.listdir(str(tmp_path / "copies" / "sessions")))
    assert copies == [sids[0], sids[2], "20260304-200000", "20260307-200000"]
    kept = os.listdir(str(tmp_path / "copies" / "sessions" / sids[0]))
    assert "analysis.json" in kept and "map.jpg" in kept
    assert not {"frames", "screenshot.jpg", "sent.json"} & set(kept)
    assert sorted(os.listdir(str(tmp_path / "copies"))) == ["sessions"]      # surtout pas le lien vers le vrai site


def test_a_player_who_was_not_jungling(tmp_path, capsys):
    real(["20260301-200000"], [RIVAL], my_role="TOP")
    out = tmp_path / "essai"
    assert base_essai.main(["--sortie", str(out)]) == 0
    (_, mine), (account, theirs) = views_of(out)
    assert mine["analysis"]["lineup"]["roles"][mine["analysis"]["me"]["champion"]] == "TOP"
    assert account == "adverse-01"
    assert theirs["analysis"]["lineup"]["roles"][theirs["analysis"]["me"]["champion"]] == "JUNGLE"
    assert mine["analysis"]["me"]["team"] != theirs["analysis"]["me"]["team"]
    assert "n'y était pas jungler" in capsys.readouterr().out


def test_old_debriefs_are_taken_and_failures_are_told(tmp_path, monkeypatch, capsys):
    root = real(["20260301-200000", "20260302-200000"], [RIVAL, OTHER_RIVAL])
    path = os.path.join(root, "20260301-200000", "analysis.json")
    old = settings.read_json(path)
    for key in ("lineup", "scoreboard", "app_version"):
        old.pop(key)                                            # un débrief fait par une vieille version
    settings.write_json(path, old)
    work = releve.pack

    def fails_for_the_second(doc, names):
        if doc["order"] == 2 and doc["me"]["source"] == "choice":
            raise KeyError(OTHER_RIVAL)                         # une erreur qui cite un pseudo
        return work(doc, names)
    monkeypatch.setattr(releve, "pack", fails_for_the_second)
    out = tmp_path / "essai"
    assert base_essai.main(["--sortie", str(out)]) == 0
    assert [(account, p["order"]) for account, p in rows(out)] == [
        ("joueur", 1), ("adverse-01", 1), ("joueur", 2)]
    assert views_of(out)[0][1]["analysis"]["lineup"]
    said = capsys.readouterr().out
    assert "20260302-200000  adverse-02 : erreur KeyError" in said and SECRET not in said


def test_nothing_leaves_if_a_name_remains(tmp_path, monkeypatch, capsys):
    """Le dernier contrôle de l'envoi au site s'applique ici aussi."""
    real(["20260301-200000"], [RIVAL])
    monkeypatch.setattr(releve, "_word", lambda value, pattern=None: ME)
    out = tmp_path / "essai"
    assert base_essai.main(["--sortie", str(out)]) == base_essai.NOTHING
    assert os.listdir(str(tmp_path)) == ["home"] and "Un pseudo n'a pas pu être retiré" in capsys.readouterr().out


def test_without_debriefs(tmp_path, capsys):
    out = tmp_path / "essai"
    assert base_essai.main(["--sortie", str(out)]) == base_essai.NOTHING
    said = capsys.readouterr().out
    assert "Aucun débrief réel" in said and "--fabriquees 20" in said and not out.exists()
    sim_only = tmp_path / "autre" / "20260301-200000"
    sim_only.mkdir(parents=True)
    settings.write_json(str(sim_only / "meta.json"), {"status": "done", "simulated": True})
    assert base_essai.main(["--sortie", str(out), "--debriefs", str(tmp_path / "autre")]) == base_essai.NOTHING
    assert "partie simulée" in capsys.readouterr().out


def test_only_the_latest_games(tmp_path):
    for i in range(3):
        d = tmp_path / ("2026030%d-200000" % i)
        d.mkdir()
        settings.write_json(str(d / "meta.json"), {
            "status": "done", "players": [{"me": True}], "replay": {"game_id": i + 1}})
    kept, skipped = base_essai.sources(str(tmp_path), 2)
    assert kept == ["20260301-200000", "20260302-200000"] and "plus ancienne" in skipped[0][1]


def test_ranks_follow_the_game_number(tmp_path):
    for sid, number in (("a", 30), ("b", 10), ("c", None)):     # « b » a été jouée avant « a », et capturée après
        (tmp_path / sid).mkdir()
        settings.write_json(str(tmp_path / sid / "meta.json"), {"replay": {"game_id": number}})
    assert base_essai.ranks(str(tmp_path), ["a", "b", "c"]) == {"b": 1, "a": 2}


def test_who_is_who():
    who = base_essai.Opponents()
    first = who.account({"name": "Un Rival", "tag": "EUW"})
    assert who.account({"name": "unrival#euw"}) == first == who.account({"name": "UN RIVAL"}) == "adverse-01"
    second = who.account({"name": "Un Rival", "tag": "1234"})   # même nom, autre tag : quelqu'un d'autre
    assert second == "adverse-02" and who.account({"name": "Un Rival#1234"}) == second
    assert who.account({"name": "Un Rival"}) == "adverse-03"    # sans tag, on ne peut plus savoir lequel
    assert who.account({"name": "Riv\u00e2l"}) == who.account({"name": "Riva\u0302l"})        # « â » écrit de deux façons
    assert who.account({"name": ""}) != who.account({})         # sans nom, jamais deux fois le même compte


# ------------------------------------------------------------ où l'on écrit
def test_git_must_ignore_the_output(tmp_path, capsys):
    repo = tmp_path / "depot"
    (repo / "sous").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text("*.jsonl.gz\ncopies/\n")
    assert base_essai.refused_by_git(str(repo / "sous" / "essai.json"))
    assert base_essai.refused_by_git(str(repo / "autres" / "x"))
    assert not base_essai.refused_by_git(str(repo / "sous" / "a.jsonl.gz"))
    assert not base_essai.refused_by_git(str(repo / "copies" / "sessions"))
    assert not base_essai.refused_by_git(str(tmp_path / "essai.json"))
    (tmp_path / "raccourci").symlink_to(repo / "sous")
    assert base_essai.refused_by_git(str(tmp_path / "raccourci" / "essai.json"))
    for options in (["--sortie", str(repo / "essai.json")],
                    ["--sortie", str(tmp_path / "e"), "--copies", str(repo / "debriefs")]):
        with pytest.raises(SystemExit):
            base_essai.main(["--fabriquees", "1"] + options)
        assert "pourraient être publiées" in capsys.readouterr().err
    assert not (tmp_path / "e").exists()


@pytest.mark.skipif(not os.path.exists(os.path.join(ROOT, ".git")), reason="paquet sans git")
def test_the_default_output_is_ignored():
    assert not base_essai.refused_by_git(base_essai.OUTPUT)
    assert not base_essai.refused_by_git(base_essai.OUTPUT + "abc.jsonl.gz")          # le fichier en cours d'écriture


def test_copies_never_replace_your_own_debriefs(tmp_path):
    root, home = tmp_path / "source", tmp_path / "appli"
    for sid in ("a1", "b2"):
        (root / sid).mkdir(parents=True)
        (root / sid / "meta.json").write_text("{}")
    (home / "sessions" / "b2").mkdir(parents=True)
    (home / "sessions" / "b2" / "a-moi").write_text("")
    assert base_essai.copy_sessions(str(root), ["a1", "b2"], str(home)) == (1, 1)
    assert os.listdir(str(home / "sessions" / "b2")) == ["a-moi"]
    assert base_essai.copy_sessions(str(root), ["b2"], str(home)) == (0, 1)      # a1 venait d'une copie : elle repart
    assert os.listdir(str(home / "sessions")) == ["b2"]
    with pytest.raises(SystemExit):
        base_essai.main(["--debriefs", str(home), "--copies", str(home), "--sortie", str(tmp_path / "x")])


def test_the_simulator_knows_every_made_champion():
    import random
    for i in range(20):
        players = base_essai._made_players(random.Random(i), i)
        assert {p["champion"] for p in players} == set(sim.CHAMPION_KEYS) and sum(p["me"] for p in players) == 1
        assert collections.Counter(p["team"] for p in players) == {"blue": 5, "red": 5}
