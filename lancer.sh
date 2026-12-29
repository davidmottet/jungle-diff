#!/bin/bash
# Lance Jungle Diff. Tout se passe dans plugin/lancer.sh ; les bibliothèques restent dans le dossier .venv d'ici.
cd "$(dirname "$0")" || exit 1
JUNGLEDEBRIEF_VENV="$PWD/.venv" exec bash plugin/lancer.sh "$@"
