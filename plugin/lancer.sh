#!/bin/bash
# Lance Jungle Diff.
# Au premier lancement, crée un environnement Python dans le dossier .venv (à côté de ce fichier, ou à la racine du projet
# quand c'est le lancer.sh de la racine qui appelle) et y installe les quatre bibliothèques listées dans requirements.txt.
# Rien n'est installé ailleurs.

cd "$(dirname "$0")" || exit 1
VENV="$PWD/.venv"
case "${JUNGLEDEBRIEF_VENV:-}" in /*/.venv) VENV="$JUNGLEDEBRIEF_VENV" ;; esac      # un dossier .venv, et rien d'autre

ready() {
  [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -c 'import cv2, numpy, mss, certifi' >/dev/null 2>&1
}

if ! ready; then
  echo "Première installation (une à deux minutes, il faut être connecté à Internet)…"
  installed=""
  for candidate in python3.13 python3.12 python3.11 python3.14 python3.10 python3 python3.9 \
                   /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
    py="$(command -v "$candidate" 2>/dev/null)" || continue
    "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1 || continue
    echo "  avec $py ($("$py" -c 'import sys; print("Python %d.%d.%d" % sys.version_info[:3])'))"
    rm -rf "$VENV"
    if "$py" -m venv "$VENV" >/dev/null 2>&1 \
       && "$VENV/bin/python" -m pip install --quiet --upgrade pip >/dev/null 2>&1 \
       && "$VENV/bin/python" -m pip install --quiet --only-binary=:all: -r requirements.txt \
       && ready; then
      installed="oui"
      break
    fi
    echo "  l'installation n'a pas abouti avec ce Python, j'essaie le suivant."
  done
  if [ -z "$installed" ]; then
    rm -rf "$VENV"
    echo
    echo "Impossible d'installer l'appli : il faut Python 3.9 ou plus récent."
    echo "- Si macOS vient de proposer d'installer les « outils de ligne de commande », accepte,"
    echo "  attends la fin de l'installation, puis relance cette commande."
    echo "- Sinon, installe Python depuis https://www.python.org/downloads/ puis relance cette commande."
    exit 1
  fi
fi

PYTHONPATH="$PWD" exec "$VENV/bin/python" -m jungledebrief "$@"
