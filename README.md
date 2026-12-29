# Jungle Diff

Un débrief d'après-partie pour League of Legends, pensé pour les junglers. Il répond à trois questions : où la partie s'est jouée,
qu'est-ce que tu pouvais y faire, et qu'est-ce qui revient d'une partie à l'autre.

L'appli tourne sur ton Mac. Elle rejoue le replay en accéléré, suit les dix champions sur la minimap, lit les statistiques de fin et en tire
une analyse. Un site, facultatif, range tes parties et ton style de jeu pour les relire de partout.

Elle travaille **après** la partie, sur le replay. Elle ne donne aucune consigne en jeu et ne lit pas la mémoire du jeu.

![La page « Ton style de jeu », avec des parties fabriquées](docs/images/style-de-jeu.png)

*Parties et portraits fabriqués pour les essais.*

## Ce que tu y trouves

- **La conclusion** : le poste qui a le plus coûté, ou rapporté, avec les chiffres et les heures. Ou l'aveu que rien ne ressort.
- **Les moments clés** : quand et où ça a basculé, où tu étais, et si tu pouvais y faire quelque chose.
- **Le bilan de fin** : tes chiffres face à l'autre jungler, dans l'ordre qui compte pour ce rôle.
- **Les duels par rôle**, l'or, les objets, les passages à la boutique.
- **Le duo bot** : quand la lane est perdue, ce qui revient dans ses combats (support seul devant, ADC seul devant, infériorité,
  draft), avec les heures. Souvent, la réponse est que rien ne permet de trancher.
- **Ta jungle** : premier clear, camps, passages en lane, trajets sur la carte.
- **Le résumé entre deux parties** : 120 mots au plus, à lire pendant la file et la draft. Pourquoi c'est gagné ou perdu, un point
  réussi, un point raté comparés à tes habitudes, et un objectif pour la suivante. Avec « J'enchaîne », tu télécharges le replay, tu
  le lances, et l'appli fait le reste. [Comment ça marche](LISEZMOI.md#enchaîner-les-parties).
- **Ton style de jeu** : ce qui revient sur toutes tes parties, et un seul point à travailler en premier.
- **Les règles** : tout le barème est écrit dans l'appli, avec ses limites.

## Lancer l'appli

Il faut un Mac et Python 3.9 ou plus récent. Dans le Terminal :

```sh
git clone https://github.com/davidmottet/jungle-diff.git
cd jungle-diff
bash lancer.sh            # ou, sans le jeu, avec une partie simulée : bash lancer.sh --demo
```

Réglages, autorisations macOS et dépannage : [LISEZMOI.md](LISEZMOI.md).

## Lancer le site

Il faut Docker.

```sh
cd site
docker compose up -d --build        # puis http://localhost:8020
```

Créer un compte, relier le Mac, installer sur un serveur, sauvegarder : [site/README.md](site/README.md).

## Architecture

```mermaid
flowchart LR
  subgraph mac["Ton Mac"]
    lol["Replay dans League of Legends"] -->|minimap filmée| capture["Capture"]
    rofl["Fichier .rofl"] -->|statistiques de fin| analyse
    capture --> analyse["Analyse"]
    analyse --> page["Débrief dans le navigateur"]
  end
  subgraph serveur["Ton serveur, facultatif"]
    proxy["Reverse proxy HTTPS"] --> site["Site Django"]
    site --> base[("PostgreSQL")]
  end
  analyse -->|résultats, sans image ni pseudo| proxy
```

