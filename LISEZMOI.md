# Jungle Diff

Tu rejoues un replay dans League of Legends, l'appli prend la main dessus (retour à 0:00, lecture en ×8), enregistre la minimap, suit les 10 champions et te sort un débrief de ton point de vue :

- **la conclusion** : où ça s'est le plus joué, à quel poste, avec les preuves et ce qui les nuance ;
- **le bilan de fin** : tes chiffres de jungler face à celui d'en face, puis le tableau complet des dix joueurs ;
- **les duels** : chacun face à celui qui tient le même rôle en face (or, morts, participation, contrôles, protection, vision) ;
- **le fil de la partie** : quand et où ça a basculé, ce qui a coûté, ce qui a rapporté ;
- **les moments clés** : pour chaque combat ou objectif qui a compté, où tu étais, où était le jungler adverse, et si tu pouvais y faire quelque chose ;
- **l'or, le farm et les objets** : ton duel face au jungler adverse, tes passages à la boutique, l'or gardé sans le dépenser ;
- **ta jungle** : premier clear, camps, passages en lane, morts, contre-jungle, où chacun a passé son temps ;
- **ton style de jeu** : ce qui revient d'une partie à l'autre, et ce qu'il vaut mieux travailler en premier ;
- **les règles** : une FAQ de tout ce que l'appli regarde et des seuils qu'elle applique.

L'analyse se fait sur ton Mac si tu as pris le projet entier, comme expliqué ici. Avec le plugin seul (le dossier `plugin/`), l'appli filme et envoie, et c'est ton site qui fait le débrief. L'appli se connecte à deux endroits seulement :

- le site de données de Riot (Data Dragon), pour télécharger les portraits des champions et la liste des objets ;
- ton propre site Jungle Diff, si tu en installes un et que tu le relies à l'appli. Sans ça, aucun débrief ne part (voir « Ton site »).

## Deux façons de l'utiliser

Tu veux juste filmer et envoyer, sans Terminal ? La petite appli s'installe aussi comme une appli normale :
[plugin/INSTALLER.md](plugin/INSTALLER.md).

