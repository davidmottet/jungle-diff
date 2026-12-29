# Le plugin

Il tourne sur ton ordinateur, à côté de League of Legends. Il retrouve ta partie, rejoue le replay en accéléré, filme la minimap, reconnaît
les dix champions, lit les chiffres de la partie, puis envoie le tout à ton site. Il ne juge rien : c'est l'analyse qui explique.

Les images filmées et les pseudos ne quittent jamais ton ordinateur. Ce qui part est décrit champ par champ dans `docs/RELEVE.md`, à la racine
du projet.

## Le lancer

```sh
bash lancer.sh            # ou, sans le jeu, avec une partie simulée : bash lancer.sh --demo
```

Au premier lancement, le script installe quatre bibliothèques dans `.venv`, à côté de lui (voir `requirements.txt`). Il faut un Mac et Python 3.9
ou plus récent. Tes parties sont rangées dans le dossier de données de l'appli, jamais ici.

Sur l'accueil : « Préparation », « Ton site » (colle le code créé sur la page « Appareils » du site), puis « Démarrer la capture » ou
« J'enchaîne ». Chaque partie envoyée a son lien « Ouvrir sur le site ».

Si le dossier `analyse/` est à côté de `plugin/`, les débriefs se lisent aussi sur cet ordinateur, sans site. Un seul fichier fait ce lien :
`jungledebrief/pont.py`.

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
| « J'enchaîne » | `session.py` |
| Les pages de l'appli | `web/` |
| Tout ce qui dépend du système | `systeme.py` |

Un changement dans ce que contient le relevé se fait des deux côtés : lis d'abord les règles d'évolution dans `docs/RELEVE.md`.
