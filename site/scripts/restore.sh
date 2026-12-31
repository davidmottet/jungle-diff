#!/bin/sh
# Remet la base dans l'état d'une copie : scripts/restore.sh backups/jungle-diff-AAAAMMJJ-HHMMSS.dump [--oui]
# Tout ce qui est arrivé sur le site depuis cette copie est perdu. Le site est choisi comme pour backup.sh.
set -eu
FILE=${1:-}
[ -n "$FILE" ] && [ -f "$FILE" ] || { echo "Usage : scripts/restore.sh FICHIER.dump [--oui]" >&2; exit 2; }
FILE=$(cd "$(dirname "$FILE")" && pwd)/$(basename "$FILE")
cd "$(dirname "$0")/.."

docker compose up -d --wait db
# Le fichier est relu en entier avant de toucher à quoi que ce soit : une copie tronquée est refusée ici.
docker compose exec -T db pg_restore --list < "$FILE" | grep -q "TABLE DATA public parties_game" \
  && docker compose exec -T db pg_restore --file=/dev/null < "$FILE" \
  || { echo "Ce fichier n'est pas une copie complète du site : rien n'a été touché." >&2; exit 1; }
if [ "${2:-}" != "--oui" ]; then
  printf "Remplacer tout le contenu du site par cette copie ? Écris « oui » : "
  read -r answer
  [ "$answer" = "oui" ] || { echo "Rien n'a été touché."; exit 1; }
fi
docker compose stop jungle-web jungle-analyse jungle-notifs
# Au redémarrage, le service « migrate » redonne ses droits au site et met la copie au niveau de cette version.
trap 'docker compose up -d --wait --wait-timeout 90 jungle-web jungle-analyse jungle-notifs' EXIT
# Un rôle a pu changer ses propres réglages : ils ne sont pas dans la copie, on remet ceux d'origine.
docker compose exec -T db sh /docker-entrypoint-initdb.d/20-roles.sh < /dev/null
# Une seule transaction, validée seulement si la copie a été lue jusqu'au bout. Sinon, la base reste comme avant.
{ echo "SET client_min_messages = warning; BEGIN; DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
  docker compose exec -T db pg_restore --no-owner --no-privileges --file=- < "$FILE" \
    && echo "TRUNCATE public.django_session; COMMIT; SELECT 'remise-faite';"      # une session volée ne revient pas
} | docker compose exec -T db psql -U jungle_owner -d jungle --quiet -v ON_ERROR_STOP=1 | grep -q "remise-faite" \
  || { echo "La remise en place a échoué : la base est restée comme avant." >&2; exit 1; }
echo "Copie remise en place. Tous les navigateurs sont déconnectés."
echo "Les codes d'appareils révoqués et les mots de passe changés depuis cette copie valent de nouveau :"
echo "si l'un d'eux avait été volé, révoque le code et change le mot de passe encore une fois."
