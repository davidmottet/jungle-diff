# Consignes pour Claude dans ce dépôt

Le dépôt est public : jamais de nom de machine, d'adresse, de chemin de serveur, de pseudo ni de secret dedans.

## Un nouveau travail = un espace complet

Avant de coder une PR, monte son espace : `outils/atelier.sh nouveau NOM` (dossier à part, branche `pr/NOM`, appli, site et
base PostgreSQL à elle). Travaille dans ce dossier, pas dans le dépôt principal.

La base est remplie toute seule : le compte `joueur`, un compte par jungler d'en face (`adverse-01`…), avec les débriefs du PC
s'il y en a, sinon des parties inventées. `outils/atelier.sh essai NOM [--fabriquees 20]` la refait. `outils/atelier.sh donnees
NOM` y met à la place une copie du vrai site, seulement si la personne le demande.

Quand c'est fini : `outils/atelier.sh publier NOM` (tests sur le PC, puis envoi sur GitHub). La mise à jour
du vrai site, `outils/atelier.sh en-ligne`, se fait une fois la PR fusionnée, et seulement avec l'accord de la personne.

Le serveur est un réglage du PC (`~/.config/jungle-diff/serveur`) : ne l'écris jamais en dur.

## Repères

- Règles et barème : les constantes en tête de module, expliquées par `jungledebrief/rules.py`. Après un changement, lance
  `python outils/regles_en_markdown.py`.
- L'appli doit marcher avec Python 3.9. Tests : `pytest tests` (plusieurs minutes) ; ceux du site sont dans `site/README.md`.
- Textes et commentaires en français. On tutoie, sans accord de genre avec « tu ».
- L'appli ne dicte rien pendant une partie, ne lit pas la mémoire du jeu et n'invente aucun chiffre.
