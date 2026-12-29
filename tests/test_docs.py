"""La documentation publique suit le code."""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_published_rules_are_the_applied_ones():
    out = subprocess.run([sys.executable, "outils/regles_en_markdown.py", "--verifier"], cwd=ROOT,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
