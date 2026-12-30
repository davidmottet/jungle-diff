"""Le point d'entrée de l'appli installée. Elle n'a pas de Terminal : ce qui se dit va dans un journal, et ce qui l'empêche
de s'ouvrir s'affiche dans une fenêtre du système."""
from __future__ import annotations

import faulthandler
import os
import sys
import traceback

from jungledebrief import commande, settings, systeme

LOG = "appli.log"           # dans le dossier des données ; il repart de zéro à chaque ouverture


def main() -> None:
    path = os.path.join(settings.app_dir(), LOG)
    wanted = sys.argv[1:]
    if not {"--version", "-h", "--help"} & set(wanted):
        # Une deuxième copie ajoute à la suite : elle ne doit pas effacer le journal de celle qui tourne.
        held = systeme.hold(os.path.join(settings.app_dir(), "ouverte.verrou"))
        log = open(path, "w" if held else "a", encoding="utf-8", buffering=1)
        if held:
            held.close()
        sys.stdout = sys.stderr = log
        faulthandler.enable(log)
    try:
        commande.main()
    except SystemExit as e:
        if isinstance(e.code, str):         # une phrase écrite pour toi, pas un code de sortie
            print(e.code)
            systeme.alert("Jungle Diff ne s'est pas ouverte", e.code)
            raise SystemExit(1) from None
        raise
    except Exception:
        traceback.print_exc()
        systeme.alert("Jungle Diff s'est arrêtée", "Rouvre-la. Si ça recommence, le détail est dans ce fichier : " + path)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
