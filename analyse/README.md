# L'analyse

Tout ce qui juge ou explique une partie, et les pages du débrief. Elle ne voit jamais ton écran : elle reçoit un relevé, c'est-à-dire ce que le
plugin a mesuré, et rend le débrief. Elle sert au site, et au plugin quand les deux sont sur le même ordinateur.

C'est du Python pur, sans aucune bibliothèque, sans fichier écrit et sans réseau. Le même relevé donne toujours le même débrief.

## S'en servir

```python
from analyse import releve, run

partie = releve.read(octets)          # décompresse et contrôle ; releve.Refused dit pourquoi si ça ne va pas
debrief = run.analyse(partie)         # {"meta", "analysis", "tracks", "facts"}
```

Pour raconter la partie du point de vue de quelqu'un d'autre : `run.analyse(releve.with_me(partie, "Ahri"))`. Le contenu d'un relevé, ses
limites et ses règles d'évolution sont dans `docs/RELEVE.md`, à la racine du projet.

## La tester

Depuis le dossier qui contient `analyse/` :

```sh
python3 -m venv .venv && .venv/bin/python -m pip install pytest
.venv/bin/python -m pytest analyse/tests
```

Moins d'une minute, sans le plugin ni le site.

## Y participer

| Ce que tu cherches | Où |
|---|---|
| Lire et contrôler un relevé | `releve.py` |
| L'ordre des étapes, les mises en garde | `run.py` |
| Camps, ganks, trajets | `jungle.py`, `geo.py`, `track.py`, `buildings.py` |
| Une lane : sbires, morts en lane, départs | `lane.py` |
| Or, objets, moments clés, duels, bilan | `economy.py`, `story.py`, `lineup.py`, `scoreboard.py` |
| Étapes, seuils et conseils d'un rôle | `roles/`, un fichier par rôle ; ce qui vaut pour tous est dans `roles/commun.py` |
| Choisir l'étape à travailler, la suivre | `axes.py`, qui ne connaît aucun rôle |
| Camps, horaires et monstres d'une version du jeu | `data/saison_*.json`, lus par `saison.py` ; voir `docs/SAISONS.md` |
| Style de jeu, Résumé | `style.py`, `brief.py` |
| Le texte du barème | `rules.py`, puis `python outils/regles_en_markdown.py` à la racine |
| Les pages | `web/` |

`__version__` (dans `__init__.py`) change dès qu'un même relevé peut donner un autre résultat. Le site regarde ce numéro et le contenu des
fichiers pour savoir quelles parties recalculer.
