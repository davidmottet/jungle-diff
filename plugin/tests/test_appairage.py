"""Relier l'ordinateur au compte : le code court, l'accord donné sur le site, et tout ce qui peut mal tourner."""
from __future__ import annotations

import json
import os

import pytest

from faux_site import TOKEN, site, wait_for      # noqa: F401  (site : fixture)
from jungledebrief import __version__, appairage, server, settings, sync


@pytest.fixture
def pairing(app_home):
    app = server.App(full=False)
    p = app.chain.pairing
    yield p
    p.cancel()


def ended(p, state: str) -> dict:
    wait_for(lambda: p.view()["state"] == state)
    return p.view()


def test_one_click_on_the_site_is_enough(site, pairing, capsys):      # noqa: F811
    assert pairing.start(site.url) == {"ok": True}
    view = pairing.view()
    assert view == {"state": "waiting", "code": "K7M2-QX", "error": None, "silent": False}
    assert pairing.page == site.url + "/relier/?code=K7M2-QX"
    asked = site.asked[0]["corps"]
    assert set(asked) == {"nom", "systeme", "version"} and asked["version"] == __version__ and asked["nom"]
    assert all("Authorization" not in headers for _m, _p, headers in site.requests)       # aucun jeton n'est présenté
    wait_for(lambda: sum(1 for _m, path, _h in site.requests if "attente" in path) >= 2)
    assert sync.load_site() is None                                                       # rien sans ton accord
    site.decide("accepte")
    ended(pairing, "done")
    assert sync.load_site()["token"] == TOKEN and settings.load_config()["site_address"] == site.url
    # ni la demande secrète, ni le jeton ne sortent
    shown = json.dumps([pairing.view(), pairing.outbox.state()]) + "".join(capsys.readouterr())
    assert TOKEN not in shown and "secret-" not in shown
    with open(settings.config_path(), encoding="utf-8") as f:
        assert TOKEN not in f.read()


@pytest.mark.parametrize("said,state", [("refuse", "refused"), ("expire", "expired")])
def test_a_no_links_nothing(site, pairing, said, state):      # noqa: F811
    pairing.start(site.url)
    site.decide(said)
    assert ended(pairing, state)["code"] is None and sync.load_site() is None
    assert pairing.start(site.url)["ok"] and pairing.view()["code"] == "K7M3-QX"            # on peut recommencer


def test_the_code_dies_even_if_the_site_says_nothing(site, pairing, monkeypatch):      # noqa: F811
    monkeypatch.setattr(appairage, "_between", lambda value, *a: 0.3 if value == 600 else 0.05)
    pairing.start(site.url)
    ended(pairing, "expired")


def test_in_a_hurry_or_cut_off_it_just_waits(site, pairing, monkeypatch):      # noqa: F811
    monkeypatch.setattr(appairage, "SLOWER_S", 0.05)
    site.answers += [("PAIR", 201, {"demande": "s" * 40, "code": "K7M4-QX", "page": "/relier/", "expire": 600, "intervalle": 0.05}, None),
                     ("PAIR", 429, {}, {"Retry-After": "1"}), ("PAIR", 503, {}, None),
                     ("PAIR", 200, {"etat": "accepte", "code_connexion": site.code}, None)]
    pairing.start(site.url)
    ended(pairing, "done")
    assert sync.load_site()["url"] == site.url


def test_a_silent_site_is_told_and_the_wait_goes_on(site, pairing):      # noqa: F811
    pairing.start(site.url)
    site.alive = False
    wait_for(lambda: pairing.view()["silent"])
    assert pairing.view()["state"] == "waiting"
    site.alive = True
    wait_for(lambda: not pairing.view()["silent"])
    site.decide("accepte")
    ended(pairing, "done")


def test_an_answer_cut_in_the_middle_is_only_a_cut(site, pairing):      # noqa: F811
    """Une demi-réponse n'est pas la réponse d'un autre site : on attend, on ne renonce pas."""
    site.cut = 1
    assert "joindre" in pairing.start(site.url)["error"]
    pairing.start(site.url)
    site.cut = 2
    wait_for(lambda: not site.cut)
    assert pairing.view()["state"] == "waiting"
    site.decide("accepte")
    ended(pairing, "done")