| Partie | Rôle | Où |
|---|---|---|
| Capture | Pilote la lecture du replay et filme la minimap | `jungledebrief/recorder.py`, `screen.py`, `gameapi.py` |
| Reconnaissance | Retrouve les dix champions et leurs trajets | `detect.py`, `track.py`, `locate.py` |
| Lecture du replay | Statistiques de fin, joueurs | `rofl.py` |
| Analyse | Jungle, moments clés, or, duels, duo bot, bilan, style de jeu | `jungle.py`, `story.py`, `economy.py`, `lineup.py`, `duo.py`, `scoreboard.py`, `style.py` |
| Résumé court | Le texte, les habitudes, l'objectif ; l'enchaînement des parties | `brief.py`, `session.py` |
| Règles | Le texte du barème, tiré des seuils du code | `rules.py`, [docs/REGLES.md](docs/REGLES.md) |
| Interface | La même pour l'appli et le site, sans bibliothèque externe | `jungledebrief/web/` |
| Envoi | Retire les pseudos, puis envoie au site | `sync.py` |
| Site | Comptes, appareils, parties, limites | `site/` (Django 5.2, PostgreSQL 17, Docker) |

L'analyse se fait toujours sur le Mac, parce qu'il a le jeu. Le site range et affiche. Ses tables sont décrites dans
[site/README.md](site/README.md#la-base-de-données).

### Où vont tes données

- **Les images filmées** restent sur ton Mac et s'effacent après 7 jours (réglable), avec 2 débriefs illustrés au plus. Ensuite, tu peux encore
  relancer l'analyse ; pour refaire la reconnaissance des champions, il faut rejouer le replay.
- **Le site** reçoit les résultats, les trajets, un fond de carte et les portraits. Jamais les images filmées ni les pseudos. Il
  reçoit le numéro de la partie, qui permet de retrouver les joueurs chez Riot.
- **Sans site**, aucun débrief ne quitte le Mac.

## Le système de notation

Tout est comparé **à l'intérieur de la partie**, face à la personne qui tient le même rôle. L'appli n'a aucune moyenne par rang et n'en
invente pas.

| Ce qui est noté | Comment |
|---|---|
| Un poste | 1 point par 1 000 po d'écart (5 au plus), l'or à 14:00 pesant 1,6 fois plus que l'or de fin, plus 60 % du duel |
| Un duel | Morts, participation, dégâts, contrôle, soins, vision ; un support est jugé sur d'autres chiffres qu'un ADC |
| Une lane bot perdue | La même situation au moins 2 fois, dans 60 % des combats perdus, et 2 fois de plus qu'en face. Sinon, pas de verdict |
| Un moment clé | Ce que chaque équipe y prend : élimination 1, dragon 1,3, baron 3, tourelle de 1,2 à 1,8… gagné à partir de 0,9 d'écart |
| « Tu pouvais y faire quelque chose ? » | Selon ta distance, ton temps de trajet et le nombre de joueurs autour de toi |
| Une habitude | Elle revient dans au moins 65 % des parties, et au moins 4 fois |

Le barème complet, avec tous les seuils et les limites : **[docs/REGLES.md](docs/REGLES.md)**. Ce fichier est généré depuis le code.

Ces valeurs sont des choix, réglés sur des parties fabriquées. Elles se discutent, et c'est le sujet idéal d'une PR.

## Participer

[CONTRIBUTING.md](CONTRIBUTING.md) dit comment signaler une conclusion fausse, où se trouve chaque seuil et ce qui est attendu
d'une PR. Les chantiers ouverts :

- la note de fin de partie du client, gardée champion par champion ;
- le build comparé d'une partie à l'autre : ordre des objets, heures, écarts avec ton habitude ;
- l'adaptation du build à l'équipe d'en face, quand le champion s'y prête ;
- se comparer à d'autres sur le même champion et au même niveau, avec une source fiable ;
- plusieurs barèmes au choix, pour comparer ce qu'ils disent de la même partie.

`outils/atelier.sh nouveau NOM` monte un espace complet pour une PR : dossier, branche, appli, site et base de données à part.

## État

Projet personnel en cours. L'appli et le site ont été éprouvés sur des parties fabriquées ; les seuils restent à ajuster sur de vraies
parties. [LISEZMOI.md](LISEZMOI.md) détaille ce qui a été vérifié et ce qui ne l'a pas été.

## Licence

[MIT](LICENSE). Elle couvre le code de ce dépôt, pas ce qui appartient à Riot Games (noms, portraits, icônes).

Jungle Diff isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing
or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
