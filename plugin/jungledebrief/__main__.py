"""Lancement : python -m jungledebrief"""
from __future__ import annotations

import argparse

from . import __version__, server


def main() -> None:
    parser = argparse.ArgumentParser(prog="jungle-diff", description="Filme le replay d'une partie de LoL et l'envoie à ton site.")
    parser.add_argument("--port", type=int, default=8765, help="port local de l'interface")
    parser.add_argument("--no-browser", action="store_true", help="ne pas ouvrir le navigateur")
    parser.add_argument("--demo", action="store_true",
                        help="mode test : remplace League of Legends par un replay simulé")
    parser.add_argument("--complet", action="store_true",
                        help="interface complète, pour le développement : réglages, liste des parties, débriefs")
    parser.add_argument("lien", nargs="?", help="lien jungle-diff://relier?site=… ouvert depuis ton site")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args()
    server.serve(port=args.port, demo=args.demo, open_browser=not args.no_browser, full=args.complet,
                 link=args.lien)


if __name__ == "__main__":
    main()