def test_the_connection_code_is_not_lost_in_a_cut(site, pairing):      # noqa: F811
    """Le site ne le donne qu'une fois : si la vérification qui suit échoue, on la refait."""
    pairing.start(site.url)
    site.answers += [("GET", 503, {}, None), ("GET", 503, {}, None)]
    site.decide("accepte")
    ended(pairing, "done")
    assert sync.load_site()["token"] == TOKEN


def test_a_site_that_falls_right_after_the_yes_is_waited_for(site, pairing):      # noqa: F811
    """Le site redémarre juste après avoir donné le code : ton accord n'est pas perdu, et la fenêtre dit ce qui se passe."""
    pairing.start(site.url)
    site.answers += [("GET", 503, {}, None)] * 12
    site.decide("accepte")
    wait_for(lambda: pairing.view()["silent"])
    assert pairing.view()["state"] == "waiting"
    ended(pairing, "done")
    assert sync.load_site()["token"] == TOKEN and pairing.view()["silent"] is False


@pytest.mark.parametrize("cancel", [True, False])
def test_a_computer_accepted_then_dropped_is_taken_off_the_site(site, pairing, monkeypatch, cancel):      # noqa: F811
    monkeypatch.setattr(appairage, "CONNECT_S", 0.3)
    monkeypatch.setattr(appairage, "_between", lambda value, *a: 0.3 if value == 600 else 0.05)
    pairing.start(site.url)
    site.answers += [("GET", 503, {}, None)] * 60
    site.decide("accepte")
    wait_for(lambda: pairing.view()["silent"])
    if cancel:
        pairing.cancel()
    wait_for(lambda: site.unlinked == 1)
    assert sync.load_site() is None and pairing.view()["state"] == (None if cancel else "failed")


def test_taken_off_the_site_before_the_check(site, pairing):      # noqa: F811
    """Retiré sur la page « Appareils » juste après l'accord : il n'y a pas de code à coller, il faut recommencer."""
    pairing.start(site.url)
    site.answers += [("GET", 401, {"ok": False, "error": "Code refusé."}, None)]
    site.decide("accepte")
    said = ended(pairing, "failed")["error"]
    assert "Recommence" in said and "colle" not in said and sync.load_site() is None


def test_asked_too_often_it_says_how_long_to_wait(site, pairing):      # noqa: F811
    for wait, said in (("840", "14 minutes"), ("20", "une minute"), (None, "une minute")):
        site.answers.append(("PAIR", 429, {}, wait and {"Retry-After": wait}))
        assert "Attends %s, puis" % said in pairing.start(site.url)["error"]


def test_the_token_only_serves_the_chosen_site(site, pairing):      # noqa: F811
    """Un site qui écrit une autre adresse devant son jeton ne fait pas partir les parties ailleurs."""
    pairing.start(site.url)
    site.answers.append(("PAIR", 200, {"etat": "accepte", "code_connexion": "https://ailleurs.example#" + TOKEN}, None))
    ended(pairing, "done")
    assert sync.load_site()["url"] == site.url


@pytest.mark.parametrize("change", [
    {"page": "https://ailleurs.example/relier/"}, {"page": "//ailleurs.example/"}, {"page": "/\\ailleurs.example"}, {"page": ""},
    {"page": "/relier/ x"}, {"page": "/relier/\n"}, {"page": "@ailleurs.example/"}, {"code": "O0I1-LL"}, {"code": "<b>K7</b>"}, {"code": None}, {"demande": "court"},
    {"demande": None}])
def test_a_strange_answer_opens_nothing(site, pairing, change):      # noqa: F811
    good = {"demande": "s" * 40, "code": "K7M4-QX", "page": "/relier/?code=K7M4-QX", "expire": 600, "intervalle": 3}
    site.answers.append(("PAIR", 201, dict(good, **change), None))
    out = pairing.start(site.url)
    assert out["ok"] is False and out["error"] and pairing.page is None and pairing.view()["state"] is None


