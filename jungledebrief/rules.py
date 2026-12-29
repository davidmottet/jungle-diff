"""La page « Règles » : ce que l'appli regarde et comment elle en tire ses résultats, en questions-réponses.

Tous les seuils affichés sont lus dans les modules qui font le calcul. Changer une constante là-bas change donc
cette page : elle ne peut pas décrire autre chose que ce qui est appliqué.
"""
from __future__ import annotations

from . import economy, jungle, lineup, retention, scoreboard, settings, story, style
from .geo import fmt_time

SP = "\u202f"


def _n(v: float) -> str:
    """1300 → « 1 300 », 0.6 → « 0,6 »."""
    if abs(v - round(v)) < 1e-9:
        return "{:,}".format(int(round(v))).replace(",", SP)
    return ("%.2f" % v).rstrip("0").rstrip(".").replace(".", ",")


def _pct(v: float) -> str:
    return "%d\u00a0%%" % round(100 * v)


def _pts(v: float) -> str:
    return "%s point%s" % (_n(v), "s" if v >= 2 else "")


def _u(v: float) -> str:
    return _n(v) + " unités"


def _table(head: list[str], rows: list[list[str]]) -> dict:
    return {"head": head, "rows": rows}


def _identity() -> dict:
    return {"id": "toi", "title": "Qui es-tu dans la partie ?", "items": [
        {"q": "Comment l'appli sait quel joueur est toi ?", "a": [
            "Le fichier du replay contient les dix joueurs avec leur pseudo, mais il ne dit pas lequel a enregistré la "
            "partie. L'appli compare donc ces pseudos au tien.",
            "Ton pseudo est retenu la première fois que tu te désignes dans un débrief. Tu peux aussi l'écrire toi-même "
            "sur la page d'accueil, dans « Préparation »."]},
        {"q": "Et si elle se trompe, ou si je regarde la partie de quelqu'un d'autre ?", "a": [
            "En haut du débrief, clique sur « Changer » à côté de « Tu jouais », puis choisis le bon joueur parmi les dix. "
            "Tout le débrief est refait de son point de vue : conclusion, bilan, moments clés.",
            "Ton dernier choix devient le pseudo retenu pour les prochaines captures."]},
        {"q": "Et si je n'ai pas joué jungle ?", "a": [
            "La conclusion, le bilan et les moments clés te suivent, toi. L'onglet « Ta jungle » suit le jungler de ton "
            "équipe."]}]}


def _sources() -> dict:
    return {"id": "sources", "title": "D'où viennent les chiffres ?", "items": [
        {"q": "Quelles données l'appli lit-elle ?", "a": [_table(["Source", "Ce qu'elle donne", "Fiabilité"], [
            ["Le fichier du replay", "Les chiffres de fin de partie des dix joueurs : ceux du tableau de fin de game",
             "Exacts : ce sont ceux du jeu"],
            ["La minimap filmée", "La position des dix champions, seconde par seconde",
             "Approximative : une icône peut en cacher une autre"],
            ["Les données du jeu pendant le replay", "Éliminations, dragons, tourelles, niveaux, objets",
             "Exactes, si le jeu les fournit pendant un replay"],
            ["La chronologie du client (option)", "L'or de chaque joueur minute par minute, les achats, l'endroit des morts",
             "Exacte"]]),
            "Les distances sont en unités du jeu : la carte fait environ %s de côté." % _u(14900),
            "Ce qui manque est affiché « – » ou « non connu ». L'appli ne remplace jamais un chiffre absent par une "
            "estimation sans le dire."]},
        {"q": "Est-ce qu'elle me compare à une moyenne de mon rang ?", "a": [
            "Non. L'appli n'a aucune moyenne par rang, donc elle n'en invente pas. Elle te compare à la personne qui tient "
            "le même rôle en face, dans la même partie."]}]}


