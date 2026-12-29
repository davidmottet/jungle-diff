"""La lecture d'un relevé : ce qui est accepté, ce qui est laissé de côté, ce qui est refusé, et avec quels mots."""
from __future__ import annotations

import copy
import gzip
import json
import os
import random
import re
import subprocess
import sys
import tracemalloc

import pytest

import partie
from analyse import releve, run

HERE = os.path.dirname(os.path.abspath(__file__))
PNG, JPEG = b"\x89PNG\r\n\x1a\n" + b"0" * 40, b"\xff\xd8\xff\xe0" + b"0" * 40


@pytest.fixture(scope="module")
def doc():
    """Un relevé complet : chronologie du client, données du jeu, bâtiments, images."""
    game = partie.LongGame(seed=4, minutes=11)
    out = partie.releve(game)
    n, champions = 133, [p["champion"] for p in game.players]
    out["buildings"] = {"times": [5.0 * i for i in range(n)], "pixels": [[60] * n for _ in range(30)]}
    out["live"] = {
        "events": [{"name": "ChampionKill", "t": k["t"], "killer": k["killer"], "victim": k["victim"], "assisters": k["assisters"]}
                   for k in game.kills],
        "final": {c: {"kills": 1, "deaths": 2, "assists": 3, "cs": 40, "level": 9, "items": [1001]} for c in champions},
        "samples": {"t": [5.0 * i for i in range(n)], "champions": {c: {
            "level": [1 + i // 15 for i in range(n)], "cs": [i // 2 for i in range(n)], "kills": [0] * n, "deaths": [0] * n,
            "assists": [0] * n, "dead": [0] * n, "items": [[0, []], [30, [[1001, 1, 300]]]]} for c in champions}}}
    out["map"] = releve.base64.b64encode(JPEG).decode()
    out["portraits"] = {"Evelynn": releve.base64.b64encode(PNG).decode()}
    return json.loads(json.dumps(out))


def refused(doc) -> releve.Refused:
    with pytest.raises(releve.Refused) as e:
        releve.check(doc)
    return e.value


def test_a_releve_survives_a_round_trip(doc):
    body = gzip.compress(json.dumps(doc).encode())
    clean = releve.read(body)
    assert clean == releve.read(json.dumps(doc).encode()) == releve.check(clean) == releve.read(releve.dump(clean))
    assert clean["map"] == JPEG and clean["portraits"] == {"Evelynn": PNG}
    light = releve.without_images(clean)
    assert light["map"] is None and light["portraits"] == {} and releve.read(releve.dump(light)) == light
    assert run.analyse(light) == run.analyse(clean)


def test_the_same_releve_always_gives_the_same_analysis(doc):
    clean = releve.check(doc)
    before = copy.deepcopy(clean)
    first = json.dumps(run.analyse(clean), sort_keys=True)
    assert clean == before                                            # l'analyse ne modifie pas ce qu'on lui donne
    assert json.dumps(run.analyse(releve.check(doc)), sort_keys=True) == first


def test_unknown_fields_are_left_out_and_missing_ones_are_fine(doc):
    more = copy.deepcopy(doc)
    more["nouveau"] = more["capture"]["nouveau"] = more["players"][0]["nouveau"] = {"secret": "Zorglub"}
    more["client"]["frames"][0]["nouveau"] = "Zorglub"
    assert releve.check(more) == releve.check(doc) and b"Zorglub" not in gzip.decompress(releve.dump(releve.check(more)))
    least = {k: doc[k] for k in ("format", "plugin", "uid", "created", "simulated", "players", "tracks")}
    least["capture"] = {"length": doc["capture"]["length"]}
    clean = releve.check(least)
    assert clean["me"] is clean["client"] is clean["live"] is clean["buildings"] is clean["map"] is None
    out = run.analyse(clean)
    assert out["analysis"]["sources"]["deaths"] == "minimap" and out["analysis"]["me"] is None


def test_another_version_gets_a_clear_answer(doc):
    old, new = refused(dict(doc, format=1)), refused(dict(doc, format=3))
    assert old.code == "plugin_old" and "mets le plugin à jour" in old.message
    assert new.code == "plugin_new" and "mets le site à jour" in new.message
    assert refused(dict(doc, format="2")).code == refused(dict(doc, format=True)).code == refused([]).code == "shape"


def test_the_same_game_can_be_told_to_someone_else(doc):
    clean = releve.check(doc)
    other = releve.with_me(clean, "LeeSin")
    assert other["me"] == {"champion": "LeeSin", "source": "choice"} and clean["me"]["champion"] == "Evelynn"
    a = run.analyse(other)
    assert a["analysis"]["me"]["team"] == "red" and a["meta"]["summary"]["champion"] == "LeeSin"
    assert releve.with_me(clean, None)["me"] is None
    with pytest.raises(releve.Refused):
        releve.with_me(clean, "Teemo")


@pytest.mark.parametrize("where, value", [
    (("uid",), "7000000001"), (("plugin",), "1.0 <b>"), (("created",), 12), (("order",), -1), (("simulated",), 1),
    (("players",), []), (("players", 0, "champion"), "../x"), (("players", 0, "team"), "green"),
    (("players", 0, "champion_name"), "Moi#EUW"), (("players", 1, "champion"), "Evelynn"), (("players", 0, "kills"), "9"),
    (("me",), {"champion": "Teemo", "source": "name"}), (("capture", "length"), 0), (("capture", "length"), 1e9),
    (("capture", "still_spans"), [[1]]), (("tracks", "champions"), {}), (("tracks", "champions", "Evelynn", "x"), [1.0]),
    (("tracks", "champions", "Evelynn", "x", 3), 1e9), (("tracks", "champions", "Evelynn", "x", 3), None),
    (("buildings", "pixels"), [[1]]), (("buildings", "times", 3), 1.0), (("live", "samples", "t", 2), 0.0),
    (("live", "events", 0, "name"), "Champion Kill !"), (("live", "samples", "champions", "Evelynn", "items"), [[5, []], [2, []]]),
    (("client", "champions"), {"1": "Evelynn"}), (("client", "frames", 0, "timestamp"), "0"),
    (("client", "participants", 0, "stats", "kills"), "Zorglub le grand"), (("items", "1001", "name"), "a\nb"),
    (("map",), "pas du base64 !"), (("map",), "AAAA"), (("portraits",), {"Teemo": None})])
def test_what_is_out_of_bounds_is_refused(doc, where, value):
    bad = copy.deepcopy(doc)
    node = bad
    for key in where[:-1]:
        node = node[key]
    node[where[-1]] = value
    e = refused(bad)
    assert e.message.endswith(".") and "Zorglub" not in e.message


def test_a_word_in_the_place_of_a_figure_costs_nothing_else(doc):
    """Un chiffre du client donné en toutes lettres est laissé de côté : le reste du débrief n'en souffre pas."""
    odd = copy.deepcopy(doc)
    odd["client"]["participants"][0]["stats"].update(visionScore="beaucoup", goldEarned=[1], kills={"x": 1, "y": 2})
    odd["client"]["frames"][3]["participantFrames"]["1"].update(totalGold="riche", position=None)
    clean = releve.check(odd)
    assert not {"visionScore", "goldEarned", "kills"} & set(clean["client"]["participants"][0]["stats"])
    assert clean["client"]["frames"][3]["participantFrames"]["1"]["position"] is None
    assert run.missing(run.analyse(clean)["analysis"]) == []


def test_a_hostile_body_is_stopped_early(doc):
    with pytest.raises(releve.Refused):
        releve.read(b"")
    for body in (b"\x1f\x8b\x08", gzip.compress(b"{}")[:-3], gzip.compress(b"{}") + b"x", b'{"format": NaN}', b"\xff\xfe",
                 b"[" * 100_000, b'{"format": 2, "format"'):
        with pytest.raises(releve.Refused):
            releve.read(body)
    bomb = gzip.compress(b" " * (releve.MAX_JSON * 3))
    tracemalloc.start()
    with pytest.raises(releve.Refused) as e:
        releve.read(bomb)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert e.value.code == "too_big" and peak < 3 * releve.MAX_JSON
    with pytest.raises(releve.Refused) as e:
        releve.read(b"[" + b"[]," * releve.MAX_NODES + b"[]]")
    assert e.value.code == "too_big"


def test_whatever_passes_the_control_can_be_analysed(doc):
    """Une valeur changée au hasard, 250 fois : soit le relevé est refusé, soit l'analyse aboutit et s'écrit en JSON."""
    rnd = random.Random(8)
    values = [None, -1, 0, 1, 7.5, 1e6, "", "x", [], {}, True, False]
    kept = 0
    for _ in range(250):
        bad = copy.deepcopy(doc)
        node = bad
        while True:
            key = rnd.choice(list(node) if isinstance(node, dict) else range(len(node)))
            if not isinstance(node[key], (dict, list)) or not node[key] or rnd.random() < 0.1:
                node[key] = rnd.choice(values)
                break
            node = node[key]
        try:
            clean = releve.check(bad)
        except releve.Refused:
            continue
        kept += 1
        json.dumps(run.analyse(clean), allow_nan=False)
    assert 40 <= kept <= 230, kept


def test_the_analysis_needs_nothing_but_python():
    """Ni bibliothèque d'images, ni réseau, ni fichier ouvert une fois les données du jeu chargées."""
    code = """
import builtins, sys
sys.path[:0] = [%r, %r]
for name in ("numpy", "cv2", "mss", "certifi", "jungledebrief", "socket", "ssl", "urllib.request", "http.client", "subprocess"):
    sys.modules[name] = None
import partie
from analyse import brief, releve, rules, run, style
doc = releve.check(partie.releve(partie.LongGame(seed=2, minutes=8)))
def closed(*a, **k): raise AssertionError("fichier ouvert : %%r" %% (a,))
builtins.open = closed
import io, os; io.open = os.open = closed
out = run.analyse(doc)
row = style.row("a", out["meta"], out["analysis"])
style.from_rows([row]); brief.payload("a", dict(out["meta"], status="done"), out["analysis"], []); rules.build()
""" % (os.path.dirname(os.path.dirname(HERE)), HERE)
    done = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_the_limits_are_written_in_the_documentation():
    path = os.path.join(os.path.dirname(os.path.dirname(HERE)), "docs", "RELEVE.md")
    if not os.path.exists(path):
        pytest.skip("la documentation est dans le dépôt complet")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert "**format %d**" % releve.FORMAT in text
    numbers = {int(re.sub(r"\D", "", n)) for n in re.findall(r"\d[\d\u202f\u00a0 ]*", text)}
    for limit in (releve.MAX_BODY // 2 ** 20, releve.MAX_JSON // 2 ** 20, releve.MAX_NODES, releve.MAX_FRAMES, releve.MAX_EVENTS,
                  releve.MAX_SAMPLES, releve.MAX_ITEMS, releve.MAX_HELD, releve.MAX_MAP // 1024, releve.MAX_PORTRAIT // 1024):
        assert limit in numbers, limit
