"""Les tests de l'analyse n'ont besoin que de Python : ni le plugin, ni un réseau, ni une bibliothèque d'images."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))       # le dossier qui contient analyse/
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