def _conclusion() -> dict:
    L = lineup
    return {"id": "conclusion", "title": "La conclusion : où ça a le plus foiré", "items": [
        {"q": "Comment le poste désigné est-il choisi ?", "a": [
            {"list": [
                "L'appli compare quatre postes : top, jungle, mid et duo bot.",
                "Chaque poste reçoit des points : positifs si l'écart est en défaveur de ton équipe, négatifs sinon.",
                "En cas de défaite, elle désigne le poste avec le plus de points contre ton équipe. En cas de victoire, "
                "celui qui a le plus rapporté.",
                "Les mêmes règles s'appliquent aux dix joueurs, toi compris."]}]},
        {"q": "Comment les points d'un poste sont-ils calculés ?", "a": [
            {"list": [
                "L'or d'abord : %s par 1%s000 po d'écart, %s au plus." % (_pts(1), SP, _pts(L.GOLD_CAP)),
                "Quand l'or minute par minute est connu, c'est une moyenne entre l'écart à %s et l'écart à la fin, et "
                "celui de %s compte %s fois plus fort : un retard pris tôt entraîne le reste." % (
                    fmt_time(L.LANE_PHASE[1]), fmt_time(L.LANE_PHASE[1]), _n(L.EARLY_GOLD)),
                "Puis le duel entre les joueurs (barème plus bas) : %s de ses points sont ajoutés, ou %s de chacun des deux "
                "duels pour le bot." % (_pct(L.SHARE_SOLO), _pct(L.SHARE_DUO)),
                "Si les rôles ne sont pas connus, seul l'écart de morts remplace le duel."]}]},
        {"q": "Que veulent dire « nette », « partagée » et « rien ne ressort » ?", "a": [
            {"list": [
                "Nette : le premier poste a au moins %s fois les points du deuxième, et l'or de chaque joueur est connu." % _n(
                    L.NET),
                "Partagée : un poste ressort, mais un autre n'est pas loin, ou l'or n'est pas connu.",
                "Rien ne ressort : aucun poste n'atteint %s. L'appli ne désigne alors personne." % _pts(L.CLEAR)]}]},
        {"q": "Quand est-ce qu'elle désigne un seul joueur du duo bot ?", "a": [
            "Quand son duel lui coûte au moins %s, %s fois plus que celui de l'autre, avec au moins %s entre les deux. "
            "Sinon, elle parle du duo." % (_pts(L.FOCUS_MIN), _n(L.FOCUS_RATIO), _pts(L.FOCUS_MIN))]},
        {"q": "Et si on menait avant de perdre ?", "a": [
            "Si ton équipe a eu au moins %s po d'avance et perd quand même, la conclusion commence par le moment où cette "
            "avance s'en va, avant de parler d'un poste, et elle n'est jamais dite « nette ». Il faut l'or minute par minute "
            "pour le voir." % _n(L.THROW)]},
        {"q": "Que veut dire « à ton avantage » ou « à leur avantage » ?", "a": [
            "L'écart atteint %s dans un sens ou dans l'autre. En dessous, c'est « équilibré ». Un poste n'est jamais dit à "
            "l'avantage d'une équipe qui y finit avec plus de %s po de retard." % (_pts(L.VERDICT), _n(L.END_MARGIN))]}]}


def _duels() -> dict:
    L = lineup
    c = lambda k: "%s par mort d'écart, %s au plus" % (_pts(L.COUNTS[k]["each"]), _n(L.COUNTS[k]["cap"]))   # noqa: E731

    def ratio(k: str, unit: str) -> list[str]:
        r = L.RATIOS[k]
        one = lambda v: "ne compte pas" if not v else "%s à %s" % (_n(v), _pts(2 * v))      # noqa: E731
        return ["Moins de %s du chiffre d'en face, si le plus haut atteint %s%s" % (_pct(r["floor"]), _n(r["least"]), unit),
                one(r["points"]), one(r["support"])]
    k = L.KP_RULE
    return {"id": "duels", "title": "Les duels par rôle", "items": [
        {"q": "Quels chiffres comptent, et combien ?", "a": [
            _table(["Morts", "Points"], [
                ["Nombre de morts", c("deaths")], ["dont sous une tourelle adverse", c("deaths_tower")],
                ["dont sans allié à proximité", c("deaths_alone")], ["dont en premier dans un combat", c("deaths_first")]]),
            "Un écart d'une seule mort est ignoré. Une même mort peut cocher plusieurs lignes : l'ensemble est plafonné à "
            "%s." % _pts(L.DEATHS_CAP),
            _table(["Autres chiffres", "Quand ça compte", "Points", "Pour un support"], [
                ["Participation aux éliminations", "Écart d'au moins %s, si chaque équipe a %d éliminations ou plus" % (
                    _pct(k["step"]), k["kills"]), "%s par tranche de %s, %s au plus" % (
                        _n(k["points"]), _pct(k["step"]), _n(k["cap"])), "pareil"],
                ["Dégâts aux champions"] + ratio("damage", ""), ["Temps de contrôle infligé"] + ratio("cc", " s"),
                ["Soins et boucliers aux alliés"] + ratio("protect", ""), ["Score de vision"] + ratio("vision", ""),
                ["Temps à côté de l'ADC en lane", "Écart d'au moins %s" % _pct(L.NEAR_RULE["gap"]), "–",
                 _pts(L.NEAR_RULE["points"])],
                ["Morts de l'ADC avec le support loin", "Au moins %d d'écart" % L.COUNT_LEAST, "–",
                 "%s par mort, %s au plus" % (_n(L.COUNTS["away"]["each"]), _n(L.COUNTS["away"]["cap"]))]]),
            "Les sbires et les dégâts aux objectifs sont affichés mais ne donnent pas de points."]},
        {"q": "Et l'or, dans un duel ?", "a": [
            "Il est compté au niveau du poste (voir la conclusion). Au top, dans la jungle et au mid, le verdict du duel est donc "
            "celui du poste, or compris. Pour l'ADC, son écart d'or s'ajoute au verdict affiché. Pour le support, non : en "
            "gagner peu fait partie du rôle."]},
        {"q": "Pourquoi ces valeurs-là ?", "a": [
            "Ce sont des choix, pas une vérité officielle. Ils ont été réglés sur des parties fabriquées où la réponse est "
            "connue : un support qui meurt six fois seul sous la tourelle adverse, une avance perdue, une partie équilibrée.",
            "Si une conclusion te paraît fausse sur une vraie partie, c'est utile à signaler : c'est ce qui permettra de "
            "mieux les régler."]},
        {"q": "Que veut dire l'étoile « dépend du champion » ?", "a": [
            "Un champion fait pour bloquer ou encaisser aura toujours plus de contrôle ou de dégâts subis qu'un autre. "
            "L'écart vient alors autant du choix du champion que de la façon de jouer."]}]}


