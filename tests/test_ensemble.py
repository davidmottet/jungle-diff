"""Les deux moitiés ensemble : ce que le plugin écrit, l'analyse le lit, et l'envoi au site arrive entier."""
from __future__ import annotations

import json
import os

import pytest

import longgame
import partie
from analyse import geo, releve as reader, rules, run, structures
from faux_site import FakeSite, edit, site, wait_for      # noqa: F401  (site : fixture)
from simulation import fake_ddragon
from jungledebrief import carte, pipeline, pont, releve, retention, server, settings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SID = "20260101-100000"


def capture(folder, sid: str = SID, simulated: bool = True, **kw) -> str:
    """Une longue partie écrite comme une capture déjà lue."""
    longgame.write_session(longgame.make_base(os.path.join(str(folder), ".base")), os.path.join(str(folder), sid), **kw)
    d = os.path.join(str(folder), sid)
    if not simulated:                       # une vraie partie, prête à partir sur le site
        edit(d, "meta.json", lambda m: m.update(simulated=False, processed=1.0, ddragon_version="16.24.1"))
    return d


def sent(d: str, sid: str = SID) -> dict:
    """Ce que le site a entre les mains : le corps envoyé, relu et contrôlé."""
    return reader.read(releve.pack(releve.write(sid, d, pipeline.game_tables), releve.names_of(d, None)))


# ------------------------------------------------------------ les deux côtés disent la même chose
def test_both_sides_agree_on_the_format():
    assert releve.FORMAT == reader.FORMAT == 2
    assert releve.STATS == reader.STATS and releve.TEAMS == reader.TEAMS and releve.ROLES == reader.ROLES[:-1]
    assert set(releve.ITEM_KEYS) == {"name", "total", *reader.ITEM_FLAGS}
    # ce que le plugin accepte d'envoyer ne dépasse jamais ce que le site accepte de recevoir
    for mine, theirs in (("MAX_GZIP", "MAX_BODY"), ("MAX_JSON", "MAX_JSON"), ("MAX_MAP", "MAX_MAP"),
                         ("MAX_PORTRAIT", "MAX_PORTRAIT")):
        assert getattr(releve, mine) <= getattr(reader, theirs), mine
    for text in ("TurretKilled", "Turret_T1_C_05_A", "CHAMPION_KILL"):
        assert releve.WORD_RE.fullmatch(text) and reader.WORD.fullmatch(text)


def test_both_sides_use_the_same_map():
    for name in ("MAP_MIN", "MAP_MAX", "FOUNTAIN"):
        assert getattr(carte, name) == getattr(geo, name), name
    assert set(carte.LANES) == set(geo.LANES)
    assert carte.load_camps() == geo.load_camps() and carte.STRUCTURES == structures.STRUCTURES
    assert len(carte.windows(384)) == reader.BUILDINGS
    for t in range(0, 2400, 13):
        assert carte.respawn_seconds(t) == geo.respawn_seconds(t)
        assert carte.px_to_game(t % 384, t % 380, 384, 384) == geo.px_to_game(t % 384, t % 380, 384, 384)


def test_the_rules_page_tells_the_settings_of_the_plugin():
    assert rules.PLUGIN == {
        "least_s": settings.MIN_PARTIAL_S, "images_days": settings.DEFAULTS["frames_days"],
        "days_min": retention.DAYS_MIN, "days_max": retention.DAYS_MAX, "keep_last": retention.KEEP_LAST}


# ------------------------------------------------------------ écrit par l'un, lu par l'autre
@pytest.mark.parametrize("seed,minutes,client", [(1, 30.0, True), (6, 14.0, True), (9, 22.0, False), (12, 41.0, True)])
def test_the_releve_read_is_the_game_that_was_captured(tmp_path, seed, minutes, client):
    d = capture(tmp_path, seed=seed, minutes=minutes, client=client)
    got = sent(d)
    game = partie.LongGame(seed=seed, minutes=minutes, blue_win_rate=0.4)
    want = reader.check(json.loads(json.dumps(partie.releve(game, client=client))))
    for key in ("players", "me", "buildings", "live", "client", "items"):
        assert got[key] == want[key], key
    assert got["tracks"]["champions"] == want["tracks"]["champions"]
    # et l'analyse n'y voit pas de différence
    a, b = run.analyse(got)["analysis"], run.analyse(want)["analysis"]
    for key in ("teams", "story", "economy", "lineup", "scoreboard", "deaths"):
        assert a[key] == b[key], key


