# Jungle Diff

Une appli Mac qui rejoue un replay de League of Legends, suit les dix champions sur la minimap et en tire un débrief d'après-partie, pensé pour les junglers : où la partie s'est jouée, moments clés, bilan de fin, duels par rôle, or et objets, parcours en jungle.

Elle travaille après la partie, sur le replay. Elle ne donne aucune consigne en jeu et ne lit pas la mémoire du jeu. L'analyse se fait sur ton Mac.

Au fil des parties, une page « Style de jeu » dit ce qui revient chez toi : tes habitudes, où tu es devant ou derrière l'autre jungler, et un seul point à travailler en premier. Les images filmées, elles, s'effacent toutes seules après quelques jours.

Tu peux aussi héberger un site, avec des comptes, qui range tes débriefs et ton style de jeu pour les relire de partout. L'appli lui envoie les débriefs, jamais les images filmées ni les pseudos. Il se lance avec Docker : [site/README.md](site/README.md).

## Lancer

Il faut Python 3.9 ou plus récent. Dans le Terminal, depuis ce dossier :

```
bash lancer.sh
```

Pour essayer sans le jeu, avec une partie simulée :

```
bash lancer.sh --demo
```

Le mode d'emploi complet est dans [LISEZMOI.md](LISEZMOI.md) : réglages, autorisations macOS, sources des chiffres, limites, dépannage.

## État

Projet personnel en cours. Les seuils ont été réglés sur des parties fabriquées et restent à ajuster sur de vraies parties ; LISEZMOI.md détaille ce qui a été vérifié et ce qui ne l'a pas été.

Jungle Diff n'est ni approuvé ni soutenu par Riot Games.
