"""La vraie fenêtre de la petite appli : une page web du système, sans onglet, sans barre d'adresse, avec son icône à elle.

Elle vient de pywebview (licence BSD). C'est la seule bibliothèque que l'appli installée ajoute, et voici pourquoi : elle
montre nos pages telles quelles avec le moteur déjà présent dans le système (WebKit sur Mac, Edge WebView2 sur Windows),
donc sans embarquer un navigateur de 200 Mo. Lancée depuis le projet, l'appli s'en passe et ouvre un onglet.

La page ne reçoit aucun pouvoir de plus : pas de pont entre JavaScript et Python, tout passe par le serveur local et ses
protections, comme dans un onglet.
"""
from __future__ import annotations

import threading
import time

from . import systeme

WIDTH, HEIGHT = 480, 672        # 640 pour la page, le reste pour la barre de titre de macOS
DEAF_S = 5.0                    # la page n'a pas montré la question après ce délai : on laisse fermer
WORDS = {
    "global.ok": "OK", "global.quit": "Quitter", "global.cancel": "Annuler",
    "cocoa.menu.about": "À propos de", "cocoa.menu.services": "Services", "cocoa.menu.view": "Présentation",
    "cocoa.menu.edit": "Édition", "cocoa.menu.hide": "Masquer", "cocoa.menu.hideOthers": "Masquer les autres",
    "cocoa.menu.showAll": "Tout afficher", "cocoa.menu.quit": "Quitter", "cocoa.menu.fullscreen": "Plein écran",
    "cocoa.menu.cut": "Couper", "cocoa.menu.copy": "Copier", "cocoa.menu.paste": "Coller",
    "cocoa.menu.selectAll": "Tout sélectionner",
}


class Window:
    """`busy()` dit si une capture est en cours : fermer la perdrait, alors la page pose d'abord la question.

    `state` : « prevue », « ouverte », puis « affichee » quand la page tourne pour de vrai dedans."""

    def __init__(self, url: str, busy):
        self.url, self.busy = url, busy
        self.state = "prevue"
        self._view = None
        self._lock = threading.Lock()
        self._asked_at: float | None = None     # tu as voulu fermer pendant une capture
        self._heard = False                     # la page a reçu la question
        self._leave = False

    def run(self, link, leaving) -> None:
        """Ouvre la fenêtre et rend la main quand elle est fermée. À appeler depuis le fil principal.

        `link(adresse)` : un lien jungle-diff:// ouvert par le système. `leaving()` : l'appli va s'arrêter."""
        import webview
        systeme.listen_to_macos(link, leaving)
        systeme.stay_awake("Filmer un replay")
        self._view = webview.create_window("Jungle Diff", self.url, width=WIDTH, height=HEIGHT, resizable=False,
                                           text_select=True, localization=WORDS)
        self._view.events.closing += self.closing
        self._view.events.shown += self._shown
        webview.start()

    def _shown(self) -> None:
        if self.state == "prevue":
            self.state = "ouverte"

    def page_asked(self, agent: str) -> None:
        """La page demande des nouvelles. Seul un vrai moteur web dit « AppleWebKit » : un test ne compte pas."""
        if "AppleWebKit" in agent:
            self.state = "affichee"

    # ---------------------------------------------------------------- fermer
    def closing(self) -> bool:
        """La fenêtre peut-elle se fermer ? Sinon, la page montre « Fermer maintenant ? » (voir `asked`)."""
        with self._lock:
            now = time.monotonic()
            deaf = self._asked_at is not None and not self._heard and now - self._asked_at > DEAF_S
            if self._leave or deaf or not self.busy():
                return True
            if self._asked_at is None:
                self._asked_at, self._heard = now, False
        self.show()
        return False

    def asked(self) -> bool:
        """Faut-il poser la question ? Lu par la page à chaque nouvelle. Capture finie : il n'y a plus rien à demander."""
        busy = self.busy()
        with self._lock:
            if not busy:
                self._asked_at = None
            self._heard = self._heard or self._asked_at is not None
            return self._asked_at is not None

    def answer(self, leave: bool) -> None:
        with self._lock:
            self._asked_at, self._leave = None, leave
        if leave and self._view:
            self._view.destroy()

    def show(self) -> bool:
        """Remet la fenêtre devant les autres. Faux s'il n'y en a pas encore."""
        if not self._view or self.state == "prevue":
            return False
        self._view.restore()
        self._view.show()
        return True
