#!/bin/sh
# Met à jour un site installé sur un serveur, sans poser de question. À lancer là où il tourne :
#
#   scripts/update.sh              la dernière version de la branche principale
#   scripts/update.sh VERSION      une version que git connaît déjà ici (commit ou étiquette)
#
# La base est copiée avant. Si la nouvelle version ne répond pas, l'ancienne est remise, et le code de sortie est 1.
# Le site est coupé une dizaine de secondes. Ensuite, si les règles ont changé, le service d'analyse refait tout seul
# l'analyse des parties : le site marche pendant ce temps, et chaque débrief d'avant reste lisible jusqu'au nouveau.
set -eu
die() { echo "$1" >&2; exit 1; }

start() {
  # Le site s'est d'abord appelé « web » : un retour en arrière peut mener à une de ces versions.
  all=$(docker compose config --services </dev/null) || return 1
  service=$(echo "$all" | grep -Ex 'jungle-web|web') || return 1
  worker=$(echo "$all" | grep -x 'jungle-analyse') || worker=          # absent avant la version 0.7
  # « --wait-timeout » rend parfois 0 avec d'anciens compose (2.27) : on demande donc au site s'il répond.
  docker compose up -d --build --remove-orphans --wait --wait-timeout 90 "$service" $worker </dev/null \
    && docker compose exec -T "$service" /venv/bin/python scripts/healthcheck.py </dev/null \
    && { [ -z "$worker" ] || docker compose exec -T "$worker" /venv/bin/python scripts/healthcheck.py analyse </dev/null; }
}

main() {
  cd "$(dirname "$0")/.."
  [ -f .env ] || die "Il manque $PWD/.env : rien n'a été touché."
  # Sans cette ligne, « docker compose » prendrait compose.yaml, fait pour un essai sur ta machine.
  [ -n "${COMPOSE_FILE:-}" ] || grep -q '^COMPOSE_FILE=.' .env \
    || die "Ajoute COMPOSE_FILE dans $PWD/.env (voir .env.example) : rien n'a été touché."
  before=$(git rev-parse HEAD)
  if [ $# = 0 ]; then
    git fetch --quiet origin main
    set -- FETCH_HEAD
  fi
  after=$(git rev-parse --verify --quiet "$1^{commit}") || die "Version inconnue ici : $1. Rien n'a été touché."
  echo "Sauvegarde de la base…"
  sh scripts/backup.sh </dev/null || die "La sauvegarde a échoué : rien n'a été touché."
  git checkout --quiet --detach "$after" || die "Des fichiers ont été modifiés ici : rien n'a été touché."
  if start; then
    echo "En ligne : $(git log -1 --format='%h %s')"
    return
  fi
  echo "La nouvelle version ne répond pas : retour à la précédente." >&2
  git checkout --quiet --detach "$before"
  if start; then echo "L'ancienne version tourne de nouveau." >&2; else echo "L'ancienne version ne répond pas non plus." >&2; fi
  echo "Pour remettre aussi la base d'avant : scripts/restore.sh, avec la copie faite plus haut." >&2
  exit 1
}
main "$@"; exit          # sur une seule ligne : ce fichier change pendant la mise à jour
