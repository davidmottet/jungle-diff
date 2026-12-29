#!/bin/sh
# Démarrage du site. Le schéma de la base est mis à jour avant, par le service « migrate » : ce conteneur-ci n'en a ni le
# droit, ni le mot de passe.
set -eu
PY=/venv/bin/python
$PY manage.py check --fail-level ERROR
$PY manage.py migrate --check >/dev/null || {
  echo "La base n'est pas joignable, ou pas à jour. Lance : docker compose up -d (le service « migrate » s'en charge)." >&2
  sleep 5
  exit 1
}
# Après une mise à jour, les calculs sont refaits pendant que le site tourne déjà.
( $PY manage.py refaire_calculs || echo "Des parties n'ont pas pu être recalculées ; le site tourne quand même." >&2 ) &
exec /venv/bin/gunicorn config.wsgi