def _deaths() -> dict:
    L = lineup
    return {"id": "morts", "title": "Les morts", "items": [
        {"q": "Comment une mort est-elle repérée ?", "a": [
            "Si le jeu ou le client donne les éliminations, elles sont reprises telles quelles.",
            "Sinon, l'appli lit la minimap : une icône qui disparaît au moins %s s puis réapparaît à la fontaine. L'heure et le "
            "lieu sont alors approximatifs, et le nom de qui a tué n'est pas connu." % _n(jungle.DEATH_MIN_HIDDEN)]},
        {"q": "« Sous une tourelle adverse » ?", "a": [
            "À moins de %s d'une tourelle ennemie encore debout à ce moment-là. Si l'heure de chute des tourelles n'est pas "
            "connue, seules les morts d'avant %s comptent. Les tourelles du nexus ne comptent pas à part." % (
                _u(L.TOWER_RANGE), fmt_time(L.LANE_PHASE[1])),
            "Ce n'est pas forcément une erreur (siège, fin de combat) : c'est l'écart avec le vis-à-vis qui parle."]},
        {"q": "« Sans allié à proximité » ?", "a": [
            "Aucun coéquipier vivant repéré à moins de %s dans les secondes qui précèdent." % _u(L.ALONE)]},
        {"q": "« En premier dans un combat » ?", "a": ["La première mort d'un combat qui en compte au moins deux."]},
        {"q": "« Support loin » ?", "a": [
            "L'ADC meurt alors que le support est en vie, à plus de %s. Le temps « à côté de l'ADC » est mesuré de %s à %s, à "
            "moins de %s, quand les deux sont visibles hors de la base." % (
                _u(L.AWAY), fmt_time(L.LANE_PHASE[0]), fmt_time(L.LANE_PHASE[1]), _u(L.DUO_NEAR))]}]}


def _board() -> dict:
    B = scoreboard
    names = {k: B.ROWS[k][0] for k in B.KEYS_JUNGLE}
    return {"id": "bilan", "title": "Le bilan de fin de partie", "items": [
        {"q": "Quels chiffres comptent le plus pour un jungler, et pourquoi ?", "a": [
            _table(["Repère", "Pourquoi"], [[names[k], B.WHY[k]] for k in B.KEYS_JUNGLE]),
            "C'est ma sélection, pas un classement officiel. Les autres chiffres sont dans le tableau complet, juste en "
            "dessous. Si tu n'as pas joué jungle, le farm total remplace le farm de jungle."]},
        {"q": "Quand dit-on que tu es devant ?", "a": [
            "Quand ton chiffre est meilleur de plus de %s que celui d'en face. En dessous, c'est à égalité. Pour les morts et "
            "le temps passé mort, le plus bas est le meilleur." % _pct(B.SAME)]},
        {"q": "Pourquoi certaines lignes n'ont pas de vainqueur ?", "a": [
            "Parce que plus n'y veut pas dire mieux. Les dégâts subis, par exemple : c'est le travail d'un tank, mais un "
            "problème pour un assassin. Les dégâts totaux comptent aussi les camps et les sbires."]},
        {"q": "Le bilan influence-t-il la conclusion ?", "a": [
            "Les six repères non : ils servent à lire ta partie. La conclusion utilise le barème des duels."]}]}


