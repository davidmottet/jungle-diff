"""Refaire l'analyse d'une capture existante : sans les images, avec des données en plus, depuis une ancienne version."""
from __future__ import annotations

import json
import os

import pytest

from simulation import add_client_files, add_live_files, copy_session
from analyse import __version__
from jungledebrief import pipeline, pont, settings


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
    os.remove(os.path.join(d, "positions.json"))
    os.remove(os.path.join(d, "tracks.json"))
    with pytest.raises(pipeline.PipelineError) as err:
        pipeline.reanalyse(d)
    assert "relance l'analyse complète" in str(err.value)


def test_a_debrief_made_by_the_first_version_can_be_reanalysed(sim_run, tmp_path):
    d = copy_session(sim_run, tmp_path, frames=False)
    old = read(d, "analysis.json")
    for key in ("story", "economy", "sources", "app_version", "final_stats", "detection_warnings"):
        old.pop(key, None)
    old["warnings"] = ["La phrase de l'ancienne version."]
    old["calibration"]["quality"] = 0.41
    settings.write_json(os.path.join(d, "analysis.json"), old)
    for name in ("positions.json", "structs.json", "facts.json"):          # rien de tout ça en 0.1
        os.remove(os.path.join(d, name))
    a = pipeline.reanalyse(d)
    assert a["app_version"] == __version__ and len(a["story"]["moments"]) == 2
    assert a["sources"]["buildings"] is None                         # pas de relevé des tourelles dans cette capture
    # la mise en garde est refaite à partir de ce qui a été mesuré, avec les mots d'aujourd'hui
    assert a["warnings"][0].startswith("Les icônes des champions ont été mal reconnues (qualité 0.41")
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


def test_a_failed_analysis_leaves_the_debrief_as_it_was(sim_run, tmp_path, monkeypatch):
    """Le disque se remplit au milieu de l'écriture : l'ancien débrief est remis en place, entier."""
    d = copy_session(sim_run, tmp_path)
    names = ("analysis.json", "meta.json", "tracks.json", "facts.json")
    before = {n: open(os.path.join(d, n), "rb").read() for n in names}
    real = settings.write_json

    def full_disk(path, data):
        if path.endswith("analysis.json"):
            raise OSError("disque plein")
        real(path, data)

    monkeypatch.setattr(settings, "write_json", full_disk)
    with pytest.raises(OSError):
        pipeline.reanalyse(d)
    assert before == {n: open(os.path.join(d, n), "rb").read() for n in names}


def test_a_capture_read_without_the_analysis_gets_its_debrief_later(sim_run, tmp_path, monkeypatch):
    """Le plugin seul a rangé les positions ; le jour où `analyse/` est là, le débrief se fait sans refaire la lecture."""
    d = copy_session(sim_run, tmp_path)
    whole = read(d, "analysis.json")
    for name in ("analysis.json", "tracks.json", "facts.json"):
        os.remove(os.path.join(d, name))
    with monkeypatch.context() as m:
        m.setattr(pont, "_modules", {})
        assert pipeline.reanalyse(d) is None and not os.path.exists(os.path.join(d, "analysis.json"))
        assert read(d, "meta.json")["status"] == "done"
    pipeline.reanalyse(d)
    assert read(d, "analysis.json") == whole