- **La petite appli** (`bash ~/jungle-diff/lancer.sh`) filme et envoie, sans rien montrer de la partie : tout se lit sur ton site. Elle te guide
  écran par écran, et elle est décrite dans [plugin/README.md](plugin/README.md#la-petite-appli).
- **L'interface complète** (`bash ~/jungle-diff/lancer.sh --complet`) montre aussi les débriefs sur ton Mac, sans site. La suite de cette page parle
  d'elle.

Les deux se partagent les mêmes parties et les mêmes réglages, mais une seule s'ouvre à la fois.

## Lancer l'appli

1. Ouvre l'application **Terminal** et récupère le programme, par exemple dans ton dossier personnel :

   ```
   cd ~ && git clone https://github.com/davidmottet/jungle-diff.git
   ```

2. Lance-le, en adaptant le chemin à l'endroit où tu as rangé le dossier :

   ```
   bash ~/jungle-diff/lancer.sh --complet
   ```

3. Le premier lancement installe ce qu'il faut dans le dossier `jungle-diff/.venv` (une à deux minutes, avec Internet). Ensuite ton navigateur s'ouvre sur l'appli, à l'adresse `http://127.0.0.1:8765`.
4. Laisse la fenêtre du Terminal ouverte tant que tu utilises l'appli. `Ctrl+C` pour quitter.

Il faut Python 3.9 ou plus récent. Si macOS propose d'installer les « outils de ligne de commande », accepte, attends la fin, puis relance la commande.

Tu peux aussi double-cliquer sur `Lancer.command`, qui ouvre la petite appli. Au premier essai, macOS refuse en général d'ouvrir un fichier téléchargé : clic droit → Ouvrir, ou Réglages Système → Confidentialité et sécurité → « Ouvrir quand même ».

## Mettre à jour depuis une version précédente

1. Quitte l'appli (`Ctrl+C` dans le Terminal).
2. Récupère la dernière version : `cd ~/jungle-diff && git pull`.
3. Relance la même commande qu'avant.

Si tu utilisais un dossier `jungle-debrief` reçu en zip (l'appli s'appelait « Jungle Debrief » jusqu'à la 0.4.0) : installe-la comme ci-dessus, vérifie que tes débriefs sont bien là, puis supprime l'ancien dossier.

Tes captures et tes débriefs ne sont pas dans ce dossier (voir « Où sont les données ») : ils sont conservés.

La 0.5 ajoute la page « Style de jeu », l'effacement des images après quelques jours et l'envoi vers ton propre site. Au premier lancement, les images filmées de plus de 7 jours sont effacées. Tes débriefs, eux, restent tous.

Avec la 0.7, ton site fait l'analyse lui-même. Si tu en as un, mets-le à jour avant l'appli (voir « Ton site »).

Un débrief fait avec une version précédente s'ouvre toujours. Clique sur **« Relancer l'analyse »** pour qu'il gagne le bilan de fin, la conclusion, la comparaison des joueurs et (s'il date de la 0.1) les moments clés : pas besoin de rejouer le replay. Les chiffres de fin de partie sont relus dans le fichier du replay, s'il est toujours dans ton dossier Replays. Si la relance échoue, le débrief d'avant reste en place.

## Faire un débrief

1. Dans l'appli, section **Préparation** : clique sur « Activer » à la ligne « API de replay » (une seule fois). L'appli ajoute la ligne `EnableReplayApi=1` au fichier `game.cfg` du jeu et garde une copie de l'original à côté (`game.cfg.avant-jungledebrief`).
2. Dans le client League of Legends, lance le replay d'une partie téléchargée.
3. Reviens dans l'appli et clique sur « Démarrer la capture ».
4. Affiche le jeu et laisse tourner. L'appli filme l'écran : la minimap du jeu doit rester visible, sans rien par-dessus. Si elle est cachée, le replay se met en pause et reprend quand elle revient. Au tout début, la minimap clignote une fois : l'appli demande au jeu de la masquer puis de la réafficher, pour vérifier que ce qu'elle filme est bien le replay.
5. Une voix annonce « Capture terminée » (environ 4 minutes pour une partie de 30 minutes). Reviens dans l'appli : l'analyse prend encore une à trois minutes, puis le débrief s'ouvre.
6. La première fois, le débrief te demande qui tu étais parmi les dix joueurs : le replay contient les pseudos, mais ne dit pas lequel est le tien. Tout est alors raconté de ton point de vue, et l'appli retient ton pseudo pour les parties suivantes. Tu peux aussi l'écrire à l'avance dans « Préparation », et changer de joueur à tout moment avec le bouton « Changer » en haut du débrief. Si tu ne jouais pas jungle, la partie « Ta jungle » suit le jungler de ton équipe.

Si tu fermes le replay avant la fin, l'appli garde ce qui est enregistré, à partir de 2 minutes de jeu, et en fait un débrief partiel qui dit jusqu'où il va.

### Enchaîner les parties

Sur l'accueil, l'interrupteur **« J'enchaîne »** sert à lire ton résumé pendant la file et la draft de la partie suivante. Il est éteint par défaut. Une fois allumé :

1. **Télécharge** le replay depuis l'écran de fin de partie. Un premier jet s'affiche aussitôt, avec les chiffres de fin.
2. **Lance-le** dans le client. L'enregistrement démarre tout seul, en accéléré.
3. **Laisse la minimap visible** jusqu'à « Capture terminée ». Le résumé complet remplace le premier jet.

L'accueil donne le temps habituel et le recalcule d'après ton Mac. L'appli ne pilote pas le client : c'est toi qui télécharges et qui lances. Un replay qui était déjà là, ou une vraie partie, ne déclenche rien.

Si ta partie commence avant la fin, l'appli arrête d'enregistrer, garde ce qu'elle a (il faut au moins 2 minutes de jeu) et se tait jusqu'à ton retour : ni son, ni notification, ni page qui s'ouvre, ni envoi. Le résumé dit alors jusqu'où il va.

### Avec deux écrans

L'appli n'a pas besoin que le jeu soit au premier plan, seulement que sa minimap reste visible. **Mais c'est le jeu qui décide :** sur le Mac où la 0.2.1 a été essayée, on ne peut pas passer à une autre fenêtre sans que le jeu cesse d'être visible, et il faut donc laisser l'écran au replay pendant la capture. Si c'est ton cas, essaie le mode « Fenêtré » ou « Sans bordure » ; sinon, la vitesse ×16 réduit l'attente (environ 2 minutes pour une partie de 30 minutes) ; l'appli ralentit d'elle-même si le Mac ne suit pas. La suite de cette section vaut quand le jeu reste visible.

L'appli ne se sert ni du clavier ni de la souris ; elle pilote le replay par son API et filme l'endroit de l'écran où se trouve la minimap. Elle cherche la minimap sur tous les écrans, que le jeu soit sur l'écran principal ou sur l'autre.

Ce qu'il faut respecter :

- **La minimap doit rester visible.** Pas de fenêtre posée dessus, et le jeu ne doit pas être réduit. Si le jeu disparaît dès que tu cliques sur l'autre écran, règle-le en « Sans bordure » ou « Fenêtré » plutôt qu'en « Plein écran » (options du jeu, onglet Vidéo, « Mode fenêtre »).
- **Ne déplace pas le jeu pendant la capture** (ni la fenêtre, ni d'un écran à l'autre), et ne branche ou débranche pas d'écran : l'appli filme l'endroit où elle a trouvé la minimap au départ. Si ça arrive, elle se met en pause ; remets le jeu au même endroit, ou annule et recommence.
- **La page de l'appli et le Terminal** peuvent rester derrière d'autres fenêtres. Il faut seulement que le Terminal reste ouvert.
- **En mode manuel**, il faut cliquer dans le jeu pour appuyer sur Espace ; ensuite tu peux passer à autre chose.

Si une autre image du jeu est visible sur l'autre écran (un stream, une vidéo, une capture d'écran), l'appli s'en aperçoit : la minimap du replay est celle qui disparaît quand elle demande au jeu de masquer la sienne. En mode manuel elle ne peut pas faire ce test : évite d'avoir une autre image du jeu à l'écran au moment de démarrer. Les cartes de l'appli elle-même (un débrief ouvert sur l'autre écran) ne sont pas confondues avec la minimap du jeu.

