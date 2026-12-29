"""« J'enchaîne » quand l'analyse est sur cet ordinateur : premier jet, résumé complet, et ce qui est annoncé."""
from __future__ import annotations

import os

from test_session import World, on, world      # noqa: F401  (world : fixture)
from jungledebrief import settings


def test_the_draft_then_the_full_summary(world: World):      # noqa: F811
    w = world
    on(w)
    path = w.download(7000000101)
    w.ready(7000000101)
    assert w.opened("premier") == "r-7000000101"
    draft = w.app.brief("r-7000000101")
    assert draft["stage"] == "premier" and draft["brief"]["pending"] is True
    w.watch(path)
    rec = w.filming()
    assert w.app.brief("r-7000000101")["brief"]["id"] == rec.session_id          # la capture prend la suite
    sid = w.opened()
    assert w.app.brief(sid)["stage"] == "complet" and w.app.brief("r-7000000101")["brief"]["id"] == sid
    assert [s[1] for s in w.said] == ["Enregistré : tu peux fermer le replay. Ton résumé arrive.",
                                      "Ton résumé est prêt : à lire pendant la file ou la draft."]


def test_a_replay_closed_halfway_says_where_it_stops(world: World):      # noqa: F811
    w = world
    on(w)
    w.watch(w.download(7000000110))
    rec = w.until(lambda: w.app.recorder and w.app.recorder.game_time > 200 and w.app.recorder, 90, "200 s de jeu")
    w.close()
    w.opened()
    analysis = settings.read_json(os.path.join(rec.session_dir, "analysis.json"))
    assert any("Seul le début de la partie" in text for text in analysis["warnings"])