def _moments() -> dict:
    T = story
    b = T.W_BUILDING
    return {"id": "moments", "title": "Les moments clés", "items": [
        {"q": "Qu'est-ce qu'un moment clé ?", "a": [
            {"list": [
                "Un combat : des morts à moins de %s s d'intervalle et à moins de %s les unes des autres." % (
                    _n(T.GAP_FIGHT), _u(T.SPREAD)),
                "Ce que le vainqueur prend dans les %s s qui suivent (tourelle, dragon…) est compté avec." % _n(T.FOLLOW),
                "Un objectif ou une tourelle pris sans combat forme un moment à lui seul."]}]},
        {"q": "Comment savoir s'il est gagné ou perdu ?", "a": [
            "Chaque équipe additionne ce qu'elle a pris. À partir de %s d'écart, le moment est gagné ou perdu ; en dessous, "
            "il est partagé." % _pts(T.KEY),
            _table(["Ce qui est pris", "Points"], [
                ["Une élimination", _n(T.W_KILL)], ["Un dragon", _n(T.W_OBJECTIVE["Dragon"])],
                ["Le dragon ancestral", _n(T.W_ELDER)], ["Le baron", _n(T.W_OBJECTIVE["Baron"])],
                ["Le héraut", _n(T.W_OBJECTIVE["Herald"])], ["Une larve du Néant", _n(T.W_OBJECTIVE["Horde"])],
                ["Atakhan", _n(T.W_OBJECTIVE["Atakhan"])], ["Une tourelle extérieure", _n(b[("tower", "outer")])],
                ["Une tourelle intérieure", _n(b[("tower", "inner")])],
                ["Une tourelle d'inhibiteur", _n(b[("tower", "base")])],
                ["Une tourelle du nexus", _n(b[("tower", "nexus")])],
                ["Un inhibiteur", _n(b[("inhibitor", None)])]]),
            "Quand l'or minute par minute est connu, son évolution autour du moment est affichée à côté."]},
        {"q": "« Est-ce que tu pouvais y faire quelque chose ? » : comment est-ce décidé ?", "a": [
            {"list": [
                "Oui : tu meurs avec au moins deux adversaires de plus que d'alliés autour de toi, ou tu arrives une fois le "
                "combat lancé et tu y meurs.",
                "En partie : tu étais sur place, ou tu étais à moins de %s s de trajet pendant que ça se jouait." % _n(
                    T.ETA_CLOSE),
                "Très peu : tu étais plus loin que ça quand c'est parti.",
                "Avant : tu attendais de réapparaître, la réponse est dans ta mort précédente."]},
            "Le trajet est estimé à %s par seconde, avec %s de détour pour contourner les murs. « Sur place » veut dire à moins "
            "de %s." % (_u(T.SPEED), _pct(T.DETOUR - 1), _u(T.R_FIGHT))]}]}


def _jungle() -> dict:
    J = jungle
    return {"id": "jungle", "title": "Ta jungle : camps, ganks, trajets", "items": [
        {"q": "Quand un camp est-il compté comme fait ?", "a": [
            "Quand le champion reste dessus au moins %s s. La minimap ne montre pas la mort des monstres : c'est une "
            "estimation. Un arrêt sur un camp qui vient d'être fait est écarté." % _n(J.CAMP_CLEAR_STAY),
            "Le nombre de monstres tués du bilan, lui, vient du jeu : il est exact."]},
        {"q": "Qu'est-ce qui compte comme un gank ?", "a": [
            {"list": [
                "Un passage en lane avec un adversaire à moins de %s." % _u(J.NEAR),
                "Et l'un de ces cas : une élimination, ta mort, au moins %s s sur place, ou au moins %s s avec un adversaire à "
                "moins de %s." % (_n(J.GANK_MIN_STAY), _n(J.GANK_CLOSE_STAY), _u(J.GANK_CLOSE))]}]},
        {"q": "Que couvre la « phase de lane » ?", "a": [
            "Du début à %s. C'est un repère fixe, le même pour toutes les parties." % fmt_time(J.EARLY_END)]}]}


