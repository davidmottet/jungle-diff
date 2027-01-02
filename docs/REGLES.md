# Les règles et le système de notation

> Ce fichier est écrit par `outils/regles_en_markdown.py` à partir du code : ne le modifie pas à la main.
> Pour proposer un autre barème, voir [CONTRIBUTING.md](../CONTRIBUTING.md).

C'est le contenu de la page « Règles et FAQ » de l'appli : ce qu'elle regarde, les seuils qu'elle applique et ce qu'elle
ne sait pas.

- [Qui es-tu dans la partie ?](#toi)
- [D'où viennent les chiffres ?](#sources)
- [La conclusion : où ça a le plus foiré](#conclusion)
- [Les duels par rôle](#duels)
- [Le duo bot : à cause de quoi la lane s'est perdue](#duobot)
- [Les morts](#morts)
- [Le bilan de fin de partie](#bilan)
- [Les moments clés](#moments)
- [La story de ta partie](#story)
- [Ta jungle : camps, ganks, trajets](#jungle)
- [Tes camps, tes retours, les objectifs : comment on compte](#mesures)
- [Quoi travailler : les sept étapes](#echelle)
- [Ton avance : la prendre, la garder, la creuser](#avance)
- [Si tu joues en lane : top, mid, ADC ou support](#lane)
- [D'où vient mon niveau ?](#niveau)
- [D'où viennent les conseils ?](#conseils)
- [Or et objets](#or)
- [Le résumé à lire entre deux parties](#bref)
- [Le mode « J'enchaîne »](#enchaine)
- [Ton style de jeu](#style)
- [Tes images et ton site](#donnees)
- [Ce que l'appli ne sait pas](#limites)

<a id="toi"></a>

## Qui es-tu dans la partie ?

### Comment l'appli sait quel joueur est toi ?

Le fichier du replay contient les dix joueurs avec leur pseudo, mais il ne dit pas lequel a enregistré la partie. L'appli compare donc ces pseudos au tien.

Ton pseudo est retenu la première fois que tu te désignes dans un débrief. Tu peux aussi l'écrire toi-même sur la page d'accueil, dans « Préparation ».

### Et si elle se trompe, ou si je regarde la partie de quelqu'un d'autre ?

En bas du Résumé, clique sur « Ce n'est pas toi ? », puis choisis le bon joueur parmi les dix. Tout le débrief est refait de son point de vue : conclusion, bilan, moments clés.

Ton dernier choix devient le pseudo retenu pour les prochaines captures.

### Et si je n'ai pas joué jungle ?

La conclusion, le bilan et les moments clés te suivent, toi. Au top, au mid, en ADC et en support, tu as aussi tes propres étapes et un onglet « Ta lane ». L'onglet de la jungle suit le jungler de ton équipe.

<a id="sources"></a>

## D'où viennent les chiffres ?

### Quelles données l'appli lit-elle ?

| Source | Ce qu'elle donne | Fiabilité |
| --- | --- | --- |
| Le fichier du replay | Les chiffres de fin de partie des dix joueurs : ceux du tableau de fin de game | Exacts : ce sont ceux du jeu |
| La minimap filmée | La position des dix champions, seconde par seconde | Approximative : une icône peut en cacher une autre |
| Les données du jeu pendant le replay | Éliminations, dragons, tourelles, niveaux, objets | Exactes, si le jeu les fournit pendant un replay |
| La chronologie du client (option) | L'or de chaque joueur minute par minute, les achats, l'endroit des morts | Exacte |

Les distances sont en unités du jeu : la carte fait environ 14 900 unités de côté.

Ce qui manque est affiché « – » ou « non connu ». L'appli ne remplace jamais un chiffre absent par une estimation sans le dire.

### Quand est-ce qu'elle prévient que la capture est moins sûre ?

- Les icônes sont mal reconnues : qualité sous 0,6 sur 1.
- Un champion est vu moins de 35 % du temps.
- L'enregistrement s'arrête plus de 20 secondes avant la fin de la partie.
- La minimap est restée figée. À partir de 80 % du temps enregistré, le débrief est dit non fiable.

### Est-ce qu'elle me compare à une moyenne de mon rang ?

Non. L'appli n'a aucune moyenne par rang, donc elle n'en invente pas. Elle te compare à la personne qui tient le même rôle en face, dans la même partie.

<a id="conclusion"></a>

## La conclusion : où ça a le plus foiré

### Comment le poste désigné est-il choisi ?

- L'appli compare quatre postes : top, jungle, mid et duo bot.
- Chaque poste reçoit des points : positifs si l'écart est en défaveur de ton équipe, négatifs sinon.
- En cas de défaite, elle désigne le poste avec le plus de points contre ton équipe. En cas de victoire, celui qui a le plus rapporté.
- Les mêmes règles s'appliquent aux dix joueurs, toi compris.

### Comment les points d'un poste sont-ils calculés ?

- L'or d'abord : 1 point par 1 000 po d'écart, 5 points au plus.
- Quand l'or minute par minute est connu, c'est une moyenne entre l'écart à 14:00 et l'écart à la fin, et celui de 14:00 compte 1,6 fois plus fort : un retard pris tôt entraîne le reste.
- Puis le duel entre les joueurs (barème plus bas) : 60 % de ses points sont ajoutés, ou 45 % de chacun des deux duels pour le bot.
- Si les rôles ne sont pas connus, seul l'écart de morts remplace le duel.

### Que veulent dire « nette », « partagée » et « rien ne ressort » ?

- Nette : le premier poste a au moins 1,4 fois les points du deuxième, et l'or de chaque joueur est connu.
- Partagée : un poste ressort, mais un autre n'est pas loin, ou l'or n'est pas connu.
- Rien ne ressort : aucun poste n'atteint 1,5 point. L'appli ne désigne alors personne.

### Quand est-ce qu'elle désigne un seul joueur du duo bot ?

Quand son duel lui coûte au moins 1 point, 1,5 fois plus que celui de l'autre, avec au moins 1 point entre les deux. Sinon, elle parle du duo.

Si la lecture de la lane montre une autre cause (ganks, l'autre joueur, le duo entier, l'assemblage des champions), elle parle aussi du duo, sans désigner quelqu'un. Pareil pour quelqu'un qui tombe au moins 2 fois en lane en tenant pendant que l'autre recule.

En cas de défaite, si la lane ne permet pas de trancher, elle ne désigne personne non plus. Les chiffres des deux joueurs restent affichés dessous.

### Comment sont comptées tes venues sur le poste qui a pesé ?

Avant 14:00 : un passage en lane au contact d'un adversaire, ou une élimination où tu tombes, tues ou assistes avec un joueur de cette lane, à moins de 3 000 unités d'elle, rivière et jungle comprises. Deux actions à moins de 30 s font une seule venue. La même règle sert pour l'autre jungler. L'onglet « Ta jungle », lui, ne compte que les passages sur la lane.

### Et si on menait avant de perdre ?

Si ton équipe a eu au moins 2 500 po d'avance et perd quand même, la conclusion commence par le moment où cette avance s'en va, avant de parler d'un poste, et elle n'est jamais dite « nette ». Il faut l'or minute par minute pour le voir.

### Que veut dire « à ton avantage » ou « à leur avantage » ?

L'écart atteint 1 point dans un sens ou dans l'autre. En dessous, c'est « équilibré ». Un poste n'est jamais dit à l'avantage d'une équipe qui y finit avec plus de 300 po de retard.

<a id="duels"></a>

## Les duels par rôle

### Quels chiffres comptent, et combien ?

| Morts | Points |
| --- | --- |
| Nombre de morts | 0,5 point par mort d'écart, 3 au plus |
| dont sous une tourelle adverse | 0,6 point par mort d'écart, 2,4 au plus |
| dont sans allié à proximité | 0,4 point par mort d'écart, 2 au plus |
| dont en premier dans un combat | 0,4 point par mort d'écart, 1,6 au plus |

Un écart d'une seule mort est ignoré. Une même mort peut cocher plusieurs lignes : l'ensemble est plafonné à 4 points.

| Autres chiffres | Quand ça compte | Points | Pour un support |
| --- | --- | --- | --- |
| Participation aux éliminations | Écart d'au moins 12 %, si chaque équipe a 5 éliminations ou plus | 0,5 par tranche de 12 %, 1,5 au plus | pareil |
| Dégâts aux champions | Moins de 70 % du chiffre d'en face, si le plus haut atteint 4 000 | 0,6 à 1,2 point | ne compte pas |
| Temps de contrôle infligé | Moins de 60 % du chiffre d'en face, si le plus haut atteint 10 s | 0,3 à 0,6 point | 0,8 à 1,6 point |
| Soins et boucliers aux alliés | Moins de 50 % du chiffre d'en face, si le plus haut atteint 2 000 | ne compte pas | 0,6 à 1,2 point |
| Score de vision | Moins de 70 % du chiffre d'en face, si le plus haut atteint 10 | 0,3 à 0,6 point | 0,7 à 1,4 point |
| Temps à côté de l'ADC en lane | Écart d'au moins 15 % | – | 0,6 point |
| Morts de l'ADC avec le support loin | Au moins 2 d'écart | – | 0,5 par mort, 2 au plus |

Les sbires et les dégâts aux objectifs sont affichés mais ne donnent pas de points.

### Et l'or, dans un duel ?

Il est compté au niveau du poste (voir la conclusion). Au top, dans la jungle et au mid, le verdict du duel est donc celui du poste, or compris. Pour l'ADC, son écart d'or s'ajoute au verdict affiché. Pour le support, non : en gagner peu fait partie du rôle.

### Pourquoi ces valeurs-là ?

Ce sont des choix, pas une vérité officielle. Ils ont été réglés sur des parties fabriquées où la réponse est connue : un support qui meurt six fois seul sous la tourelle adverse, une avance perdue, une partie équilibrée.

Si une conclusion te paraît fausse sur une vraie partie, c'est utile à signaler : c'est ce qui permettra de mieux les régler.

### Que veut dire l'étoile « dépend du champion » ?

Un champion fait pour bloquer ou encaisser aura toujours plus de contrôle ou de dégâts subis qu'un autre. L'écart vient alors autant du choix du champion que de la façon de jouer.

<a id="duobot"></a>

## Le duo bot : à cause de quoi la lane s'est perdue

### Qu'est-ce qui est regardé ?

Les combats au bot de 1:30 à 10:00 : une mort ou plus à moins de 1 800 unités de la bot lane, avec au moins un des quatre joueurs du bot. Des morts à moins de 22 s d'écart font un seul combat.

| Ce qui est écrit | Ce que ça veut dire |
| --- | --- |
| Là au début | Vu à moins de 2 200 unités du combat dans les 6 s avant la première mort |
| Niveaux | Ceux du support et de l'ADC des deux côtés. Lus minute par minute, l'écart ne compte que s'il est du même côté avant et après |
| Qui s'avance | La première personne qui gagne 500 unités vers l'adversaire dans les 10 s d'avant ; l'autre « suit » en gagnant autant en moins de 4 s |
| Ensuite | Tourelle, inhibiteur du bot ou dragon pris dans les 75 s |
| Près du duo | Quelqu'un d'une autre lane, vu à moins de 1 800 unités d'un des deux joueurs pendant au moins 4 s, ou présent dans un combat. Ce n'est pas le même compte que les passages en lane de « Ta jungle » |

Dans la rivière ou la jungle, jusqu'à 3 000 unités de la lane, un combat compte aussi si les deux duos y prennent part. Un combat commencé avant 10:00 se lit jusqu'au bout.

### À quoi un combat perdu est-il attribué ?

- Combat perdu : ton équipe y a plus de morts que l'autre. La première mort du duo donne la situation.
- Seul devant (support ou ADC) : mort sous une tourelle adverse, ou dans la moitié adverse, 1 000 unités plus loin que l'autre, qui est en vie à plus de 2 000 unités.
- Pas « seul devant » : quelqu'un d'une autre lane est avec, le combat est dans la rivière, ou les deux étaient ensemble dans les 15 s d'avant et c'est surtout l'autre qui est parti. Tenir pendant que l'autre recule n'est pas une faute.
- Un adversaire d'une autre lane peut-être là, icône cachée : l'appli ne dit pas « seul ».
- En infériorité : il y a plus de renforts d'une autre lane en face quand ça commence. Ça passe avant « seul devant », sauf sous la tourelle.
- ADC sans son support : l'ADC tombe dans sa moitié, son support est en vie à plus de 2 000 unités et ne prend part à rien ailleurs dans les 30 s autour. Sauf s'il était à la base ou en attente de réapparition dans les 45 s d'avant, ou à moins de 2 500 unités de ce que son équipe prend. Compte pour 0,5, et pour le duo entier : l'appli ne sait ni pourquoi l'un est parti, ni pourquoi l'autre est resté.
- Le duo ensemble : les deux sont là, sous la tourelle adverse ou avec un niveau de retard ou plus.
- Sinon : sans cause visible.

### Quand est-ce qu'un verdict sort ?

Seulement si le bot est perdu ou gagné sur la partie, et si la lane était déjà perdue à 14:00 : 500 po de retard pour le duo, ou 2 morts de plus quand l'or n'est pas connu. Il faut alors tout ça à la fois :

- La même situation au moins 2 fois (3 si les morts sont déduites de la minimap).
- Dans au moins 60 % des combats perdus.
- Au moins 2 fois de plus que chez le duo d'en face, et que chez l'autre moitié du duo.

Quand le bot est gagné, les mêmes règles s'appliquent au duo d'en face.

Si le support finit avec plus de sbires que l'ADC, les rôles sont peut-être inversés : l'appli ne désigne alors aucun des deux.

Si le support et l'ADC tombent seuls devant à peu près aussi souvent, le verdict est « le duo ». Dans tous les autres cas : « rien ne permet de trancher ». C'est la réponse la plus fréquente, et c'est voulu.

### Pourquoi tant de prudence ?

Deux personnes se partagent la lane. L'appli ne voit ni les sorts, ni les points de vie, ni ce qu'elles se disaient.

En plus, au bot, les icônes se recouvrent souvent. Une icône cachée a une position déduite, qui peut se tromper d'environ 1 000 unités. Elle ne sert jamais à dire que quelqu'un était loin, seul ou devant.

Malgré ça, un verdict peut sortir par hasard. La mesure, faite sur des parties fabriquées sans aucune cause, est dans LISEZMOI.md, « Ce qui a été vérifié ».

### Comment la draft est-elle prise en compte ?

Comme un contexte, jamais comme une excuse. Les lignes affichées, et ce qui en fait un signe contre une équipe :

| Ligne | Signe contre l'équipe |
| --- | --- |
| Dégâts de l'ADC rapportés à son or | Moins de 75 % de ceux de l'autre ADC |
| Soins, boucliers et contrôle du support | Moins de 50 % et de 60 % de ceux d'en face, avec un ADC à protéger |
| Dégâts physiques et magiques | Au moins 85 % d'un seul type |
| ADC qui dépend de sorts à viser | Au moins 2 champions solides devant en face, selon les profils |
| Quelqu'un pour tenir devant, ou pour lancer un combat | Personne dans l'équipe, quelqu'un en face, selon les profils |
| Quelqu'un pour faire tomber les champions solides | Personne, avec au moins 2 champions solides en face |
| Champions qui atteignent l'ADC | Au moins 2 en face, sans compter leur duo bot, présents dans 60 % de ses morts ou plus (3 morts au moins) |

Le verdict « assemblage des champions » demande 3 signes : les dégâts rapportés à l'or, et au moins un signe venu des profils. Il faut aussi que l'autre équipe en ait un au plus, et qu'aucune cause ne ressorte des combats.

Quand la conclusion cite l'ADC et qu'un de ces signes rendait son rôle plus difficile, elle le dit à côté. Un sort raté ne se voit pas : l'appli ne sépare pas un mauvais choix de champion d'une mauvaise visée.

### D'où viennent les profils de champions ?

D'un petit fichier écrit à la main (data/profils.json) : 171 champions, avec leur portée, s'ils sont à protéger, s'ils engagent, protègent, plongent ou tiennent devant, s'ils ciblent ou visent, s'ils comptent contre les champions solides. Ce sont des choix, pas des chiffres du jeu.

Un champion absent ne produit aucune phrase, et comparer les deux équipes demande les dix profils. Pour en proposer un autre, ou corriger un profil : une ligne à changer, expliquée dans CONTRIBUTING.md.

<a id="morts"></a>

## Les morts

### Comment une mort est-elle repérée ?

Si le jeu ou le client donne les éliminations, elles sont reprises telles quelles.

Sinon, l'appli lit la minimap : une icône qui disparaît au moins 6 s puis réapparaît à la fontaine. L'heure et le lieu sont alors approximatifs, et le nom de qui a tué n'est pas connu.

### « Sous une tourelle adverse » ?

À moins de 950 unités d'une tourelle ennemie encore debout à ce moment-là. Si l'heure de chute des tourelles n'est pas connue, seules les morts d'avant 14:00 comptent. Les tourelles du nexus ne comptent pas à part.

Ce n'est pas forcément une erreur (siège, fin de combat) : c'est l'écart avec le vis-à-vis qui parle.

### « Sans allié à proximité » ?

Aucun coéquipier vivant repéré à moins de 2 500 unités dans les secondes qui précèdent.

### « En premier dans un combat » ?

La première mort d'un combat qui en compte au moins deux.

### « Support loin » ?

L'ADC meurt alors que le support est en vie, à plus de 3 000 unités. Le temps « à côté de l'ADC » est mesuré de 1:30 à 14:00, à moins de 1 800 unités, quand les deux sont visibles hors de la base.

<a id="bilan"></a>

## Le bilan de fin de partie

### Quels chiffres comptent le plus pour un jungler, et pourquoi ?

| Repère | Pourquoi |
| --- | --- |
| Monstres de jungle tués | Ton revenu de base. Un jungler qui prend plus de camps que son vis-à-vis monte plus vite en niveau et en objets, même sans gank. |
| Or par minute | Ce que tout le reste rapporte : camps, ganks, objectifs, tourelles. |
| Participation aux éliminations | La part des éliminations de ton équipe où tu es dans le coup. C'est ce qui dit si tes déplacements tombent au bon endroit. |
| Dégâts aux objectifs | Dragons, héraut, baron, tourelles : ce qui transforme un combat gagné en avance durable. C'est la partie du travail qui revient surtout au jungler. |
| Vision par minute | Voir l'autre jungler, c'est choisir le bon côté de la carte. Rapporté à la durée pour comparer des parties courtes et longues. |
| Temps passé mort | Pendant ce temps, tes camps attendent et un objectif peut partir sans toi. Une mort tardive coûte bien plus qu'une mort précoce. |

C'est ma sélection, pas un classement officiel. Les autres chiffres sont dans le tableau complet, juste en dessous. Si tu n'as pas joué jungle, le farm total remplace le farm de jungle.

### Quand dit-on que tu es devant ?

Quand ton chiffre est meilleur de plus de 5 % que celui d'en face. En dessous, c'est à égalité. Pour les morts et le temps passé mort, le plus bas est le meilleur.

### Pourquoi certaines lignes n'ont pas de vainqueur ?

Parce que plus n'y veut pas dire mieux. Les dégâts subis, par exemple : c'est le travail d'un tank, mais un problème pour un assassin. Les dégâts totaux comptent aussi les camps et les sbires.

### Le bilan influence-t-il la conclusion ?

Les six repères non : ils servent à lire ta partie. La conclusion utilise le barème des duels.

<a id="moments"></a>

## Les moments clés

### Qu'est-ce qu'un moment clé ?

- Un combat : des morts à moins de 22 s d'intervalle et à moins de 5 200 unités les unes des autres.
- Ce que le vainqueur prend dans les 75 s qui suivent (tourelle, dragon…) est compté avec.
- Un objectif ou une tourelle pris sans combat forme un moment à lui seul.

### Comment savoir s'il est gagné ou perdu ?

Chaque équipe additionne ce qu'elle a pris. À partir de 0,9 point d'écart, le moment est gagné ou perdu ; en dessous, il est partagé.

| Ce qui est pris | Points |
| --- | --- |
| Une élimination | 1 |
| Un dragon | 1,3 |
| Le dragon ancestral | 3,5 |
| Une larve du Néant | 0,4 |
| Le héraut | 1 |
| Atakhan | 2 |
| Le baron | 3 |
| Une tourelle extérieure | 1,2 |
| Une tourelle intérieure | 1,5 |
| Une tourelle d'inhibiteur | 1,8 |
| Une tourelle du nexus | 1,5 |
| Un inhibiteur | 2,2 |

Quand l'or minute par minute est connu, son évolution autour du moment est affichée à côté.

### « Est-ce que tu pouvais y faire quelque chose ? » : comment est-ce décidé ?

- Oui : tu meurs avec au moins deux adversaires de plus que d'alliés autour de toi, ou tu arrives une fois le combat lancé et tu y meurs.
- En partie : tu étais sur place, ou tu étais à moins de 18 s de trajet pendant que ça se jouait.
- Très peu : tu étais plus loin que ça quand c'est parti.
- Avant : tu attendais de réapparaître, la réponse est dans ta mort précédente.

Le trajet est estimé à 400 unités par seconde, avec 25 % de détour pour contourner les murs. « Sur place » veut dire à moins de 2 800 unités.

<a id="story"></a>

## La story de ta partie

### Que raconte-t-elle ?

Le fil d'une partie en 10 écrans au plus, dans l'ordre du temps : un avantage, puis ce que tu en fais. Tu avances au bouton, aux flèches du clavier ou en glissant le doigt. Rien ne défile tout seul.

- Ton premier tour de jungle contre celui de l'autre jungler, au même camp.
- Jusqu'à 4 avantages : le premier, le plus gros, le mieux creusé et celui qui a coûté le plus.
- Ton plus haut, puis ce qui l'a fait fondre, ou le moment qui coûte le plus si tu n'as jamais été devant.
- Le point à travailler, montré sur la carte si aucun autre écran ne le montre déjà.
- L'objectif le plus lourd et ton meilleur moment.
- Ce que tu gardes, ce que tu travailles, et quoi faire la prochaine fois.

Deux écrans ne montrent jamais la même action : à moins de 45 s d'un avantage déjà raconté, on passe. Un avantage rendu par une mort que la chute de ton avance raconte déjà n'a pas son écran.

### D'où viennent les images ?

C'est le fond de la minimap filmée dans ton replay, assombri pour que les trajets ressortent. Par-dessus : les portraits à leur place, le chemin qui mène à l'action, ce qui suit en pointillé, et tes camps numérotés avec leur heure.

Une position que la minimap ne montrait pas reste absente. Rien n'est deviné.

### Pourquoi ma partie n'a pas de story ?

Il faut au moins 3 écrans. Une partie trop courte, une capture coupée ou un joueur inconnu n'en donnent pas assez.

Sans l'or minute par minute, il manque ton plus haut et la courbe. Si tu ne tenais pas la jungle, il manque tout ce qui parle des camps et des avantages.

<a id="jungle"></a>

## Ta jungle : camps, ganks, trajets

### Quand un camp est-il compté comme fait ?

Quand le champion reste au moins 5 s sur place à côté. Un camp se fait souvent en reculant : hors des lanes, l'arrêt va au camp présent le plus proche, jusqu'à 1 150 unités.

La minimap ne montre pas la mort des monstres : c'est une estimation. Un arrêt sur un camp qui vient d'être fait est écarté. Un petit camp revient après 2:15, le Bleu et le Rouge après 5:00.

Le nombre de monstres tués du bilan, lui, vient du jeu : il est exact.

### Qu'est-ce qui compte comme un gank ?

- Un passage en lane avec un adversaire à moins de 1 800 unités.
- Et l'un de ces cas : une élimination, ta mort, au moins 10 s sur place, ou au moins 7 s avec un adversaire à moins de 1 100 unités.

### Que couvre la « phase de lane » ?

Du début à 14:00. C'est un repère fixe, le même pour toutes les parties.

<a id="mesures"></a>

## Tes camps, tes retours, les objectifs : comment on compte

### Où s'arrête ton premier tour de jungle ?

Ce sont tes camps enchaînés avec moins de 40 s entre deux. Il s'arrête au sixième, ou à la première coupure : une mort, un retour en base, un trou plus long. Les camps pris chez l'adversaire comptent aussi.

Il est comparé à celui de l'autre jungler au même camp : si l'un des deux en saute un, c'est le cinquième contre le cinquième. Il faut voir les deux icônes au moins 60 % du temps.

### Que veut dire « tes camps attendent » ?

Après ton premier tour et jusqu'à 14:00, on regarde seconde par seconde combien de tes six camps sont là, à prendre. Le temps où tu attends de réapparaître ne compte pas.

Les camps faits par quelqu'un d'autre que les deux junglers ne se voient pas : le vrai chiffre peut être plus bas.

### Qu'est-ce qu'un temps creux ?

Au moins 25 s sans camp, sans lane, sans base, sans combat ni objectif, et sans adversaire à moins de 1 800 unités.

### Quand es-tu en place pour un objectif ?

- En place : à moins de 2 500 unités de la fosse, 30 s avant la prise.
- En retard : tu y es à la prise, pas 30 s avant.
- Loin : ni l'un ni l'autre.
- Tu attendais de réapparaître : ta mort tient encore au moment de la prise.

Si ton icône n'est pas visible à ce moment-là, la page dit qu'elle ne sait pas. Un objectif que personne ne prend n'apparaît nulle part dans les données.

Des larves prises à égalité, une chacun, ne comptent pour personne.

### Comment sait-on que l'autre jungler est passé derrière toi ?

Un allié tombe, et le jeu dit que l'autre jungler l'a tué ou a aidé. Si tu étais à moins de 2 500 unités dans les 45 s d'avant, et que tu es parti depuis plus de 5 s, c'est compté. Les autres cas ne sont pas un reproche.

### Pourquoi certaines mesures manquent-elles ?

Une partie de moins de 10 minutes, une icône trop peu vue, ou un mode de jeu plus rapide (repéré à l'heure du Baron ou des larves) : dans ces cas on se tait, et la page dit pourquoi.

<a id="echelle"></a>

## Quoi travailler : les sept étapes

### Quelles sont ces sept étapes ?

| Étape | À travailler | Tenue |
| --- | --- | --- |
| 1. Ton premier tour | L'autre jungler finit au moins 15 s avant toi, ou a fait six camps à 4:00 et pas toi, sans que tu sois devant au même camp | Six camps, au moins 10 s avant lui, ou 15 s d'avance au cinquième camp |
| 2. Garder ta jungle en route | Au moins 15 % de monstres en moins, et tes camps attendent plus que les siens ou 2 temps creux | 15 % de monstres en plus, ou des camps qui attendent nettement moins |
| 3. Choisir tes ganks | Au moins 3 passages sans élimination ou où tu meurs avant 14:00, et 60 % de tes passages | Au moins 3 passages, la moitié paye |
| 4. Rester en vie | Au moins 2 morts de plus que l'autre jungler, et plus de 3 | 2 de moins, et moins de 6 |
| 5. Transformer ton avance | Au moins 2 avantages rendus avec un fait précis à côté, ou ton plus haut fond de moitié | La moitié creusés, un tiers rendus au plus |
| 6. Être là pour l'objectif | 2 objectifs perdus alors que tu étais loin, en retard, ou que tu attendais de réapparaître | En place pour deux objectifs sur trois, et autant de pris que de perdus ; un sur deux suffit si ton équipe en prend au moins 2 de plus |
| 7. Suivre l'autre jungler | 2 fois, il arrive après ton départ et un allié tombe, avant 14:00 | Au moins 3 passages, et il ne passe jamais derrière |

Entre les deux, l'étape est à égalité. Si la mesure manque, la page dit pourquoi au lieu de deviner.

### Pourquoi cet ordre ?

C'est notre choix, pas une vérité mesurée. Une avance vient d'un tour propre et de ganks choisis : sans eux, il n'y a rien à transformer. Tes morts passent avant l'avance, parce qu'elles sont la première façon de tout rendre. L'objectif vient après : la première façon d'encaisser, ce sont tes camps et une tourelle.

Les conseils de plusieurs coachs vont dans ce sens (voir « D'où viennent les conseils ? »). Aucun ne prouve où chacun bloque.

### Pourquoi un seul axe ?

Parce qu'on ne travaille bien qu'une chose à la fois. L'étape la plus basse à travailler passe devant ; la suivante est seulement citée.

Une étape plus haute prend la place si l'écart y est flagrant : au moins 2 fois son seuil, 1,5 fois plus que l'autre, et au moins 2 moments datés. Le premier tour, lui, garde toujours sa place.

Gagner ou perdre ne change rien à ce choix. Et une mort ne compte que dans une étape.

### Pourquoi « à égalité » n'est pas un compliment ?

Faire jeu égal avec l'autre jungler, ça tient ton rang, ça ne le fait pas monter. Pour monter, il faut prendre une avance, l'encaisser, puis recommencer. À égalité partout, la page donne donc quand même un axe, avec le conseil du niveau au-dessus.

### Un même problème donne-t-il toujours le même conseil ?

Non. Pour un dragon perdu, le conseil change selon que tu attendais de réapparaître, que tu étais loin, en retard, en moins grand nombre, ou en place.

Une raison n'est donnée que si un fait daté la montre. Sinon la page garde le constat, et le conseil est écrit « À essayer ».

Pour tes morts, il en faut au moins 2 pour la même raison, et au moins une sur 4.

Rien à travailler ? L'axe est la première étape à égalité. Si tout est tenu, ou qu'il ne reste qu'un passage de l'autre jungler derrière toi, la page dit « Réussi cette fois » et donne de quoi aller plus haut.

### Comment l'axe change-t-il d'une partie à l'autre ?

- Une étape devient ton travail en cours si elle est à travailler au moins 2 fois et dans 40 % des parties où elle se mesure, sur les 10 dernières.
- La première étape dans ce cas passe d'abord. Une étape suivante ne la remplace que si tu la rates bien plus souvent : au moins 30 points de plus.
- Tenue 3 fois de suite : acquise, on passe à la suivante.
- 6 parties sans y arriver : on garde l'étape, on change de conseil.
- Pas mesurable 3 fois de suite : on change d'étape.

Tout est recalculé à partir de tes parties, dans l'ordre. En supprimer une peut donc changer la suite.

### La partie est perdue, est-ce ma faute ?

La page ne répond pas à cette question, et elle ne désigne personne. Elle dit où la partie se perd, si toi tu es devant, à égalité ou derrière l'autre jungler (500 po à 14:00, 5 % de l'or à la fin), puis ce qui dépend de toi.

« Tu étais devant jusqu'à… » demande d'avoir mené au moins 3 minutes de suite. L'heure est la fin de ton plus long passage devant.

Après 3 défaites de suite, elle regarde aussi si tu tiens tête à l'autre jungler, pour ne pas confondre une série et ton niveau.

### Pourquoi rien sur la vision ?

Le replay ne montre pas où sont posées les balises. On montre seulement combien de balises de contrôle tu as achetées, quand un objectif part alors que tu étais en place.

### Pourquoi l'autre jungler est-il parfois absent ?

Son icône doit être vue au moins 50 % du temps avant 14:00. En dessous, on ne dit rien de son trajet, et rien de son premier tour.

### Que veut dire « environ » ?

Le chiffre vient des positions filmées sur la minimap. Il est juste à quelques secondes près, pas à la seconde. C'est pour ça que moins de 10 s d'écart au premier tour compte comme la même vitesse.

### Pourquoi jamais pendant une partie ?

Parce que ce serait jouer à ta place. L'appli se tait pendant que tu joues : tout se lit après.

<a id="avance"></a>

## Ton avance : la prendre, la garder, la creuser

### Qu'est-ce qu'un avantage ?

- Ton premier tour fini au moins 15 s avant celui de l'autre jungler.
- Une élimination ou une assistance, un doublé.
- Un objectif de ton équipe où tu étais.
- Ton avance d'or qui monte d'au moins 400 po en trois minutes sans rien de tout ça : tu as mieux farmé.

Deux actions à moins de 45 s forment un seul avantage.

### Que veulent dire creusé, gardé et rendu ?

On regarde les 3 minutes qui suivent, avec l'or relevé chaque minute face à l'autre jungler.

- Rendu : l'écart recule d'au moins 400 po, ou tu meurs et il recule, ou tu passes de devant à derrière en perdant au moins 200 po.
- Creusé : il grandit d'au moins 400 po, ou une nouvelle action paye et il grandit.
- Gardé : entre les deux.

Si ta mort arrive pendant l'action elle-même, l'avantage n'est jamais dit creusé.

Sans l'or minute par minute, seuls les faits comptent : ta mort, une nouvelle élimination, tes camps.

### Un avantage rendu, c'est une erreur ?

Pas forcément. L'écart d'or bouge aussi tout seul d'une minute à l'autre. C'est pour ça qu'une raison n'est donnée que si un fait précis l'accompagne : une mort, des camps qui attendent, un doublé sans rien prendre ensuite. Sinon, la page dit qu'elle ne voit pas de cause nette. Un doublé pris avant le premier dragon (5:00) n'est jamais compté comme « rien pris » : il n'y a presque rien à prendre.

### Quand l'autre jungler meurt, qu'est-ce qui est regardé ?

Sa jungle est sans personne jusqu'à son retour. On regarde, avant 25:00, où tu es à ce moment-là, lesquels de ses six camps sont sans doute debout, et si tu as le temps d'en faire un (12 s) avant qu'il revienne dessus à pied.

C'est dit « occasion laissée » seulement si rien ne l'explique. Ne comptent pas :

- tu es mort aussi, ou tu meurs dans les 10 s
- ton équipe a moins de joueurs en vie que l'autre
- ses camps sont trop loin, déjà pris, ou gardés par au moins 2 adversaires
- tu prends autre chose : un objectif, une tourelle, une élimination
- tu rentres en base, ou tu fais tes propres camps

La minimap ne montre ni ta vie ni tes sorts, et un camp pris sans qu'on le voie passe pour debout. Une occasion laissée est donc un passage à revoir, pas une faute.

À partir de 2 occasions laissées, et plus que de camps pris, c'est le conseil donné quand tout le reste est à égalité : c'est une façon concrète de passer devant.

### Quand es-tu « devant » ?

À partir de 500 po d'avance sur l'autre jungler, 300 avant 8:00, sur deux relevés de suite. Pour l'équipe, la limite est de 1 000 po.

### Et si l'avance fond sans que tu meures ?

On part de ton plus haut (au moins 500 po) et on va jusqu'au moment où la moitié est partie. On compare alors tes monstres et les siens : sous 75 % des siens, avec au moins 12 de moins, ce sont les camps qui manquent.

### Quand « Transformer ton avance » est-elle l'étape à travailler ?

- Au moins 2 avantages rendus avec un fait précis à côté, et au moins la moitié de tes avantages.
- Ou bien ton plus haut (au moins 500 po) fond de moitié, avec un fait précis à côté.

Un avantage pris quand tu es derrière d'au moins 500 po, à 14:00 et encore à la fin, ne compte pas : l'écart grandit tout seul, et ce n'est pas une avance à toi que tu rends. La page dit alors que le premier travail est de rester au contact.

Si l'autre jungler est passé derrière toi, c'est compté dans « Suivre l'autre jungler », pas ici.

### Et si tu es devant alors que ton équipe ne l'est pas ?

La page le dit, avec l'heure : c'est toi qui donnes le rythme. Ce n'est pas un reproche fait à ton équipe, c'est le moment où ce que tu choisis pèse le plus.

<a id="lane"></a>

## Si tu joues en lane : top, mid, ADC ou support

### Quelles sont les étapes du mid ?

| Étape | À travailler | Tenue |
| --- | --- | --- |
| 1. Tes sbires | Au moins 15 % de sbires en moins à 14:00, et au moins 10 | Autant en plus |
| 2. Tenir ta lane | Au moins 2 morts dans ta lane avant 14:00, et plus qu'en face | Aucune, ou moins qu'en face |
| 3. Décaler au bon moment | Au moins 2 départs sans élimination ou où tu meurs, et 60 % de tes départs | Au moins 2 départs, la moitié paye |
| 4. Rester en vie | Au moins 2 morts de plus qu'en face, et plus de 3 | 2 de moins, et moins de 6 |
| 5. Transformer ton avance | Comme en jungle, avec les sbires à la place des camps | Comme en jungle |
| 6. Être là pour l'objectif | Comme en jungle | Comme en jungle |
| 7. Répondre à ses départs | 2 fois, la lane se vide en face, un de tes alliés tombe et tu n'y es pas | Ça n'arrive jamais |

Tu es comparé au mid d'en face, dans la même partie. Le choix de l'axe et son suivi sont les mêmes qu'en jungle.

### Et celles du top ?

| Étape | À travailler | Tenue |
| --- | --- | --- |
| 1. Tes sbires | Au moins 15 % de sbires en moins à 14:00, et au moins 10 | Autant en plus |
| 2. Tenir ta lane | Au moins 2 morts dans ta lane avant 14:00, et plus qu'en face | Aucune, ou moins qu'en face |
| 3. Décaler au bon moment | Au moins 2 départs sans élimination ou où tu meurs, et 60 % de tes départs | Au moins 2 départs, la moitié paye |
| 4. Rester en vie | Au moins 2 morts de plus qu'en face, et plus de 3 | 2 de moins, et moins de 6 |
| 5. Transformer ton avance | Comme en jungle, avec les sbires à la place des camps | Comme en jungle |
| 6. Être là pour l'objectif | Comme en jungle | Comme en jungle |
| 7. Répondre à ses départs | 2 fois, la lane se vide en face, un de tes alliés tombe et tu n'y es pas | Ça n'arrive jamais |

Les mesures sont celles du mid, les conseils sont ceux du top. Un dragon joué loin de toi avant 14:00 ne t'est pas reproché : il est à l'autre bout de la carte.

### Et celles de l'ADC ?

| Étape | À travailler | Tenue |
| --- | --- | --- |
| 1. Tes sbires | Au moins 15 % de sbires en moins à 14:00, et au moins 10 | Autant en plus |
| 2. Tenir ta lane | Au moins 2 morts dans ta lane avant 14:00, et plus qu'en face | Aucune, ou moins qu'en face |
| 3. Rester en vie | Au moins 2 morts de plus qu'en face, et plus de 3 | 2 de moins, et moins de 6 |
| 4. Peser dans les combats | Au moins 25 % de dégâts en moins pour 1 000 po gagnés | Au moins 25 % de plus |
| 5. Transformer ton avance | Comme en jungle, avec les sbires à la place des camps | Comme en jungle |
| 6. Être là pour l'objectif | Comme en jungle | Comme en jungle |

Une lane à deux contre deux : quand une mort vient du duo d'en face, l'appli le dit, sans choisir entre les deux.

Les larves et le héraut joués loin de toi avant 14:00 ne te sont pas reprochés.

### Et celles du support ?

| Étape | À travailler | Tenue |
| --- | --- | --- |
| 1. Tenir ta lane | Au moins 2 morts dans ta lane avant 14:00, et plus qu'en face | Aucune, ou moins qu'en face |
| 2. Couvrir ton ADC | 2 fois, ton ADC tombe dans la lane avant 14:00 pendant que tu es loin, et plus souvent qu'en face | Ça n'arrive jamais |
| 3. Voir avant les autres | Un score de vision plus bas d'au moins 25 %, et d'au moins 10 points | Autant en plus |
| 4. Décaler au bon moment | Au moins 2 départs sans élimination ou où tu meurs, et 60 % de tes départs | Au moins 2 départs, la moitié paye |
| 5. Rester en vie | Au moins 2 morts de plus qu'en face, et plus de 3 | 2 de moins, et moins de 6 |
| 6. Transformer ton avance | Comme en jungle, avec les sbires à la place des camps | Comme en jungle |
| 7. Être là pour l'objectif | Comme en jungle | Comme en jungle |

Tu n'as pas de sbires à prendre : l'appli ne compare jamais ceux d'un support.

Les larves et le héraut joués loin de toi avant 14:00 ne te sont pas reprochés.

### Comment tes sbires sont-ils comptés ?

Avec le relevé minute par minute gardé par le client du jeu. Il compte aussi les monstres de la jungle.

Sans lui, il reste les données du replay, qui ne montent que de 10 en 10. Un écart ne compte alors qu'à partir de 20.

Le jeu ne dit ni quels sbires tu rates, ni où en est la vague. La page ne le devine pas : si tu passes autant de temps en lane que l'autre avec moins de sbires, elle dit seulement qu'ils étaient à ta portée.

Si tu y passes moins de temps, elle calcule combien de sbires ce temps représente, au rythme de l'autre. C'est donné comme la raison seulement si ça explique au moins 33 % de l'écart.

### Quand es-tu « en lane » ?

Quand ton icône est à moins de 1 800 unités du milieu de la lane, en vie et hors de la base, entre 1:30 et 14:00.

Une mort est « après la rivière » à partir d'environ 800 unités au-delà du milieu.

### Qu'est-ce qu'un départ ?

Au moins 12 s hors de ta lane, près d'un adversaire d'une autre lane (2 000 unités) ou avec une élimination au bout.

Un départ pour un dragon, des larves ou un héraut ne compte pas ici : il se juge avec les objectifs.

« Une vague perdue » veut dire au moins 6 sbires d'écart de plus avec la personne d'en face, autour du départ. C'est mesuré à la minute près, et seulement avec le relevé du client.

Pour un support, l'appli regarde à la place si son ADC tombe dans la lane pendant ce temps.

### ADC : comment tes dégâts sont-ils comparés ?

Avec plus d'or, on fait plus de dégâts. L'appli compare donc les dégâts pour 1 000 po gagnés, sur toute la partie.

Certains champions en font moins que d'autres par nature, surtout ceux qui aident leur équipe autrement. Regarde donc si ça revient d'une partie à l'autre, plutôt qu'une seule fois.

### Support : quand ton ADC tombe « sans toi » ?

Quand ton icône est vue à au moins 2 000 unités de lui, et que rien ne l'explique. Ne comptent pas :

- tu attends de réapparaître, ou tu es en base
- tu en reviens depuis moins de 45 s
- tu aides à une élimination ou à un objectif dans les 30 s autour
- ta position n'est pas lue sur la minimap

Ce n'est pas la preuve d'une faute : l'ADC a pu rester trop loin devant. C'est un passage à revoir.

### D'où viennent ces conseils ?

Des mêmes idées que plusieurs guides connus (Mobalytics, Dignitas, Dodge.gg, WeCoach, games.gg) : pousser sa vague avant de partir ou de rentrer, signaler un départ plutôt que suivre à l'aveugle, pousser à l'opposé de l'objectif au top, taper la personne la plus proche en ADC, garder une balise de contrôle sur la carte en support. Les seuils et l'ordre des étapes sont les nôtres.

<a id="niveau"></a>

## D'où vient mon niveau ?

### Comment le niveau d'un conseil est-il choisi ?

D'abord d'après tes parties, étape par étape, s'il y en a au moins 5 où elle se mesure sur les 10 dernières :

- à travailler dans plus de 50 % d'entre elles : le conseil le plus simple ;
- dans un tiers au moins : le conseil du milieu ;
- moins souvent : le conseil le plus poussé.

Sinon, d'après le rang que tu as choisi sur le site, si tu en as choisi un. Sinon, le plus simple.

### Mon rang change-t-il ce qu'on me reproche ?

Non. Il ne change que la façon de dire le conseil, jamais les seuils ni l'axe. Il n'est pas deviné non plus : le replay ne le donne pas.

### Pourquoi il n'y a pas de moyenne de mon rang ?

Parce que nous n'en avons aucune de sûre. Les chiffres trouvés changent selon la source, le champion et la façon de compter. Tu es donc comparé à la personne qui tient ton rôle en face, et à toi-même.

### Pourquoi le site ne connaît pas mon pseudo ?

Il n'en a pas besoin : l'appli lui envoie les champions et les mesures, jamais les pseudos. C'est aussi pour ça que ton rang se choisit à la main.

<a id="conseils"></a>

## D'où viennent les conseils ?

### Sur quoi s'appuient-ils ?

Sur ce que disent des coachs et des guides connus. Ce sont leurs avis : rien ici n'est mesuré sur toi, et les seuils de cette page sont les nôtres.

| Source | Ce qu'elle dit | Ce que nous en faisons |
| --- | --- | --- |
| Wiki officiel de League of Legends | Les heures d'apparition et de retour des camps et des objectifs | Savoir quand un camp t'attend, et l'heure du prochain dragon |
| Fogbreak | Un ordre d'étapes selon le rang : le tour de jungle, puis les objectifs, puis l'autre jungler | L'ordre de nos sept étapes |
| PerryJG et Fogbreak | Un objectif se prépare environ une minute avant | Regarder où tu es avant la prise |
| Rift Kingdom | Suivre l'autre jungler, savoir où il va | L'étape « Suivre l'autre jungler » |
| eXyu | Régler d'abord son tour, puis arrêter de trop ganker | Le premier tour et les camps avant les ganks |
| MrBridge | Le farm et la vision d'abord, puis moins mourir et jouer les dragons | Les camps et les morts avant les objectifs |

### Pourquoi aucun chiffre de ces sources ?

Parce que nous ne pouvons pas vérifier comment ils ont été comptés. Leurs idées servent à écrire les conseils, pas à te noter.

<a id="or"></a>

## Or et objets

### D'où vient l'écart d'or ?

L'écart entre les deux équipes est exactement la somme des écarts des quatre postes. C'est ce qui permet de dire « 52 % de l'écart vient du bot ».

Le détail minute par minute demande la chronologie du client. Sans elle, seul l'écart de fin est connu.

### Quand l'or non dépensé est-il signalé ?

Quand tu gardes au moins 1 300 po sur deux relevés de suite (un par minute), ou au moins 1 000 po au moment d'une mort.

### Qu'est-ce qu'un passage à la boutique ?

Tous les achats faits à moins de 25 s d'intervalle.

<a id="bref"></a>

## Le résumé à lire entre deux parties

### Que contient-il, et d'où ça vient ?

- Ce qui a fait la partie, un point réussi, un point raté, et un objectif pour la suivante. 120 mots au plus : à peu près 40 secondes de lecture.
- Le premier jet n'utilise que les chiffres de fin contenus dans le fichier du replay. La version complète le remplace quand l'analyse est finie.
- Seules tes parties terminées comptent. L'appli ne lit ni la draft ni la partie en cours.

### Quand un point est-il réussi ou raté ?

Quand l'écart avec la personne qui tient ton rôle en face est assez grand. Ces écarts sont plus larges que ceux du bilan : le résumé ne parle que de ce qui se voit.

| Domaine | Ce qui est comparé | Écart qu'il faut |
| --- | --- | --- |
| Farm | Monstres de jungle ; sbires et monstres par minute dans les autres rôles | 15 % |
| Ganks et présence | Participation aux éliminations. À partir de 60 %, jamais ratée ; sous 35 %, jamais réussie | 15 points |
| Objectifs | Dégâts aux objectifs | 30 % |
| Rester en vie | Nombre de morts, si le jeu le donne. Jusqu'à 3, jamais raté ; à partir de 6, jamais réussi | 2 morts |
| Vision | Score de vision par minute | 25 % |
| Or et objets | Or à 14:00, sinon or par minute. À égalité, garder trop d'or en poche 3 fois compte comme raté | 500 po, sinon 12 % |
| Macro | Où tu es aux moments clés (voir plus bas) | – |

Le farm et l'or ne sont pas jugés pour un support.

### Que veut dire « macro » ici ?

Être au bon endroit aux moments clés : combats, objectifs et tourelles, gagnés ou perdus. L'appli ne mesure rien d'autre sous ce mot.

- Réussie : tu es sur place dans au moins deux moments sur trois.
- Ratée : tu es trop loin pour intervenir (plus de 18 s de trajet) dans au moins un moment sur deux.
- Il faut au moins 4 moments où ta position est connue. Ceux où tu attends de réapparaître ne comptent pas : ils relèvent de la mort d'avant.
- Hors jungle, seuls les moments perdus après 14:00 comptent, et la macro n'est jamais dite réussie : ces moments-là ne suffisent pas pour le dire.

Être loin n'est pas toujours une erreur : tu prenais peut-être autre chose. Le débrief montre où tu étais.

### Que veut dire « d'habitude » ?

Tes 10 dernières parties dans le même rôle, sans celle-ci. Il en faut au moins 5 où le domaine se mesure ; en dessous, l'appli le dit et ne compare pas.

Un domaine est ton point fort s'il est réussi dans au moins 65 % de ces parties et dans au moins 4 d'entre elles. Il est ton point faible s'il est raté aussi souvent. Sinon, le résumé donne seulement le compte.

La page « Style de jeu » regarde toutes tes parties avec une marge plus fine : elle peut donc être plus nuancée.

### Comment choisit-il le point réussi et le point raté ?

- Celui où l'écart est le plus grand par rapport au seuil (3 fois le seuil au plus).
- À écart voisin, ce qui sort de tes habitudes passe devant : un point faible réussi, un point fort raté. Un point faible qui revient aussi, et le domaine de ton objectif s'il est raté.
- « Macro » et « ganks et présence » mesurent presque la même chose : jamais l'un en réussi et l'autre en raté.
- À égalité : macro, rester en vie, farm, objectifs, ganks et présence, or et objets, vision.
- Si aucun chiffre ne ressort, le résumé donne un moment précis de la partie, avec son heure.

### Comment raconte-t-il la partie ?

- Une équipe mène à partir de 1 000 po d'avance qu'elle ne reperd plus. Passé 75 % de la partie, ça s'est joué sur la fin.
- « Partie serrée » : aucune équipe n'a jamais eu 1 000 po d'avance.
- Une partie est retournée si l'équipe qui gagne a eu au moins 2 500 po de retard.
- Sans l'or minute par minute, l'appli compte les moments clés gagnés et perdus, dans l'ordre : il en faut 3 de plus d'un côté. Si l'or de la fin dit le contraire, c'est lui qui compte.
- « Tu as fait ta part » : au moins 2 points réussis de plus que de ratés, dans une défaite. L'inverse dans une victoire : elle vient surtout de ton équipe.

Ce sont des constats. Le résumé ne dit pas qu'une chose a causé l'autre, et il ne désigne jamais un coéquipier dans une défaite.

### Pourquoi ce que je travaille ne change-t-il pas à chaque partie ?

Parce qu'on ne travaille bien qu'une chose à la fois. En jungle, c'est une des sept étapes : elle reste jusqu'à ce que tu l'aies tenue 3 fois de suite. Au bout de 6 parties sans y arriver, l'étape reste et le conseil change. Si elle ne se mesure plus dans 3 parties de suite, on passe à une autre.

Dans un autre rôle, c'est un objectif plus simple : le point que tu rates le plus souvent dans tes 10 dernières parties. Il change quand tu l'as tenu 3 fois de suite, ou après 6 parties sans y arriver.

Tout est recalculé à partir de tes parties, dans l'ordre. Si tu en supprimes ou en ajoutes une ancienne, ça peut donc changer.

### Et une partie très courte ?

Sous 10 minutes, elle ne donne ni point réussi, ni point raté, et l'objectif ne bouge pas. Sous 20 minutes, elle est dite rapide.

### Et si l'enregistrement s'est arrêté avant la fin ?

Le résumé le dit. Les chiffres de fin restent ceux de toute la partie, et l'écart d'or aussi si la lecture du client est activée. Le reste (moments clés, macro) ne porte que sur ce qui est enregistré.

Ce qui demande de tout voir, comme les morts isolées ou l'or gardé en poche, n'est alors pas mesuré. Sous 10 minutes enregistrées, la partie ne compte pas dans tes habitudes.

<a id="enchaine"></a>

## Le mode « J'enchaîne »

### À quoi sert-il ?

À lire ton résumé pendant la file et la draft de la partie suivante. Il est éteint tant que tu ne l'allumes pas sur l'accueil. Trois gestes :

- télécharge le replay depuis l'écran de fin de partie : le premier jet s'affiche tout de suite ;
- lance ce replay dans le client : l'enregistrement démarre tout seul ;
- laisse la minimap visible jusqu'à la fin : le résumé complet remplace le premier jet.

### Qu'est-ce qui ne démarre jamais tout seul ?

- une vraie partie ;
- un replay qui était déjà là quand tu as allumé le mode, ou déjà enregistré ;
- un replay dont l'appli ne sait pas à quel fichier il correspond. Elle écrit alors pourquoi.

L'appli ne pilote jamais le client : c'est toi qui télécharges, lances et relances.

### Et si ma partie commence avant la fin de l'enregistrement ?

L'appli s'arrête d'enregistrer et garde ce qu'elle a, s'il y a au moins 2 minutes de jeu. Le résumé dit jusqu'où il va. C'est pareil si tu fermes le replay en route, même pour une capture lancée à la main.

Pendant la partie, l'appli se tait : ni notification, ni son, ni page qui s'ouvre, ni envoi vers ton site. Elle ne lit ni la draft ni la partie, et passe en priorité basse. Tout reprend à ton retour.

<a id="style"></a>

## Ton style de jeu

### Quelles parties comptent ?

- Celles où tu as dit quel joueur tu es, et qui durent au moins 10 minutes.
- Une partie capturée deux fois ne compte qu'une fois, avec sa dernière capture.
- Une partie analysée avec une ancienne version ne compte pas tant que tu n'as pas relancé son analyse.
- Par défaut, seules comptent les parties du rôle que tu joues le plus. Avec « Tous les rôles », les constats propres à la jungle (clear, passages en lane, camps) ne regardent toujours que celles-là.

Attention : si tu te désignes comme quelqu'un d'autre dans un débrief, cette partie compte comme la tienne.

Sous 5 parties, l'appli montre tes chiffres mais ne parle pas de style : c'est trop peu.

### Quand est-ce que je suis « devant » ou « derrière » ?

Chaque chiffre est comparé à celui de la personne qui tient ton rôle en face, dans la même partie, avec la même marge que le bilan : moins de 5 % d'écart, c'est à égalité. Pour l'or à 14:00, l'égalité va jusqu'à 200 po.

Tu es « le plus souvent devant » si ça arrive dans au moins 65 % des parties où l'appli peut le voir, et dans au moins 4 parties. Sinon, l'appli dit que c'est partagé.

L'écart affiché est la médiane : la moitié des parties sont au-dessus, l'autre moitié en dessous. Une seule partie hors norme ne la déplace presque pas.

### Quand est-ce qu'une habitude est annoncée ?

- Une chose qui arrive ou pas dans une partie : si elle revient dans au moins 65 % des parties où l'appli peut le voir, et dans au moins 4 parties.
- Une part de tes morts, de tes passages en lane ou des moments perdus : si elle atteint 50 %, sur au moins 8 au total et dans au moins 4 parties.
- Une lane où tu ne passes presque jamais : 10 % de tes passages au plus, sur au moins 20.
- Un côté de la carte avant 14:00 : s'il prend plus de 55 % de ton temps.

Ce qui n'atteint pas ces seuils est rangé dans « Ce qui change d'une partie à l'autre ».

### D'où vient « À travailler en premier » ?

C'est l'étape que tu travailles, la même que sur le résumé de tes parties. Elle est choisie à un seul endroit, avec les sept étapes expliquées plus haut.

Elle tient compte de toutes tes parties en jungle, même quand la page n'en montre qu'un champion.

### Et la comparaison entre victoires et défaites ?

Il faut au moins 5 victoires et 5 défaites. Chaque défaite est comparée à chaque victoire : une différence n'est écrite que si le chiffre penche du même côté dans au moins 75 % de ces comparaisons, et plus que ce que le hasard donne d'habitude avec aussi peu de parties (test de Mann-Whitney, seuil 2).

Ça dit ce qui va avec tes défaites, pas ce qui les provoque : on meurt aussi plus souvent parce qu'on est en train de perdre.

### Et la tendance ?

Tes dernières parties (un tiers du total, entre 5 et 10) sont comparées à toutes les précédentes, avec la même règle. Il faut au moins 10 parties.

<a id="donnees"></a>

## Tes images et ton site

### Combien de temps les images filmées sont-elles gardées ?

7 jours si tu ne changes rien (de 1 à 60, au choix sur l'accueil de l'appli), et jamais pour plus de 2 débriefs à la fois. Elles ne quittent pas ton Mac.

Le débrief, lui, reste jusqu'à ce que tu le supprimes. Sans les images, l'analyse se relance encore depuis les trajets. Pour refaire la reconnaissance des champions, il faut relancer le replay et le capturer à nouveau.

### Que reçoit mon site, si j'en ai un ?

- Il reçoit : ce que la capture a mesuré (trajets, événements, or, objets, chiffres de fin), le fond de carte, les portraits des champions et le numéro de la partie. C'est lui qui en fait le débrief.
- Il ne reçoit jamais : les images filmées, la capture de ton écran, les pseudos (ni le tien, ni les autres).

Le numéro sert à reconnaître une partie déjà envoyée. Il suffit aussi à retrouver cette partie chez Riot, avec les pseudos des dix joueurs : ne donne pas une copie de ton site à n'importe qui.

Rien ne part tant que tu n'as pas relié l'appli à ton site.

### Et si je supprime une partie ?

Chaque copie se supprime là où elle est : sur le Mac, le site garde la sienne, et l'inverse. Une partie supprimée du site repart si tu cliques sur « Tout envoyer ».

<a id="limites"></a>

## Ce que l'appli ne sait pas

### Peut-elle voir les combos ratés ?

Non. Ni la minimap ni les données qu'elle lit ne disent si un sort a touché. Le temps de contrôle infligé donne une idée, mais il dépend du champion.

### Quoi d'autre lui échappe ?

- La vision que tu avais en jouant : le replay montre toute la carte, pas ce que tu voyais.
- Ce que l'équipe s'était dit, et pourquoi quelqu'un a pris un risque.
- La vie, le mana et les sorts disponibles au moment d'un combat.

C'est pour ça que chaque conclusion donne des heures : le dernier mot revient à ce que tu vois dans le replay.
