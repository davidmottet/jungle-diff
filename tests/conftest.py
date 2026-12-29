"""Les tests de l'ensemble : le relevé écrit par le plugin puis lu par l'analyse, le débrief local, la frontière.

Chaque moitié a ses propres tests à côté d'elle : plugin/tests, analyse/tests, site/parties/tests.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for folder in (os.path.join(ROOT, "analyse", "tests"), os.path.join(ROOT, "plugin", "tests"), os.path.join(ROOT, "plugin"), ROOT):
    if folder not in sys.path:
        sys.path.insert(0, folder)

from simulation import app_home, fake_install, no_download, sim_run      # noqa: E402,F401  (fixtures)
