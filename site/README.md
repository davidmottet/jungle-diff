# Jungle Diff : le site

Un site à héberger chez toi. Il reçoit les parties envoyées par [le plugin](../plugin/README.md), en fait le débrief avec
[l'analyse](../analyse/README.md) et décrit ton style de jeu.
Chaque compte ne voit que ses parties.

L'appli envoie ce qu'elle a mesuré (trajets, événements, chiffres), le fond de carte et les portraits des champions : c'est
[le relevé](../docs/RELEVE.md). Le site le garde. Elle n'envoie ni les images filmées, ni les pseudos. Elle envoie aussi le numéro de la partie : avec lui, on peut retrouver
les pseudos des dix joueurs chez Riot. Ne partage donc ni la base, ni une copie, ni un export avec n'importe qui.

Il te faut Docker avec Compose. Toutes les commandes se lancent depuis le dossier `site/`.

## L'essayer sur ta machine

```sh
docker compose up -d --build
printf '%s\n' 'un mot de passe provisoire' | docker compose exec -T jungle-web /venv/bin/python manage.py create_account NOM
```

Ouvre http://localhost:8020 et connecte-toi. Le site te demande d'abord de choisir ton vrai mot de passe.
Il ne répond qu'à cette machine.
Port déjà pris : `JD_PORT=8021 docker compose up -d`.

## Installer sur un serveur

Il faut Docker 25 ou plus récent, et un reverse proxy déjà en place pour le HTTPS. Le site ne publie aucun port : le proxy le rejoint
par un réseau Docker commun. Le type de serveur ne change que `.env`. Prévois le nom du site dans le DNS avant de commencer.

### Pour tous les serveurs

1. Récupère le dépôt et prépare les réglages.

   ```sh
   git clone ADRESSE_DU_DÉPÔT code
   cd code/site
   cp .env.example .env
   chmod 600 .env
   ```

2. Remplis `.env`. Chaque ligne y est expliquée. Pour créer un secret, et pour connaître l'adresse à mettre dans `JD_TRUSTED_PROXY` :

   ```sh
   head -c 48 /dev/urandom | base64
   docker inspect -f '{{(index .NetworkSettings.Networks "NOM_DU_RÉSEAU").IPAddress}}' CONTENEUR_DU_PROXY
   ```

3. Fais les réglages propres à ton proxy, plus bas : Caddy, nginx ou Traefik.

4. Lance le site. Il refuse de démarrer s'il manque un secret ou si un secret est trop court.

   ```sh
   docker compose up -d --build --wait jungle-web
   docker compose ps
   ```

5. Crée ton compte (voir « Les comptes »), puis connecte-toi depuis ton téléphone, hors du Wi-Fi. Sur la page « Compte », le
   réseau noté doit être celui du téléphone. Si c'est une adresse de Docker (172.…), le site ne voit pas les vrais visiteurs :
   quelques erreurs d'une seule personne bloqueraient alors la connexion de tout le monde. Le journal du site le signale souvent aussi.

`COMPOSE_FILE`, dans `.env`, dit quels fichiers compose servent ici. Lance donc toutes les commandes depuis `site/`, sans option `-f`.

`JD_TRUSTED_PROXY` compte beaucoup. Trop étroit, le site renvoie sans fin vers le HTTPS. Trop large, un conteneur voisin peut se
donner une fausse adresse et contourner la limite d'essais. Deux façons sûres de le remplir :

- **Un réseau réservé au proxy et à ce site** : `docker network create --subnet 172.30.9.0/24 jungle-proxy`, puis relie le
  proxy à ce réseau. Dans `.env`, mets `JD_PROXY_NETWORK=jungle-proxy` et `JD_TRUSTED_PROXY=172.30.9.0/24`. Le site rappelle
  au démarrage que tout le réseau est cru : ici, c'est voulu.
- **Un réseau partagé avec d'autres sites** : mets l'adresse du proxy seul. Pour qu'elle ne change pas, fixe-la dans la
  configuration du proxy (`networks: {proxy: {ipv4_address: 172.30.0.2}}`), sur un réseau créé avec `--subnet` : sinon,
  Docker choisit lui-même les adresses du réseau.

### Avec Caddy ou nginx

Dans `.env`, garde `COMPOSE_FILE=compose.proxy.yaml` et mets le réseau de Caddy dans `JD_PROXY_NETWORK`. Dans le Caddyfile :

```
jungle.exemple.org {
    reverse_proxy jungle-diff:8000
}
```

Avec un autre proxy, le principe est le même : il transmet `Host`, `X-Forwarded-Proto` et `X-Forwarded-For`. Caddy le fait déjà.
Avec nginx, dans le `server` qui fait le HTTPS :

```
location / {
    proxy_pass http://jungle-diff:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
    client_max_body_size 5m;
}
```

### Avec Traefik

Pour Traefik v3 avec le fournisseur `docker`. Il lit tout seul les étiquettes du site. La seule chose à régler
chez lui est une adresse fixe, si tu choisis cette façon de remplir `JD_TRUSTED_PROXY`. Dans `.env` :

```sh
COMPOSE_FILE=compose.proxy.yaml:compose.traefik.yaml
JD_PROXY_NETWORK=traefik-net
JD_TRAEFIK_ENTRYPOINT=websecure
JD_TRAEFIK_RESOLVER=myresolver
```

Mets les noms de ta configuration : le réseau partagé, le point d'entrée HTTPS et le résolveur de certificats. Les deux derniers
sont ici à leur valeur par défaut. Traefik demande le certificat tout seul au premier démarrage.

- Le renvoi du HTTP vers le HTTPS se règle sur le point d'entrée du port 80, dans Traefik.
- N'allume pas `forwardedHeaders.insecure` sur le point d'entrée HTTPS : les visiteurs pourraient se donner une fausse adresse.
- Traefik n'envoie rien vers le site tant qu'il n'est pas prêt. Pendant une mise à jour, le visiteur voit donc une erreur 502 ou 404.

### La place que ça prend

Mesuré avec deux processus, sur des parties fabriquées :

| | Au repos | Après 30 envois | Au plus fort | Plafond |
|---|---|---|---|---|
| Site | 105 Mo | 130 Mo | 290 Mo, avec huit connexions en même temps | 512 Mo |
| Service d'analyse | 45 Mo | 50 Mo | 190 Mo, sur un relevé fait pour le gêner | 384 Mo |
| Base | 75 Mo | 100 Mo | | 256 Mo |
| Notifications | 80 Mo | | | 256 Mo |

Chacun a droit à un cœur. Quand le processeur est saturé, les autres services passent d'abord. Tout se règle dans `.env`. Compte environ
200 Mo de plus par processus ajouté avec `JD_WORKERS`. Dans la base, une partie prend environ 270 Ko.

## L'analyse des parties

Le site range le relevé et répond aussitôt. Un service à part, `jungle-analyse`, prend ensuite les parties une par une : une partie
fabriquée de 30 minutes lui demande environ une demi-seconde. La page affiche « Analyse en cours », puis le débrief, sans être rechargée.

- **Une règle a changé ?** Au démarrage, le service compare la version de l'analyse à celle qui a fait chaque débrief, et refait les
  autres. Le plugin n'a rien à renvoyer. Tes parties qui arrivent passent devant, et l'ancien débrief reste lisible jusqu'au nouveau.
- **Plusieurs comptes ?** Ils passent à tour de rôle : un gros envoi ne bloque pas les autres.
- **Une partie pose problème ?** Son analyse est arrêtée au bout de 30 secondes de calcul ou de 256 Mo (`JD_ANALYSE_SECONDS`,
  `JD_ANALYSE_MB`). La page le dit, garde le débrief d'avant et propose de réessayer. Les autres parties continuent.
- **Le service est arrêté ?** Le site marche, les parties arrivent et attendent.

```sh
docker compose logs jungle-analyse                                                  # ce qu'il fait, sans aucun nom
docker compose exec jungle-web /venv/bin/python manage.py reanalyser                # ce qui n'est pas à jour ou a échoué
docker compose exec jungle-web /venv/bin/python manage.py reanalyser --tout         # tout ; ou --compte NOM
```

Les parties reçues avant la version 0.7 n'ont pas de relevé. Elles restent lisibles, avec leur débrief d'origine. Pour que le site puisse
refaire leur analyse, clique sur « Tout envoyer » dans l'appli à jour.

## Les notifications

Ton téléphone peut te prévenir quand une partie envoyée est analysée : résultat, score, et quoi travailler. Un appui ouvre son résumé.

Ça s'active dans « Compte », sur chaque appareil. **Sur iPhone et iPad (iOS 16.4 ou plus récent), il faut d'abord ajouter le site à l'écran
d'accueil** : dans Safari, Partager, puis « Sur l'écran d'accueil ». Ouvre ensuite le site avec son icône, connecte-toi et active les
notifications. Le bouton « Essai » en envoie une tout de suite.

- **Quand ?** Seulement pour une partie qui vient d'arriver de l'appli, même si son analyse a raté. Une analyse refaite ne prévient personne.
  Plusieurs parties envoyées d'un coup donnent une seule notification.
- **Par où ?** Un service à part, `jungle-notifs`, les remet au service du navigateur : Apple, Google, Mozilla ou Microsoft. C'est le seul
  à sortir sur Internet, et il ne contacte que ces quatre-là. Si personne n'active les notifications, il n'envoie rien.
- **Que voient-ils ?** Le message est chiffré pour ton téléphone. Restent visibles l'heure, la taille, l'adresse Internet de ton serveur et un
  contact neutre (`JD_PUSH_CONTACT` pour le changer).
- **Il faut du HTTPS avec un certificat que le téléphone reconnaît.** La notification arrive partout, mais l'ouvrir demande que le site soit
  joignable : s'il n'est accessible que chez toi ou par VPN, l'appui ne mène à rien ailleurs.
- **Les arrêter ?** « Retirer » dans « Compte », ou se déconnecter sur l'appareil. Changer de mot de passe retire tous les autres.
- **`JD_SECRET_KEY` a changé ?** La clé des notifications en vient : retire chaque appareil, puis réactive-le.

```sh
docker compose logs jungle-notifs                                                   # ce qu'il fait, sans aucun nom
```

## Les comptes

Il n'y a pas de page d'inscription. Un compte se crée ici, avec un mot de passe provisoire :

```sh
docker compose exec jungle-web /venv/bin/python manage.py create_account NOM
```

La commande demande le mot de passe, sans l'afficher ni le laisser dans l'historique. À la première connexion, le
site en demande un autre. D'ici là, rien d'autre ne s'ouvre : ni page, ni ordinateur relié, ni envoi. Si le compte existe déjà, la
commande ne change rien.

Mot de passe oublié (les navigateurs connectés à ce compte seront déconnectés) :

```sh
read -rs MDP; printf '%s\n' "$MDP" | docker compose exec -T jungle-web /venv/bin/python manage.py create_account NOM --remplacer; unset MDP
```

Le nouveau mot de passe est provisoire lui aussi : la personne choisit le sien à la connexion.

`JD_ADMIN=1` allume une page de gestion des comptes sur `/admin/`, pour les comptes créés avec
`create_account NOM --superuser`. Elle redemande le mot de passe et se referme au bout de 15 minutes.
Elle est éteinte par défaut.

## Relier un ordinateur

La page « Installer l'appli » (`/appli/`) guide en trois étapes. L'accueil y mène tant qu'aucun ordinateur n'est relié.

1. Installe l'appli, puis clique sur « Relier l'appli ».
2. L'appli et le site montrent le même code court. Compare-les.
3. Clique sur « Autoriser ». Il ne reste qu'à ouvrir un replay.

**N'autorise que si tu viens d'ouvrir l'appli toi-même.** Quelqu'un pourrait t'envoyer le lien de *son* appli : si tu l'autorises, il peut
écrire dans tes parties. La page le rappelle, et prévient si la demande vient d'un autre réseau que le tien.

`JD_APP_URL`, dans `.env`, règle où mène le bouton « Télécharger l'appli ». Sans ce réglage, il ouvre
[plugin/INSTALLER.md](../plugin/INSTALLER.md) sur la page du projet.

Le lien ne s'ouvre pas, ou tu te sers de l'interface complète ? Dans « Appareils », tout en bas, crée un code de connexion et colle-le dans
l'appli. Il ne s'affiche qu'une fois.

Un ordinateur relié peut envoyer des parties, remplacer celles du compte et les lister, rien d'autre. « Délier », dans l'appli, le retire aussi
du site quand il répond. Ordinateur perdu ou code vu par quelqu'un : révoque-le dans « Appareils ». L'activité du compte dit quand des parties ont été remplacées. Pour
retrouver l'original, supprime la partie du site, puis clique sur « Tout envoyer » dans l'appli.

## Sauvegarder et remettre en place

```sh
scripts/backup.sh
scripts/restore.sh backups/jungle-diff-AAAAMMJJ-HHMMSS.dump
```

La copie contient les comptes et les parties, pas les navigateurs connectés ni les mots de passe de la base. Elle va dans
`site/backups/`, ou dans le dossier donné par `JD_BACKUP_DIR` dans `.env`. Les 7 dernières sont gardées. Range-en une sur une autre
machine.

Rien n'est copié tout seul, sauf avant une mise à jour par `scripts/update.sh`. Pour une copie régulière, programme `scripts/backup.sh`
comme tu le fais pour tes autres services.

La remise en place efface ce qui est arrivé depuis la copie. Un fichier abîmé est refusé avant de toucher à la base.
Tout le monde est déconnecté. Attention : un code révoqué ou un mot de passe changé depuis la copie vaut de nouveau. S'il avait
été volé, révoque le code et change le mot de passe encore une fois.
Garde aussi `.env` en lieu sûr : il n'est pas dans la copie.

### Changer de serveur

1. Sur l'ancien, lance `scripts/backup.sh` et récupère la copie.
2. Installe le site sur le nouveau, avec des secrets neufs, sans créer de compte.
3. Remets-y la copie avec `scripts/restore.sh`. Les comptes, les mots de passe, les parties et les appareils suivent.
4. Si l'adresse du site change, relie à nouveau chaque ordinateur. Les parties déjà envoyées sont reconnues, sans doublon.

L'ancien site n'est pas touché. Arrête-le toi-même quand le nouveau te convient.

## Mettre à jour

```sh
scripts/update.sh
```

La commande ne pose aucune question. Elle copie la base, prend la dernière version de la branche principale et relance le site, coupé
une dizaine de secondes. Si la nouvelle version ne répond pas, elle remet l'ancienne et finit en erreur. Le service `migrate` met la
base à jour, puis s'arrête ; le site et le service d'analyse démarrent ensuite. Si les règles ont changé, les analyses sont refaites pendant que
le site tourne.

`scripts/update.sh VERSION` prend une version précise, y compris une plus ancienne. Si la base a changé de forme entre-temps et que
l'ancienne version ne démarre pas, remets la copie faite juste avant avec `scripts/restore.sh`.

Sur ta machine, sans `.env`, c'est `git pull` puis `docker compose up -d --build --remove-orphans`.
Chaque mise à jour laisse d'anciennes images : `docker image prune -f` les efface.

### Passer à la version 0.10

`scripts/update.sh` suffit : il n'y a rien à ajouter dans `.env`. Un service de plus apparaît, `jungle-notifs`, sur un réseau à lui qui sort
vers Internet. Aucune partie n'est réanalysée, et l'appli du Mac n'a pas besoin d'être mise à jour.

Deux tables s'ajoutent, `parties_pushtarget` et `parties_pushnote`, et une colonne, `announce`, dans `parties_releve`. **Revenir à la 0.9.1**
marche avec `scripts/update.sh VERSION` : elle les ignore, et les notifications s'arrêtent.

### Passer à la version 0.9

`scripts/update.sh` suffit : il n'y a rien à ajouter dans `.env`. Les règles ont changé : toutes les parties sont réanalysées pendant que
le site tourne, une par une. L'appli du Mac n'a pas besoin d'être mise à jour.

Une colonne s'ajoute aux comptes, `rank` (le rang choisi dans les réglages, vide au départ). **Revenir à la 0.8.0** marche avec
`scripts/update.sh VERSION` : elle ignore cette colonne et refait les analyses avec ses propres règles.

### Passer à la version 0.8

`scripts/update.sh` suffit : il n'y a rien à ajouter dans `.env`. Cette version relie la petite appli en un clic.

- **Les ordinateurs déjà reliés le restent.**
- **Une table s'ajoute**, `parties_pairing`. **Revenir à la 0.7.0** marche avec `scripts/update.sh VERSION` : elle ignore cette table, et les
  ordinateurs reliés entre-temps continuent d'envoyer. Pour en relier un autre, il faudra un code à copier.

### Passer à la version 0.7

Depuis la 0.6.0, `scripts/update.sh` suffit : il n'y a rien à ajouter dans `.env`. Un service de plus apparaît, `jungle-analyse`.

- **Mets le site à jour avant l'appli.** Une appli plus ancienne reçoit un message clair, et ses parties attendent sur le Mac.
- **Tes parties restent lisibles**, et les codes des Mac ne changent pas.
- **Revenir en arrière** marche avec `scripts/update.sh VERSION` : la 0.6.0 lit les débriefs faits entre-temps. L'appli 0.7, elle, ne peut
  rien lui envoyer.

Si ta base date d'avant le script `20-roles.sh`, lance-le une fois : il retire au site un droit qui permettait de faire échouer
les copies.

```sh
docker compose exec db sh /docker-entrypoint-initdb.d/20-roles.sh
```

## La base de données

PostgreSQL 17. Le relevé reçu et le débrief sont gardés à part, compressés. Le service d'analyse écrit le débrief et les tables qui en
sont tirées dans la même transaction : si un calcul échoue, rien n'est enregistré à moitié.

| Table | Ce qu'elle contient |
|---|---|
| `parties_user` | Les comptes : nom, mot de passe haché, mot de passe à changer ou non |
| `parties_device` | Les Mac reliés : nom, empreinte du code, dernière utilisation, date de révocation |
| `parties_pairing` | Les demandes pour relier un ordinateur : empreintes de la demande et du code court, nom annoncé, réseau, réponse et compte qui l'a donnée. Effacées au bout d'une heure ou deux |
| `parties_game` | Une ligne par partie : date, durée, résultat, débrief compressé, résumé de style |
| `parties_releve` | Ce que l'appli a mesuré, compressé, et où en est l'analyse : en attente, en cours, faite ou ratée, avec quelle version |
| `parties_playerstat` | Les dix joueurs d'une partie, sans pseudo : champion, équipe, rôle, chiffres de fin. Un seul est « toi » |
| `parties_moment` | Les moments clés : heure, genre, gagné ou perdu, où tu étais, poids |
| `parties_picture` | Les fonds de carte et les portraits, rangés une seule fois par compte |
| `parties_portrait` | Quel portrait va avec quel champion dans une partie |
| `parties_pushtarget` | Les appareils à prévenir : adresse donnée par le navigateur, clés pour chiffrer, nom, dernier envoi |
| `parties_pushnote` | Les notifications qui attendent de partir. Effacées une fois envoyées, ou après 12 heures |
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
| `jungle_app` | Le site, le service d'analyse et celui des notifications | Lire et écrire des lignes, rien d'autre. Mot de passe : `JD_DB_PASSWORD` |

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
- Relier un ordinateur demande un clic sur le site, avec ta session : ouvrir le lien n'accorde rien. Le code court sert une fois et dure
  10 minutes. Les codes essayés et les demandes sont limités par compte et par adresse. Un code faux, périmé ou déjà pris donne la même réponse.
- Le jeton remis à l'appli n'est gardé nulle part en clair. Le site le calcule à partir de la demande secrète, que seule l'appli possède, et de
  `JD_SECRET_KEY`. Si la réponse se perd, l'appli peut donc le redemander, pendant une minute et tant qu'il n'a pas servi.
- Un ordinateur autorisé qui n'est jamais venu est retiré au bout d'une heure.
- Chaque partie reçue est contrôlée : taille, contenu, images. Un champ inconnu n'est pas gardé.
- L'analyse d'une partie se fait dans un processus à part, sans accès à la base, avec un temps et une mémoire limités.
- Le site tourne sans droits d'administration, sur un disque en lecture seule. La base n'a pas accès à Internet.
- Le site ne peut ni créer, ni modifier, ni supprimer une table, ni lire les mots de passe de la base.
- Une notification est chiffrée pour l'appareil qui l'a demandée. Le site ne contacte que les adresses de quatre services connus : une
  adresse inventée est refusée.
- La page « Compte » montre les 20 derniers événements (connexions, appareils, parties remplacées) et, à part, le nombre
  d'essais refusés. Seul le réseau est noté, pas l'adresse complète.

Pas protégé :

- La base et ses copies ne sont pas chiffrées. Qui administre la machine peut tout lire.
- Le site ne garde aucun pseudo, mais le numéro de chaque partie permet de les retrouver chez Riot.
- Il n'y a pas de double authentification. Choisis un mot de passe long, que tu n'utilises nulle part ailleurs.
- Le site ne résiste pas à une inondation de requêtes : c'est au reverse proxy, ou à un accès par VPN, de la filtrer.
- Rien n'empêche d'autoriser l'appli de quelqu'un d'autre si tu cliques sans lire. Le nom de l'ordinateur est celui que l'appli annonce : le
  site ne peut pas le vérifier. En cas de doute, révoque dans « Appareils ».
- Qui a un code valide peut inventer une partie, ou en remplacer une par n'importe quoi. Seul le compte de ce code est touché,
  et le débrief d'origine reste sur le Mac tant que tu ne l'y supprimes pas.

## Une base d'essai

Pour développer, des comptes et des parties à regarder tout de suite. Depuis le dossier `site/`, avec le Python de l'appli :

```sh
../.venv/bin/python ../outils/base_essai.py --fabriquees 20     # sans cette option : tes débriefs
read -rs MDP; { printf '%s\n' "$MDP"; cat ../base-essai.jsonl.gz; } | docker compose exec -T jungle-web /venv/bin/python manage.py charger_essai - --vider; unset MDP
```

Le compte `joueur` a tes parties. Les comptes `adverse-01`, `adverse-02`… sont les junglers d'en face, avec les mêmes parties vues par
eux. Ils ont tous le mot de passe que tu tapes (12 caractères au moins). La commande refuse de tourner hors du mode local et ne touche
qu'aux comptes d'essai. `outils/atelier.sh nouveau` fait tout ça à ta place.

## Les tests

```sh
docker compose --profile tests run --rm --build tests
docker compose --profile tests down
```

Ces tests n'ont besoin que des dossiers `site/` et `analyse/`. Ceux de l'analyse se lancent à part : [analyse/README.md](../analyse/README.md).

## Y participer

| Ce que tu cherches | Où |
|---|---|
| Recevoir et contrôler une partie envoyée | `parties/package.py`, `parties/upload.py` |
| La file d'attente et le service d'analyse | `parties/analyses.py`, `parties/calcul.py` |
| Les notifications : la file et les textes, l'envoi chiffré, le téléphone | `parties/notifications.py`, `parties/webpush.py`, `static/notifs.js` et `sw.js` |
| Ce que lisent les pages | `parties/api.py` |
| Les tables | `parties/models.py`, `parties/tables.py` |
| Les pages de comptes et d'appareils | `parties/templates/`, `static/` |
| Le logo, le menu et le pied de page | `parties/templates/base.html` et `logo.html`, `static/menu.js` |
| Les pages du débrief | `../analyse/web/` |
| Les réglages, le numéro de version du site | `config/` |

Le numéro de version du site est dans `config/__init__.py`. Celui de l'analyse est à part, dans `analyse/__init__.py`. Pour savoir quelles
parties refaire, le site regarde ce numéro et le contenu des fichiers de l'analyse : changer un seul seuil suffit.