def test_the_local_debrief_is_the_one_the_site_will_make(sim_run, tmp_path):
    """Un seul chemin : le débrief affiché ici est l'analyse du relevé, à l'octet près."""
    d = sim_run["dir"]
    out = run.analyse(sent(d, os.path.basename(d)))
    site_view = json.loads(json.dumps(out["analysis"]))
    local = settings.read_json(os.path.join(d, "analysis.json"))
    assert set(local) == set(site_view)
    for mine, theirs in zip(local.pop("players"), site_view.pop("players")):
        assert mine.pop("name") and "name" not in theirs                     # le pseudo reste sur cet ordinateur
        assert {k: mine[k] for k in theirs} == theirs
    for key in local:
        assert local[key] == site_view[key], key
    assert settings.read_json(os.path.join(d, "tracks.json"))["champions"] == out["tracks"]["champions"]
    assert "Joueur" not in json.dumps(out, ensure_ascii=False)


def test_the_plugin_names_every_building_the_analysis_expects():
    assert [(t, i) for t, i, _x, _y in carte.windows(384)] == [(t, i) for t in structures.STRUCTURES
                                                              for i in range(len(structures.STRUCTURES[t]))]


# ------------------------------------------------------------ jusqu'au site
@pytest.fixture
def app(app_home):
    fake_ddragon("16.24.1")
    return server.App(demo=False)


def connect(app, site: FakeSite) -> None:      # noqa: F811
    assert app.outbox.connect(site.code)["ok"]


def test_a_game_reaches_the_site_and_a_new_choice_goes_too(app, site):      # noqa: F811
    d = capture(settings.sessions_dir(), simulated=False, seed=3, minutes=16.0)
    pipeline.reanalyse(d)
    connect(app, site)
    assert app.outbox.send_all()["ok"]
    wait_for(lambda: len(site.posts) == 1)
    first = reader.check(site.posts[0])
    assert run.analyse(first)["analysis"]["me"]["champion"] == "Evelynn"
    assert app.set_me(SID, "Ahri")["ok"]
    assert settings.read_json(os.path.join(d, "analysis.json"))["me"]["champion"] == "Ahri"
    app.outbox.send_all()
    wait_for(lambda: len(site.posts) == 2)
    second = reader.check(site.posts[1])
    assert second["uid"] == first["uid"] and second["me"] == {"champion": "Ahri", "source": "choice"}
    # le site aurait pu corriger lui-même : c'est la même analyse
    assert run.analyse(reader.with_me(first, "Ahri"))["analysis"]["story"] == run.analyse(second)["analysis"]["story"]


def test_the_small_app_sends_without_asking_who_you_are(app_home, site):      # noqa: F811
    """« Qui es-tu » se choisit sur le site : le relevé part sans, l'analyse l'accepte, puis suit ton choix."""
    fake_ddragon("16.24.1")
    small = server.App(full=False)
    d = capture(settings.sessions_dir(), simulated=False, seed=3, minutes=16.0)
    pipeline.reanalyse(d)
    for name in ("meta.json", "analysis.json"):
        edit(d, name, lambda m: [p.update(me=False) for p in m["players"]])
    connect(small, site)
    assert small.chain.do("anciennes", {"oui": True})["ok"]
    wait_for(lambda: len(site.posts) == 1)
    got = reader.check(site.posts[0])
    assert got["me"] is None and run.missing(run.analyse(got)["analysis"]) == []
    assert run.analyse(reader.with_me(got, "Evelynn"))["analysis"]["me"]["champion"] == "Evelynn"


def test_a_debrief_of_an_old_version_reaches_the_site_complete(app, site):      # noqa: F811
    """Les débriefs déjà faits partent en relevé : le site leur donne ce que leur vieille version n'avait pas."""
    d = capture(settings.sessions_dir(), simulated=False, seed=4, minutes=18.0)
    assert "story" not in settings.read_json(os.path.join(d, "analysis.json"))       # jamais passé par cette analyse
    connect(app, site)
    assert app.outbox.send_all()["ok"]
    wait_for(lambda: len(site.posts) == 1)
    a = run.analyse(reader.check(site.posts[0]))["analysis"]
    assert run.missing(a) == [] and a["story"]["moments"] and a["economy"]["blue"]["lead"]["gold"]


def test_the_bridge_is_the_only_way(monkeypatch):
    monkeypatch.setattr(pont, "_modules", {})
    assert pont.present() is False and pont.version() is None and pont.web_dir() is None
    with pytest.raises(pont.NoAnalysis, match="ton site"):
        pont.rules()
