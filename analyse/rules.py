"""La page « Règles » : ce que l'appli regarde et comment elle en tire ses résultats, en questions-réponses.

Tous les seuils affichés sont lus dans les modules qui font le calcul. Changer une constante là-bas change donc
cette page : elle ne peut pas décrire autre chose que ce qui est appliqué.
"""
from __future__ import annotations

from . import avance, axes, brief, duo, economy, invasion, jungle, lane, lineup, mesures, recit, run, saison, scoreboard, story, style
from .roles import ADC, JUNGLE, MID, SUPPORT, TOP, adc as role_adc, commun as K, jungle as role_jungle, lane as role_lane, support as role_support
from .geo import fmt_time, load_camps

SP = "\u202f"

#: réglages du plugin cités par cette page. Ils sont appliqués là-bas (settings.py, retention.py) ; un test à la racine
#: du dépôt vérifie que ce sont les mêmes.
PLUGIN = {"least_s": 120.0, "images_days": 7, "days_min": 1, "days_max": 60, "keep_last": 2}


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
            "En bas du Résumé, clique sur « Ce n'est pas toi ? », puis choisis le bon joueur parmi les dix. "
            "Tout le débrief est refait de son point de vue : conclusion, bilan, moments clés.",
            "Ton dernier choix devient le pseudo retenu pour les prochaines captures."]},
        {"q": "Et si je n'ai pas joué jungle ?", "a": [
            "La conclusion, le bilan et les moments clés te suivent, toi. Au top, au mid, en ADC et en support, tu as aussi "
            "tes propres étapes et un onglet « Ta lane ». L'onglet de la jungle suit le jungler de ton équipe."]}]}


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
        {"q": "Quand est-ce qu'elle prévient que la capture est moins sûre ?", "a": [
            {"list": [
                "Les icônes sont mal reconnues : qualité sous %s sur 1." % _n(run.LOW_QUALITY),
                "Un champion est vu moins de %s du temps." % _pct(run.LOW_SEEN),
                "L'enregistrement s'arrête plus de %d secondes avant la fin de la partie." % run.PARTIAL_S,
                "La minimap est restée figée. À partir de %s du temps enregistré, le débrief est dit non fiable." % _pct(
                    run.STILL_SHARE)]}]},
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
            "Sinon, elle parle du duo." % (_pts(L.FOCUS_MIN), _n(L.FOCUS_RATIO), _pts(L.FOCUS_MIN)),
            "Si la lecture de la lane montre une autre cause (ganks, l'autre joueur, le duo entier, l'assemblage des champions), "
            "elle parle aussi du duo, sans désigner quelqu'un. Pareil pour quelqu'un qui tombe au moins %s fois en lane en tenant pendant "
            "que l'autre recule." % _n(duo.LEAST),
            "En cas de défaite, si la lane ne permet pas de trancher, elle ne désigne personne non plus. Les chiffres des deux joueurs "
            "restent affichés dessous."]},
        {"q": "Comment sont comptées tes venues sur le poste qui a pesé ?", "a": [
            "Avant %s : un passage en lane au contact d'un adversaire, ou une élimination où tu tombes, tues ou assistes avec un joueur "
            "de cette lane, à moins de %s d'elle, rivière et jungle comprises. Deux actions à moins de %s s font une seule venue. "
            "La même règle sert pour l'autre jungler. L'onglet « Ta jungle », lui, ne compte que les passages sur la lane." % (
                fmt_time(L.LANE_PHASE[1]), _u(duo.RIVER_AREA), _n(mesures.VISIT_GAP))]},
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