def _gold() -> dict:
    E = economy
    return {"id": "or", "title": "Or et objets", "items": [
        {"q": "D'où vient l'écart d'or ?", "a": [
            "L'écart entre les deux équipes est exactement la somme des écarts des quatre postes. C'est ce qui permet de dire "
            "« %s de l'écart vient du bot »." % _pct(0.52),
            "Le détail minute par minute demande la chronologie du client. Sans elle, seul l'écart de fin est connu."]},
        {"q": "Quand l'or non dépensé est-il signalé ?", "a": [
            "Quand tu gardes au moins %s po sur deux relevés de suite (un par minute), ou au moins %s po au moment d'une "
            "mort." % (_n(E.UNSPENT), _n(E.UNSPENT_AT_DEATH))]},
        {"q": "Qu'est-ce qu'un passage à la boutique ?", "a": [
            "Tous les achats faits à moins de %s s d'intervalle." % _n(E.TRIP_GAP)]}]}


def _style() -> dict:
    S = style
    until = fmt_time(jungle.EARLY_END)
    often = "dans au moins %s des parties où l'appli peut le voir, et dans au moins %d parties" % (_pct(S.OFTEN), S.LEAST_HITS)
    return {"id": "style", "title": "Ton style de jeu", "items": [
        {"q": "Quelles parties comptent ?", "a": [
            {"list": [
                "Celles où tu as dit quel joueur tu es, et qui durent au moins %d minutes." % (S.MIN_LENGTH // 60),
                "Une partie capturée deux fois ne compte qu'une fois, avec sa dernière capture.",
                "Une partie analysée avec une ancienne version ne compte pas tant que tu n'as pas relancé son analyse.",
                "Par défaut, seules les parties jouées jungle comptent. Avec « Tous les rôles », les constats propres à la "
                "jungle (clear, passages en lane, camps) ne regardent toujours que celles-là."]},
            "Attention : si tu te désignes comme quelqu'un d'autre dans un débrief, cette partie compte comme la tienne.",
            "Sous %d parties, l'appli montre tes chiffres mais ne parle pas de style : c'est trop peu." % S.MIN_GAMES]},
        {"q": "Quand est-ce que je suis « devant » ou « derrière » ?", "a": [
            "Chaque chiffre est comparé à celui de la personne qui tient ton rôle en face, dans la même partie, avec la même "
            "marge que le bilan : moins de %s d'écart, c'est à égalité. Pour l'or à %s, l'égalité va jusqu'à %s po." % (
                _pct(scoreboard.SAME), until, _n(S.EARLY_SAME)),
            "Tu es « le plus souvent devant » si ça arrive %s. Sinon, l'appli dit que c'est partagé." % often,
            "L'écart affiché est la médiane : la moitié des parties sont au-dessus, l'autre moitié en dessous. Une seule partie "
            "hors norme ne la déplace presque pas."]},
        {"q": "Quand est-ce qu'une habitude est annoncée ?", "a": [
            {"list": [
                "Une chose qui arrive ou pas dans une partie : si elle revient %s." % often,
                "Une part de tes morts, de tes passages en lane ou des moments perdus : si elle atteint %s, sur au moins %d au "
                "total et dans au moins %d parties." % (_pct(S.HALF), S.LEAST_EVENTS, S.LEAST_HITS),
                "Une lane où tu ne passes presque jamais : %s de tes passages au plus, sur au moins %d." % (
                    _pct(S.RARE), S.RARE_EVENTS),
                "Un côté de la carte avant %s : s'il prend plus de %s de ton temps." % (until, _pct(0.5 + S.SIDE_MARGIN))]},
            "Ce qui n'atteint pas ces seuils est rangé dans « Ce qui change d'une partie à l'autre »."]},
        {"q": "Comment la priorité est-elle choisie ?", "a": [
            {"list": [
                "L'appli suit neuf points au plus : morts sans allié, morts sous tourelle, morts qui coûtent un objectif, "
                "moments perdus où tu es trop loin, nombre de morts, participation, farm, dégâts aux objectifs, vision.",
                "Elle compte les parties où chaque point est à ton désavantage. Pour les morts sans allié, sous tourelle ou qui "
                "coûtent un objectif, il en faut au moins %d dans la partie, et plus que la personne d'en face." % S.REPEAT,
                "Pour « trop loin », il faut au moins %d moments perdus de chaque côté, que tu sois trop loin dans au moins %s "
                "des tiens, et plus souvent que la personne d'en face dans les siens." % (S.LEAST_LOST, _pct(S.HALF)),
                "Un point doit revenir %s." % often,
                "Celui qui revient dans la plus grande part des parties est choisi. À égalité, le premier de la liste."]},
            "Si aucun ne passe ces seuils, l'appli le dit et ne désigne rien. L'or n'est pas dans la liste : c'est le résultat de "
            "tout le reste, pas une chose à travailler."]},
        {"q": "Et la comparaison entre victoires et défaites ?", "a": [
            "Il faut au moins %d victoires et %d défaites. Chaque défaite est comparée à chaque victoire : une différence n'est "
            "écrite que si le chiffre penche du même côté dans au moins %s de ces comparaisons, et plus que ce que le hasard "
            "donne d'habitude avec aussi peu de parties (test de Mann-Whitney, seuil %s)." % (
                S.SPLIT_GAMES, S.SPLIT_GAMES, _pct(S.SPLIT_SHARE), _n(S.SPLIT_Z)),
            "Ça dit ce qui va avec tes défaites, pas ce qui les provoque : on meurt aussi plus souvent parce qu'on est en train de "
            "perdre."]},
        {"q": "Et la tendance ?", "a": [
            "Tes dernières parties (un tiers du total, entre %d et %d) sont comparées à toutes les précédentes, avec la même règle. "
            "Il faut au moins %d parties." % (S.SPLIT_GAMES, S.RECENT_MAX, 2 * S.SPLIT_GAMES)]}]}


def _data() -> dict:
    R = retention
    return {"id": "donnees", "title": "Tes images et ton site", "items": [
        {"q": "Combien de temps les images filmées sont-elles gardées ?", "a": [
            "%d jours si tu ne changes rien (de %d à %d, au choix sur l'accueil de l'appli), et jamais pour plus de %d débriefs à "
            "la fois. Elles ne quittent pas ton Mac." % (
                settings.DEFAULTS["frames_days"], R.DAYS_MIN, R.DAYS_MAX, R.KEEP_LAST),
            "Le débrief, lui, reste jusqu'à ce que tu le supprimes. Sans les images, l'analyse se relance encore depuis les "
            "trajets. Pour refaire la reconnaissance des champions, il faut relancer le replay et le capturer à nouveau."]},
        {"q": "Que reçoit mon site, si j'en ai un ?", "a": [
            {"list": [
                "Il reçoit : le débrief, les trajets, le fond de carte, les portraits des champions et le numéro de la partie.",
                "Il ne reçoit jamais : les images filmées, la capture de ton écran, les pseudos (ni le tien, ni les autres)."]},
            "Le numéro sert à reconnaître une partie déjà envoyée. Il suffit aussi à retrouver cette partie chez Riot, avec les "
            "pseudos des dix joueurs : ne donne pas une copie de ton site à n'importe qui.",
            "Rien ne part tant que tu n'as pas collé un code de connexion dans l'appli."]},
        {"q": "Et si je supprime une partie ?", "a": [
            "Chaque copie se supprime là où elle est : sur le Mac, le site garde la sienne, et l'inverse. Une partie supprimée du "
            "site repart si tu cliques sur « Tout envoyer »."]}]}


def _limits() -> dict:
    return {"id": "limites", "title": "Ce que l'appli ne sait pas", "items": [
        {"q": "Peut-elle voir les combos ratés ?", "a": [
            "Non. Ni la minimap ni les données qu'elle lit ne disent si un sort a touché. Le temps de contrôle infligé donne "
            "une idée, mais il dépend du champion."]},
        {"q": "Quoi d'autre lui échappe ?", "a": [
            {"list": [
                "La vision que tu avais en jouant : le replay montre toute la carte, pas ce que tu voyais.",
                "Ce que l'équipe s'était dit, et pourquoi quelqu'un a pris un risque.",
                "La vie, le mana et les sorts disponibles au moment d'un combat."]},
            "C'est pour ça que chaque conclusion donne des heures : le dernier mot revient à ce que tu vois dans le replay."]}]}


def build() -> dict:
    return {"sections": [_identity(), _sources(), _conclusion(), _duels(), _deaths(), _board(), _moments(), _jungle(),
                         _gold(), _style(), _data(), _limits()]}