Deux garde-fous signalent une capture douteuse en haut du débrief : l'appli n'a pas pu vérifier que l'image filmée était celle du replay, ou bien l'image est restée figée alors que le replay avançait (une fenêtre qui n'est plus redessinée en arrière-plan, par exemple). Dans le second cas, refais la capture en gardant le jeu au premier plan.

### Autorisations que macOS va demander

| Demande | Pourquoi |
|---|---|
| Enregistrement de l'écran, pour « Terminal » | Lire la minimap. Après l'avoir accordée, quitte complètement le Terminal (Cmd+Q) et relance l'appli. |
| Accès au dossier Documents | Tes replays sont dans `Documents/League of Legends/Replays`. |
| Gestion des apps, pour « Terminal » (peut-être) | Modifier `game.cfg`, qui est rangé dans l'application League of Legends. Si macOS refuse, ajoute toi-même la ligne `EnableReplayApi=1` sous `[General]` dans ce fichier. |

### Si l'API de replay ne répond pas

Le bouton « Mode manuel » (sous « Démarrer la capture ») fait la même chose sans piloter le jeu : tu mets le replay en pause à 0:00 en vitesse ×8, tu démarres la capture, tu appuies sur Espace dans le jeu, et tu cliques sur « Terminer » à la fin. L'heure de chaque image est alors recalculée à partir de la fin du replay ; c'est un peu moins précis.

## Ce que montre le débrief

### Le Résumé

Une partie s'ouvre sur son **Résumé**, à lire en dix secondes : ce qui a fait la partie, un seul point à travailler, un conseil pour la prochaine, et la carte de ces moments. Une heure cliquée montre d'où tu venais, d'où venait l'autre jungler et les camps faits en route. En dessous : ce que tu fais bien, ce qui coince et où tu en es. « Revivre la partie » ouvre la **Story** : quelques écrans dans l'ordre du temps, avec la minimap filmée et les trajets. Au téléphone, touche à droite pour avancer, à gauche pour revenir, et glisse vers le bas pour fermer ; à l'ordinateur, les flèches et Échap. Rien n'avance tout seul. « Voir tout le détail » ouvre la vue **Avancé** : tous les onglets, avec à côté les scènes de la partie, l'une après l'autre, et la carte libre. Chaque point est comparé à tes 10 dernières parties dans le même rôle. Il en faut au moins 5 ; en dessous, le résumé le dit et ne compare pas. L'objectif reste le même tant que tu ne l'as pas tenu 3 fois de suite, sauf s'il ne marche pas au bout de 6 essais ou ne se mesure plus.

Le résumé ne lit ni la draft ni la partie en cours, seulement tes parties finies. Les seuils sont dans « Règles et FAQ ».

### La conclusion

Une phrase dit où ça s'est le plus joué (« C'est au bot que ça a le plus foiré, surtout au poste de support »), avec son degré de certitude :

- **net** : un poste ressort clairement devant les autres ;
- **partagé** : un poste ressort, mais un autre pèse aussi, ou une partie des chiffres manque ;
- **rien ne ressort** : l'appli le dit et ne désigne personne.

En dessous : les preuves, avec les heures à revoir ; ce qui nuance ; « et toi là-dedans » (tes passages de ce côté de la carte, où tu étais quand ça mourait, ton propre duel) ; et, quand quelque chose s'est répété, une piste pour la prochaine fois. Si ton équipe menait nettement avant de perdre, la conclusion commence par le moment où l'avance s'en va. En cas de victoire, elle dit ce qui l'a fait gagner.

