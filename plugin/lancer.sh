#!/bin/bash
# Lance Jungle Diff.
# Au premier lancement, crée un environnement Python dans le dossier .venv (à côté de ce fichier)
# et y installe les quatre bibliothèques listées dans requirements.txt. Rien n'est installé ailleurs.

cd "$(dirname "$0")" || exit 1

ready() {
  [ -x .venv/bin/python ] && .venv/bin/python -c 'import cv2, numpy, mss, certifi' >/dev/null 2>&1
}

if ! ready; then
  echo "Première installation (une à deux minutes, il faut être connecté à Internet)…"
  installed=""
  for candidate in python3.13 python3.12 python3.11 python3.14 python3.10 python3 python3.9 \
                   /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
    py="$(command -v "$candidate" 2>/dev/null)" || continue
    "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1 || continue
    echo "  avec $py ($("$py" -c 'import sys; print("Python %d.%d.%d" % sys.version_info[:3])'))"
    rm -rf .venv
    if "$py" -m venv .venv >/dev/null 2>&1 \
       && .venv/bin/python -m pip install --quiet --upgrade pip >/dev/null 2>&1 \
       && .venv/bin/python -m pip install --quiet --only-binary=:all: -r requirements.txt \
       && ready; then
      installed="oui"
      break
    fi
    echo "  l'installation n'a pas abouti avec ce Python, j'essaie le suivant."
  done
  if [ -z "$installed" ]; then
    rm -rf .venv
    echo
    echo "Impossible d'installer l'appli : il faut Python 3.9 ou plus récent."
    echo "- Si macOS vient de proposer d'installer les « outils de ligne de commande », accepte,"
    echo "  attends la fin de l'installation, puis relance cette commande."
    echo "- Sinon, installe Python depuis https://www.python.org/downloads/ puis relance cette commande."
    exit 1
  fi
fi

PYTHONPATH="$PWD/plugin" exec .venv/bin/python -m jungledebrief "$@"
