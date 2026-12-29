"""L'entrée unique, du relevé au débrief : une étape qui plante ne l'emporte pas, et la capture est jugée en clair."""
from __future__ import annotations

import pytest

import partie
from analyse import buildings, economy, gamedata, jungle, run, story


@pytest.fixture(scope="module")
def doc():
    return partie.releve(partie.LongGame(seed=6, minutes=14))


def boom(*_a, **_k):
    raise ValueError("forme inattendue")


def test_the_four_documents(doc):
    out = partie.full(doc)
    assert set(out) == {"meta", "analysis", "tracks", "facts"}
    summary = out["meta"]["summary"]
    assert summary["champion"] == "Evelynn" and summary["win"] in (True, False) and summary["length"] == 840.0
    assert out["tracks"]["step"] == 1.0 and set(out["tracks"]["champions"]) == {p["champion"] for p in doc["players"]}
    assert run.missing(out["analysis"]) == [] and out["analysis"]["warnings"] == []


def test_a_failing_section_leaves_the_rest_of_the_debrief(doc, monkeypatch):
    lines = []
    monkeypatch.setattr(story, "build", boom)
    a = partie.full(doc, lines.append)["analysis"]
    assert a["story"] is None and a["story_error"] == "ValueError : forme inattendue" and "story" in run.missing(a)
    assert any("moments clés n'ont pas pu être calculés" in w for w in a["warnings"]) and a["economy"]["blue"]["lead"]["gold"]
    trace = [m for m in lines if m.startswith("Moments clés : échec")]
    assert len(trace) == 1 and "Traceback" in trace[0]
    monkeypatch.undo()
    monkeypatch.setattr(economy, "build", boom)
    a = partie.full(doc)["analysis"]
    assert a["economy"] is None and a["story"]["moments"] and any("Or, farm et objets" in w for w in a["warnings"])


def test_unreadable_game_data_falls_back_to_the_minimap(doc, monkeypatch):
    monkeypatch.setattr(gamedata, "collect", boom)
    a = partie.full(doc)["analysis"]
    assert a["sources"]["client"] is False and a["sources"]["deaths"] == "minimap" and a["story"]["moments"]
    assert any("s'appuie sur la minimap seule" in w for w in a["warnings"])


def test_a_failing_tower_reading_is_dropped_and_said(doc, monkeypatch):
    monkeypatch.setattr(buildings, "falls", boom)
    n = 840
    more = dict(doc, client=None, buildings={"times": [float(i) for i in range(n)], "pixels": [[50] * n for _ in range(30)]})
    a = partie.full(more)["analysis"]
    assert a["sources"]["buildings"] is None and any("tourelles n'ont pas pu être lues" in w for w in a["warnings"])


def test_game_events_that_break_the_jungle_reading_are_set_aside(doc, monkeypatch):
    real = jungle.analyse

    def picky(players, tracks, length, kills=None, objectives=None):
        if kills is not None or objectives is not None:
            raise KeyError("killerId")
        return real(players, tracks, length)

    monkeypatch.setattr(jungle, "analyse", picky)
    a = partie.full(doc)["analysis"]
    assert a["sources"]["deaths"] == "minimap" and a["exact_deaths"] is False and a["sources"]["gold"] is True
    assert any("événements du jeu" in w and "déduites de la minimap" in w for w in a["warnings"])


def test_a_chronology_of_another_game_is_left_aside(doc):
    other = dict(doc, client=dict(doc["client"], champions=None))
    a = partie.full(other)["analysis"]
    assert a["sources"]["client"] is False and any("ne correspond pas aux champions" in w for w in a["warnings"])


# ------------------------------------------------------ ce que la capture oblige à dire
def test_the_doubt_sentence_depends_on_what_was_on_screen():
    assert run.minimap_doubt({"candidates": 1, "verified": True, "ambiguous": False}) is None
    assert run.minimap_doubt({}) is None                                    # capture d'une version précédente
    assert "Plusieurs minimaps" in run.minimap_doubt({"candidates": 2, "ambiguous": True})
    assert "n'a pas pu vérifier que l'image filmée" in run.minimap_doubt({"candidates": 1, "ambiguous": True})


def test_a_still_image_is_reported():
    assert "a filmé une image fixe" in run.still_warning([[2.0, 149.0]], 150.0)
    text = run.still_warning([[200.0, 260.0]], 330.0)
    assert "restée figée de 3:20 à 4:20" in text and "arrière-plan" in text
    assert run.still_warning([], 420.0) is None and run.still_warning(None, 420.0) is None


def test_a_poor_capture_is_said_before_anything_else(doc):
    seen = dict(doc["capture"]["seen"], Garen=0.2)
    a = partie.full(dict(doc, capture=dict(doc["capture"], seen=seen, calibration={"quality": 0.4}, length=600.0)))["analysis"]
    assert a["warnings"][:3] == [
        "Les icônes des champions ont été mal reconnues (qualité 0.40 sur 1) : les trajets sont peu fiables.",
        "Champions vus moins de 35 % du temps : Garen.",
        "Seul le début de la partie a été enregistré (jusqu'à 10:00)."]
    assert a["detection_warnings"] == a["warnings"][:3]
