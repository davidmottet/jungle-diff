#!/bin/sh
# Met le schéma de la base à jour, avec le rôle propriétaire, puis redonne ses droits au rôle du site. S'arrête ensuite.
set -eu
PY=/venv/bin/python
$PY manage.py migrate --noinput
$PY manage.py accorder_droits
