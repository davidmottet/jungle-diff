"""Le petit serveur web de l'appli, joignable depuis cet ordinateur seulement."""
from __future__ import annotations

import socketserver
from http.server import ThreadingHTTPServer


class LocalServer(ThreadingHTTPServer):
    """Celui de Python, sans sa recherche du nom de la machine sur le réseau.

    Elle ne sert à rien ici, et sur un Mac dont le réseau ne répond pas, elle peut retenir l'ouverture de longues secondes."""

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]
