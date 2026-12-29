"""Refaire l'analyse d'une capture existante : sans les images, avec des données en plus, depuis une ancienne version."""
from __future__ import annotations

import json
import os

import pytest

from conftest import add_client_files, add_live_files, copy_session
from jungledebrief import __version__, pipeline, settings


def read(d, name):
    return settings.read_json(os.path.join(d, name))


def test_light_reanalysis_gives_the_same_debrief_as_the_full_one(sim_run, tmp_path):
    d = copy_session(sim_run, tmp_path)
    before = read(d, "analysis.json")
    after = pipeline.reanalyse(d)
    assert json.loads(json.dumps(after)) == before
    assert read(d, "analysis.json") == before and read(d, "meta.json")["status"] == "done"


def test_minimap_only_debrief_says_what_it_does_not_know(sim_run):
    a = read(sim_run["dir"], "analysis.json")
    assert a["app_version"] == __version__
    src = a["sources"]
    assert src["deaths"] == "minimap" and src["buildings"] == "minimap" and src["objectives"] is None
    assert src["client"] is False and src["live"] is False and src["gold"] is False and src["purchases"] is None
    moments = a["story"]["moments"]
    assert [m["kind"] for m in moments] == ["fight", "fight"] and all(m["exact"] is False for m in moments)
    first, second = (m["views"]["blue"] for m in moments)
    assert first["verdict"] == "good" and "probable" in first["title"]
    assert second["verdict"] == "bad" and second["case"] == "died_first"
    assert second["you"].startswith("D'après la minimap, tu meurs vers 6:0")
    assert all("mort probable" in e["text"] for e in second["events"][:2])
    # la tourelle du mid est vue tomber sur la minimap, à quelques secondes près
    tower = [k for k in moments[1]["marks"] if k["kind"] == "building"]
    assert len(tower) == 1 and abs(tower[0]["t"] - 400) <= 6 and "approximative" in second["events"][-1]["text"]
    eco = a["economy"]["blue"]
    assert set(eco["lead"]) == {"kills"} and eco["duel"] == {} and eco["tally"] == {"for": {}, "against": {"Tourelles": 1}}
    assert eco["items"]["hero"]["trips"] is None                    # pas d'achats sans données du jeu : rien d'inventé
    assert a["story"]["summary"]["blue"]["headline"].startswith("Défaite de 7:00.")
    assert read(sim_run["dir"], "facts.json")["buildings_detail"]["blue_1"]["status"] == "tombé"


def test_client_timeline_turns_guesses_into_facts(sim_run, tmp_path):
    d = copy_session(sim_run, tmp_path)
    add_client_files(d, sim_run["game"])
    a = pipeline.reanalyse(d)
    src = a["sources"]
    assert src["client"] is True and src["deaths"] == "events" and src["gold"] is True and src["purchases"] == "client"
    assert src["buildings"] == "events" and a["exact_deaths"] is True
    moments = a["story"]["moments"]
    assert [(m["t0"], m["kills"]) for m in moments] == [(232.0, {"blue": 1, "red": 0}), (362.0, {"blue": 0, "red": 2})]
    win, loss = moments[0]["views"]["blue"], moments[1]["views"]["blue"]
    assert win["case"] == "present" and "1 assistance" in win["you"] and win["gold"][1] > win["gold"][0]
    assert loss["case"] == "died_first" and loss["agency"] == "toi" and "1 contre 2" in loss["answer"]
    assert "sur le camp Raptors (la jungle adverse), par LeeSin avec Zed" in loss["you"]
    assert "Dragon infernal" in loss["title"] and "tourelle extérieure mid" in loss["title"]
    assert [k["kind"] for k in moments[1]["marks"]] == ["death", "death", "objective", "building"]
    s = a["story"]["summary"]["blue"]
    assert s["turn"]["good"] is False and s["turn"]["moments"] == [1] and s["chains"][0]["cost"][0] == "Dragon infernal"
    eco = a["economy"]["blue"]
    assert {"gold", "kills"} <= set(eco["lead"]) and {"gold", "cs", "xp"} <= set(eco["duel"])
    assert eco["lead"]["gold"]["v"][-1] < 0
    assert [t["t"] for t in eco["items"]["hero"]["trips"]] == [4.0, 377.0]
    assert eco["tally"] == {"for": {}, "against": {"Dragon": 1, "Tourelles": 1}}
    assert any(n["type"] == "unspent" and "6:02" in n["texte"] for n in eco["notes"])
    # la mort d'Evelynn, cachée sous une autre icône, est recalée sur l'endroit donné par le jeu
    track = read(d, "tracks.json")["champions"]["Evelynn"]
    assert abs(track["x"][362] - 7925) <= 5 and abs(track["y"][362] - 9464) <= 5
    facts = read(d, "facts.json")
    assert facts["sources"]["client"] is True and facts["offset"] == 0.0 and len(facts["kills"]) == 3
    assert read(d, "meta.json")["summary"]["win"] is False