Comment c'est calculé : chaque joueur est comparé à celui qui tient le même rôle en face, avec les mêmes règles pour les dix, toi compris. L'or compte le plus (l'écart entre les équipes est la somme des écarts par poste), puis les morts, la participation aux éliminations et les chiffres propres au rôle. Pour le support : contrôles infligés, soins et boucliers donnés, vision, temps passé près de l'ADC en lane, morts de l'ADC pendant que le support est vivant mais loin.

Ce que ça ne peut pas dire : **un combo raté ne se voit nulle part** dans ce que l'appli lit. Le temps de contrôle infligé en donne une idée, mais il dépend beaucoup du champion : un champion fait pour bloquer les adversaires en aura toujours plus qu'un autre. Ces chiffres sont signalés. Pour les combos, il faut regarder les moments cités dans le replay.

### Le bilan de fin

Les chiffres du tableau de fin de partie, rangés pour un jungler. Six repères d'abord, face au jungler adverse : monstres de jungle tués, or par minute, participation aux éliminations, dégâts aux objectifs, vision par minute, temps passé mort. Chacun dit pourquoi il compte. C'est une sélection de l'appli, pas un classement officiel, et la comparaison se fait dans la même partie : l'appli n'a aucune moyenne par rang.

En dessous : tous tes chiffres, puis le tableau des dix joueurs en cinq vues (ensemble, dégâts, or et farm, objectifs et vision, morts), avec les totaux d'équipe. Un clic sur un joueur montre ses objets et ses morts.

### Les règles

Le lien « Règles et FAQ », en haut de chaque page, explique ce que l'appli regarde et comment elle conclut. Les nombres affichés sont lus directement dans le calcul. Les liens « Comment c'est calculé ? » du débrief mènent à la bonne rubrique.

### Les duels par rôle

Pour chaque rôle, les deux joueurs côte à côte. Pour chaque joueur, la liste de ses morts, avec trois étiquettes possibles :

- **sous une tourelle adverse** : à portée d'une tourelle ennemie encore debout ;
- **sans allié à proximité** : aucun coéquipier vivant repéré à moins de 2 500 unités, soit environ trois portées de tourelle ;
- **en premier** : première mort d'un combat qui en compte au moins deux.

### Le duo bot

Un bouton « Duo bot », à côté des cinq rôles, prend le support et l'ADC ensemble. La conclusion y mène quand le bot a le plus pesé.

- **Un verdict**, quand une même situation revient : support seul devant, ADC seul devant, duo pris ensemble, infériorité (gank), ou assemblage des champions. Il vient avec ses preuves, leurs heures, et le compte de l'autre duo. Si le bot est gagné, la même règle s'applique au duo d'en face.
- **« Rien ne permet de trancher »**, dans tous les autres cas, avec la raison. C'est la réponse la plus fréquente.
- **La jungle** : tes passages près du duo d'en face, et combien de fois tu étais là, ou à portée, sur les combats perdus.
- **Les combats au bot**, de 1:30 à 10:00 : qui était là, les niveaux, la distance entre l'ADC et le support, qui s'avance, qui tombe et dans quel ordre, ce qui est pris ensuite.
- **La draft**, comme un contexte : d'abord les chiffres de la partie, puis quelques phrases tirées d'un petit fichier de profils écrits à la main. Elles commencent par « Selon nos profils ». Elles comparent les deux équipes : qui tient devant, qui lance un combat, qui fait tomber les champions solides, et si l'ADC dépend de sorts à viser. Un champion absent du fichier ne produit rien. L'appli ne voit pas les sorts ratés : elle ne sépare pas un mauvais choix de champion d'une mauvaise visée.

N'est jamais dit « seul devant » : quelqu'un qui tient pendant que l'autre recule, qui avance avec son jungler, ou qui tombe près d'un jungler adverse dont l'icône était cachée. Un ADC qui tombe sans son support ne désigne que le duo, jamais le support seul.

Une position déduite (icône cachée) ne sert jamais à dire que quelqu'un était seul, loin ou devant. Sans la chronologie du client, il manque l'or et les niveaux minute par minute, et parfois les heures exactes des morts : l'appli dit ce qui manque et demande plus de répétitions avant de conclure.

### Le fil de la partie

Un résumé en quelques lignes : victoire ou défaite, combien de moments clés ton équipe gagne et perd, le passage où l'écart se creuse, ce que tu faisais dans les moments perdus (tu tombes en premier, tu attendais de réapparaître, tu étais trop loin, à portée sans y être, sur place) et dans les moments gagnés. À côté, une petite carte montre où ces moments se sont joués (▲ gagné, ▼ perdu, ◆ partagé ; plus le signe est gros, plus le moment a pesé). En dessous : les trois moments les plus coûteux, les trois plus rentables, et un tableau phase par phase.

Chaque heure affichée est un lien : un clic ouvre la fiche du moment et place la carte à cet instant.

### Moments clés

Une fiche par combat, objectif ou tourelle qui a compté, dans l'ordre de la partie :

- ce qui s'est passé, à la seconde quand le jeu le dit ;
- **Toi** : où tu étais, d'où tu venais, à combien de secondes de trajet ;
- **Jungler adverse** : la même chose pour celui d'en face ;
- **Contexte** : le nombre de joueurs de chaque camp sur place juste avant, l'écart d'or et de niveau quand ils sont connus ;
- **« Est-ce que tu pouvais y faire quelque chose ? »** (ou « Qu'est-ce qui a marché ? » pour un moment gagné), avec une étiquette : *tu avais la main*, *en partie entre tes mains*, *ça se jouait avant*, *peu de prise*, *impossible à dire* ;
- quand il y en a, des pistes : où était le jungler adverse 10 secondes avant ta mort, ce que la mort a coûté ensuite.

Le bouton « Voir sur la carte » place la carte 8 secondes avant le moment, avec ton trajet et celui du jungler adverse sur les deux dernières minutes. Le filtre « Où tu avais la main » ne garde que les moments sur lesquels tu pouvais peser.

Le replay montre toute la carte, y compris ce que tu ne voyais pas en partie. Quand une remarque s'appuie sur une information que tu n'avais pas forcément (la position d'un adversaire dans le brouillard), la fiche le dit.

### Or, farm et objets

- des constats chiffrés : ton or, tes sbires et ton niveau face au jungler adverse aux moments repères (5, 10, 14, 20 minutes, puis toutes les 5 à 10 minutes), l'heure de ton premier objet terminé et de tes bottes face aux siens, l'or gardé sans le dépenser, ta part de l'or de l'équipe, ta participation aux éliminations, ton temps passé mort ;
- deux courbes : l'avance de ton équipe (or, objets ou éliminations) et ton duel face au jungler adverse (or, sbires, expérience). Les moments clés sont reportés dessus ; un clic place la carte à cet instant ;
- tes passages à la boutique et ceux du jungler adverse.

### Ta jungle

Le contenu de la version 0.1 : premier clear, camps faits, passages en lane au contact, morts, contre-jungle, répartition du temps sur la carte, frise des deux junglers. Le sélecteur « Période » (début, phase de lane, toute la partie) ne s'applique qu'à cette partie.

## Ton style de jeu

Le lien « Style de jeu », en haut de chaque page, résume toutes tes parties analysées :

- **ton style en une phrase**, avec tes chiffres habituels ;
- **à travailler en premier** : un seul point, celui qui revient dans la plus grande part de tes parties, avec trois parties à revoir ;
- **face à l'autre jungler** : dans combien de parties tu es devant ou derrière, chiffre par chiffre ;
- **tes habitudes** : début de partie, passages en lane, morts, or gardé, et où tu es quand ton équipe perd un moment ;
- **quand tu perds, quand tu gagnes**, puis **en ce moment** : ce qui change vraiment d'un groupe de parties à l'autre ;
- **par champion**.

Il faut 5 parties d'au moins 10 minutes pour qu'un style soit annoncé. En dessous, tu vois les chiffres, sans conclusion. La page compte tes parties en jungle ; un bouton montre tous les rôles, une liste filtre par champion. Les parties laissées de côté sont listées en bas, avec la raison : un vieux débrief peut avoir besoin d'un « Relancer l'analyse ».

Une habitude n'est écrite que si elle revient assez souvent, et rien n'est comparé à une moyenne de rang : l'appli n'en a pas. Les seuils sont dans « Règles et FAQ ».

## Les images, et combien de temps elles restent

Pendant la capture, l'appli garde des images de la minimap sur ton Mac (de l'ordre de 100 Mo par partie). Elles servent à reconnaître les champions, puis presque plus à rien.

- Elles sont effacées après **7 jours**. Tu peux choisir de 1 à 60 jours sur l'accueil, dans « Préparation ».
- Seuls les **2 derniers débriefs** en gardent, quel que soit ce réglage.
- L'onglet « Fiabilité » d'un débrief dit s'il les a encore, et permet de les effacer tout de suite.

Le débrief n'est jamais effacé avec elles. Sans images, l'analyse se relance toujours depuis les trajets. Seule la reconnaissance des champions ne peut plus être refaite : pour ça, il faut relancer le replay et le capturer à nouveau.

## Ton site

Tu peux héberger un site qui range tes débriefs et ton style de jeu, pour les relire ailleurs que sur ton Mac. Tout est dans le dossier `site/` ; l'installation est expliquée dans [site/README.md](site/README.md).

Pour relier ton Mac avec la petite appli, ouvre « Installer l'appli » sur ton site et suis les trois étapes. À la fin, l'appli et le site montrent le même code : clique sur « Autoriser », mais seulement si tu viens d'ouvrir l'appli toi-même. Avec l'interface complète :

1. Sur le site, page « Appareils », ouvre « Utilise un code à copier », tout en bas, et crée un code de connexion.
2. Dans l'appli, sur l'accueil, colle-le dans « Ton site ». L'appli te dit combien de parties tu as déjà.
3. Clique sur « Tout envoyer » pour les mettre sur le site. Les suivantes partent toutes seules ; une case permet de couper cet envoi.

Le site fait l'analyse lui-même. Une partie qui vient d'arriver porte « Analyse en cours », et son débrief s'affiche tout seul, d'ordinaire en quelques secondes. Le Résumé et la page « Style de jeu » y sont aussi.

- **« Qui étais-tu ? »** : si l'appli ne l'a pas deviné, le site te le demande. Clique sur ton champion, le débrief se fait aussitôt.
- **Tu n'étais pas ce joueur ?** Clique sur « Ce n'est pas toi ? », tout en bas du Résumé. Le débrief se refait de ton point de vue ; celui d'avant reste lisible en attendant.
- **Après une mise à jour du site**, il refait ses analyses tout seul. Ton Mac n'a rien à renvoyer.

**Ce qui part :** ce que la capture a mesuré (les trajets, les événements, les chiffres de la partie), le fond de carte, les portraits des champions et le numéro de la partie. Le débrief n'en fait pas partie : c'est ton site qui le refait. La liste exacte est dans [docs/RELEVE.md](docs/RELEVE.md). Ce numéro suffit à retrouver la partie chez Riot, avec les pseudos des dix joueurs : ne donne pas une copie de ton site à n'importe qui.

**Ce qui ne part jamais :** les images filmées, la capture de ton écran, les pseudos (le tien et les autres), les chemins de ton Mac.

- Les parties déjà envoyées par une version d'avant la 0.7 restent lisibles sur le site. « Tout envoyer » les renvoie une fois dans la nouvelle forme : le site peut alors refaire leur analyse et te laisser changer de joueur.
- Mets le site à jour avant l'appli. Un site à jour refuse les envois d'une appli d'avant la 0.7 : rien n'est perdu, les parties attendent sur ton Mac.
- Tant que tu n'as pas dit qui tu étais dans une partie, l'interface complète ne l'envoie pas. La petite appli l'envoie : ça se choisit sur le site.
- Une partie capturée deux fois ne compte qu'une fois : c'est le débrief le plus récent qui part.
- Les parties simulées ne partent que vers un site ouvert sur ce Mac.
- Si le site ne répond pas, l'appli réessaie plus tard, même après un redémarrage.
- Supprimer un débrief sur le Mac ne le supprime pas du site, et l'inverse.
- « Délier » (ou « Déconnecter ») retire aussi ce Mac du site, s'il répond. Sinon l'appli te le dit : retire-le sur la page « Appareils ».
- Le code vaut un mot de passe. S'il a pu être vu, révoque-le sur le site et crées-en un autre.

## D'où viennent les chiffres

L'appli empile quatre sources. Chaque section du débrief indique celles qu'elle a utilisées, et ce qui manque quand il en manque une.

| Source | Ce qu'elle apporte | Disponible |
|---|---|---|
| La minimap du replay | Les positions des 10 champions, les morts probables, les tourelles qui disparaissent | Toujours |
| Le fichier du replay | Les chiffres de fin de partie : or, sbires, dégâts, vision, objets finaux | Si le fichier est lisible |
| Les données du jeu pendant le replay | Objets, niveaux, sbires et scores toutes les 5 secondes ; éliminations, dragons, barons et tourelles à la seconde | Si le jeu les fournit pendant un replay : je ne le sais pas encore (voir plus bas). Rien à régler : l'appli les prend si elles sont là |
| La chronologie du client (option) | Or, expérience et sbires de chaque joueur minute par minute ; achats à la seconde ; éliminations avec leur emplacement exact ; objectifs et bâtiments | Si tu actives l'option |

Avec la minimap seule, tu as déjà les moments clés, mais à partir de morts **déduites** (une icône disparaît puis réapparaît à la fontaine) : l'heure et le lieu sont approximatifs, on ne sait pas qui a tué, et les dragons et barons ne sont pas connus. Les fiches portent alors la mention « heure et lieu approximatifs » et les phrases le disent (« d'après la minimap, tu meurs vers… »). L'or minute par minute et les achats demandent la chronologie du client.

## L'option « Chronologie du client »

Désactivée par défaut. Elle s'active à la ligne « Chronologie du client » de la section Préparation, et se coupe au même endroit.

**Ce qu'elle fait.** À la fin d'une capture (ou depuis un débrief déjà fait, bouton « Lire la chronologie de cette partie dans le client »), l'appli demande au client League of Legends ouvert sur ton Mac l'historique de cette partie : ce sont les chiffres de l'onglet « Graphiques » de ton historique. Pas besoin de refaire la capture.

**Ce qu'elle ne fait pas.** Elle ne modifie rien dans le client, ne lance aucune action, et la réponse du client reste sur ton Mac. Si tu as relié un site, il reçoit ces chiffres, sans pseudo ni identifiant de compte. Elle ne lit que ton nom en jeu, pour savoir lequel des dix joueurs tu es, et ton historique : la partie du replay, demandée par son numéro (si le numéro n'est pas connu, la liste de tes 20 dernières parties, pour la retrouver par sa durée). Le mot de passe temporaire que le client utilise pour son interface locale n'est écrit nulle part (ni fichier, ni journal, ni diagnostic), et les identifiants de compte contenus dans la réponse sont retirés avant l'enregistrement.