def _duo() -> dict:
    D = duo
    start, end = fmt_time(D.WINDOW[0]), fmt_time(D.WINDOW[1])
    known = duo.profiles()
    return {"id": "duobot", "title": "Le duo bot : à cause de quoi la lane s'est perdue", "items": [
        {"q": "Qu'est-ce qui est regardé ?", "a": [
            "Les combats au bot de %s à %s : une mort ou plus à moins de %s de la bot lane, avec au moins un des quatre joueurs du "
            "bot. Des morts à moins de %s d'écart font un seul combat." % (start, end, _u(D.BOT_AREA), _n(story.GAP_FIGHT) + " s"),
            _table(["Ce qui est écrit", "Ce que ça veut dire"], [
                ["Là au début", "Vu à moins de %s du combat dans les %s s avant la première mort" % (_u(D.PRESENT), _n(D.ARRIVE))],
                ["Niveaux", "Ceux du support et de l'ADC des deux côtés. Lus minute par minute, l'écart ne compte que s'il est du même côté "
                            "avant et après"],
                ["Qui s'avance", "La première personne qui gagne %s vers l'adversaire dans les %s s d'avant ; l'autre « suit » en gagnant autant "
                                 "en moins de %s s" % (_u(D.STEP_UP), _n(D.STEP_TIME), _n(D.FOLLOW_TIME))],
                ["Ensuite", "Tourelle, inhibiteur du bot ou dragon pris dans les %s s" % _n(D.AFTER)],
                ["Près du duo", "Quelqu'un d'une autre lane, vu à moins de %s d'un des deux joueurs pendant au moins %s s, ou présent "
                                "dans un combat. Ce n'est pas le même compte que les passages en lane de « Ta jungle »" % (
                                    _u(D.VISIT_NEAR), _n(D.VISIT_STAY))]]),
            "Dans la rivière ou la jungle, jusqu'à %s de la lane, un combat compte aussi si les deux duos y prennent part. Un combat "
            "commencé avant %s se lit jusqu'au bout." % (_u(D.RIVER_AREA), end)]},
        {"q": "À quoi un combat perdu est-il attribué ?", "a": [
            {"list": [
                "Combat perdu : ton équipe y a plus de morts que l'autre. La première mort du duo donne la situation.",
                "Seul devant (support ou ADC) : mort sous une tourelle adverse, ou dans la moitié adverse, %s plus loin que l'autre, "
                "qui est en vie à plus de %s." % (_u(D.AHEAD), _u(D.APART)),
                "Pas « seul devant » : quelqu'un d'une autre lane est avec, le combat est dans la rivière, ou les deux étaient ensemble "
                "dans les %s s d'avant et c'est surtout l'autre qui est parti. Tenir pendant que l'autre recule n'est pas une faute."
                % _n(D.PARTED),
                "Un adversaire d'une autre lane peut-être là, icône cachée : l'appli ne dit pas « seul ».",
                "En infériorité : il y a plus de renforts d'une autre lane en face quand ça commence. Ça passe avant « seul devant », "
                "sauf sous la tourelle.",
                "ADC sans son support : l'ADC tombe dans sa moitié, son support est en vie à plus de %s et ne prend part à rien "
                "ailleurs dans les 30 s autour. Sauf s'il était à la base ou en attente de réapparition dans les %s s d'avant, ou à "
                "moins de %s de ce que son équipe prend. Compte pour %s, et pour le duo entier : l'appli ne sait ni pourquoi l'un "
                "est parti, ni pourquoi l'autre est resté." % (_u(D.APART), _n(D.BACK_FROM_BASE), _u(D.HELPING), _n(D.HALF)),
                "Le duo ensemble : les deux sont là, sous la tourelle adverse ou avec un niveau de retard ou plus.",
                "Sinon : sans cause visible."]}]},
        {"q": "Quand est-ce qu'un verdict sort ?", "a": [
            "Seulement si le bot est perdu ou gagné sur la partie, et si la lane était déjà perdue à %s : %s po de retard pour le duo, "
            "ou %d morts de plus quand l'or n'est pas connu. Il faut alors tout ça à la fois :" % (
                fmt_time(lineup.LANE_PHASE[1]), _n(D.LANE_LOST), D.LANE_DEATHS),
            {"list": [
                "La même situation au moins %s fois (%s si les morts sont déduites de la minimap)." % (_n(D.LEAST), _n(D.LEAST_APPROX)),
                "Dans au moins %s des combats perdus." % _pct(D.SHARE),
                "Au moins %s fois de plus que chez le duo d'en face, et que chez l'autre moitié du duo." % _n(D.MARGIN)]},
            "Quand le bot est gagné, les mêmes règles s'appliquent au duo d'en face.",
            "Si le support finit avec plus de sbires que l'ADC, les rôles sont peut-être inversés : l'appli ne désigne alors "
            "aucun des deux.",
            "Si le support et l'ADC tombent seuls devant à peu près aussi souvent, le verdict est « le duo ». Dans tous les autres "
            "cas : « rien ne permet de trancher ». C'est la réponse la plus fréquente, et c'est voulu."]},
        {"q": "Pourquoi tant de prudence ?", "a": [
            "Deux personnes se partagent la lane. L'appli ne voit ni les sorts, ni les points de vie, ni ce qu'elles se disaient.",
            "En plus, au bot, les icônes se recouvrent souvent. Une icône cachée a une position déduite, qui peut se tromper "
            "d'environ %s. Elle ne sert jamais à dire que quelqu'un était loin, seul ou devant." % _u(1000),
            "Malgré ça, un verdict peut sortir par hasard. La mesure, faite sur des parties fabriquées sans aucune cause, est dans "
            "LISEZMOI.md, « Ce qui a été vérifié »."]},
        {"q": "Comment la draft est-elle prise en compte ?", "a": [
            "Comme un contexte, jamais comme une excuse. Les lignes affichées, et ce qui en fait un signe contre une équipe :",
            _table(["Ligne", "Signe contre l'équipe"], [
                ["Dégâts de l'ADC rapportés à son or", "Moins de %s de ceux de l'autre ADC" % _pct(D.DAMAGE_PER_GOLD)],
                ["Soins, boucliers et contrôle du support", "Moins de %s et de %s de ceux d'en face, avec un ADC à protéger" % (
                    _pct(D.PROTECT_LOW), _pct(D.CC_LOW))],
                ["Dégâts physiques et magiques", "Au moins %s d'un seul type" % _pct(D.ONE_KIND)],
                ["ADC qui dépend de sorts à viser", "Au moins %d champions solides devant en face, selon les profils" % D.FRONT],
                ["Quelqu'un pour tenir devant, ou pour lancer un combat", "Personne dans l'équipe, quelqu'un en face, selon les profils"],
                ["Quelqu'un pour faire tomber les champions solides", "Personne, avec au moins %d champions solides en face" % D.FRONT],
                ["Champions qui atteignent l'ADC", "Au moins %d en face, sans compter leur duo bot, présents dans %s de ses morts ou plus (%d morts au moins)" % (
                    D.DIVERS, _pct(D.DIVE_SHARE), D.DIVE_DEATHS)]]),
            "Le verdict « assemblage des champions » demande %d signes : les dégâts rapportés à l'or, et au moins un signe venu des "
            "profils. Il faut aussi que l'autre équipe en ait un au plus, et qu'aucune cause ne ressorte des combats." % D.DRAFT_SIGNS,
            "Quand la conclusion cite l'ADC et qu'un de ces signes rendait son rôle plus difficile, elle le dit à côté. Un sort raté "
            "ne se voit pas : l'appli ne sépare pas un mauvais choix de champion d'une mauvaise visée."]},
        {"q": "D'où viennent les profils de champions ?", "a": [
            "D'un petit fichier écrit à la main (data/profils.json) : %d champions, avec leur portée, s'ils sont à protéger, s'ils "
            "engagent, protègent, plongent ou tiennent devant, s'ils ciblent ou visent, s'ils comptent contre les champions solides. "
            "Ce sont des choix, pas des chiffres du jeu." % len(known),
            "Un champion absent ne produit aucune phrase, et comparer les deux équipes demande les dix profils. Pour en proposer un autre, ou corriger un profil : une ligne à changer, "
            "expliquée dans CONTRIBUTING.md."]}]}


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


def _epics() -> list[list[str]]:
    out = []
    for o in saison.current().objectives.values():
        out.append([o["article"] or o["nom"], _n(o["poids"])])
        out += [["Le " + o["sortes"][k].lower(), _n(w)] for k, w in o["poids_sortes"].items()]
    return out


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
                ["Une élimination", _n(T.W_KILL)], *_epics(), ["Une tourelle extérieure", _n(b[("tower", "outer")])],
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


def _tale() -> dict:
    R = recit
    return {"id": "story", "title": "La story de ta partie", "items": [
        {"q": "Que raconte-t-elle ?", "a": [
            "Le fil d'une partie en %d écrans au plus, dans l'ordre du temps : un avantage, puis ce que tu en fais. Tu avances "
            "au bouton, aux flèches du clavier ou en glissant le doigt. Rien ne défile tout seul." % R.MOST,
            {"list": [
                "Ton premier tour de jungle contre celui de l'autre jungler, au même camp.",
                "Jusqu'à %d avantages : le premier, le plus gros, le mieux creusé et celui qui a coûté le plus." % R.ADVANTAGES,
                "Ton plus haut, puis ce qui l'a fait fondre, ou le moment qui coûte le plus si tu n'as jamais été devant.",
                "Le point à travailler, montré sur la carte si aucun autre écran ne le montre déjà.",
                "L'objectif le plus lourd et ton meilleur moment.",
                "Ce que tu gardes, ce que tu travailles, et quoi faire la prochaine fois."]},
            "Deux écrans ne montrent jamais la même action : à moins de %s s d'un avantage déjà raconté, on passe. "
            "Un avantage rendu par une mort que la chute de ton avance raconte déjà n'a pas son écran." % _n(R.SAME_TIME)]},
        {"q": "D'où viennent les images ?", "a": [
            "C'est le fond de la minimap filmée dans ton replay, assombri pour que les trajets ressortent. Par-dessus : les portraits "
            "à leur place, le chemin qui mène à l'action, ce qui suit en pointillé, et tes camps numérotés avec leur heure.",
            "Une position que la minimap ne montrait pas reste absente. Rien n'est deviné."]},
        {"q": "Pourquoi ma partie n'a pas de story ?", "a": [
            "Il faut au moins %d écrans. Une partie trop courte, une capture coupée ou un joueur inconnu n'en donnent pas assez."
            % R.LEAST,
            "Sans l'or minute par minute, il manque ton plus haut et la courbe. Si tu ne tenais pas la jungle, il manque tout ce qui "
            "parle des camps et des avantages."]}]}


