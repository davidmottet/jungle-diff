# Proposer une amélioration

Le projet a deux parties, chacune avec son README et ses tests : [le plugin](plugin/README.md), qui filme et mesure, et le site, fait de
[pages et de comptes](site/README.md) et d'une [analyse](analyse/README.md). Elles ne se parlent que par [le relevé](docs/RELEVE.md).

Les idées et les PR sont bienvenues, surtout sur le système de notation : ses valeurs sont des choix, réglés sur des parties
fabriquées. Une vraie partie qui donne une conclusion fausse est déjà une contribution utile.

## Signaler une conclusion fausse

Ouvre une issue avec :

- ce que l'appli a conclu, et ce que tu aurais conclu en regardant le replay ;
- l'heure des moments en cause ;
- les chiffres de l'onglet « Bilan de fin » et du duel concerné.

Le fichier de diagnostic aide beaucoup, mais il contient une capture de ton écran où des pseudos peuvent rester lisibles :
regarde ce qu'il contient avant de le publier, et ne mets jamais les données d'autres personnes dans une issue.

## Proposer un autre barème

Les règles appliquées aujourd'hui sont dans [docs/REGLES.md](docs/REGLES.md). Chaque seuil est une constante en tête d'un module :

| Ce que tu veux changer | Où |
|---|---|
| Points des duels, poste désigné, conclusion | `analyse/lineup.py` |
| Ce qui fait un moment clé, son poids, « tu pouvais y faire quelque chose ? » | `analyse/story.py` |
| Duo bot : combats de lane, cause d'une lane perdue, signes de draft | `analyse/duo.py` |
| Profils de champions, écrits à la main | `analyse/data/profils.json` |
| Camps, passages en lane, morts lues sur la minimap | `analyse/jungle.py` |
| Or gardé, passages à la boutique | `analyse/economy.py` |
| Chiffres du bilan de fin et leur ordre | `analyse/scoreboard.py` |
| Résumé du style de jeu | `analyse/style.py` |

Dans la PR, explique :

1. le cas où la règle actuelle se trompe ;
2. ce que tu changes, et pourquoi cette valeur plutôt qu'une autre ;
3. ce que ça change sur les parties d'exemple des tests, y compris là où c'est moins bien.

Une règle doit pouvoir s'expliquer en une phrase à la personne qui joue. Après un changement, mets à jour `rules.py` si le
texte ne suit plus, puis lance `python outils/regles_en_markdown.py`.

Pour voir l'effet de ta règle sur des dizaines de parties : change-la, puis relance ton site d'essai (`docker compose up -d --build` dans
`site/`). Il refait toutes ses analyses tout seul, à partir des mêmes mesures.

## Proposer un autre profil de champion

La partie « Duo bot » donne un contexte de draft. Il s'appuie d'abord sur les chiffres de la partie, et un peu sur
`analyse/data/profils.json` : un champion par ligne, avec quelques traits.

```json
"Jinx": ["portee_moyenne", "a_proteger", "cible", "anti_solide"],
```

Les traits possibles et leur sens sont en tête du fichier. Ce sont des choix, pas des chiffres du jeu.

- Un champion absent ne produit aucune phrase : mieux vaut pas de ligne qu'une ligne au hasard.
- Une liste vide (`[]`) veut dire : connu, mais aucun de ces traits ne le décrit bien.
- Le nom est l'identifiant du champion dans les données du jeu, celui de son portrait (`LeeSin`, `MonkeyKing`).
- Une seule portée par champion. `cible` et `a_viser` s'excluent : dans le doute, ne mets ni l'un ni l'autre. `engage_sur` va
  toujours avec `engage`. Les autres traits se cumulent.
- Dans la PR, dis pourquoi le profil actuel trompe, et sur quelle partie.

`python -m pytest analyse/tests/test_duo.py` vérifie la forme du fichier.

## Changer ce qui désigne quelqu'un au bot

C'est l'endroit où une erreur blesse le plus. Avant de toucher à un seuil de `duo.py`, mesure deux choses avec
`analyse/tests/duogame.py` : la cause connue est retrouvée ou tue, et une lane tirée au hasard n'accuse presque jamais personne.
Donne les deux chiffres dans la PR. Pense aussi à qui fait bien son travail : tenir pendant que l'autre recule, revenir de la base,
aider ailleurs, avancer avec son jungler. `test_nobody_is_blamed_for_the_right_move` les garde.

