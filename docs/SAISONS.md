# Les fiches de saison

Le jeu change tout le temps : un camp apparaît plus tôt, un monstre arrive, un autre s'en va. Tout ce qui dépend de la version du
jeu est dans une fiche, `analyse/data/saison_*.json`, et nulle part ailleurs. Le reste du moteur la lit par `analyse/saison.py`.

Chaque partie est analysée avec la fiche la plus récente qui n'est pas plus jeune qu'elle. Une vieille partie garde donc les
horaires de son époque, même refaite un an après. Une partie d'une année sans fiche prend la dernière connue, et le débrief le dit.

## Ajouter une fiche

Une nouvelle fiche n'écrit que ce qui change par rapport à une autre :

```json
{
  "depuis": "27.1",
  "comme": "26.1",
  "nom": "2027",
  "camps": {"blue_gromp": {"spawn": 90}, "red_gromp": {"spawn": 90}},
  "objectifs": {"Atakhan": null}
}
```

- `depuis` : première version concernée, comme dans les notes de version. Le jeu dit « 16 » ou « 17 » là où elles disent « 26 » ou « 27 » :
  c'est pareil ici.
- `comme` : la fiche de départ. Sans elle, la fiche doit tout décrire.
- Un camp ou un monstre mis à `null` disparaît ; un nouveau doit être décrit en entier.

N'y mets que ce qui a été vérifié, dans les notes de version ou sur de vraies parties. Ensuite : `pytest analyse/tests/test_saison.py`,
`python outils/regles_en_markdown.py`, et un nouveau numéro dans `analyse/__init__.py`. Si un camp change de place, corrige aussi
`plugin/jungledebrief/data/camps.json` : l'appli s'en sert pour lire l'image.

## Un camp

`id`, `team` (`blue`, `red` ou `null`), `side` (`top`, `bot`), `kind` (`buff`, `camp`, `scuttle`, `epic`), `nom`, `x` et `y` en unités de jeu, `r` (rayon),
`spawn` (première apparition, en secondes) et `respawn` (réapparition).

## Un monstre épique

La clé est le nom que le jeu lui donne, sans « Kill » : `DragonKill` donne `Dragon`.

| Champ | Contenu |
|---|---|
| `client` | son nom dans la chronologie du client, comme `BARON_NASHOR` |
| `nom`, `article`, `court`, `bilan` | les mots pour le dire : « Héraut », « Le héraut », « héraut », et dans le bilan de fin |
| `fosse` | le camp `epic` où il apparaît, ou `null` si l'endroit change |
| `stat` | son compteur dans le fichier du replay |
| `poids` | ce qu'il pèse dans un moment clé, une élimination valant 1 |
| `scene`, `recit` | sa place dans le choix des scènes et de la story |
| `sortes`, `poids_sortes` | ses variantes (les dragons) et celles qui pèsent autrement |
| `groupe_s` | deux prises plus proches que ça n'en font qu'une (les larves) |
| `jamais_avant`, `jamais_apres` | une prise hors de ces heures trahit un mode de jeu plus rapide |

Un monstre sans fiche n'est pas perdu : il apparaît sous le nom que le jeu lui donne, avec un poids de 1.
