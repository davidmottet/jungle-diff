#!/bin/sh
# Copie de la base dans un fichier, à lancer sur la machine qui héberge le site. Garde les 7 dernières copies.
#
#   scripts/backup.sh                                       site local (compose.yaml)
#   COMPOSE_FILE=compose.proxy.yaml scripts/backup.sh       site derrière un reverse proxy
#
# JD_BACKUP_DIR : dossier des copies (par défaut, site/backups).
set -eu
cd "$(dirname "$0")/.."
DIR=${JD_BACKUP_DIR:-./backups}
KEEP=7
umask 077
mkdir -p "$DIR"
FILE="$DIR/jungle-diff-$(date +%Y%m%d-%H%M%S).dump"
trap 'rm -f "$FILE.tmp"' EXIT

# Sans les navigateurs connectés : qui lirait la copie entrerait dans les comptes. Ni les compteurs d'essais, inutiles.
docker compose exec -T db pg_dump -U jungle_owner -d jungle --format=custom --no-owner --no-privileges \
  --exclude-table-data=django_session --exclude-table-data=parties_throttle > "$FILE.tmp"
# Une copie illisible ne remplace jamais une bonne : on la relit avant de la garder.
docker compose exec -T db pg_restore --list < "$FILE.tmp" | grep -q "TABLE DATA public parties_game" \
  && docker compose exec -T db pg_restore --file=/dev/null < "$FILE.tmp" \
  || { echo "La copie est illisible ou incomplète : elle n'est pas gardée." >&2; exit 1; }
mv "$FILE.tmp" "$FILE"
ls -1t "$DIR"/jungle-diff-*.dump | tail -n +$((KEEP + 1)) | while IFS= read -r old; do rm -f -- "$old"; done
echo "Copie faite : $FILE"
