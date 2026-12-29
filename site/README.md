# Jungle Diff : le site

Un site à héberger chez toi. Il range les débriefs envoyés par l'appli Mac et en tire ton style de jeu.
Chaque compte ne voit que ses parties.

L'appli envoie le débrief, les trajets, le fond de carte et les portraits des champions.
Elle n'envoie ni les images filmées, ni les pseudos. Elle envoie aussi le numéro de la partie : avec lui, on peut retrouver
les pseudos des dix joueurs chez Riot. Ne partage donc ni la base, ni une copie, ni un export avec n'importe qui.

Il te faut Docker avec Compose. Toutes les commandes se lancent depuis le dossier `site/`.

## L'essayer sur ta machine

```sh
docker compose up -d --build
printf '%s\n' 'un mot de passe provisoire' | docker compose exec -T web /venv/bin/python manage.py create_account NOM
```

Ouvre http://localhost:8020 et connecte-toi. Le site te demande d'abord de choisir ton vrai mot de passe.
Il ne répond qu'à cette machine.
Port déjà pris : `JD_PORT=8021 docker compose up -d`.

## L'installer derrière un reverse proxy

Le reverse proxy (Caddy, Traefik, nginx…) s'occupe du HTTPS. Le site ne publie aucun port : le proxy le rejoint par un
réseau Docker commun.

1. Copie les réglages, puis remplis `.env`. Chaque ligne y est expliquée.

   ```sh
   cp .env.example .env
   chmod 600 .env
   ```

2. Lance le site. Il refuse de démarrer s'il manque un secret ou si un secret est trop court.

   ```sh
   docker compose -f compose.proxy.yaml up -d --build
   ```

   Crée ensuite ton compte (voir « Les comptes »).

3. Dirige le nom du site vers `http://jungle-diff:8000`. Avec Caddy :

   ```
   jungle.example.com {
       reverse_proxy jungle-diff:8000
   }
   ```

   Le proxy doit transmettre `Host`, `X-Forwarded-Proto` et `X-Forwarded-For`. Caddy le fait déjà. Avec nginx, ajoute
   aussi `client_max_body_size 5m;`.

4. Connecte-toi depuis ton téléphone, hors du Wi-Fi, et regarde « Activité du compte » : le réseau noté doit être celui du
   téléphone. Si c'est une adresse de Docker (172.…), le proxy ne voit pas les visiteurs : quelques erreurs d'une seule
   personne bloqueraient alors la connexion de tout le monde. Le journal du site le signale souvent aussi.

`JD_TRUSTED_PROXY` compte beaucoup. Trop étroit, le site renvoie sans fin vers le HTTPS. Trop large, un conteneur voisin peut se
donner une fausse adresse et contourner la limite d'essais. Deux façons sûres de le remplir :

- **Un réseau réservé au proxy et à ce site** : `docker network create --subnet 172.30.9.0/24 jungle-proxy`, puis relie le
  proxy à ce réseau. Dans `.env`, mets `JD_PROXY_NETWORK=jungle-proxy` et `JD_TRUSTED_PROXY=172.30.9.0/24`. Le site rappelle
  au démarrage que tout le réseau est cru : ici, c'est voulu.
- **Un réseau partagé avec d'autres sites** : mets l'adresse du proxy seul. Pour qu'elle ne change pas, fixe-la dans la
  configuration du proxy (`networks: {proxy: {ipv4_address: 172.30.0.2}}`), sur un réseau créé avec `--subnet` : sinon,
  Docker choisit lui-même les adresses du réseau.

Pour la suite, ajoute `-f compose.proxy.yaml` à chaque commande `docker compose`, ou lance une fois
`export COMPOSE_FILE=compose.proxy.yaml`.

## Les comptes

Il n'y a pas de page d'inscription. Un compte se crée ici, avec un mot de passe provisoire :

```sh
read -rs MDP; printf '%s\n' "$MDP" | docker compose exec -T web /venv/bin/python manage.py create_account NOM; unset MDP
```

