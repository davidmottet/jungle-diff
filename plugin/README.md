# Le plugin

Il tourne sur ton ordinateur, à côté de League of Legends. Il retrouve ta partie, rejoue le replay en accéléré, filme la minimap, reconnaît
les dix champions, lit les chiffres de la partie, puis envoie le tout à ton site. Il ne juge rien : c'est l'analyse qui explique.

Les images filmées et les pseudos ne quittent jamais ton ordinateur. Ce qui part est décrit champ par champ dans `docs/RELEVE.md`, à la racine
du projet.

## Le lancer

Pour l'installer comme une appli normale, sans Terminal : [INSTALLER.md](INSTALLER.md). Depuis le projet :

```sh
bash lancer.sh            # ou, sans le jeu, avec un replay simulé : bash lancer.sh --demo
```

Au premier lancement, le script installe quatre bibliothèques dans `.venv`, à côté de lui (voir `requirements.txt`). Il faut un Mac et Python 3.9
ou plus récent. Tes parties sont rangées dans le dossier de données de l'appli, jamais ici.

### La petite appli

Elle montre une chose à la fois, et aucun résultat : ils sont sur ton site.

1. **La première fois**, elle ouvre ton site. Les deux montrent le même code court : tu cliques sur « Autoriser », rien n'est à copier. Puis
   macOS te demande si elle peut voir l'écran, et elle ajoute une ligne aux réglages du jeu (avec une copie de l'original).
2. **Ensuite**, lance un replay. Elle le voit, te laisse quelques secondes pour dire non, le filme, l'envoie, et t'ouvre la bonne partie sur le
   site. Une partie déjà envoyée est reconnue : elle le dit au lieu de recommencer.
   Dès qu'un replay est filmé, tu peux ouvrir le suivant. L'appli doit encore lire les images sur ton ordinateur pour retrouver où étaient
   les dix champions, mais elle le fait derrière, une partie après l'autre, au ralenti tant qu'un replay est filmé.
3. **S'il y a un problème**, un seul s'affiche, avec quoi faire. Si le site ne répond pas, la partie est gardée et repart toute seule.

Elle remet le replay au début, le lit à vitesse normale et te laisse choisir ton champion dans la liste de la caméra, en bas à gauche du
replay : elle passe alors en accéléré, et la caméra reste sur lui. C'est le seul geste à faire, et le jeu n'en permet pas d'autre : son API accepte un nom de
joueur, mais la caméra ne suit que ce que tu choisis toi-même. Sans réponse au bout de 45 secondes, l'appli continue sans te suivre. Pour savoir lequel des dix tu es, l'appli prend le nom écrit dans ses
réglages, sinon celui du compte ouvert dans le client (si tu lui permets de le lire), sinon le seul nom présent dans tous tes derniers
replays. Dans le doute, elle ne te demande rien et filme. Ce nom reste sur ton ordinateur.

Les réglages de l'appli :

| Réglage | Au départ | Ce qu'il fait |
|---|---|---|
| Vitesse | ×8 | ×2 à ×16. Si l'ordinateur ne suit pas, l'appli ralentit d'elle-même |
| Suivre mon champion | oui | au début, elle te laisse choisir ton champion dans le replay ; la caméra reste sur lui |
| Ton nom en jeu | vide | à remplir seulement si l'appli ne te reconnaît pas |
| Filmer sans attendre | oui | sinon, un replay ouvert attend ton clic |
| Revenir au début après | non | une fois filmé, le replay revient au début, en pause |
| M'avertir | avec la voix | sans la voix, ou jamais |
| Lire le client LoL | non | l'or et les achats minute par minute, et ton nom en jeu |
| Images gardées | 7 jours | elles restent sur l'ordinateur, puis s'effacent |

« Qui es-tu dans cette partie », le Résumé et le style de jeu se règlent sur le site. Les parties filmées avant
elle sont proposées une fois à l'envoi. Une seule copie de l'appli s'ouvre à la fois ; la deuxième montre la première.

Aucune adresse de site n'est écrite dans ce dépôt. L'appli la connaît par un lien ouvert depuis le site
(`jungle-diff://relier?site=https://…`, avec une confirmation), par `jungledebrief/data/fabrication.json` si le paquet a été fabriqué pour un
site, ou parce que tu l'écris. Un code de connexion créé sur la page « Appareils » se colle au même endroit. Pour un essai :
`JUNGLEDEBRIEF_SITE=http://localhost:8020 bash lancer.sh --demo`.

### L'interface complète, pour le développement

```sh
bash lancer.sh --complet
```

L'ancien accueil : liste des captures, mode manuel, test de la capture, lecture du client, envoi partie par partie. Si le dossier `analyse/` est
à côté de `plugin/`, les débriefs s'y lisent aussi, sans site. Un seul fichier fait ce lien : `jungledebrief/pont.py`.

## Le tester

```sh
.venv/bin/python -m pip install -r requirements-tests.txt
.venv/bin/python -m pytest tests
```

Les tests n'ont besoin ni du jeu, ni d'Internet, ni de `analyse/`. Ceux de « J'enchaîne » suivent un jeu simulé en temps réel : compte une
bonne dizaine de minutes pour tout.

## Y participer

| Ce que tu cherches | Où |
|---|---|
| Piloter le replay et filmer | `recorder.py`, `screen.py`, `gameapi.py` |
| Reconnaître les champions | `locate.py`, `detect.py`, `track.py` |
| Lire le fichier du replay, le jeu, le client | `rofl.py`, `gameapi.py`, `lcu.py` |
| Le relevé, et le retrait des pseudos | `releve.py` |
| L'envoi au site | `sync.py` |
| La petite appli : quel écran, et ce qui avance tout seul | `guide.py` ; ses mots et ses dessins : `web/petite.js` |
| Relier l'ordinateur au compte | `appairage.py` |
| « J'enchaîne », et ce qui distingue un replay d'une vraie partie | `session.py` |
| La vraie fenêtre de l'appli installée | `fenetre.py` |
| Fabriquer l'appli installable | [`paquet/`](paquet/README.md) |
| Le petit serveur local | `ecoute.py`, `server.py` |
| L'interface complète | `web/accueil.js`, `web/base.js` |
| Tout ce qui dépend du système | `systeme.py` |

### Relier l'ordinateur : ce que le site doit répondre

| Demande de l'appli | Réponse du site |
|---|---|
| `POST /api/v1/appairage/` `{"nom", "systeme", "version"}` | 201 `{"demande", "code", "page", "expire", "intervalle"}` |
| `POST /api/v1/appairage/attente/` `{"demande"}` | 200 `{"etat"}` : `attente`, `refuse`, `expire`, ou `accepte` avec `code_connexion`. Si la réponse se perd, le même demandeur peut le reprendre pendant une minute |
| `POST /api/v1/delier`, avec le jeton de cet ordinateur | 200 `{"ok": true}` : il est retiré du compte |

Les deux premières sont en JSON simple, sans jeton. `code` est court et sans caractère ambigu (ni 0, O, 1, I, L), `page` est un chemin du site : l'appli
refuse d'ouvrir une autre adresse. Une réponse 429 avec `Retry-After` la fait attendre. « Délier » efface d'abord le lien ici, puis laisse 5 secondes au site : s'il ne confirme pas,
l'appli le dit. Quand le site ne lit plus ce que cette version envoie, il
répond 426, ou une erreur dont le champ `code` vaut `plugin_old` : l'appli demande alors sa mise à jour et garde la partie.

Un changement dans ce que contient le relevé se fait des deux côtés : lis d'abord les règles d'évolution dans `docs/RELEVE.md`.
