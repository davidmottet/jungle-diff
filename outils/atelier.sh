#!/bin/bash
# L'atelier : un espace de travail complet et séparé pour chaque PR, puis PC → GitHub → serveur.
#
#   outils/atelier.sh nouveau NOM            dossier à part, branche pr/NOM, appli, site et base d'essai à elle
#   outils/atelier.sh essai NOM [--fabriquees N]   refait la base d'essai : tes débriefs, ou N parties inventées
#   outils/atelier.sh donnees NOM [FICHIER]  remplit cette base avec une sauvegarde du vrai site (une copie : le vrai n'est pas touché)
#   outils/atelier.sh appli NOM              lance l'appli de cette PR, avec ses propres débriefs
#   outils/atelier.sh tester NOM             lance tous les tests sur le PC
#   outils/atelier.sh publier NOM            tests sur le PC, puis envoi de la branche sur GitHub
#   outils/atelier.sh en-ligne               met le vrai site à jour avec la branche principale de GitHub
#   outils/atelier.sh liste
#   outils/atelier.sh fermer NOM             efface l'espace et sa base (refuse si du travail n'est pas envoyé)
#
# Le serveur est un réglage, dans ~/.config/jungle-diff/serveur (jamais dans le dépôt). Changer de serveur, c'est changer ces lignes :
#   SERVEUR=utilisateur@machine              comme pour ssh
#   DOSSIER=/chemin/du/site                  contient depot.git, code, essais et backups
#   ESSAI=oui                                facultatif : « publier » lance aussi les tests du site sur le serveur, avant GitHub
set -euo pipefail

MAIN="$(cd "$(dirname "$0")/.." && pwd)"
MAIN="$(cd "$MAIN" && cd "$(git rev-parse --git-common-dir)/.." && pwd)"     # le dépôt d'origine, même lancé depuis un espace
SPACES="${JD_ATELIERS:-$(dirname "$MAIN")/jungle-diff-pr}"
CONFIG="${JD_SERVEUR:-$HOME/.config/jungle-diff/serveur}"
BRANCH=main

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
die() { printf '%s\n' "$*" >&2; exit 1; }
usage() { sed -n '4,12p' "$0" | sed 's/^# *//'; exit 2; }

need_name() {
  [[ "${1:-}" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || die "Donne un nom court pour la PR : minuscules, chiffres et tirets (par exemple « note-client »)."
  NAME=$1; SPACE="$SPACES/$NAME"
}
need_space() { need_name "${1:-}"; [ -d "$SPACE/site" ] || die "Pas d'espace « $NAME ». Crée-le : outils/atelier.sh nouveau $NAME"; }
need_docker() { docker info >/dev/null 2>&1 || die "Docker ne répond pas : lance Docker Desktop (ou OrbStack), puis recommence."; }

need_server() {
  [ -f "$CONFIG" ] || die "Aucun serveur réglé. Crée $CONFIG avec deux lignes : SERVEUR=utilisateur@machine et DOSSIER=/chemin/du/site"
  SERVEUR=$(sed -n 's/^SERVEUR=//p' "$CONFIG" | tail -1); DOSSIER=$(sed -n 's/^DOSSIER=//p' "$CONFIG" | tail -1)
  [[ "$SERVEUR" =~ ^[A-Za-z0-9][A-Za-z0-9._@-]*$ ]] || die "SERVEUR est mal écrit dans $CONFIG."
  [[ "$DOSSIER" =~ ^/[A-Za-z0-9._/-]+$ ]] || die "DOSSIER est mal écrit dans $CONFIG."
}
# Le dépôt du serveur où le PC dépose le code : créé la première fois.
need_mailbox() {
  on_server "$DOSSIER" <<'SH'
set -eu
mkdir -p "$1"
[ -d "$1/depot.git" ] || { git init --quiet --bare "$1/depot.git"; git --git-dir="$1/depot.git" symbolic-ref HEAD refs/heads/main; }
SH
}
# Les tests du site doivent-ils aussi tourner sur le serveur ? Non, sauf si le réglage le demande.
trial_on_server() {
  [ -f "$CONFIG" ] || return 1
  case "$(sed -n 's/^ESSAI=//p' "$CONFIG" | tail -1)" in
    oui) return 0 ;;
    non|"") return 1 ;;
    *) die "ESSAI vaut oui ou non dans $CONFIG." ;;
  esac
}
# Lance sur le serveur le script lu sur l'entrée standard ; $1, $2… lui sont passés.
on_server() { ssh "$SERVEUR" sh -s -- "$@"; }