**Pourquoi c'est une option.** Cette lecture passe par l'interface locale du client (souvent appelée « LCU »), qui n'est pas une API publique documentée comme l'API de replay. Riot a publié des règles à son sujet. Je n'ai pas pu ouvrir ces pages au moment d'écrire cette version ; d'après les résumés que j'en ai lus, Riot demande aux développeurs qui **publient** une appli utilisant cette interface de se signaler et de s'en tenir à une liste de points d'accès approuvés, et interdit de s'en servir pour donner un avantage en jeu. Je n'ai pas pu vérifier si la lecture de l'historique fait partie de cette liste. L'appli ne fait que lire, après la partie, des chiffres que le client t'affiche déjà ; mais c'est à toi de décider, en connaissance de cause. Les pages à lire sont citées à la fin de ce fichier.

Si le client est fermé, l'appli le dit et le débrief se fait sans ces chiffres.

## Ce que l'appli lit, et ses limites

Les positions viennent de la minimap, à raison d'une position par seconde de jeu.

- **Camp fait** : ton champion s'arrête au moins 5 secondes sur l'emplacement d'un camp. La minimap ne montre pas les monstres tués : c'est une estimation. Un arrêt sur un camp qui vient d'être fait est noté « passage, camp déjà fait ».
- **Passage en lane au contact** : au moins 10 secondes sur une lane avec un adversaire à proximité (ou 7 secondes tout près de lui, ou une mort dans la foulée). Une simple traversée n'est pas comptée.
- **Mort** : exacte si le jeu ou le client la donne. Sinon elle est déduite : l'icône disparaît puis réapparaît à la fontaine. L'appli écrit alors « mort probable ».
- **Icône cachée** : dans un combat, les icônes se recouvrent. L'appli fait suivre à l'icône cachée celle qui la recouvre ; ces positions sont dessinées en pointillés et marquées « déduites ».
- **Moment clé** : des morts à moins de 22 secondes d'écart et proches sur la carte forment un combat ; ce que le camp vainqueur prend dans les 75 secondes (dragon, baron, tourelle) est compté comme sa suite. Un moment est « gagné » ou « perdu » d'après un barème interne (une élimination, un dragon, un baron, une tourelle n'ont pas le même poids). Ce barème sert à classer les moments entre eux ; ce n'est pas de l'or.
- **« Tu pouvais y faire quelque chose ? »** : la réponse part de ta position et d'un temps de trajet estimé (vitesse d'un champion avec des bottes, détours compris). Elle ne connaît ni ta vie, ni tes sorts disponibles, ni ce que tu voyais : c'est une aide pour savoir quels moments revoir, pas un verdict.
- **Morts seul, sous tourelle** : le lieu est exact avec la chronologie du client ; sinon c'est la dernière position vue sur la minimap, donc approximatif. Mourir sous une tourelle n'est pas toujours une erreur (siège, fin de combat) : c'est l'écart avec le vis-à-vis qui compte.
- **Conclusion** : elle s'appuie sur des seuils réglés sur des parties fabriquées. Elle classe les postes ; elle ne connaît ni les consignes de l'équipe ni les sorts utilisés.
- **Or non dépensé** : signalé quand tu gardes plus de 1 300 po pendant au moins deux relevés d'affilée, ou plus de 1 000 po au moment de mourir. Il faut la chronologie du client.
- **Tourelles lues sur la minimap** : l'appli repère la disparition de l'icône, à quelques secondes près, et écarte les détections incohérentes (une tourelle qui tomberait avant celle qui la protège, plusieurs bâtiments au même instant).
- Tous ces seuils ont été réglés sur des parties simulées. Ils sont regroupés en tête des fichiers `analyse/lineup.py`, `duo.py`, `jungle.py`, `story.py`, `economy.py` et `buildings.py`, et devront sans doute être ajustés sur de vraies parties.