def test_live_game_data_gives_items_and_exact_kills(sim_run, tmp_path):
    d = copy_session(sim_run, tmp_path)
    add_live_files(d, sim_run["game"])
    a = pipeline.reanalyse(d)
    src = a["sources"]
    assert src["live"] is True and src["live_items"] is True and src["client"] is False
    assert src["deaths"] == "events" and src["gold"] is False and src["purchases"] == "live"
    eco = a["economy"]["blue"]
    assert {"items", "kills"} <= set(eco["lead"]) and "gold" not in eco["lead"]
    assert {"items", "cs"} <= set(eco["duel"]) and eco["items"]["hero"]["approx"] is True
    assert [round(t["t"]) for t in eco["items"]["hero"]["trips"]] == [5, 380]        # à 5 s près
    loss = a["story"]["moments"][1]["views"]["blue"]
    assert loss["case"] == "died_first" and any("Niveau 5 pour toi, 6 pour LeeSin" in f for f in loss["facts"])


def test_reanalysis_twice_changes_nothing(sim_run, tmp_path):
    d = copy_session(sim_run, tmp_path)
    add_client_files(d, sim_run["game"])
    first = json.loads(json.dumps(pipeline.reanalyse(d)))
    tracks = read(d, "tracks.json")
    second = json.loads(json.dumps(pipeline.reanalyse(d)))
    assert first == second and read(d, "tracks.json") == tracks        # le recalage des morts ne dérive pas


def test_reanalysis_without_images_and_full_analysis_needs_them(sim_run, tmp_path):
    d = copy_session(sim_run, tmp_path, frames=False)
    assert not os.path.exists(os.path.join(d, "frames"))
    assert pipeline.reanalyse(d)["story"]["moments"]
    with pytest.raises(pipeline.PipelineError):
        pipeline.process(d)
    os.remove(os.path.join(d, "tracks.json"))
    with pytest.raises(pipeline.PipelineError) as err:
        pipeline.reanalyse(d)
    assert "relance l'analyse complète" in str(err.value)


def test_a_debrief_made_by_the_first_version_can_be_reanalysed(sim_run, tmp_path):
    d = copy_session(sim_run, tmp_path, frames=False)
    old = read(d, "analysis.json")
    for key in ("story", "economy", "sources", "app_version", "final_stats", "detection_warnings"):
        old.pop(key, None)
    old["warnings"] = ["Avertissement de l'ancienne version."]
    settings.write_json(os.path.join(d, "analysis.json"), old)
    for name in ("structs.json", "facts.json"):
        os.remove(os.path.join(d, name))
    a = pipeline.reanalyse(d)
    assert a["app_version"] == __version__ and len(a["story"]["moments"]) == 2
    assert a["sources"]["buildings"] is None                         # pas de relevé des tourelles dans cette capture
    assert a["warnings"][0] == "Avertissement de l'ancienne version."
    assert a["economy"]["blue"]["tally"] is None
    assert "tourelle" not in a["story"]["moments"][1]["views"]["blue"]["title"]
    # et relancée une deuxième fois, l'avertissement n'est pas dupliqué
    assert pipeline.reanalyse(d)["warnings"] == a["warnings"]


def test_a_broken_client_file_does_not_block_the_debrief(sim_run, tmp_path):
    d = copy_session(sim_run, tmp_path, frames=False)
    add_client_files(d, sim_run["game"])
    with open(os.path.join(d, "client_timeline.json"), "w", encoding="utf-8") as f:
        f.write('{"frames": [{"timestamp": "pas un nombre", "participantFrames": 3}, 7]}')
    a = pipeline.reanalyse(d)
    assert a["sources"]["client"] is False and a["sources"]["deaths"] == "minimap"
    assert len(a["story"]["moments"]) == 2


# ---------------------------------------------------------------------------
# Une étape ajoutée en 0.2 qui plante ne doit pas emporter tout le débrief
# ---------------------------------------------------------------------------

