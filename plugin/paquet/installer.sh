#!/bin/bash
# Installe, dans le Python courant, de quoi fabriquer et tester l'appli : versions exactes, empreintes vérifiées.
# Rien n'est construit depuis un code source, sauf proxy-tools (une page de Python pur) qui n'existe que comme ça ; on le
# construit avec le setuptools vérifié juste avant, sans rien télécharger d'autre.
set -euo pipefail
cd "$(dirname "$0")"
python -m pip install --require-hashes --only-binary :all: -r exigences-outils.txt
python -m pip install --require-hashes --only-binary :all: --no-binary proxy-tools --no-build-isolation -r exigences.txt
python -m pip check