free_port() {
  python3 - "$1" <<'PY'
import socket, sys
port = int(sys.argv[1])
while True:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            print(port)
            break
        except OSError:
            port += 1
PY
}
setting() { sed -n "s/^$1=//p" "$SPACE/site/.env" | tail -1; }

# Remplit la base et l'appli de cet espace : avec les débriefs de ce PC, seulement lus, ou avec $1 parties inventées.
# Les vraies parties ne passent que par un dossier temporaire à toi seul, sans pseudo ni image. Renvoie 1 en cas d'échec.
fill() {
  local made=${1:-} dir code=0 password origin
  local tool=("$SPACE/.venv/bin/python" "$SPACE/outils/base_essai.py")
  [ -f "${tool[1]}" ] || { echo "Cette branche est plus ancienne que la base d'essai : rien n'a été rempli. Mets-la à jour avec la branche principale."; return 0; }
  dir=$(mktemp -d); trap "rm -rf '$dir'" EXIT
  tool+=(--sortie "$dir/essai.jsonl.gz" --copies "$SPACE/.atelier-debriefs")
  if [ -z "$made" ]; then
    "${tool[@]}" || code=$?
    if [ "$code" = 3 ]; then made=20; echo "Aucun débrief à toi sur ce PC : la base est remplie de parties inventées."; fi
    [ "$code" = 0 ] || [ "$code" = 3 ] || return 1
  fi
  if [ -n "$made" ]; then
    "${tool[@]}" --fabriquees "$made" || return 1
    origin="$made parties INVENTÉES"
  else
    origin="TES débriefs, et les mêmes parties vues par le jungler d'en face"
  fi
  password=$(setting ATELIER_ESSAI)
  if [ -z "$password" ]; then
    password=$(python3 -c 'import secrets
print("-".join("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(4)) for _ in range(4)))') || return 1
    printf 'ATELIER_ESSAI=%s\n' "$password" >> "$SPACE/site/.env"
  fi
  { printf '%s\n' "$password"; cat "$dir/essai.jsonl.gz"; } | (cd "$SPACE/site" \
    && docker compose exec -T jungle-web /venv/bin/python manage.py charger_essai - --vider) || return 1
  rm -rf "$dir"
  printf '\nBase d'\''essai : %s.\nTous ces comptes ont le même mot de passe : %s\n' "$origin" "$password"
}

new() {
  need_name "${1:-}"; need_docker
  [ -e "$SPACE" ] && die "L'espace « $NAME » existe déjà : $SPACE"
  say "1/5  Dossier et branche"
  git -C "$MAIN" fetch --quiet origin "$BRANCH"
  mkdir -p "$SPACES"
  if git -C "$MAIN" show-ref --verify --quiet "refs/heads/pr/$NAME"; then
    git -C "$MAIN" worktree add --quiet "$SPACE" "pr/$NAME"
  else
    git -C "$MAIN" worktree add --quiet --no-track -b "pr/$NAME" "$SPACE" "origin/$BRANCH"
  fi
  local port app; port=$(free_port 8030); app=$(free_port 8780)
  cat > "$SPACE/site/.env" <<ENV
# Écrit par outils/atelier.sh : un site et une base réservés à cette PR.
COMPOSE_PROJECT_NAME=jungle-pr-$NAME
JD_IMAGE=jungle-pr-$NAME
JD_PORT=$port
ATELIER_APPLI=$app
ENV
  chmod 600 "$SPACE/site/.env"
  say "2/5  Appli"
  python3 -m venv "$SPACE/.venv"
  "$SPACE/.venv/bin/python" -m pip install --quiet --upgrade pip
  "$SPACE/.venv/bin/python" -m pip install --quiet --only-binary=:all: -r "$SPACE/requirements.txt" pytest
  say "3/5  Site et base de données (quelques minutes la première fois)"
  (cd "$SPACE/site" && docker compose up -d --build --wait jungle-web)
  say "4/5  Compte tout neuf"
  (cd "$SPACE/site" && printf 'demo\n' | docker compose exec -T jungle-web /venv/bin/python manage.py create_account demo)
  say "5/5  Base d'essai"
  fill || echo "La base d'essai n'a pas pu être remplie. Le reste marche ; pour réessayer : outils/atelier.sh essai $NAME" >&2
  say "Prêt."
  cat <<TXT
Dossier : $SPACE
Branche : pr/$NAME
Site    : http://localhost:$port   (comptes d'essai ci-dessus)
          compte « demo », mot de passe « demo » : sans partie, pour essayer une première connexion
Appli   : outils/atelier.sh appli $NAME
Base    : réservée à cette PR. Pour la refaire : outils/atelier.sh essai $NAME [--fabriquees 20]
          Pour y mettre à la place une copie du vrai site : outils/atelier.sh donnees $NAME
TXT
}

trial() {
  need_space "${1:-}"
  local made=
  if [ $# -gt 1 ]; then
    [ $# = 3 ] && [ "$2" = --fabriquees ] && [[ "$3" =~ ^[1-9][0-9]?$ ]] || usage
    made=$3
  fi
  need_docker
  (cd "$SPACE/site" && docker compose up -d --build --remove-orphans --wait jungle-web)
  fill "$made" || die "La base d'essai n'a pas pu être refaite."
  echo "Site : http://localhost:$(setting JD_PORT)"
}

data() {
  need_space "${1:-}"; need_docker
  local file=${2:-} tmp
  if [ -z "$file" ]; then
    need_server
    tmp=$(mktemp -d); trap "rm -rf '$tmp'" EXIT
    file="$tmp/copie.dump"
    say "Récupération de la dernière sauvegarde du site"
    on_server "$DOSSIER" > "$file" <<'SH'
set -eu
last=$(ls -1t "$1"/backups/jungle-diff-*.dump 2>/dev/null | head -1)
[ -n "$last" ] || { echo "Aucune sauvegarde dans $1/backups." >&2; exit 1; }
cat "$last"
SH
  fi
  (cd "$SPACE/site" && sh scripts/restore.sh "$file" --oui)
  echo "La base de « $NAME » contient une copie de tes parties. Connecte-toi avec ton compte habituel : http://localhost:$(setting JD_PORT)"
}

app() {
  need_space "${1:-}"
  cd "$SPACE"
  PYTHONPATH="$SPACE/plugin" JUNGLEDEBRIEF_HOME="$SPACE/.atelier-debriefs" exec .venv/bin/python -m jungledebrief --port "$(setting ATELIER_APPLI)" --demo --complet
}

run_tests() {
  need_space "${1:-}"; need_docker
  say "Tests de l'appli sur le PC (plusieurs minutes)"
  (cd "$SPACE" && .venv/bin/python -m pytest -q)
  say "Tests du site sur le PC"
  (cd "$SPACE/site" && docker compose --profile tests run --rm --build tests && docker compose --profile tests rm -fsv tests db-tests >/dev/null)
}

publish() {
  need_space "${1:-}"
  local there=; if trial_on_server; then there=1; need_server; fi
  [ -z "$(git -C "$SPACE" status --porcelain)" ] || die "Il reste des modifications non commitées dans $SPACE."
  git -C "$SPACE" fetch --quiet origin "$BRANCH"
  [ -n "$(git -C "$SPACE" log --oneline -1 "origin/$BRANCH..HEAD")" ] || die "Rien de nouveau sur pr/$NAME."
  run_tests "$NAME"
  if [ -n "$there" ]; then try_on_server; fi
  say "Envoi sur GitHub"
  git -C "$SPACE" push -u origin "pr/$NAME"
  echo "Il reste à ouvrir la PR sur GitHub. Une fois fusionnée : outils/atelier.sh en-ligne"
}

try_on_server() {
  say "Essai sur le serveur (le vrai site n'est pas touché)"
  need_mailbox
  git -C "$SPACE" push --quiet --force "$SERVEUR:$DOSSIER/depot.git" "HEAD:refs/heads/pr/$NAME"
  on_server "$DOSSIER" "$NAME" <<'SH'
set -eu
dir="$1/essais/$2"
export COMPOSE_PROJECT_NAME="jungle-essai-$2" JD_IMAGE="jungle-essai-$2"
clean() {
  [ -d "$dir/site" ] && (cd "$dir/site" && docker compose --profile tests down --volumes --rmi local >/dev/null 2>&1 </dev/null) || true
  rm -rf "$dir"
}
trap clean EXIT
clean
mkdir -p "$1/essais"
git clone --quiet --branch "pr/$2" "$1/depot.git" "$dir"
cd "$dir/site"
docker compose --profile tests run --rm --build tests </dev/null
echo "Essai réussi sur le serveur."
SH
}

online() {
  need_server
  git -C "$MAIN" fetch --quiet origin "$BRANCH"
  local sha; sha=$(git -C "$MAIN" rev-parse "origin/$BRANCH")
  echo "Le vrai site sur $SERVEUR va passer à : $(git -C "$MAIN" log -1 --format='%h %s' "$sha")"
  printf "Il est coupé quelques secondes. Écris « oui » pour continuer : "
  local answer; read -r answer; [ "$answer" = "oui" ] || die "Rien n'a été touché."
  need_mailbox
  git -C "$MAIN" push --quiet --force "$SERVEUR:$DOSSIER/depot.git" "$sha:refs/heads/$BRANCH"
  on_server "$DOSSIER" "$sha" <<'SH'
set -eu
cd "$1/code/site" 2>/dev/null || { echo "Le site n'est pas encore installé dans $1/code." >&2; exit 1; }
git fetch --quiet "$1/depot.git" "$2"
# Le script de la nouvelle version, pas celui de la version qui tourne : lui sait mettre la nouvelle en place.
trap 'rm -f scripts/.update.sh' EXIT
git show "$2:site/scripts/update.sh" > scripts/.update.sh
JD_BACKUP_DIR="$1/backups" sh scripts/.update.sh "$2" </dev/null
SH
}

list() {
  git -C "$MAIN" worktree list | grep -F "$SPACES/" || echo "Aucun espace ouvert."
}

close() {
  need_space "${1:-}"; need_docker
  [ -z "$(git -C "$SPACE" status --porcelain)" ] || die "Il reste des modifications non commitées dans $SPACE : rien n'a été effacé."
  git -C "$SPACE" fetch --quiet origin
  local sent; sent=$(git -C "$SPACE" branch -r --contains HEAD)
  [ -n "$sent" ] || die "Des commits de pr/$NAME ne sont pas sur GitHub : rien n'a été effacé."
  (cd "$SPACE/site" && docker compose --profile tests down --volumes --rmi local)
  git -C "$MAIN" worktree remove --force "$SPACE"
  echo "Espace « $NAME » effacé, avec sa base. La branche pr/$NAME est gardée."
}

case "${1:-}" in
  nouveau) new "${2:-}" ;;
  essai) shift; trial "$@" ;;
  donnees) data "${2:-}" "${3:-}" ;;
  appli) app "${2:-}" ;;
  tester) run_tests "${2:-}" ;;
  publier) publish "${2:-}" ;;
  en-ligne) online ;;
  liste) list ;;
  fermer) close "${2:-}" ;;
  *) usage ;;
esac