def _jungle() -> dict:
    J = jungle
    return {"id": "jungle", "title": "Ta jungle : camps, ganks, trajets", "items": [
        {"q": "Quand un camp est-il compté comme fait ?", "a": [
            "Quand le champion reste au moins %s s sur place à côté. Un camp se fait souvent en reculant : hors des lanes, l'arrêt "
            "va au camp présent le plus proche, jusqu'à %s." % (_n(J.CAMP_CLEAR_STAY), _u(J.CAMP_REACH)),
            "La minimap ne montre pas la mort des monstres : c'est une estimation. Un arrêt sur un camp qui vient d'être fait est "
            "écarté. Un petit camp revient après %s, le Bleu et le Rouge après %s." % tuple(
                fmt_time(next(c["respawn"] for c in load_camps() if c["kind"] == kind)) for kind in ("camp", "buff")),
            "Le nombre de monstres tués du bilan, lui, vient du jeu : il est exact."]},
        {"q": "Qu'est-ce qui compte comme un gank ?", "a": [
            {"list": [
                "Un passage en lane avec un adversaire à moins de %s." % _u(J.NEAR),
                "Et l'un de ces cas : une élimination, ta mort, au moins %s s sur place, ou au moins %s s avec un adversaire à "
                "moins de %s." % (_n(J.GANK_MIN_STAY), _n(J.GANK_CLOSE_STAY), _u(J.GANK_CLOSE))]}]},
        {"q": "Que couvre la « phase de lane » ?", "a": [
            "Du début à %s. C'est un repère fixe, le même pour toutes les parties." % fmt_time(J.EARLY_END)]}]}