La commande attend que tu tapes le mot de passe, sans l'afficher ni le laisser dans l'historique. À la première connexion, le
site en demande un autre. D'ici là, rien d'autre ne s'ouvre : ni page, ni code pour un Mac, ni envoi. Si le compte existe déjà, la
commande ne change rien.

Mot de passe oublié (les navigateurs connectés à ce compte seront déconnectés) :

```sh
read -rs MDP; printf '%s\n' "$MDP" | docker compose exec -T web /venv/bin/python manage.py create_account NOM --remplacer; unset MDP
```

Le nouveau mot de passe est provisoire lui aussi : la personne choisit le sien à la connexion.

`JD_ADMIN=1` allume une page de gestion des comptes sur `/admin/`, pour les comptes créés avec
`create_account NOM --superuser`. Elle redemande le mot de passe et se referme au bout de 15 minutes.
Elle est éteinte par défaut.

## Connecter ton Mac

1. Sur le site, ouvre « Appareils », donne un nom à ton Mac et crée un code. Il ne s'affiche qu'une fois.
2. Dans l'appli, sur l'accueil, colle ce code dans « Ton site ».
3. Les prochains débriefs partent tout seuls. « Tout envoyer » envoie ceux que tu as déjà.

Un code permet d'envoyer des parties, de remplacer celles du compte et de les lister, rien d'autre. Mac perdu ou code vu par
quelqu'un : révoque-le dans « Appareils ». L'activité du compte dit quand des parties ont été remplacées. Pour
retrouver l'original, supprime la partie du site, puis clique sur « Tout envoyer » dans l'appli.

## Sauvegarder et remettre en place

```sh
scripts/backup.sh
scripts/restore.sh backups/jungle-diff-AAAAMMJJ-HHMMSS.dump
```

La copie contient les comptes et les parties, pas les navigateurs connectés ni les mots de passe de la base. Elle va dans `site/backups/`, ou dans le dossier donné par `JD_BACKUP_DIR`. Les 7 dernières sont gardées.
Range-en une sur une autre machine. Pour une copie chaque nuit, avec cron :

```
30 4 * * * cd /chemin/vers/jungle-diff/site && COMPOSE_FILE=compose.proxy.yaml scripts/backup.sh
```

La remise en place efface ce qui est arrivé depuis la copie. Un fichier abîmé est refusé avant de toucher à la base.
Tout le monde est déconnecté. Attention : un code révoqué ou un mot de passe changé depuis la copie vaut de nouveau. S'il avait
été volé, révoque le code et change le mot de passe encore une fois.
Garde aussi `.env` en lieu sûr : il n'est pas dans la copie.

## Mettre à jour

```sh
scripts/backup.sh
git pull
docker compose up -d --build
```

Le service `migrate` met la base à jour, puis s'arrête ; le site démarre ensuite. Les tableaux et les résumés de style sont refaits
pendant qu'il tourne. Pour tout refaire à la main :

```sh
docker compose exec web /venv/bin/python manage.py refaire_calculs --tout
```

Si ta base date d'avant le script `20-roles.sh`, lance-le une fois : il retire au site un droit qui permettait de faire échouer
les copies.

```sh
docker compose exec db sh /docker-entrypoint-initdb.d/20-roles.sh
```

## La base de données

PostgreSQL 17. Le débrief reçu est gardé tel quel, compressé. Les autres tables en sont tirées à la réception, dans la même
transaction : si un calcul échoue, rien n'est enregistré à moitié.

