# Le relevé

Le relevé est ce que le plugin envoie au site après une partie. C'est aussi ce que lit l'analyse sur ton ordinateur,
quand le dossier `analyse/` est là. Il contient ce qui a été **mesuré**, et rien d'autre : aucune phrase, aucun jugement.
Les phrases et les jugements sont faits par `analyse/`, qui peut les refaire plus tard à partir du même relevé.

- Écrit par `plugin/jungledebrief/releve.py`.
- Relu et contrôlé par `analyse/releve.py`, sur ton ordinateur comme sur le site.
- Version actuelle : **format 2**.

## Ce qui n'y est jamais

- Aucun pseudo, aucun tag, aucun identifiant de compte (puuid, numéro de compte). Un joueur est désigné par son champion.
- Aucun chemin de fichier, aucun nom d'ordinateur.
- Aucune image filmée, aucune capture d'écran. Les seules images sont le fond de carte et les portraits des champions.

Les pseudos sont retirés au moment où le relevé est écrit. Juste avant l'envoi, le relevé entier est relu : si un pseudo
connu de la partie s'y trouve encore, rien ne part.

Le **numéro de la partie** chez Riot (`order`) y reste. Il sert à ranger les parties dans l'ordre et à ne pas enregistrer
deux fois la même. Avec ce numéro, on peut retrouver la partie chez Riot, donc les joueurs. C'est pour cela qu'un site
reste privé et demande un compte.

## La forme

