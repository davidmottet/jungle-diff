"""La vraie fenêtre, avec un faux pywebview et un faux macOS : ici, rien ne s'affiche. Le vrai essai est paquet/essai.py."""
from __future__ import annotations

import os
import sys
import threading
import types

import pytest

from faux_site import wait_for
from local import POST, call
from jungledebrief import fenetre, server, settings, systeme


class Handlers(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self


class FakeView:
    """Ce que fenetre.py utilise d'une fenêtre de pywebview 6.2, et rien d'autre."""

    def __init__(self, title, url, **options):
        self.title, self.url, self.options, self.moves, self.gone = title, url, options, [], threading.Event()
        self.events = types.SimpleNamespace(closing=Handlers(), shown=Handlers())

    def restore(self):
        self.moves.append("restore")

    def show(self):
        self.moves.append("show")

    def destroy(self):
        self.cross()

    def cross(self) -> bool:
        """Un clic sur la croix. Vrai si la fenêtre s'est fermée."""
        if False in [handler() for handler in self.events.closing]:
            return False
        self.gone.set()
        return True


@pytest.fixture
def views(monkeypatch):
    made: list = []

    def start():
        for handler in made[-1].events.shown:
            handler()
        assert made[-1].gone.wait(60)
    fake = types.SimpleNamespace(create_window=lambda *a, **k: made.append(FakeView(*a, **k)) or made[-1], start=start)
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(systeme, "listen_to_macos", lambda link, leaving: False)        # sur un Mac, le vrai s'inscrirait
    monkeypatch.setattr(systeme, "stay_awake", lambda reason: False)
    return made


def test_the_window_asks_before_losing_a_capture(views, monkeypatch):
    filming = [False]
    w = fenetre.Window("http://127.0.0.1:1/", lambda: filming[0])
    assert w.state == "prevue" and w.show() is False
    thread = threading.Thread(target=w.run, args=(None, None))
    thread.start()
    wait_for(lambda: w.state == "ouverte")
    view = views[0]
    assert view.url == "http://127.0.0.1:1/" and view.options["resizable"] is False and "js_api" not in view.options
    w.page_asked("Python-urllib/3.13")
    assert w.state == "ouverte"
    w.page_asked("Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 (KHTML, like Gecko)")
    assert w.state == "affichee"
    # pendant une capture : la croix ne ferme pas, la page pose la question
    filming[0] = True
    assert not w.asked()
    assert not view.cross() and view.moves == ["restore", "show"] and w.asked()
    w.answer(False)
    assert not w.asked()
    # la capture finit pendant que la question est à l'écran : plus rien à demander, même à la suivante
    assert not view.cross() and w.asked()
    filming[0] = False
    assert not w.asked()
    filming[0] = True
    assert not w.asked()
    # une page bloquée ne peut pas empêcher de fermer
    now = [1000.0]
    monkeypatch.setattr(fenetre, "time", types.SimpleNamespace(monotonic=lambda: now[0]))
    assert not view.cross()
    now[0] += 1
    assert not view.cross()
    now[0] += fenetre.DEAF_S
    assert view.cross()
    thread.join(10)
    assert not thread.is_alive()


def test_leaving_anyway_closes_the_window(views):
    w = fenetre.Window("http://127.0.0.1:1/", lambda: True)
    thread = threading.Thread(target=w.run, args=(None, None))
    thread.start()
    wait_for(lambda: w.state == "ouverte")
    assert not views[0].cross()
    w.answer(True)
    thread.join(10)
    assert not thread.is_alive()


def test_the_app_lives_in_its_window(views, tmp_path, monkeypatch):
    """L'appli entière dans sa fenêtre : une deuxième copie la remet devant, et la fermer arrête tout proprement."""
    monkeypatch.setenv("JUNGLEDEBRIEF_HOME", str(tmp_path))
    pages: list = []
    monkeypatch.setattr(server.App, "open_page", staticmethod(lambda url: pages.append(url) or True))
    before = threading.active_count()
    thread = threading.Thread(target=server.serve, kwargs={"port": 18830, "demo": True, "window": True})
    thread.start()
    wait_for(lambda: views and os.path.exists(server.address_file()) and views[0].events.shown)
    about = settings.read_json(server.address_file())
    assert about["pid"] == os.getpid() and views[0].url == "http://127.0.0.1:%d/" % about["port"]
    wait_for(lambda: call(about["port"], "GET", "/api/version")[1]["fenetre"] == "ouverte")
    call(about["port"], "GET", "/api/petite", headers={"User-Agent": "AppleWebKit/605"})
    assert call(about["port"], "GET", "/api/version")[1]["fenetre"] == "affichee"
    server.serve(demo=True, window=True, link="jungle-diff://relier?site=https://site.example")         # la deuxième copie
    assert views[0].moves == ["restore", "show"] and len(views) == 1 and pages == []
    view = call(about["port"], "GET", "/api/petite")[1]
    assert view["ecran"] == "confirmer" and view["hote"] == "site.example" and view["fermer"] is False
    assert call(about["port"], "POST", "/api/petite/fermer", {"oui": False}, POST)[1]["ok"]
    assert views[0].cross()
    thread.join(20)
    assert not thread.is_alive() and not os.path.exists(server.address_file())
    held = systeme.hold(os.path.join(str(tmp_path), "ouverte.verrou"))                                  # la place est libre
    assert held
    held.close()
    wait_for(lambda: threading.active_count() <= before + 1)                                            # reste le ménage des images


def test_without_a_window_the_browser_is_used(tmp_path, monkeypatch):
    monkeypatch.setenv("JUNGLEDEBRIEF_HOME", str(tmp_path))
    app = server.App(demo=True, full=False)
    assert app.window is None and app.chain.view()["fermer"] is False
    assert app.chain.do("montrer", {})["ok"] is False and app.chain.do("fermer", {"oui": True})["ok"] is False


def test_macos_hands_over_links_and_the_end(monkeypatch):
    """Un faux macOS. Il vérifie notre côté : qui s'inscrit, à quoi, et ce qui est transmis. Pas que le vrai répond pareil."""
    if sys.platform != "darwin":
        assert systeme.listen_to_macos(None, None) is False and systeme.stay_awake("rien") is False
    seen, handlers = {}, {}

    class NSObject:
        @classmethod
        def alloc(cls):
            return cls()

        def init(self):
            return self

    def python_name(selector: str) -> str:
        return selector.replace(":", "_")
    center = types.SimpleNamespace(addObserver_selector_name_object_=lambda who, what, name, _: seen.update(
        {name: getattr(who, python_name(what))}))
    manager = types.SimpleNamespace(setEventHandler_andSelector_forEventClass_andEventID_=lambda who, what, kind, number: handlers
                                    .update({(kind, number): getattr(who, python_name(what))}))
    monkeypatch.setitem(sys.modules, "Foundation", types.SimpleNamespace(
        NSObject=NSObject, NSNotificationCenter=types.SimpleNamespace(defaultCenter=lambda: center),
        NSAppleEventManager=types.SimpleNamespace(sharedAppleEventManager=lambda: manager)))
    monkeypatch.setitem(sys.modules, "AppKit", types.SimpleNamespace(
        NSApplicationWillFinishLaunchingNotification="prête", NSApplicationWillTerminateNotification="fin"))
    monkeypatch.setattr(systeme.sys, "platform", "darwin")
    links, ends = [], []
    assert systeme.listen_to_macos(links.append, lambda: ends.append(1)) is True
    assert set(seen) == {"prête", "fin"} and handlers == {}
    seen["prête"](None)
    ((code, handler),) = handlers.items()
    assert [n.to_bytes(4, "big") for n in code] == [b"GURL", b"GURL"]
    address = types.SimpleNamespace(stringValue=lambda: "jungle-diff://relier?site=https://site.example")
    handler(types.SimpleNamespace(paramDescriptorForKeyword_=lambda key: address if key == 0x2D2D2D2D else None), None)
    wait_for(lambda: links == ["jungle-diff://relier?site=https://site.example"])
    seen["fin"](None)
    assert ends == [1]
