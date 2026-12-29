"""Les tests du plugin seul : ils passent sans le dossier `analyse/`, et se comportent pareil quand il est là.

Ce qui demande les deux moitiés (le débrief affiché sur cet ordinateur, le relevé écrit puis lu) est testé dans le
dossier `tests/` à la racine du dépôt.
"""
from __future__ import annotations

import pytest

from simulation import app_home, fake_install, run_simulated_capture      # noqa: F401  (app_home, fake_install : fixtures)
from jungledebrief import pont


@pytest.fixture(autouse=True)
def alone(monkeypatch):
    """`analyse/` n'est pas là, même quand le dépôt est complet."""
    monkeypatch.setattr(pont, "_modules", {})


@pytest.fixture(scope="session")
def sim_run(tmp_path_factory):
    """La capture pilotée et sa lecture sur la partie simulée, une fois pour tous les tests du plugin."""
    before, pont._modules = pont._modules, {}
    try:
        return run_simulated_capture(str(tmp_path_factory.mktemp("sim-home")))
    finally:
        pont._modules = before
