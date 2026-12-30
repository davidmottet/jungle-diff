"""Ouvre l'appli fabriquée pour de vrai et lui fait faire tout le parcours, avec un replay simulé et un faux site.

    python plugin/paquet/essai.py "/Applications/Jungle Diff.app" --traces DOSSIER

Rien ne vient du vrai jeu ni du vrai écran. Chaque étape s'écrit sur une ligne ; au premier échec, l'écran où l'appli est
restée et son journal sont montrés, et le code de sortie vaut 1. Une ligne « À REGARDER » n'arrête pas l'essai.

Sur Mac, l'appli est ouverte par macOS (« open »), comme d'un double-clic. Ailleurs, on lance le programme lui-même.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(os.path.dirname(HERE), "tests"), os.path.dirname(HERE)]
from faux_site import FakeSite                                  # noqa: E402
from jungledebrief import __version__                           # noqa: E402

MAC, NAME, PORT = sys.platform == "darwin", "Jungle Diff", 18765
ON_GITHUB = os.environ.get("GITHUB_ACTIONS") == "true"


class Failed(Exception):
    pass


def ok(text: str) -> None:
    print("OK           " + text, flush=True)


def look_at(text: str) -> None:
    print("À REGARDER   " + text, flush=True)
    if ON_GITHUB:
        print("::warning title=Essai de l'appli::" + text, flush=True)


def until(test, seconds: float, what: str):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = test()
        if got:
            return got
        time.sleep(0.3)
    raise Failed("%s : toujours pas après %d secondes" % (what, seconds))


class Installed:
    """L'appli, et de quoi lui parler comme le fait sa fenêtre."""

    def __init__(self, path: str, window: bool):
        self.path, self.window = os.path.abspath(path), window
        self.program = os.path.join(self.path, "Contents", "MacOS", NAME) if MAC else os.path.join(self.path, NAME)
        if not os.path.isfile(self.program):
            raise Failed("programme introuvable : " + self.program)
        self.home = tempfile.mkdtemp(prefix="jungle-diff-essai-")
        self.pages = os.path.join(self.home, "pages.txt")       # les pages que l'appli demande au navigateur d'ouvrir
        browser = os.path.join(self.home, "navigateur.sh")
        with open(browser, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\nprintf "%%s\\n" "$1" >> "%s"\n' % self.pages)
        os.chmod(browser, 0o755)
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"speed": 40}, f)
        self.extra = {"JUNGLEDEBRIEF_HOME": self.home, "BROWSER": browser + " %s"}
        self.args = ["--demo", "--port", str(PORT)] + (["--fenetre"] if window else ["--sans-fenetre", "--no-browser"])
        self.process = None

    def start(self) -> None:
        if MAC:
            command = ["open", "-n", self.path]
            for key, value in self.extra.items():
                command += ["--env", key + "=" + value]
            done = subprocess.run(command + ["--args", *self.args], capture_output=True, text=True)
            if done.returncode:
                raise Failed("macOS n'a pas pu ouvrir l'appli : " + (done.stderr or done.stdout).strip())
        else:
            self.process = subprocess.Popen([self.program, *self.args], env=dict(os.environ, **self.extra))

    def second(self, *args: str) -> int:
        """Une deuxième copie, lancée pendant que la première tourne : elle doit s'effacer."""
        return subprocess.run([self.program, *self.args, *args], env=dict(os.environ, **self.extra), timeout=60).returncode

    def about(self) -> dict:
        try:
            with open(os.path.join(self.home, "ouverte.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def ask(self, path: str, body: dict | None = None):
        port = self.about().get("port")
        if not port:
            return None
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), None if body is None else json.dumps(
            body).encode("utf-8"), {"X-Jungle-Debrief": "1", "Content-Type": "application/json"})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as r:
                return json.loads(r.read().decode("utf-8"))
        except OSError:
            return None

    def screen(self) -> dict:
        return self.ask("/api/petite") or {}

    def see(self, name: str, seconds: float) -> dict:
        return until(lambda: (lambda s: s if s.get("ecran") == name else None)(self.screen()), seconds, "l'écran « %s »" % name)

    def do(self, action: str, **body) -> None:
        out = self.ask("/api/petite/" + action, body) or {}
        if not out.get("ok"):
            raise Failed("« %s » a répondu : %s" % (action, out.get("error") or "rien"))

    def opened(self) -> list:
        try:
            with open(self.pages, encoding="utf-8") as f:
                return f.read().split()
        except OSError:
            return []

    def quit_request(self) -> bool:
        """« Quitter », demandé par macOS comme depuis le Dock. Faux si on ne sait pas le faire ici."""
        try:
            import AppKit
        except ImportError:
            return False
        running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(self.about().get("pid") or 0)
        return bool(running and running.terminate())

    def alive(self) -> bool:
        if self.process:
            return self.process.poll() is None
        try:
            os.kill(self.about().get("pid") or self.pid, 0)
            return True
        except (OSError, AttributeError):
            return False

    def stop(self) -> None:
        pid = self.about().get("pid")
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        if self.process:
            try:
                self.process.wait(15)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def log(self) -> str:
        try:
            with open(os.path.join(self.home, "appli.log"), encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return "(pas de journal : le programme ne s'est pas rendu jusque-là)"


def journey(app: Installed, site: FakeSite, picture) -> None:
    app.start()
    begun = time.monotonic()
    about = until(lambda: app.ask("/api/version") or app.process and not app.alive(), 90, "le démarrage")
    if about is True:
        raise Failed("le programme s'est arrêté tout de suite (code %s)" % app.process.returncode)
    if about["version"] != __version__ or not about["demo"]:
        raise Failed("ce n'est pas l'appli attendue : %r" % about)
    app.pid = app.about()["pid"]
    ok("l'appli %s démarre et répond (en %.0f s)" % (about["version"], time.monotonic() - begun))
    if app.window:
        until(lambda: app.ask("/api/version")["fenetre"] == "affichee", 60, "la page affichée dans la fenêtre (état : %s)" % app.ask(
            "/api/version")["fenetre"])
        ok("la fenêtre est ouverte et la page tourne dedans")
    app.see("adresse", 20)
    picture("1-premiere-fois")

    link = "jungle-diff://relier?site=https://site.example"
    if MAC:
        done = subprocess.run(["open", link], capture_output=True, text=True)
        if done.returncode:
            raise Failed("macOS ne connaît pas les liens jungle-diff:// : " + done.stderr.strip())
    elif app.second(link):
        raise Failed("la deuxième copie, ouverte avec un lien, ne s'est pas bien terminée")
    if app.see("confirmer", 20)["hote"] != "site.example":
        raise Failed("le lien est arrivé abîmé")
    app.do("confirmer", oui=False)
    app.see("adresse", 10)
    ok("un lien jungle-diff:// arrive à l'appli déjà ouverte, et demande ton accord")
    if app.second() or not app.alive():
        raise Failed("une deuxième copie aurait dû s'effacer devant la première")
    ok("une seule copie tourne à la fois")

    app.do("adresse", texte=site.url)
    if app.see("code", 10)["code"] != site.asked[0]["code"]:
        raise Failed("le code affiché n'est pas celui du site")
    until(lambda: site.url + "/relier/?code=" + site.asked[0]["code"] in app.opened(), 15, "la page du site dans le navigateur")
    site.decide("accepte")
    ok("l'ordinateur se relie au faux site, avec le même code des deux côtés")

    app.see("capture", 90)
    picture("2-capture")
    if MAC and app.window:
        asked = app.quit_request()
        try:
            until(lambda: app.screen().get("fermer"), 15, "la question « Fermer maintenant ? »")
            app.do("fermer", oui=False)
            ok("quitter pendant une capture pose d'abord la question")
        except Failed as e:
            if not app.alive():
                raise Failed("« Quitter » a arrêté l'appli en pleine capture, sans rien demander") from None
            look_at("%s (demande envoyée à macOS : %s)" % (e, "oui" if asked else "non"))
    app.see("fini", 420)
    if len(site.games) != 1:
        raise Failed("le faux site a reçu %d parties au lieu d'une" % len(site.games))
    ok("le replay simulé est filmé, lu, et envoyé au faux site")
    app.do("voir")
    page = site.url + "/#/d/" + next(iter(site.games.values()))["id"]
    until(lambda: page in app.opened(), 15, "la page de la partie dans le navigateur")
    ok("le bouton ouvre la bonne partie sur le site")
    picture("3-fini")

    if MAC and app.window:
        app.quit_request()
        try:
            until(lambda: not app.alive(), 20, "la fermeture")
            if os.path.exists(os.path.join(app.home, "ouverte.json")):
                raise Failed("l'appli a quitté sans faire son ménage")
            ok("« Quitter » arrête l'appli proprement")
        except Failed as e:
            look_at(str(e))
            return
        begun = time.monotonic()
        app.start()
        until(lambda: app.ask("/api/version"), 90, "la réouverture")
        ok("l'appli se rouvre (en %.0f s)" % (time.monotonic() - begun))


def main() -> int:
    parser = argparse.ArgumentParser(description="Essaie l'appli fabriquée, du démarrage à l'envoi, sans le jeu.")
    parser.add_argument("appli", help="« Jungle Diff.app » sur Mac, le dossier fabriqué ailleurs")
    parser.add_argument("--traces", default=".", help="où ranger le journal et les images de l'écran")
    parser.add_argument("--sans-fenetre", action="store_true", help="là où aucune fenêtre n'est possible (essai sous Linux)")
    args = parser.parse_args()
    os.makedirs(args.traces, exist_ok=True)
    site, app = FakeSite(), None

    def picture(name: str) -> None:
        """Une image de tout l'écran, pour les yeux. Elle peut manquer : macOS a le droit de la refuser."""
        if MAC:
            time.sleep(1.5)
            path = os.path.join(args.traces, name + ".png")
            subprocess.run(["screencapture", "-x", path], timeout=30, check=False)
            if not os.path.exists(path):
                look_at("pas d'image de l'écran pour « %s »" % name)
    try:
        app = Installed(args.appli, not args.sans_fenetre)
        journey(app, site, picture)
        print("\nTout le parcours est passé. Le replay, l'écran filmé et le site étaient simulés.")
        return 0
    except (Failed, subprocess.TimeoutExpired) as e:
        picture("echec")
        print("\nÉCHEC        %s" % e, flush=True)
        if ON_GITHUB:
            print("::error title=Essai de l'appli::%s" % str(e).replace("\n", " "))
        if app:
            state = app.screen()
            print("Écran de l'appli : %s\nToujours en marche : %s\n--- son journal ---\n%s" % (
                {k: state.get(k) for k in ("ecran", "erreur", "raison")} if state else "elle ne répond pas",
                "oui" if app.alive() else "non", app.log()))
        return 1
    finally:
        if app:
            app.stop()
            with open(os.path.join(args.traces, "appli.log"), "w", encoding="utf-8") as f:
                f.write(app.log())
            shutil.rmtree(app.home, ignore_errors=True)
        site.stop()


if __name__ == "__main__":
    sys.exit(main())