| Table | Ce qu'elle contient |
|---|---|
| `parties_user` | Les comptes : nom, mot de passe haché, mot de passe à changer ou non |
| `parties_device` | Les Mac reliés : nom, empreinte du code, dernière utilisation, date de révocation |
| `parties_game` | Une ligne par partie : date, durée, résultat, débrief compressé, résumé de style |
| `parties_playerstat` | Les dix joueurs d'une partie, sans pseudo : champion, équipe, rôle, chiffres de fin. Un seul est « toi » |
| `parties_moment` | Les moments clés : heure, genre, gagné ou perdu, où tu étais, poids |
| `parties_picture` | Les fonds de carte et les portraits, rangés une seule fois par compte |
| `parties_portrait` | Quel portrait va avec quel champion dans une partie |
| `parties_securityevent` | L'activité du compte : connexions, mot de passe, appareils, parties remplacées, export. Effacée après 90 jours |
| `parties_throttle` | Les compteurs qui limitent les essais et les envois |
| `django_session` | Les navigateurs connectés |
| `django_admin_log` | Ce qui a été fait dans `/admin/`. Effacé après 90 jours, ou avec le compte concerné |

La base vérifie elle-même ce qu'elle reçoit : une partie n'existe qu'une fois par compte, un champion une fois par partie, les durées
et les chiffres restent dans des bornes. Supprimer une partie ou un compte emporte tout ce qui en dépend.

Trois rôles, avec des droits différents :

| Rôle | Qui s'en sert | Ce qu'il peut faire |
|---|---|---|
| `postgres` | Personne à distance | Administrer. Il n'a pas de mot de passe : il n'existe que depuis l'intérieur du conteneur de la base |
| `jungle_owner` | `migrate`, sauvegardes | Créer et modifier les tables. Mot de passe : `JD_DB_OWNER_PASSWORD` |
| `jungle_app` | Le site | Lire et écrire des lignes, rien d'autre. Mot de passe : `JD_DB_PASSWORD` |

Le conteneur du site ne reçoit pas le mot de passe de `jungle_owner`. Pour changer un mot de passe plus tard, change-le dans `.env`,
puis lance ces trois commandes. Elles remettent aussi les réglages d'origine des deux rôles, à faire si quelqu'un a pu agir à
la place du site :

```sh
docker compose up -d --wait db
docker compose exec db sh /docker-entrypoint-initdb.d/20-roles.sh
docker compose up -d
```

## Tout effacer

`docker compose down` arrête le site et garde les données. `docker compose down -v` efface aussi la base.

## Ce qui est protégé, et ce qui ne l'est pas

Protégé :

- Tout demande une connexion, sauf la page de connexion, les fichiers de style et de script, le numéro de version et
  l'état du site.
- Les mots de passe sont hachés avec Argon2id. Les codes des appareils ne sont gardés que sous forme d'empreinte.
- Les essais de connexion sont limités par adresse et par compte. Quelqu'un qui s'acharne sur ton compte ne bloque pas
  un navigateur où tu t'es déjà connecté avec ton mot de passe actuel.
- Une session volée ne peut ni deviner ton mot de passe, ni t'empêcher de le changer, ce qui la ferme.
- Chaque partie reçue est contrôlée : taille, contenu, images, pseudos retirés s'il en restait.
- Le site tourne sans droits d'administration, sur un disque en lecture seule. La base n'a pas accès à Internet.
- Le site ne peut ni créer, ni modifier, ni supprimer une table, ni lire les mots de passe de la base.
- La page « Compte » montre les 20 derniers événements (connexions, appareils, parties remplacées) et, à part, le nombre
  d'essais refusés. Seul le réseau est noté, pas l'adresse complète.

Pas protégé :

- La base et ses copies ne sont pas chiffrées. Qui administre la machine peut tout lire.
- Le site ne garde aucun pseudo, mais le numéro de chaque partie permet de les retrouver chez Riot.
- Il n'y a pas de double authentification. Choisis un mot de passe long, que tu n'utilises nulle part ailleurs.
- Le site ne résiste pas à une inondation de requêtes : c'est au reverse proxy, ou à un accès par VPN, de la filtrer.
- Qui a un code valide peut inventer une partie, ou en remplacer une par n'importe quoi. Seul le compte de ce code est touché,
  et le débrief d'origine reste sur le Mac tant que tu ne l'y supprimes pas.

## Les tests

```sh
docker compose --profile tests run --rm --build tests
docker compose --profile tests down
```