def _boom(*_a, **_k):
    raise ValueError("forme inattendue")


def _log_into(lines):
    return lambda message: lines.append(message)


def test_a_failing_story_still_gives_the_rest_of_the_debrief(sim_run, tmp_path, monkeypatch):
    from jungledebrief import story
    d = copy_session(sim_run, tmp_path)
    add_client_files(d, sim_run["game"])
    monkeypatch.setattr(story, "build", _boom)
    lines = []
    a = pipeline.reanalyse(d, log=_log_into(lines))
    assert a["story"] is None and a["story_error"] == "ValueError : forme inattendue"
    assert any("moments clés n'ont pas pu être calculés" in w for w in a["warnings"])
    assert a["economy"]["blue"]["lead"]["gold"] and a["junglers"]["blue"] == "Evelynn"       # le reste est là
    assert read(d, "meta.json")["status"] == "done" and read(d, "analysis.json")["story"] is None
    trace = [m for m in lines if m.startswith("Moments clés : échec")]
    assert len(trace) == 1 and "Traceback" in trace[0] and "ValueError: forme inattendue" in trace[0]


def test_a_less_complete_result_never_replaces_the_old_one(sim_run, tmp_path, monkeypatch):
    from jungledebrief import story
    d = copy_session(sim_run, tmp_path)
    names = ("analysis.json", "meta.json", "tracks.json", "facts.json")
    before = {n: open(os.path.join(d, n), "rb").read() for n in names}
    monkeypatch.setattr(story, "build", _boom)
    with pytest.raises(pipeline.PipelineError) as err:
        pipeline.reanalyse(d, keep_better=True)
    assert "moins complète" in str(err.value)
    assert before == {n: open(os.path.join(d, n), "rb").read() for n in names}


def test_a_failing_economy_still_gives_the_key_moments(sim_run, tmp_path, monkeypatch):
    from jungledebrief import economy
    d = copy_session(sim_run, tmp_path)
    monkeypatch.setattr(economy, "build", _boom)
    a = pipeline.reanalyse(d)
    assert a["economy"] is None and a["economy_error"].startswith("ValueError")
    assert len(a["story"]["moments"]) == 2 and any("Or, farm et objets" in w for w in a["warnings"])


def test_unreadable_game_data_falls_back_to_the_minimap(sim_run, tmp_path, monkeypatch):
    from jungledebrief import gamedata
    d = copy_session(sim_run, tmp_path)
    add_client_files(d, sim_run["game"])
    monkeypatch.setattr(gamedata, "collect", _boom)
    lines = []
    a = pipeline.reanalyse(d, log=_log_into(lines))
    src = a["sources"]
    assert src["client"] is False and src["deaths"] == "minimap" and src["gold"] is False
    assert src["buildings"] == "minimap"                                  # les tourelles vues sur la minimap restent
    assert any("s'appuie sur la minimap seule" in w for w in a["warnings"])
    assert len(a["story"]["moments"]) == 2 and a["economy"]["blue"] is not None
    assert any(m.startswith("Lecture des données de la partie : échec") for m in lines)


def test_a_failing_tower_reading_is_dropped_and_said(sim_run, tmp_path, monkeypatch):
    from jungledebrief import buildings
    d = copy_session(sim_run, tmp_path)
    monkeypatch.setattr(buildings, "falls", _boom)
    a = pipeline.reanalyse(d)
    assert a["sources"]["buildings"] is None and any("tourelles n'ont pas pu être lues" in w for w in a["warnings"])
    assert all(not [k for k in m["marks"] if k["kind"] == "building"] for m in a["story"]["moments"])


def test_game_events_that_break_the_jungle_reading_are_set_aside(sim_run, tmp_path, monkeypatch):
    from jungledebrief import jungle
    d = copy_session(sim_run, tmp_path)
    add_client_files(d, sim_run["game"])
    real = jungle.analyse

    def picky(players, tracks, length, kills=None, objectives=None):
        if kills is not None or objectives is not None:
            raise KeyError("killerId")
        return real(players, tracks, length)

    monkeypatch.setattr(jungle, "analyse", picky)
    a = pipeline.reanalyse(d)
    assert a["sources"]["deaths"] == "minimap" and a["exact_deaths"] is False
    assert any("événements du jeu" in w and "déduites de la minimap" in w for w in a["warnings"])
    assert a["sources"]["gold"] is True and len(a["story"]["moments"]) >= 2        # l'or du client reste utilisable