Un objet JSON en UTF-8, compressé en gzip. Pas de `NaN` ni d'infini. Les heures sont en secondes de jeu, les positions en
unités de la carte (0 à environ 14 900 sur chaque axe, l'origine en bas à gauche). `null` veut dire « on ne sait pas ».

Un joueur est désigné partout par l'identifiant de son champion, comme `LeeSin`.

### Les champs du haut

| Champ | Obligatoire | Contenu |
|---|---|---|
| `format` | oui | `2` |
| `plugin` | oui | version du plugin qui a écrit le relevé, comme `0.7.0` |
| `uid` | oui | empreinte de la partie, 64 caractères hexadécimaux. La même partie capturée deux fois a la même |
| `created` | oui | date de la capture, en secondes depuis 1970 |
| `order` | non | numéro de la partie chez Riot, ou `null` |
| `simulated` | oui | vrai pour une partie du mode test |
| `capture` | oui | comment la partie a été filmée |
| `players` | oui | les joueurs, 10 au plus |
| `me` | non | le joueur que tu es : `{"champion", "source"}`. `source` vaut `name` (reconnu par ton pseudo) ou `choice` (choisi par toi) |
| `end` | non | chiffres de fin relus après coup dans le fichier du replay, pour une capture ancienne |
| `tracks` | oui | les positions, seconde par seconde |
| `buildings` | non | les tourelles et inhibiteurs vus sur la minimap |
| `live` | non | ce que le jeu a dit pendant la lecture du replay |
| `client` | non | la chronologie lue dans le client, si tu l'as permis |
| `items` | non | les objets cités dans ce relevé |
| `runes` | non | le nom des runes citées dans ce relevé |
| `map` | non | le fond de carte : une image JPEG en base64 |
| `portraits` | non | champion → image PNG en base64 |

### `capture`

| Champ | Contenu |
|---|---|
| `length` | durée filmée. Le seul champ obligatoire de ce bloc |
| `game_version` | version du jeu |
| `game_length`, `replay_length` | durée de la partie, selon le fichier du replay et selon le jeu |
| `captured_until` | heure de jeu de la dernière image |
| `sample_dt` | temps de jeu entre deux images |
| `speed`, `mode` | vitesse du replay ; `auto`, `manual` |
| `frames` | nombre d'images lues |
| `players_source` | d'où vient la liste des joueurs |
| `still_spans` | passages où l'image n'a pas bougé : `[[début, fin], …]` |
| `minimap` | `verified` (la minimap a été reconnue à coup sûr), `ambiguous` (un doute demeure), `candidates` (combien d'images y ressemblaient) |
| `calibration` | réglages et qualité de la lecture : `quality` de 0 à 1, `diameter`, `zoom`, `ring_radius`, `ring_seen`, `typical` par champion, `tried` |
| `seen` | champion → part du temps où son icône a été vue, de 0 à 1 |

### `players`

Dans l'ordre de la partie. `champion`, `champion_name` (le nom affiché), `team` (`blue` ou `red`), `position` (`TOP`,
`JUNGLE`, `MIDDLE`, `BOTTOM`, `UTILITY` ou vide), `identified_score` (à quel point l'icône a été reconnue).

S'y ajoutent les chiffres de fin du fichier du replay quand ils sont connus : `win`, `items` et les nombres de la liste
`STATS` de `analyse/releve.py` (éliminations, or, dégâts, vision…). `end` a la même forme, rangé par champion.

`runes`, facultatif, donne les runes du joueur par leurs numéros : `picks` (six au plus, la clé de voûte d'abord, puis le reste
de l'arbre principal, puis l'arbre secondaire, dont l'ordre ne veut rien dire), `trees` (arbre principal, arbre secondaire)
et `shards` (les trois fragments). Une capture dont le fichier de replay n'existe plus n'a que la clé de voûte et les arbres.

### `tracks`

`{"step": 1, "champions": {"LeeSin": {"x": […], "y": […], "inf": […]}}}`

Une valeur par seconde de jeu, depuis 0:00. `null` : le champion n'est pas visible. `inf` vaut 1 quand la position est
déduite (icône cachée sous une autre) et 0 quand elle a été vue. Il y a un trajet par joueur, tous de la même longueur.

### `buildings`

`{"times": […], "pixels": [30 listes]}`

Pour chaque bâtiment, le nombre de points de sa couleur sur chaque image. Il y a 15 bâtiments par équipe, les bleus
d'abord, dans l'ordre de `STRUCTURES` (`analyse/structures.py`). L'analyse en déduit quand chacun est tombé.

### `live`

- `events` : `name` (le nom donné par le jeu, comme `ChampionKill`), `t`, `killer`, `victim`, `assisters`, et si besoin
  `target` (la tourelle), `dragon`, `stolen`.
- `final` : champion → derniers chiffres vus.
- `samples` : `{"t": […], "champions": {…}}`, un relevé toutes les 5 secondes. Pour chaque champion : `level`, `cs`,
  `kills`, `deaths`, `assists`, `dead`, une valeur par relevé. `items` ne garde que les changements :
  `[[rang du relevé, [[numéro de l'objet, nombre, prix], …]], …]`. `cs` va de 10 en 10 : c'est ainsi que le jeu le donne.
  Neeko déguisée et Viego dans un corps gardent leurs propres chiffres : l'appli suit le joueur, pas le champion affiché.

### `client`

- `champions` : numéro de participant → champion. `null` si la chronologie ne correspond pas à cette partie.
- `participants` : `participantId` et `stats`.
- `frames` : une par minute, avec `timestamp` (millisecondes), `participantFrames` et `events`.

Les noms des champs sont ceux du client. Seuls ceux qui décrivent le jeu sont gardés : la liste exacte est dans
`plugin/jungledebrief/releve.py` (`CLIENT_STATS`, `CLIENT_FRAME`, `CLIENT_EVENT`). Dans `stats` et `participantFrames`, tout est un nombre
ou un oui/non, sauf `position` : une autre valeur est laissée de côté, comme un champ inconnu.

### `items`

Numéro → `{"name", "total", "completed", "boots_done", "trinket", "consumable"}`. Le site n'a donc rien à télécharger
pour nommer un objet, et une vieille partie garde les prix de son époque.

### `runes`

Numéro → `{"name", "key"}`. `name` est le nom affiché, `key` celui du jeu, le même dans toutes les langues. Les fragments n'ont
pas de nom ici. Une rune ajoutée par une nouvelle version passe donc toute seule.

## Les limites

Au-delà, le relevé est refusé avec une phrase claire. Une partie d'une heure en est loin.

| Quoi | Limite | Partie de 30 min | Partie de 60 min |
|---|---|---|---|
| Corps compressé | 4 Mio | environ 310 Ko | 455 à 550 Ko |
| JSON décompressé | 24 Mio | environ 820 Ko | 1,4 à 1,7 Mio |
| Valeurs dans le JSON | 800 000 | environ 138 000 | 275 000 à 386 000 |
| Images lues | 60 000 | | |
| Événements | 20 000 | | |
| Relevés de `live.samples` | 10 000 | | |
| Objets décrits | 1 000 | | |
| Objets portés par un joueur | 40 | | |
| Runes nommées | 300 | | |
| Fond de carte | 400 Kio | environ 37 Ko | |
| Portrait | 100 Kio | environ 12 Ko | |

Les tailles viennent de parties fabriquées, avec toutes les données possibles. Sans les images, une partie de 30 minutes
pèse environ 150 Ko compressée.

## Comment le format évolue

- **Ajouter un champ ne change pas le numéro.** Qui lit laisse de côté un champ inconnu. Le nouveau champ est donc
  facultatif : un relevé écrit avant lui reste lisible, et l'analyse sait s'en passer.
- **Retirer un champ, en changer le sens ou l'unité change le numéro.** On ne le fait que s'il n'y a pas d'autre moyen.
- Une valeur hors limites dans un champ connu fait refuser le relevé entier : mieux vaut un refus qu'un débrief faux.
- **Plugin trop ancien** : « Cet envoi vient d'un plugin trop ancien : mets le plugin à jour, puis renvoie la partie. »
- **Plugin trop récent** : « Cet envoi vient d'un plugin plus récent que ce site : mets le site à jour. »

Le plugin et le site ont chacun leur numéro de version. Ils n'ont pas à être les mêmes : seul le numéro du format les relie.

Avant la version 0.7, le plugin envoyait le débrief déjà fait (format 1). Ces envois ne contiennent pas de quoi refaire
l'analyse. Le site affiche toujours ceux qu'il a déjà reçus, mais ne peut pas les recalculer. Il refuse les nouveaux (code 403),
avec un message qui dit à la personne de mettre son appli à jour : la partie reste en attente sur son ordinateur.

Pour ajouter un champ : l'écrire dans `plugin/jungledebrief/releve.py`, le contrôler dans `analyse/releve.py`, le décrire
ici, et lancer `tests/test_ensemble.py`, qui vérifie que les deux moitiés parlent bien la même langue.