def _measures() -> dict:
    M = mesures
    until = fmt_time(jungle.EARLY_END)
    return {"id": "mesures", "title": "Tes camps, tes retours, les objectifs : comment on compte", "items": [
        {"q": "Où s'arrête ton premier tour de jungle ?", "a": [
            "Ce sont tes camps enchaînés avec moins de %s s entre deux. Il s'arrête au sixième, ou à la première coupure : une "
            "mort, un retour en base, un trou plus long. Les camps pris chez l'adversaire comptent aussi." % _n(jungle.CLEAR_GAP),
            "Il est comparé à celui de l'autre jungler au même camp : si l'un des deux en saute un, c'est le cinquième contre le "
            "cinquième. Il faut voir les deux icônes au moins %s du temps." % _pct(M.ME_SEEN)]},
        {"q": "Que veut dire « tes camps attendent » ?", "a": [
            "Après ton premier tour et jusqu'à %s, on regarde seconde par seconde combien de tes six camps sont là, à prendre. Le "
            "temps où tu attends de réapparaître ne compte pas." % until,
            "Les camps faits par quelqu'un d'autre que les deux junglers ne se voient pas : le vrai chiffre peut être plus bas."]},
        {"q": "Qu'est-ce qu'un temps creux ?", "a": [
            "Au moins %s s sans camp, sans lane, sans base, sans combat ni objectif, et sans adversaire à moins de %s." % (
                _n(M.IDLE), _u(M.IDLE_ENEMY))]},
        {"q": "Quand es-tu en place pour un objectif ?", "a": [
            {"list": [
                "En place : à moins de %s de la fosse, %s s avant la prise." % (_u(M.PLACE), _n(M.BEFORE)),
                "En retard : tu y es à la prise, pas %s s avant." % _n(M.BEFORE),
                "Loin : ni l'un ni l'autre.",
                "Tu attendais de réapparaître : ta mort tient encore au moment de la prise."]},
            "Si ton icône n'est pas visible à ce moment-là, la page dit qu'elle ne sait pas. Un objectif que personne ne prend "
            "n'apparaît nulle part dans les données.",
            "Des larves prises à égalité, une chacun, ne comptent pour personne."]},
        {"q": "Comment sait-on que l'autre jungler est passé derrière toi ?", "a": [
            "Un allié tombe, et le jeu dit que l'autre jungler l'a tué ou a aidé. Si tu étais à moins de %s dans les %s s d'avant, "
            "et que tu es parti depuis plus de %s s, c'est compté. Les autres cas ne sont pas un reproche." % (
                _u(M.BEHIND_NEAR), _n(M.BEHIND_WINDOW), _n(M.BEHIND_LEFT))]},
        {"q": "Pourquoi certaines mesures manquent-elles ?", "a": [
            "Une partie de moins de %d minutes, une icône trop peu vue, ou un mode de jeu plus rapide (repéré à l'heure du Baron ou "
            "des larves) : dans ces cas on se tait, et la page dit pourquoi." % (M.SHORT // 60)]}]}


def _advantage() -> dict:
    A, I = avance, invasion
    return {"id": "avance", "title": "Ton avance : la prendre, la garder, la creuser", "items": [
        {"q": "Qu'est-ce qu'un avantage ?", "a": [
            {"list": [
                "Ton premier tour fini au moins %d s avant celui de l'autre jungler." % A.CLEAR_AHEAD,
                "Une élimination ou une assistance, un doublé.",
                "Un objectif de ton équipe où tu étais.",
                "Ton avance d'or qui monte d'au moins %s po en trois minutes sans rien de tout ça : tu as mieux farmé." % _n(A.MOVE)]},
            "Deux actions à moins de %s s forment un seul avantage." % _n(A.MERGE)]},
        {"q": "Que veulent dire creusé, gardé et rendu ?", "a": [
            "On regarde les %s minutes qui suivent, avec l'or relevé chaque minute face à l'autre jungler." % _n(A.FOLLOW_UP / 60),
            {"list": [
                "Rendu : l'écart recule d'au moins %s po, ou tu meurs et il recule, ou tu passes de devant à derrière en perdant au "
                "moins %s po." % (_n(A.MOVE), _n(A.SLIP)),
                "Creusé : il grandit d'au moins %s po, ou une nouvelle action paye et il grandit." % _n(A.MOVE),
                "Gardé : entre les deux."]},
            "Si ta mort arrive pendant l'action elle-même, l'avantage n'est jamais dit creusé.",
            "Sans l'or minute par minute, seuls les faits comptent : ta mort, une nouvelle élimination, tes camps."]},
        {"q": "Un avantage rendu, c'est une erreur ?", "a": [
            "Pas forcément. L'écart d'or bouge aussi tout seul d'une minute à l'autre. C'est pour ça qu'une raison n'est donnée que si "
            "un fait précis l'accompagne : une mort, des camps qui attendent, un doublé sans rien prendre ensuite. Sinon, la page "
            "dit qu'elle ne voit pas de cause nette. Un doublé pris avant le premier dragon (%s) n'est jamais compté comme « rien pris » : "
            "il n'y a presque rien à prendre." % fmt_time(avance.TAKE_FROM)]},
        {"q": "Quand l'autre jungler meurt, qu'est-ce qui est regardé ?", "a": [
            "Sa jungle est sans personne jusqu'à son retour. On regarde, avant %s, où tu es à ce moment-là, lesquels de ses six camps sont "
            "sans doute debout, et si tu as le temps d'en faire un (%s s) avant qu'il revienne dessus à pied." % (
                fmt_time(I.LATE), _n(I.CAMP)),
            "C'est dit « occasion laissée » seulement si rien ne l'explique. Ne comptent pas :",
            {"list": [
                "tu es mort aussi, ou tu meurs dans les %s s" % _n(I.DIES),
                "ton équipe a moins de joueurs en vie que l'autre",
                "ses camps sont trop loin, déjà pris, ou gardés par au moins %d adversaires" % I.GUARDED,
                "tu prends autre chose : un objectif, une tourelle, une élimination",
                "tu rentres en base, ou tu fais tes propres camps"]},
            "La minimap ne montre ni ta vie ni tes sorts, et un camp pris sans qu'on le voie passe pour debout. Une occasion laissée est "
            "donc un passage à revoir, pas une faute.",
            "À partir de %d occasions laissées, et plus que de camps pris, c'est le conseil donné quand tout le reste est à égalité : c'est une "
            "façon concrète de passer devant." % K.TIMES]},
        {"q": "Quand es-tu « devant » ?", "a": [
            "À partir de %s po d'avance sur l'autre jungler, %s avant %s, sur deux relevés de suite. Pour l'équipe, la limite est de "
            "%s po." % (_n(A.AHEAD), _n(A.AHEAD_EARLY), fmt_time(A.EARLY), _n(A.TEAM_AHEAD))]},
        {"q": "Et si l'avance fond sans que tu meures ?", "a": [
            "On part de ton plus haut (au moins %s po) et on va jusqu'au moment où la moitié est partie. On compare alors tes monstres "
            "et les siens : sous %s des siens, avec au moins %d de moins, ce sont les camps qui manquent." % (
                _n(A.AHEAD), _pct(A.CAMPS_LESS), A.CAMPS_GAP)]},
        {"q": "Quand « %s » est-elle l'étape à travailler ?" % JUNGLE.NAME["avance"], "a": [
            {"list": [
                "Au moins %d avantages rendus avec un fait précis à côté, et au moins la moitié de tes avantages." % K.TIMES,
                "Ou bien ton plus haut (au moins %s po) fond de moitié, avec un fait précis à côté." % _n(K.LEAD)]},
            "Un avantage pris quand tu es derrière d'au moins %s po, à %s et encore à la fin, ne compte pas : l'écart grandit "
            "tout seul, et ce n'est pas une avance à toi que tu rends. La page dit alors que le premier travail est de rester au "
            "contact." % (_n(K.LEAD), fmt_time(jungle.EARLY_END)),
            "Si l'autre jungler est passé derrière toi, c'est compté dans « %s », pas ici." % JUNGLE.NAME["pister"]]},
        {"q": "Et si tu es devant alors que ton équipe ne l'est pas ?", "a": [
            "La page le dit, avec l'heure : c'est toi qui donnes le rythme. Ce n'est pas un reproche fait à ton équipe, c'est le "
            "moment où ce que tu choisis pèse le plus."]}]}


def _ladder() -> dict:
    X = axes
    until = fmt_time(jungle.EARLY_END)
    rules = {
        "clear": ("L'autre jungler finit au moins %d s avant toi, ou a fait six camps à %s et pas toi, sans que tu sois devant au "
                  "même camp" % (role_jungle.CLEAR_BEHIND, fmt_time(mesures.CLEAR_LIMIT)),
                  "Six camps, au moins %d s avant lui, ou %d s d'avance au cinquième camp" % (role_jungle.CLEAR_SAME, role_jungle.CLEAR_BEHIND)),
        "camps": ("Au moins %s de monstres en moins, et tes camps attendent plus que les siens ou %d temps creux" % (
            _pct(role_jungle.FARM_GAP), role_jungle.IDLE_TIMES),
                  "%s de monstres en plus, ou des camps qui attendent nettement moins" % _pct(role_jungle.FARM_GAP)),
        "ganks": ("Au moins %d passages sans élimination ou où tu meurs avant %s, et %s de tes passages" % (
            role_jungle.GANKS_LEAST, until, _pct(role_jungle.GANKS_BAD)), "Au moins %d passages, la moitié paye" % role_jungle.GANKS_LEAST),
        "vie": ("Au moins %d morts de plus que l'autre jungler, et plus de %d" % (K.DEATHS_GAP, K.DEATHS_FEW),
                "%d de moins, et moins de %d" % (K.DEATHS_GAP, K.DEATHS_MANY)),
        "avance": ("Au moins %d avantages rendus avec un fait précis à côté, ou ton plus haut fond de moitié" % K.TIMES,
                   "La moitié creusés, un tiers rendus au plus"),
        "objectif": ("%d objectifs perdus alors que tu étais loin, en retard, ou que tu attendais de réapparaître" %
                     K.OBJECTIVES_LOST, "En place pour deux objectifs sur trois, et autant de pris que de perdus ; un sur deux suffit si ton équipe en prend "
                     "au moins %d de plus" % K.OBJECTIVES_AHEAD),
        "pister": ("%d fois, il arrive après ton départ et un allié tombe, avant %s" % (role_jungle.BACK_REPEAT, until),
                   "Au moins %d passages, et il ne passe jamais derrière" % role_jungle.GANKS_LEAST)}
    return {"id": "echelle", "title": "Quoi travailler : les sept étapes", "items": [
        {"q": "Quelles sont ces sept étapes ?", "a": [
            _table(["Étape", "À travailler", "Tenue"], [["%d. %s" % (JUNGLE.NUMBER[s], JUNGLE.NAME[s]), *rules[s]] for s in JUNGLE.STEPS]),
            "Entre les deux, l'étape est à égalité. Si la mesure manque, la page dit pourquoi au lieu de deviner."]},
        {"q": "Pourquoi cet ordre ?", "a": [
            "C'est notre choix, pas une vérité mesurée. Une avance vient d'un tour propre et de ganks choisis : sans eux, il "
            "n'y a rien à transformer. Tes morts passent avant l'avance, parce qu'elles sont la première façon de tout rendre. "
            "L'objectif vient après : la première façon d'encaisser, ce sont tes camps et une tourelle.",
            "Les conseils de plusieurs coachs vont dans ce sens (voir « D'où viennent les conseils ? »). Aucun ne prouve où "
            "chacun bloque."]},
        {"q": "Pourquoi un seul axe ?", "a": [
            "Parce qu'on ne travaille bien qu'une chose à la fois. L'étape la plus basse à travailler passe devant ; la "
            "suivante est seulement citée.",
            "Une étape plus haute prend la place si l'écart y est flagrant : au moins %s fois son seuil, %s fois plus que "
            "l'autre, et au moins %d moments datés. Le premier tour, lui, garde toujours sa place." % (
                _n(X.FLAGRANT), _n(X.FLAGRANT_RATIO), X.FLAGRANT_TIMES),
            "Gagner ou perdre ne change rien à ce choix. Et une mort ne compte que dans une étape."]},
        {"q": "Pourquoi « à égalité » n'est pas un compliment ?", "a": [
            "Faire jeu égal avec l'autre jungler, ça tient ton rang, ça ne le fait pas monter. Pour monter, il faut prendre une "
            "avance, l'encaisser, puis recommencer. À égalité partout, la page donne donc quand même un axe, avec le conseil du "
            "niveau au-dessus."]},
        {"q": "Un même problème donne-t-il toujours le même conseil ?", "a": [
            "Non. Pour un dragon perdu, le conseil change selon que tu attendais de réapparaître, que tu étais loin, en "
            "retard, en moins grand nombre, ou en place.",
            "Une raison n'est donnée que si un fait daté la montre. Sinon la page garde le constat, et le conseil est écrit « À "
            "essayer ».",
            "Pour tes morts, il en faut au moins %d pour la même raison, et au moins une sur %d." % (K.TIMES, round(1 / K.DEATHS_SHARE)),
            "Rien à travailler ? L'axe est la première étape à égalité. Si tout est tenu, ou qu'il ne reste qu'un passage de l'autre "
            "jungler derrière toi, la page dit « Réussi cette fois » et donne de quoi aller plus haut."]},
        {"q": "Comment l'axe change-t-il d'une partie à l'autre ?", "a": [
            {"list": [
                "Une étape devient ton travail en cours si elle est à travailler au moins %d fois et dans %s des parties où "
                "elle se mesure, sur les %d dernières." % (X.JOB_HITS, _pct(X.JOB_SHARE), X.WINDOW),
                "La première étape dans ce cas passe d'abord. Une étape suivante ne la remplace que si tu la rates bien plus "
                "souvent : au moins %d points de plus." % round(100 * X.JOB_MORE),
                "Tenue %d fois de suite : acquise, on passe à la suivante." % X.GOAL_STREAK,
                "%d parties sans y arriver : on garde l'étape, on change de conseil." % X.GOAL_TRIES,
                "Pas mesurable %d fois de suite : on change d'étape." % X.GOAL_BLIND]},
            "Tout est recalculé à partir de tes parties, dans l'ordre. En supprimer une peut donc changer la suite."]},
        {"q": "La partie est perdue, est-ce ma faute ?", "a": [
            "La page ne répond pas à cette question, et elle ne désigne personne. Elle dit où la partie se perd, si toi tu es "
            "devant, à égalité ou derrière l'autre jungler (%s po à %s, %s de l'or à la fin), puis ce qui dépend de toi." % (
                _n(X.GOLD_GAP), until, _pct(X.END_GAP)),
            "« Tu étais devant jusqu'à… » demande d'avoir mené au moins %s minutes de suite. L'heure est la fin de ton plus long "
            "passage devant." % _n(X.LED_LEAST / 60),
            "Après %d défaites de suite, elle regarde aussi si tu tiens tête à l'autre jungler, pour ne pas confondre une "
            "série et ton niveau." % X.STREAK_LOSSES]},
        {"q": "Pourquoi rien sur la vision ?", "a": [
            "Le replay ne montre pas où sont posées les balises. On montre seulement combien de balises de contrôle tu as "
            "achetées, quand un objectif part alors que tu étais en place."]},
        {"q": "Pourquoi l'autre jungler est-il parfois absent ?", "a": [
            "Son icône doit être vue au moins %s du temps avant %s. En dessous, on ne dit rien de son trajet, et rien de son "
            "premier tour." % (_pct(role_jungle.RIVAL_SEEN), until)]},
        {"q": "Que veut dire « environ » ?", "a": [
            "Le chiffre vient des positions filmées sur la minimap. Il est juste à quelques secondes près, pas à la seconde. "
            "C'est pour ça que moins de %d s d'écart au premier tour compte comme la même vitesse." % role_jungle.CLEAR_SAME]},
        {"q": "Pourquoi jamais pendant une partie ?", "a": [
            "Parce que ce serait jouer à ta place. L'appli se tait pendant que tu joues : tout se lit après."]}]}


def _lane() -> dict:
    L, M, B, V = role_lane, lane, role_adc, role_support
    until = fmt_time(jungle.EARLY_END)
    rules = {
        "farm": ("Au moins %s de sbires en moins à %s, et au moins %d" % (_pct(L.FARM_GAP), until, L.FARM_LEAST), "Autant en plus"),
        "lane": ("Au moins %d morts dans ta lane avant %s, et plus qu'en face" % (L.FALLS, until), "Aucune, ou moins qu'en face"),
        "decale": ("Au moins %d départs sans élimination ou où tu meurs, et %s de tes départs" % (L.ROAMS_LEAST, _pct(L.ROAMS_BAD)),
                   "Au moins %d départs, la moitié paye" % L.ROAMS_LEAST),
        "vie": ("Au moins %d morts de plus qu'en face, et plus de %d" % (K.DEATHS_GAP, K.DEATHS_FEW), "%d de moins, et moins de %d" % (K.DEATHS_GAP, K.DEATHS_MANY)),
        "avance": ("Comme en jungle, avec les sbires à la place des camps", "Comme en jungle"),
        "objectif": ("Comme en jungle", "Comme en jungle"),
        "suivre": ("%d fois, la lane se vide en face, un de tes alliés tombe et tu n'y es pas" % L.LEFT_REPEAT, "Ça n'arrive jamais"),
        "poids": ("Au moins %s de dégâts en moins pour 1\u202f000 po gagnés" % _pct(1 - B.HITS_LESS), "Au moins %s de plus" % _pct(B.HITS_MORE - 1)),
        "adc": ("%d fois, ton ADC tombe dans la lane avant %s pendant que tu es loin, et plus souvent qu'en face" % (V.ALONE, until), "Ça n'arrive jamais"),
        "vision": ("Un score de vision plus bas d'au moins %s, et d'au moins %d points" % (_pct(V.VISION_GAP), V.VISION_LEAST), "Autant en plus")}
    steps = lambda R: _table(["Étape", "À travailler", "Tenue"], [["%d. %s" % (R.NUMBER[s], R.NAME[s]), *rules[s]] for s in R.STEPS])      # noqa: E731
    return {"id": "lane", "title": "Si tu joues en lane : top, mid, ADC ou support", "items": [
        {"q": "Quelles sont les étapes du mid ?", "a": [
            steps(MID), "Tu es comparé au mid d'en face, dans la même partie. Le choix de l'axe et son suivi sont les mêmes qu'en jungle."]},
        {"q": "Et celles du top ?", "a": [
            steps(TOP), "Les mesures sont celles du mid, les conseils sont ceux du top. Un dragon joué loin de toi avant %s ne t'est pas reproché : il "
            "est à l'autre bout de la carte." % until]},
        {"q": "Et celles de l'ADC ?", "a": [
            steps(ADC), "Une lane à deux contre deux : quand une mort vient du duo d'en face, l'appli le dit, sans choisir entre les deux.",
            "Les larves et le héraut joués loin de toi avant %s ne te sont pas reprochés." % until]},
        {"q": "Et celles du support ?", "a": [
            steps(SUPPORT), "Tu n'as pas de sbires à prendre : l'appli ne compare jamais ceux d'un support.",
            "Les larves et le héraut joués loin de toi avant %s ne te sont pas reprochés." % until]},
        {"q": "Comment tes sbires sont-ils comptés ?", "a": [
            "Avec le relevé minute par minute gardé par le client du jeu. Il compte aussi les monstres de la jungle.",
            "Sans lui, il reste les données du replay, qui ne montent que de 10 en 10. Un écart ne compte alors qu'à partir de %d." % L.FARM_ROUGH,
            "Le jeu ne dit ni quels sbires tu rates, ni où en est la vague. La page ne le devine pas : si tu passes autant de temps en lane que "
            "l'autre avec moins de sbires, elle dit seulement qu'ils étaient à ta portée.",
            "Si tu y passes moins de temps, elle calcule combien de sbires ce temps représente, au rythme de l'autre. C'est donné comme la raison "
            "seulement si ça explique au moins %s de l'écart." % _pct(L.THERE_SHARE)]},
        {"q": "Quand es-tu « en lane » ?", "a": [
            "Quand ton icône est à moins de %s du milieu de la lane, en vie et hors de la base, entre %s et %s." % (_u(M.WIDE), fmt_time(M.START), until),
            "Une mort est « après la rivière » à partir d'environ %s au-delà du milieu." % _u(M.FORWARD)]},
        {"q": "Qu'est-ce qu'un départ ?", "a": [
            "Au moins %d s hors de ta lane, près d'un adversaire d'une autre lane (%s) ou avec une élimination au bout." % (M.AWAY_LEAST, _u(M.NEAR)),
            "Un départ pour un dragon, des larves ou un héraut ne compte pas ici : il se juge avec les objectifs.",
            "« Une vague perdue » veut dire au moins %d sbires d'écart de plus avec la personne d'en face, autour du départ. C'est mesuré à la minute "
            "près, et seulement avec le relevé du client." % L.ROAM_COST,
            "Pour un support, l'appli regarde à la place si son ADC tombe dans la lane pendant ce temps."]},
        {"q": "ADC : comment tes dégâts sont-ils comparés ?", "a": [
            "Avec plus d'or, on fait plus de dégâts. L'appli compare donc les dégâts pour 1\u202f000 po gagnés, sur toute la partie.",
            "Certains champions en font moins que d'autres par nature, surtout ceux qui aident leur équipe autrement. Regarde donc si ça revient "
            "d'une partie à l'autre, plutôt qu'une seule fois."]},
        {"q": "Support : quand ton ADC tombe « sans toi » ?", "a": [
            "Quand ton icône est vue à au moins %s de lui, et que rien ne l'explique. Ne comptent pas :" % _u(duo.APART),
            {"list": ["tu attends de réapparaître, ou tu es en base",
                      "tu en reviens depuis moins de %s s" % _n(duo.BACK_FROM_BASE),
                      "tu aides à une élimination ou à un objectif dans les 30 s autour",
                      "ta position n'est pas lue sur la minimap"]},
            "Ce n'est pas la preuve d'une faute : l'ADC a pu rester trop loin devant. C'est un passage à revoir."]},
        {"q": "D'où viennent ces conseils ?", "a": [
            "Des mêmes idées que plusieurs guides connus (Mobalytics, Dignitas, Dodge.gg, WeCoach, games.gg) : pousser sa vague avant de partir ou de "
            "rentrer, signaler un départ plutôt que suivre à l'aveugle, pousser à l'opposé de l'objectif au top, taper la personne la plus proche en "
            "ADC, garder une balise de contrôle sur la carte en support. Les seuils et l'ordre des étapes sont les nôtres."]}]}


def _level() -> dict:
    X = axes
    return {"id": "niveau", "title": "D'où vient mon niveau ?", "items": [
        {"q": "Comment le niveau d'un conseil est-il choisi ?", "a": [
            "D'abord d'après tes parties, étape par étape, s'il y en a au moins %d où elle se mesure sur les %d dernières :" % (
                X.LEVEL_GAMES, X.WINDOW),
            {"list": [
                "à travailler dans plus de %s d'entre elles : le conseil le plus simple ;" % _pct(X.LEVEL_LOW),
                "dans un tiers au moins : le conseil du milieu ;",
                "moins souvent : le conseil le plus poussé."]},
            "Sinon, d'après le rang que tu as choisi sur le site, si tu en as choisi un. Sinon, le plus simple."]},
        {"q": "Mon rang change-t-il ce qu'on me reproche ?", "a": [
            "Non. Il ne change que la façon de dire le conseil, jamais les seuils ni l'axe. Il n'est pas deviné non plus : le "
            "replay ne le donne pas."]},
        {"q": "Pourquoi il n'y a pas de moyenne de mon rang ?", "a": [
            "Parce que nous n'en avons aucune de sûre. Les chiffres trouvés changent selon la source, le champion et la façon de "
            "compter. Tu es donc comparé à la personne qui tient ton rôle en face, et à toi-même."]},
        {"q": "Pourquoi le site ne connaît pas mon pseudo ?", "a": [
            "Il n'en a pas besoin : l'appli lui envoie les champions et les mesures, jamais les pseudos. C'est aussi pour ça "
            "que ton rang se choisit à la main."]}]}


def _origins() -> dict:
    return {"id": "conseils", "title": "D'où viennent les conseils ?", "items": [
        {"q": "Sur quoi s'appuient-ils ?", "a": [
            "Sur ce que disent des coachs et des guides connus. Ce sont leurs avis : rien ici n'est mesuré sur toi, et les "
            "seuils de cette page sont les nôtres.",
            _table(["Source", "Ce qu'elle dit", "Ce que nous en faisons"], [
                ["Wiki officiel de League of Legends", "Les heures d'apparition et de retour des camps et des objectifs",
                 "Savoir quand un camp t'attend, et l'heure du prochain dragon"],
                ["Fogbreak", "Un ordre d'étapes selon le rang : le tour de jungle, puis les objectifs, puis l'autre jungler",
                 "L'ordre de nos sept étapes"],
                ["PerryJG et Fogbreak", "Un objectif se prépare environ une minute avant", "Regarder où tu es avant la prise"],
                ["Rift Kingdom", "Suivre l'autre jungler, savoir où il va", "L'étape « %s »" % JUNGLE.NAME["pister"]],
                ["eXyu", "Régler d'abord son tour, puis arrêter de trop ganker", "Le premier tour et les camps avant les ganks"],
                ["MrBridge", "Le farm et la vision d'abord, puis moins mourir et jouer les dragons",
                 "Les camps et les morts avant les objectifs"]])]},
        {"q": "Pourquoi aucun chiffre de ces sources ?", "a": [
            "Parce que nous ne pouvons pas vérifier comment ils ont été comptés. Leurs idées servent à écrire les conseils, "
            "pas à te noter."]}]}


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
                "Par défaut, seules comptent les parties du rôle que tu joues le plus. Avec « Tous les rôles », les constats propres à la "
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
        {"q": "D'où vient « À travailler en premier » ?", "a": [
            "C'est l'étape que tu travailles, la même que sur le résumé de tes parties. Elle est choisie à un seul endroit, avec "
            "les sept étapes expliquées plus haut.",
            "Elle tient compte de toutes tes parties en jungle, même quand la page n'en montre qu'un champion."]},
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


def _brief() -> dict:
    B, S, X = brief, style, axes
    until = fmt_time(jungle.EARLY_END)
    order = ", ".join(B.LABEL[k].lower() for k in B.DOMAINS)
    share = lambda v: {2 / 3.0: "deux moments sur trois", 0.5: "un moment sur deux"}.get(v, _pct(v) + " des moments")  # noqa: E731
    return {"id": "bref", "title": "Le résumé à lire entre deux parties", "items": [
        {"q": "Que contient-il, et d'où ça vient ?", "a": [
            {"list": [
                "Ce qui a fait la partie, un point réussi, un point raté, et un objectif pour la suivante. %d mots au plus : à peu "
                "près %d secondes de lecture." % (B.MAX_WORDS, round(B.MAX_WORDS * 60 / B.WORDS_PER_MINUTE)),
                "Le premier jet n'utilise que les chiffres de fin contenus dans le fichier du replay. La version complète le remplace "
                "quand l'analyse est finie.",
                "Seules tes parties terminées comptent. L'appli ne lit ni la draft ni la partie en cours."]}]},
        {"q": "Quand un point est-il réussi ou raté ?", "a": [
            "Quand l'écart avec la personne qui tient ton rôle en face est assez grand. Ces écarts sont plus larges que ceux du bilan : "
            "le résumé ne parle que de ce qui se voit.",
            _table(["Domaine", "Ce qui est comparé", "Écart qu'il faut"], [
                [B.LABEL["farm"], "Monstres de jungle ; sbires et monstres par minute dans les autres rôles", _pct(B.FARM_GAP)],
                [B.LABEL["presence"], "Participation aux éliminations. À partir de %s, jamais ratée ; sous %s, jamais réussie" % (
                    _pct(B.PRESENCE_FINE), _pct(B.PRESENCE_LOW)), "%d points" % round(100 * B.PRESENCE_GAP)],
                [B.LABEL["objectives"], "Dégâts aux objectifs", _pct(B.OBJECTIVES_GAP)],
                [B.LABEL["deaths"], "Nombre de morts, si le jeu le donne. Jusqu'à %d, jamais raté ; à partir de %d, jamais réussi" % (
                    B.DEATHS_FEW, B.DEATHS_MANY), "%d morts" % B.DEATHS_GAP],
                [B.LABEL["vision"], "Score de vision par minute", _pct(B.VISION_GAP)],
                [B.LABEL["gold"], "Or à %s, sinon or par minute. À égalité, garder trop d'or en poche %d fois compte comme raté" % (
                    until, B.UNSPENT_BAD), "%s po, sinon %s" % (_n(B.GOLD_GAP), _pct(B.GOLD_RATE_GAP))],
                [B.LABEL["macro"], "Où tu es aux moments clés (voir plus bas)", "–"]]),
            "Le farm et l'or ne sont pas jugés pour un support."]},
        {"q": "Que veut dire « macro » ici ?", "a": [
            "Être au bon endroit aux moments clés : combats, objectifs et tourelles, gagnés ou perdus. L'appli ne mesure rien d'autre "
            "sous ce mot.",
            {"list": [
                "Réussie : tu es sur place dans au moins %s." % share(B.MACRO_THERE),
                "Ratée : tu es trop loin pour intervenir (plus de %s s de trajet) dans au moins %s." % (
                    _n(story.ETA_CLOSE), share(B.MACRO_FAR)),
                "Il faut au moins %d moments où ta position est connue. Ceux où tu attends de réapparaître ne comptent pas : ils "
                "relèvent de la mort d'avant." % B.MACRO_LEAST,
                "Hors jungle, seuls les moments perdus après %s comptent, et la macro n'est jamais dite réussie : ces moments-là ne "
                "suffisent pas pour le dire." % until]},
            "Être loin n'est pas toujours une erreur : tu prenais peut-être autre chose. Le débrief montre où tu étais."]},
        {"q": "Que veut dire « d'habitude » ?", "a": [
            "Tes %d dernières parties dans le même rôle, sans celle-ci. Il en faut au moins %d où le domaine se mesure ; en dessous, "
            "l'appli le dit et ne compare pas." % (B.WINDOW, S.MIN_GAMES),
            "Un domaine est ton point fort s'il est réussi dans au moins %s de ces parties et dans au moins %d d'entre elles. Il est "
            "ton point faible s'il est raté aussi souvent. Sinon, le résumé donne seulement le compte." % (_pct(S.OFTEN), S.LEAST_HITS),
            "La page « Style de jeu » regarde toutes tes parties avec une marge plus fine : elle peut donc être plus nuancée."]},
        {"q": "Comment choisit-il le point réussi et le point raté ?", "a": [
            {"list": [
                "Celui où l'écart est le plus grand par rapport au seuil (%s fois le seuil au plus)." % _n(B.SEVERITY_MAX),
                "À écart voisin, ce qui sort de tes habitudes passe devant : un point faible réussi, un point fort raté. Un point "
                "faible qui revient aussi, et le domaine de ton objectif s'il est raté.",
                "« Macro » et « ganks et présence » mesurent presque la même chose : jamais l'un en réussi et l'autre en raté.",
                "À égalité : %s." % order,
                "Si aucun chiffre ne ressort, le résumé donne un moment précis de la partie, avec son heure."]}]},
        {"q": "Comment raconte-t-il la partie ?", "a": [
            {"list": [
                "Une équipe mène à partir de %s po d'avance qu'elle ne reperd plus. Passé %s de la partie, ça s'est joué sur la "
                "fin." % (_n(B.LEAD), _pct(B.LATE)),
                "« Partie serrée » : aucune équipe n'a jamais eu %s po d'avance." % _n(B.LEAD),
                "Une partie est retournée si l'équipe qui gagne a eu au moins %s po de retard." % _n(lineup.THROW),
                "Sans l'or minute par minute, l'appli compte les moments clés gagnés et perdus, dans l'ordre : il en faut %d de plus "
                "d'un côté. Si l'or de la fin dit le contraire, c'est lui qui compte." % B.BALANCE,
                "« Tu as fait ta part » : au moins %d points réussis de plus que de ratés, dans une défaite. L'inverse dans une "
                "victoire : elle vient surtout de ton équipe." % B.CLEARLY]},
            "Ce sont des constats. Le résumé ne dit pas qu'une chose a causé l'autre, et il ne désigne jamais un coéquipier dans une "
            "défaite."]},
        {"q": "Pourquoi ce que je travaille ne change-t-il pas à chaque partie ?", "a": [
            "Parce qu'on ne travaille bien qu'une chose à la fois. En jungle, c'est une des sept étapes : elle reste jusqu'à ce que "
            "tu l'aies tenue %d fois de suite. Au bout de %d parties sans y arriver, l'étape reste et le conseil change. Si elle ne "
            "se mesure plus dans %d parties de suite, on passe à une autre." % (X.GOAL_STREAK, X.GOAL_TRIES, X.GOAL_BLIND),
            "Dans un autre rôle, c'est un objectif plus simple : le point que tu rates le plus souvent dans tes %d dernières "
            "parties. Il change quand tu l'as tenu %d fois de suite, ou après %d parties sans y arriver." % (
                B.WINDOW, B.GOAL_STREAK, B.GOAL_TRIES),
            "Tout est recalculé à partir de tes parties, dans l'ordre. Si tu en supprimes ou en ajoutes une ancienne, ça peut donc "
            "changer."]},
        {"q": "Et une partie très courte ?", "a": [
            "Sous %d minutes, elle ne donne ni point réussi, ni point raté, et l'objectif ne bouge pas. Sous %d minutes, elle est "
            "dite rapide." % (S.MIN_LENGTH // 60, B.QUICK // 60)]},
        {"q": "Et si l'enregistrement s'est arrêté avant la fin ?", "a": [
            "Le résumé le dit. Les chiffres de fin restent ceux de toute la partie, et l'écart d'or aussi si la lecture du client est "
            "activée. Le reste (moments clés, macro) ne porte que sur ce qui est enregistré.",
            "Ce qui demande de tout voir, comme les morts isolées ou l'or gardé en poche, n'est alors pas mesuré. Sous %d minutes "
            "enregistrées, la partie ne compte pas dans tes habitudes." % (S.MIN_LENGTH // 60)]}]}


def _chain() -> dict:
    least = PLUGIN["least_s"] // 60
    return {"id": "enchaine", "title": "Le mode « J'enchaîne »", "items": [
        {"q": "À quoi sert-il ?", "a": [
            "À lire ton résumé pendant la file et la draft de la partie suivante. Il est éteint tant que tu ne l'allumes pas sur "
            "l'accueil. Trois gestes :",
            {"list": [
                "télécharge le replay depuis l'écran de fin de partie : le premier jet s'affiche tout de suite ;",
                "lance ce replay dans le client : l'enregistrement démarre tout seul ;",
                "laisse la minimap visible jusqu'à la fin : le résumé complet remplace le premier jet."]}]},
        {"q": "Qu'est-ce qui ne démarre jamais tout seul ?", "a": [
            {"list": [
                "une vraie partie ;",
                "un replay qui était déjà là quand tu as allumé le mode, ou déjà enregistré ;",
                "un replay dont l'appli ne sait pas à quel fichier il correspond. Elle écrit alors pourquoi."]},
            "L'appli ne pilote jamais le client : c'est toi qui télécharges, lances et relances."]},
        {"q": "Et si ma partie commence avant la fin de l'enregistrement ?", "a": [
            "L'appli s'arrête d'enregistrer et garde ce qu'elle a, s'il y a au moins %d minutes de jeu. Le résumé dit jusqu'où il va. "
            "C'est pareil si tu fermes le replay en route, même pour une capture lancée à la main." % least,
            "Pendant la partie, l'appli se tait : ni notification, ni son, ni page qui s'ouvre, ni envoi vers ton site. Elle ne lit "
            "ni la draft ni la partie, et passe en priorité basse. Tout reprend à ton retour."]}]}


def _data() -> dict:
    return {"id": "donnees", "title": "Tes images et ton site", "items": [
        {"q": "Combien de temps les images filmées sont-elles gardées ?", "a": [
            "%d jours si tu ne changes rien (de %d à %d, au choix sur l'accueil de l'appli), et jamais pour plus de %d débriefs à "
            "la fois. Elles ne quittent pas ton Mac." % (
                PLUGIN["images_days"], PLUGIN["days_min"], PLUGIN["days_max"], PLUGIN["keep_last"]),
            "Le débrief, lui, reste jusqu'à ce que tu le supprimes. Sans les images, l'analyse se relance encore depuis les "
            "trajets. Pour refaire la reconnaissance des champions, il faut relancer le replay et le capturer à nouveau."]},
        {"q": "Que reçoit mon site, si j'en ai un ?", "a": [
            {"list": [
                "Il reçoit : ce que la capture a mesuré (trajets, événements, or, objets, chiffres de fin), le fond de carte, les portraits "
                "des champions et le numéro de la partie. C'est lui qui en fait le débrief.",
                "Il ne reçoit jamais : les images filmées, la capture de ton écran, les pseudos (ni le tien, ni les autres)."]},
            "Le numéro sert à reconnaître une partie déjà envoyée. Il suffit aussi à retrouver cette partie chez Riot, avec les "
            "pseudos des dix joueurs : ne donne pas une copie de ton site à n'importe qui.",
            "Rien ne part tant que tu n'as pas relié l'appli à ton site."]},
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
    return {"sections": [_identity(), _sources(), _conclusion(), _duels(), _duo(), _deaths(), _board(), _moments(), _tale(), _jungle(),
                         _measures(), _ladder(), _advantage(), _lane(), _level(), _origins(),
                         _gold(), _brief(), _chain(), _style(), _data(), _limits()]}
