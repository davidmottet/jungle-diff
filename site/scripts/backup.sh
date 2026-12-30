#!/bin/sh
# Copie de la base dans un fichier, à lancer sur la machine qui héberge le site. Garde les 7 dernières copies.
#
#   scripts/backup.sh
#
# Le site est celui que désigne COMPOSE_FILE (.env) ; sans .env, celui de compose.yaml.
# JD_BACKUP_DIR (.env, ou devant la commande) : dossier des copies, site/backups par défaut.
set -eu
cd "$(dirname "$0")/.."
DIR=${JD_BACKUP_DIR:-$(sed -n 's/^JD_BACKUP_DIR=//p' .env 2>/dev/null | tail -n 1)}
DIR=${DIR:-./backups}
KEEP=7
umask 077
mkdir -p "$DIR"
FILE="$DIR/jungle-diff-$(date +%Y%m%d-%H%M%S).dump"
trap 'rm -f "$FILE.tmp"' EXIT
trap 'exit 1' HUP INT TERM

# Sans les navigateurs connectés : qui lirait la copie entrerait dans les comptes. Ni les compteurs d'essais, inutiles.
docker compose exec -T db pg_dump -U jungle_owner -d jungle --format=custom --no-owner --no-privileges \
  --exclude-table-data=django_session --exclude-table-data=parties_throttle \
  --exclude-table-data=parties_pairing > "$FILE.tmp"
# Une copie illisible ne remplace jamais une bonne : on la relit avant de la garder.
docker compose exec -T db pg_restore --list < "$FILE.tmp" | grep -q "TABLE DATA public parties_game" \
  && docker compose exec -T db pg_restore --file=/dev/null < "$FILE.tmp" \
  || { echo "La copie est illisible ou incomplète : elle n'est pas gardée." >&2; exit 1; }
mv "$FILE.tmp" "$FILE"
ls -1t "$DIR"/jungle-diff-*.dump | tail -n +$((KEEP + 1)) | while IFS= read -r old; do rm -f -- "$old"; done
echo "Copie faite : $FILE"