## Idées ouvertes

Rien de ce qui suit n'existe encore. Si tu en prends une, ouvre d'abord une issue pour dire comment tu comptes t'y prendre.

### La note de fin de partie du client

Le client affiche une note par champion à la fin (S, A, B…). L'idée : la garder avec chaque partie, la montrer à côté du bilan,
et voir par champion ce qui va avec les bonnes notes. À vérifier d'abord : où cette note se lit après la partie, et combien de temps
elle reste disponible. Si elle ne se retrouve plus ensuite, une saisie à la main reste possible. Son calcul n'est pas public : on
l'affiche, on ne prétend pas la reproduire.

### Le build, partie après partie

Pour chaque champion : l'ordre des objets, l'heure du premier, du deuxième et du troisième, et l'écart avec ton build habituel. Une
grande partie des données est déjà là (`economy.py`, objets de fin). Il reste à les comparer d'une partie à l'autre. Faire toujours le
même build n'est pas une faute : c'est un constat.

### L'adaptation à l'équipe d'en face

Certains champions changent d'objets selon l'adversaire (beaucoup de soins, de tanks, de dégâts magiques…), d'autres se jouent très
bien avec un seul build. L'idée : décrire l'équipe d'en face et dire si le build a changé en conséquence, sans conclure que c'était
une erreur quand le champion n'en a pas besoin. Il faut des données sur les objets et les champions, à jour à chaque version du jeu.

### Se comparer à d'autres sur le même champion

« Pour ce champion, à ce niveau, est-ce que c'est bien ? » L'appli ne compare qu'au vis-à-vis de la même partie, parce qu'elle n'a
aucune moyenne. Il faudrait une source fiable, dont les conditions d'usage le permettent, avec la version du jeu, le rang et le nombre
de parties affichés à côté de chaque moyenne.

### Plusieurs barèmes au choix

Pouvoir choisir un barème dans l'appli et comparer ce que deux barèmes disent de la même partie. C'est la bonne porte d'entrée
pour un système de notation très différent de l'actuel.

### Le plugin sur Windows

Tout ce qui dépend du système est dans un seul fichier, `plugin/jungledebrief/systeme.py` : le dossier des données, la liste des programmes
ouverts, les écrans et leur capture, l'autorisation d'enregistrement et sa page de réglages, les notifications, la priorité basse, le verrou
qui garde une seule copie ouverte. Le reste du plugin n'a pas à changer (un test l'interdit).

L'appli installable n'est donc préparée que pour Mac. Pour Windows, il manque, dans cet ordre :

1. les réponses de Windows dans `systeme.py`, dont le verrou, écrit avec un module (`fcntl`) que Windows n'a pas ;
2. les dossiers où le jeu s'installe (`lol.py`) ;
3. l'enregistrement du lien `jungle-diff://` et un programme d'installation : la recette de `plugin/paquet/` ne fait que l'appli Mac ;
4. un passage de `plugin/paquet/essai.py` sur une machine Windows de GitHub, où l'appli s'ouvre pour de vrai ;
5. quelqu'un pour l'essayer avec le vrai jeu.

## Ce qui sera refusé

- une aide pendant la partie, ou la lecture de la mémoire du jeu : le projet travaille après la partie, sur le replay ;
- l'envoi de données hors du Mac sans action explicite de la personne ;
- un chiffre inventé, ou une moyenne sans source ;
- une phrase qui accuse un joueur sans montrer les chiffres et les heures.

## Avant d'envoyer

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
.venv/bin/python -m pytest                  # tout : l'analyse, le plugin, puis les deux ensemble
.venv/bin/python -m pytest analyse/tests     # une seule partie
```

Pas de replay sous la main ? `outils/atelier.sh nouveau NOM` monte un espace avec le site et une base remplie de parties inventées.

Les tests n'ont besoin ni du jeu ni d'Internet. L'analyse seule prend moins d'une minute ; le tout, une vingtaine. Ceux du site se lancent à part, voir
[site/README.md](site/README.md). L'appli doit marcher avec Python 3.9, et les textes sont en français.

## Licence

Le projet est sous licence [MIT](LICENSE). En envoyant une PR, tu acceptes que ta contribution soit publiée sous cette licence.