L'appli ne te dit pas quoi faire en jeu : elle travaille après la partie, sur le replay, et ne lit pas la mémoire du jeu.

## Ce qui a été vérifié, et ce qui ne l'a pas été

Cette version a été écrite et testée sur une machine Linux, sans League of Legends. Les versions 0.1 et 0.2.1 ont tourné sur un Mac avec le jeu (captures et débriefs obtenus), mais aucun journal ni fichier de diagnostic d'une vraie partie n'a encore été relu : les réglages restent ceux des parties fabriquées.

Vérifié :

- la chaîne complète (pilotage du replay, capture, suivi des 10 champions, analyse, interface) sur une **partie simulée** de 7 minutes dont le scénario est connu ;
- les moments clés, l'or et les objets sur des **parties fabriquées** de 30 minutes (plusieurs dizaines de variantes), dans les trois situations : minimap seule, données du jeu simulées, chronologie d'un client simulé ;
- la conclusion sur des parties fabriquées où l'on connaît la réponse : un support qui meurt six fois seul sous la tourelle adverse, une avance perdue, une partie sans poste qui ressort, des rôles inconnus ;
- le duo bot sur des parties fabriquées. Quand la cause est connue (support seul devant, ADC seul devant, gank), elle est presque toujours retrouvée avec la chronologie du client (95 fois sur 96) ; sans elle, l'appli la retrouve ou se tait, et n'en a jamais donné une autre. Dans des lanes où quelqu'un tombe en faisant ce qu'il faut (tenir pendant que l'autre recule, revenir de la base, aider ailleurs, avancer avec son jungler) ou devant un jungler caché, la partie « Duo bot » n'a désigné personne. La conclusion générale, elle, compare toute la partie et peut encore citer quelqu'un ; une nuance le dit alors. Sur 2 000 lanes tirées au hasard, sans aucune cause voulue, aucune n'a accusé une personne seule : un verdict sort quand même dans 4 % des 723 lanes perdues ou gagnées avec la chronologie du client (29 ganks, 3 fois le duo), 7 % des 300 avec les données du jeu (11 et 10), et jamais sur les 279 avec la minimap seule ;
- le bilan de fin et la page des règles : les totaux correspondent aux parties fabriquées, et les nombres de la page suivent ceux du calcul ;
- la relance de l'analyse d'une capture existante, avec ou sans ses images, et depuis des débriefs faits par les versions 0.1 à 0.3 ;
- le style de jeu sur 24 parties fabriquées, dont on connaît les habitudes ;
- le résumé court sur deux soirées fabriquées de 30 et 28 parties, lu en entier, ses chiffres recomptés à part ;
- le mode « J'enchaîne » face à un Mac simulé : deux parties de suite, replay fermé en route, partie qui commence trop tôt, vieux replay, deux replays de même durée ;
- l'envoi vers le site, de bout en bout, avec des parties fabriquées : 30 parties envoyées par le plugin seul, analysées par le site et relues dans un navigateur ; puis une règle changée, et tout refait sans le plugin ;
- la mise à jour d'un site 0.6.0 derrière un reverse proxy en HTTPS, le retour à la 0.6.0, et une appli 0.6.0 face à un site à jour ;
- les cas gênants d'une capture, toujours en simulation : une fenêtre qui passe devant le jeu, un replay qui s'arrête avant la durée annoncée, une capture annulée, le mode manuel, un client fermé ;
- la capture avec deux écrans, en simulation aussi : le jeu sur un second écran placé à gauche de l'écran principal, une image fixe du jeu sur l'autre écran, un jeu caché au départ puis affiché, un jeu qui n'obéit pas quand on lui demande de masquer sa minimap, un affichage qui se fige en cours de route ;
- qu'aucune page du débrief n'est prise pour la minimap du jeu, sur cinq tailles d'écran ;
- le repérage de la minimap et la reconnaissance des icônes sur **une capture d'écran réelle** d'un replay (une seule image) ;
- l'interface dans un navigateur (thème clair, thème sombre, écran étroit) ;
- l'installation par `lancer.sh`, puis l'appli et ses tests automatiques, avec Python 3.9 et Python 3.13.

Pas encore vérifié, parce que ça demande un Mac avec le jeu :

- ce que fait le vrai jeu quand il n'est pas au premier plan en mode « Fenêtré » : s'il reste affiché, et s'il continue à dessiner le replay à la même vitesse. S'il ralentit, la capture dure plus longtemps mais reste juste (chaque image est datée par le replay) ; s'il se fige, le débrief le signale ;
- le masquage de la minimap sur demande. C'est un réglage documenté de l'API de replay, mais il n'a jamais été essayé sur le vrai jeu ; s'il ne répond pas, l'appli fait comme dans la version précédente ;
- la capture sur un vrai second écran (écran à gauche ou au-dessus du principal, écrans de densités différentes) ;
- que le jeu fournit ses données (objets, niveaux, éliminations, objectifs) pendant un replay ;
- la lecture des chiffres de fin de partie dans un vrai fichier `.rofl` (tout le bilan de fin en dépend : si un chiffre n'est pas trouvé, il s'affiche « – ») ;
- la chronologie du client : l'emplacement de son fichier de connexion sur macOS et la forme exacte de ses réponses. Cette partie est écrite d'après la documentation de la communauté et testée face à un client simulé ;
- le duo bot sur une vraie partie : les seuils, la distance réelle entre un ADC et son support, et la part des positions lisibles quand les icônes se recouvrent. Ces pourcentages viennent de parties inventées, pas de vraies soirées ;
- les profils de champions : écrits de mémoire. Leurs noms ont été comparés à une liste publique, leurs traits n'ont été relus par personne ;
- la détection des tourelles sur une vraie minimap ;
- le suivi des champions sur une vraie partie entière, avec les vrais portraits ;
- le style de jeu et l'envoi au site avec de vraies parties, depuis un vrai Mac ;
- le mode « J'enchaîne » sur un vrai Mac : reconnaître le replay ouvert, si le client laisse relancer une recherche pendant un replay, et le temps réel jusqu'au résumé ;
- le réglage des seuils (ce qui fait un combat, ce qui est « à portée », etc.) sur de vraies parties.

Attends-toi donc à des ratés. Le fichier de diagnostic sert à les corriger.

## Si quelque chose ne marche pas

- **« Fichier game.cfg introuvable »** : colle dans le Terminal la commande affichée par l'appli, puis indique le chemin trouvé dans le champ prévu.
- **L'appli reste sur « En attente du replay »** : le replay doit avoir été lancé *après* l'activation de l'API. Ferme-le et relance-le. Sinon, passe par le mode manuel.
- **« Je ne vois la minimap du jeu sur aucun écran »** : affiche le replay et vérifie que rien ne recouvre sa minimap. Clique sur « Tester la capture » : si l'image ne montre que ton fond d'écran, c'est l'autorisation d'enregistrement de l'écran qui manque.
- **La capture se met en pause dès que tu cliques ailleurs** : le jeu se réduit ou se cache quand il perd la main. Règle-le en « Sans bordure » ou « Fenêtré » (voir « Avec deux écrans »).
- **« Il y a bien une image du jeu à l'écran, mais ce n'est pas la minimap du replay »** : l'appli voit une vidéo, une capture ou une autre image du jeu, mais pas le replay lui-même. Affiche la fenêtre du replay.
- **Un bandeau « l'appli n'a pas pu vérifier… » ou « l'image est restée figée… »** en haut d'un débrief : voir « Avec deux écrans ». Le débrief est à prendre avec prudence, ou à refaire.
- **« Je ne trouve pas le client League of Legends »** (option Chronologie du client) : le client doit être ouvert et connecté. C'est déjà le cas quand tu lances un replay.
- **Un bandeau « … n'a pas pu être calculé à cause d'une erreur »** en haut d'un débrief : une des nouvelles parties de l'analyse (moments clés, or, tourelles, données de la partie) a rencontré un cas imprévu. Le reste du débrief est bon ; le détail de l'erreur est dans le fichier de diagnostic.
- **« L'analyse a échoué »** après « Relancer l'analyse » : le message dit pourquoi, et le journal de la capture (dans le fichier de diagnostic) contient le détail.
- **« Le site ne reconnaît plus ton code de connexion »** : il a été révoqué. Relie l'appli à nouveau, ou crée un autre code sur la page « Appareils » du site et colle-le dans « Ton site ».
- **Un débrief reste « Envoi raté »** : la raison est écrite à côté, avec un bouton pour réessayer.
- **« Ce site attend une version plus récente de l'appli »** : quitte l'appli, mets-la à jour, relance-la, puis clique sur « Tout envoyer ». Les parties en attente partent.
- **Sur le site, une partie reste « Analyse en cours » ou affiche « Analyse ratée »** : la partie est bien gardée. Ouvre-la, la raison y est écrite, avec un bouton « Réessayer ». Si rien n'avance, le service d'analyse est peut-être arrêté : [site/README.md](site/README.md#lanalyse-des-parties).
- **Débrief incohérent** : regarde l'onglet « Fiabilité » du débrief (part du temps où chaque champion a été vu), et la ligne « D'où ça vient » sous le fil de la partie.

Dans tous les cas, le bouton **« Télécharger le fichier de diagnostic »** (onglet « Fiabilité » d'un débrief, ou sur l'écran d'erreur) fabrique un zip avec le journal, les résultats, les données de partie que l'appli a lues, une vingtaine d'images de la minimap et une capture de ton écran prise au début de l'enregistrement. Dans les fichiers, les pseudos des joueurs sont remplacés par « Joueur 1 », « Joueur 2 »…, le numéro de la partie est retiré, et le nom de ton compte Mac est retiré des chemins. Les pseudos peuvent rester lisibles sur la capture d'écran : regarde ce que le zip contient avant de l'envoyer à qui que ce soit.

## Essayer sans le jeu

```
bash ~/jungle-diff/lancer.sh --demo --complet
```

League of Legends est remplacé par un replay simulé de 7 minutes. Deux cases permettent d'essayer les trois situations : « simuler les données du jeu pendant le replay » et « simuler la chronologie du client ». Tout ce qui s'affiche alors est marqué « partie simulée » : les champions et les résultats sont fictifs.

## Où sont les données, comment tout enlever

- Captures et débriefs : `~/Library/Application Support/JungleDebrief/` (l'ancien nom de l'appli, gardé pour ne pas perdre les débriefs déjà faits). Une capture pèse de l'ordre de 100 Mo pour une partie de 30 minutes ; ces images sont effacées après quelques jours (voir « Les images, et combien de temps elles restent »). Les débriefs restent tant que tu ne les supprimes pas.
- Le code de ton site est dans le même dossier, dans `site.json`, lisible par ton compte Mac seulement. « Déconnecter » l'efface du Mac et demande au site de ne plus l'accepter. Si le site ne répond pas à ce moment-là, révoque-le sur sa page « Appareils ».
- Pour désinstaller : supprime ce dossier et le dossier `jungle-diff`. Pour remettre le jeu comme avant, remplace `game.cfg` par sa copie `game.cfg.avant-jungledebrief` (ou enlève simplement la ligne `EnableReplayApi=1`).

## Pour les curieux

- Options : `bash lancer.sh --port 9000`, `--no-browser`, `--demo`, `--complet`.
- Tests : `.venv/bin/python -m pip install pytest` puis `.venv/bin/python -m pytest` (une vingtaine de minutes ; voir aussi [CONTRIBUTING.md](CONTRIBUTING.md)). Ils n'ont besoin ni du jeu ni d'Internet.
- L'API de replay et les données du jeu pendant un replay sont celles que Riot documente pour ses outils (adresse locale `https://127.0.0.1:2999`). Les portraits et la liste des objets viennent de Data Dragon.
- Règles de Riot à lire avant d'activer la chronologie du client : `https://developer.riotgames.com/league-client-apis.html` et `https://developer.riotgames.com/policies/general`.

Jungle Diff n'est ni approuvé ni soutenu par Riot Games.