def test_a_site_too_old_for_this_says_what_to_do(site, pairing):      # noqa: F811
    site.answers.append(("PAIR", 404, {}, None))
    assert "colle ici un code" in pairing.start(site.url)["error"]
    assert "joindre" in pairing.start("http://127.0.0.1:9")["error"]
    site.answers.append(("PAIR", 426, {}, None))
    assert "plus récente" in pairing.start(site.url)["error"]


def test_giving_up_links_nothing_later(site, pairing):      # noqa: F811
    pairing.start(site.url)
    pairing.cancel()
    site.decide("accepte")
    wait_for(lambda: pairing.view()["state"] is None)
    assert sync.load_site() is None and pairing.view()["code"] is None


def test_giving_up_during_the_last_check_links_nothing(site, pairing, monkeypatch):      # noqa: F811
    """Tu cliques sur « Annuler » pendant que l'appli vérifie le code qu'elle vient de recevoir."""
    real, seen = sync.ping, []

    def slow(asked):
        out = real(asked)
        pairing.cancel()
        seen.append(1)
        return out
    monkeypatch.setattr(sync, "ping", slow)
    pairing.start(site.url)
    site.decide("accepte")
    wait_for(lambda: seen)
    wait_for(lambda: site.unlinked == 1)        # le site avait déjà ajouté cet ordinateur : il est prévenu
    assert sync.load_site() is None and pairing.view()["state"] is None and settings.load_config()["site_address"] is None


@pytest.mark.parametrize("status,headers", [(301, {"Location": "https://ailleurs.example/"}), (400, None), (401, None), (426, None)])
def test_a_refusal_never_talks_about_a_game(site, pairing, status, headers):      # noqa: F811
    """À ce moment-là, aucune partie n'est en jeu, et « colle un code ici » n'a pas de sens."""
    site.answers.append(("PAIR", status, {"error": "non"}, headers))
    said = pairing.start(site.url)["error"]
    assert "partie" not in said and "colle" not in said and "ailleurs.example" not in said
    assert sum(1 for _m, path, _h in site.requests if path.startswith("/api/")) == 1          # et rien n'a suivi ailleurs


def test_addresses_and_links():
    ok = sync.site_address
    assert ok("site.example") == ok(" https://Site.example/ ") == "https://site.example"
    assert ok("site.example:8443") == "https://site.example:8443" and ok("localhost:8020") == "http://localhost:8020"
    link = appairage.parse_link
    assert link("jungle-diff://relier?site=https://site.example") == "https://site.example"
    assert link("jungle-diff://relier/?site=https%3A%2F%2Fsite.example%3A8443") == "https://site.example:8443"
    for bad in ("", "http://site.example", "https://moi@site.example", "https://site.example/chemin", "ftp://site.example",
                "https://site.example#x", "javascript:alert(1)", "https://site.example?a=1"):
        with pytest.raises(sync.SyncError):
            ok(bad)
        with pytest.raises(sync.SyncError):
            link("jungle-diff://relier?site=" + bad)
    for bad in ("https://relier?site=https://site.example", "jungle-diff://autre?site=https://site.example", "jungle-diff://relier",
                "jungle-diff://relier?site=site.example", "jungle-diff://relier?site=https://a.example&site=https://b.example",
                "jungle-diff://relier?site=https://a.example&code=x", "jungle-diff://relier/x?site=https://a.example", None):
        with pytest.raises(sync.SyncError):
            link(bad)


def test_no_address_is_written_in_the_project(monkeypatch):
    here = os.path.join(os.path.dirname(appairage.__file__), "data", "fabrication.json")
    assert settings.read_json(here) == {"site": ""}
    monkeypatch.delenv("JUNGLEDEBRIEF_SITE", raising=False)
    assert appairage.default_site() is None
    monkeypatch.setenv("JUNGLEDEBRIEF_SITE", "https://site.example/")
    assert appairage.default_site() == "https://site.example"
