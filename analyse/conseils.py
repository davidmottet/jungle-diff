"""Les conseils : pour chaque étape, chaque cause mesurée et chaque niveau, une phrase à essayer ; et toutes les phrases des axes.

Rien ne se décide ici : `axes.py` choisit l'étape, la cause et le niveau, puis demande les mots. Un même symptôme (un dragon
perdu, par exemple) a donc autant de conseils que de causes possibles.

Les phrases disent ce qui est mesuré, avec l'heure. Quand une position filmée sert, elles écrivent « environ ».
"""
from __future__ import annotations

from .geo import fmt_time
from .story import _join, _pl, _po, _que

LEVELS = ("debuter", "consolider", "pro")
#: les étapes dans l'ordre : identifiant, nom à l'écran, question, onglet qui le prouve
LADDER = (
    ("clear", "Ton premier tour", "Tu finis tes six camps vite et sans trou ?", "jungle"),
    ("camps", "Garder ta jungle en route", "Tes camps attendent-ils pendant que tu fais autre chose ?", "jungle"),
    ("ganks", "Choisir tes ganks", "Tes passages en lane rapportent-ils plus que les camps laissés ?", "jungle"),
    ("vie", "Rester en vie", "Tes morts sont-elles évitables, et que coûtent-elles ?", "moments"),
    ("avance", "Transformer ton avance", "Une fois devant, tu creuses ou tu rends ?", "or"),
    ("objectif", "Être là pour l'objectif", "En vie et en place une minute avant ?", "moments"),
    ("pister", "Suivre l'autre jungler", "Il arrive après toi : l'avais-tu en tête ?", "jungle"),
)
STEPS = tuple(r[0] for r in LADDER)
NAME = {r[0]: r[1] for r in LADDER}
NUMBER = {r[0]: i + 1 for i, r in enumerate(LADDER)}
TAB = {r[0]: r[3] for r in LADDER}

#: CONSEILS[étape][cause] : une phrase par niveau, dans l'ordre de LEVELS. L'ordre des causes départage les égalités.
CONSEILS = {
    "clear": {
        "trou": ("Lance l'outil d'entraînement, fais tes six camps deux fois avant de jouer. Un seul but : le même ordre à "
                 "chaque fois.",
                 "Quand un camp n'a presque plus de vie, commence à marcher vers le suivant.",
                 "Choisis ton dernier camp près de la lane où tu veux être à 3:10."),
        "interrompu": ("Finis tes six camps avant de regarder une lane.",
                       "N'interromps ton tour que pour une élimination presque sûre.",
                       "Avant de commencer, choisis après quel camp tu pourras passer en lane."),
        "mort_avant": ("Pars du côté où personne ne t'attend, et garde le Châtiment pour le deuxième gros camp.",
                       "Regarde qui manque en lane avant d'entrer au troisième camp.",
                       "Change de côté dès que l'autre équipe se montre à l'entrée."),
        "lent": ("Frappe toujours le gros monstre d'abord, sans t'arrêter de marcher.",
                 "Attaque, recule d'un pas, attaque : le camp te suit vers le prochain.",
                 "Compare ton Châtiment et l'ordre des sorts avec un tour d'un joueur de ton champion."),
    },
    "camps": {
        "creux": ("Tu ne sais pas quoi faire ? Va au camp le plus proche qui est revenu.",
                  "Finis un camp en sachant déjà lequel est le suivant.",
                  "Pendant que tu fais un camp, décide déjà des deux choses que tu feras après."),
        "retour": ("Avant de rentrer, demande-toi : un camp revient-il pendant que je suis en base ?",
                   "Rentre juste après avoir vidé un côté, pas au milieu.",
                   "Un petit camp revient 2:15 après sa mort : va en base pendant ce temps, pas après."),
        "ganks_trop": ("Si tes camps sont là, fais-les, sauf si l'élimination est presque sûre.",
                       "Un passage en lane par tour de jungle, pas deux de suite.",
                       "Passe en lane sur ton chemin, jamais à l'opposé du prochain camp."),
        "cote": ("Alterne : un tour en commençant en haut, le suivant en bas.",
                 "Quand un côté est vide, traverse par la rivière en regardant la lane du milieu.",
                 "L'autre équipe prend tes camps d'un côté ? Prends les siens de l'autre."),
    },
    "ganks": {
        "camps_laisses": ("Tes camps d'abord. Va en lane quand ta jungle est vide.",
                          "Compare : deux camps sûrs, ou une élimination possible ?",
                          "Fais le camp qui est sur le chemin, puis va en lane."),
        "trop_longtemps": ("Rien ne s'ouvre en 10 secondes ? Repars vers un camp.",
                           "Entre en lane sur un signe : l'adversaire vient d'utiliser un sort important, ou s'est trop avancé.",
                           "Fais-toi voir. L'adversaire recule ? Repars : ta lane respire déjà."),
        "meme_lane": ("Change de lane après deux passages sans rien.",
                      "Choisis la lane où un gank est possible, pas la plus proche.",
                      "Va sur la lane où ton allié peut immobiliser l'adversaire avant toi."),
        "suivi": None,                             # le conseil est celui de « pister » (voir `advice`)
        "inconnue": ("Revois ces passages : l'adversaire avait-il encore de quoi fuir ?",) * 3,
    },
    "vie": {
        "seul": ("Personne à côté de toi ? N'entre pas dans une zone que tu ne vois pas.",
                 "Avant d'entrer chez l'autre équipe, compte ceux que tu vois : s'il en manque trois, attends.",
                 "En combat, laisse ton équipe commencer, puis arrive par un autre côté."),
        "tourelle": ("Sous leur tourelle, c'est non, sauf si tu ressors en vie à coup sûr.",
                     "Dis-toi avant qui prend les coups de la tourelle.",
                     "Attaquez à deux : quand la tourelle te vise, sors et laisse l'autre finir."),
        "or": ("Plus de 1\u202f000 po ? Rentre avant le prochain combat.",
               "Après chaque avantage, va dépenser ton or avant le prochain combat.",
               "Va acheter assez tôt pour être sur place une minute avant l'objectif."),
        "premier": ("Attends que l'autre équipe vise un allié, puis arrive une seconde après.",
                    "Rejoins le combat quand l'adversaire a déjà utilisé ses sorts importants.",
                    "Laisse le combat commencer, puis arrive par le côté."),
    },
    "avance": {
        "mort_or": ("Après un doublé : rentre et dépense, tout de suite.",
                    "Va acheter avant de repartir te battre : ton or ne sert qu'une fois dépensé.",
                    "Pousse la vague avec ton équipe, puis rentrez ensemble."),
        "mort": ("Tu viens de gagner ? Pas de deuxième combat. Va à tes camps.",
                 "Regarde avec Tab dans combien de temps les morts reviennent. C'est bientôt ? Pars.",
                 "Reste là où ton équipe voit et peut te rejoindre."),
        "rien_pris": ("Après un doublé, prends quelque chose qui reste : dragon, tourelle, ou leurs camps.",
                      "Avant la fin du combat, choisis déjà quoi prendre : une tourelle, le dragon ou leurs camps.",
                      "Prends l'objectif, puis leurs camps du même côté."),
        "ganks_sans": ("Un gank a payé : retourne d'abord à tes camps.",
                       "Un avantage, un tour de jungle, puis le prochain gank.",
                       "Reviens là où l'adversaire n'a plus ses sorts."),
        "camps": ("Un avantage pris, c'est le moment de reprendre tous tes camps.",
                  "Après chaque avantage, refais tous tes camps : c'est ce qui agrandit l'écart.",
                  "Prends aussi ses camps du côté où il vient de mourir."),
        "creux": ("Pas d'idée ? Va au camp le plus proche.",
                  "Décide la suite pendant que tu reviens de la base.",
                  "Prends aussi ses camps du côté où il vient de mourir."),
        "objectif_contre": ("Après un avantage en haut, regarde l'heure du dragon.",
                            "Après un avantage, va du côté où le prochain objectif apparaît.",
                            "L'autre équipe prend l'objectif en bas ? Prends une tourelle ou des camps en haut."),
        "equipe": ("Aide la lane qui tient encore, pas celle qui est déjà perdue.",
                   "Passe deux fois sur la même lane, pour qu'un allié prenne vraiment l'avantage.",
                   "Regroupe-toi avec la personne la plus en avance."),
        "chez_lui": ("Leur jungler meurt ? Prends son camp le plus proche, puis repars.",
                     "Leur jungler meurt ? Regarde avec Tab quand il revient, et prends un ou deux camps chez lui.",
                     "Il meurt d'un côté ? Prends ses camps de ce côté, et pose une balise avant de repartir."),
        "inconnue": ("Ça repart ici sans cause nette. Revois ce passage.",) * 3,
    },
    "objectif": {
        "mort": ("À partir de là, plus de combat : attends que l'objectif apparaisse.",
                 "Va acheter plus tôt, pour être sur place une minute avant l'objectif.",
                 "Un allié meurt juste avant ? Laisse l'objectif et prends une tourelle ou des camps ailleurs."),
        "retard": ("Pars 60 secondes avant, même si un camp reste.",
                   "Fais tes derniers camps du côté où l'objectif va apparaître.",
                   "Sois à la rivière avant eux, et attends-les."),
        "loin": ("Mets l'heure du prochain dragon dans ta tête : 5 minutes après le dernier.",
                 "Commence ta jungle loin de l'objectif, et finis-la juste à côté.",
                 "Trop loin pour arriver à temps ? Prends une tourelle ou des camps là où tu es."),
        "inferieur": ("À 4 contre 5, laisse l'objectif et prends des camps.",
                      "Compte les joueurs en vie avant d'y aller. À moins nombreux, prends autre chose ailleurs.",
                      "Reste tout près sans te battre : l'autre équipe hésite, et tes alliés reviennent."),
        "place_perdu": ("Achète une balise de contrôle et pose-la dans la rivière une minute avant.",
                        "Pose ta balise, enlève la leur, et commence l'objectif seulement après.",
                        "Pose ta balise, recule hors de vue, puis reviens par un autre côté."),
    },
    "pister": {
        "reparti": ("En quittant une lane, dis à ton allié de reculer : l'autre jungler peut encore arriver.",
                    "Il est plus lent que toi ? Il arrive donc après. Reste 10 s de plus, à couvert, ou fais reculer ta lane.",
                    "Reste à couvert avec ton allié : l'autre jungler arrivera seul contre vous deux."),
        "meme_cote": ("À 3:00, ouvre Tab : son nombre de monstres te dit s'il a fini sa jungle.",
                      "Demande-toi : où l'ai-je vu en dernier, et vers où allait-il ?",
                      "Tu le vois en haut ? Va en bas, ou prends ses camps pendant ce temps."),
    },
}
#: le conseil d'une étape quand aucune cause ne ressort : la première ligne de son tableau. Pour l'avance, celle qui creuse.
GENERAL = {"clear": "trou", "camps": "creux", "ganks": "camps_laisses", "vie": "seul", "avance": "camps", "objectif": "retard",
           "pister": "reparti"}

SMALL = 0.05                 # monstres : en dessous de 5 % d'écart, « presque autant »
#: le titre de l'axe : ce qu'il y a à faire, en quelques mots
TITLES = {
    "clear": {"trou": "Enchaîne tes camps sans trou", "interrompu": "Finis ton tour avant d'aller en lane",
              "mort_avant": "Finis ton premier tour en vie", "lent": "Va plus vite sur chaque camp",
              None: "Un premier tour plus rapide"},
    "camps": {"creux": "Enchaîne : un camp, puis le suivant", "retour": "Choisis le moment de rentrer",
              "ganks_trop": "Tes camps avant les lanes", "cote": "Ne laisse pas un côté dormir",
              None: "Garde ta jungle en route"},
    "ganks": {"camps_laisses": "Vide ta jungle avant la lane", "trop_longtemps": "Reste moins longtemps en lane",
              "meme_lane": "Change de lane", "suivi": "L'autre jungler passe après toi", "inconnue": "Choisis mieux tes ganks",
              None: "Choisis mieux tes ganks"},
    "vie": {"seul": "Reste près d'un allié", "tourelle": "Laisse leur tourelle tranquille",
            "or": "Dépense avant de te battre", "premier": "Laisse un allié commencer le combat", None: "Reste en vie"},
    "avance": {"mort_or": "Après un avantage, rentre dépenser", "mort": "Après un avantage, pas de deuxième combat",
               "rien_pris": "Après un doublé, prends quelque chose", "ganks_sans": "Après un gank qui paye, tes camps",
               "camps": "Après un avantage, retourne à tes camps", "creux": "Après un avantage, enchaîne",
               "objectif_contre": "Joue ton avantage du côté de l'objectif", "equipe": "Donne ton avantage à ton équipe",
               "chez_lui": "Quand leur jungler meurt, prends ses camps",
               "inconnue": "Revois où ça repart", None: "Encaisse tes avantages"},
    "objectif": {"mort": "Sois en vie une minute avant l'objectif", "retard": "Pars plus tôt vers l'objectif",
                 "loin": "Prépare le prochain objectif", "inferieur": "En moins grand nombre, laisse l'objectif",
                 "place_perdu": "Prépare la rivière avant l'objectif", None: "Sois là pour l'objectif"},
    "pister": {"reparti": "L'autre jungler passe après toi", "meme_cote": "Garde l'autre jungler en tête",
               None: "Garde l'autre jungler en tête"},
}
EVEN_TITLES = {"clear": "À égalité sur le premier tour", "camps": "À égalité sur les camps",
               "ganks": "Choisis encore mieux tes ganks",
               "vie": "À égalité sur les morts", "avance": "Des avantages gardés, pas encore creusés",
               "objectif": "À égalité sur les objectifs", "pister": "Un seul retour derrière toi"}
MORE = "Pour aller plus haut"
AHEAD_OBJECTIVES = "Ton équipe prend les objectifs, arrive plus tôt"
#: rien à corriger : ce qui est réussi, dit comme tel. Le conseil qui suit s'appelle MORE
HELD_TITLES = {"clear": "Ton premier tour est bon", "camps": "Ta jungle tourne", "ganks": "Tes ganks rapportent",
               "vie": "Tu restes en vie", "avance": "Tu transformes ton avance", "objectif": "Les objectifs sont pour vous",
               "pister": "L'autre jungler ne te suit pas"}
#: les mêmes, quand rien n'est net sans qu'il y ait égalité
UNEVEN_TITLES = {"camps": "Moins de monstres que l'autre jungler", "vie": "Pas d'écart net sur les morts",
                 "objectif": "Sois là avant le prochain objectif"}
HOLDS = "Ça tient ton rang, ça ne le fait pas monter."
WARDS = "Le replay ne montre pas où sont les balises. On sait seulement que tu en as acheté %s de contrôle sur la partie."
WARDS_UNKNOWN = "Le replay ne montre pas où sont les balises."
REFERRAL = "Un avantage repart aussi quand l'autre jungler passe derrière toi : c'est compté dans « %s »." % NAME["pister"]

LANE_AT = {"top": "en haut", "mid": "au milieu", "bot": "en bas"}
RESULT = {"elimination": "avec une élimination", "assistance": "avec une assistance",
          "echange": "un échange, une mort de chaque côté", "mort": "tu y meurs", "sans": "sans élimination"}
OBJECTIVE = {"Dragon": "dragon", "Horde": "larves", "Herald": "héraut", "Baron": "baron", "Atakhan": "Atakhan"}
STATE_AT = {"mort": "tu attendais de réapparaître", "retard": "tu arrives trop tard", "loin": "tu étais loin",
            "place": "tu étais en place", "inconnu": "ta position n'est pas connue"}
ADVANTAGE = {"clear": "premier tour plus rapide", "kill": "élimination", "double": "doublé", "objectif": "objectif pris",
             "farm": "plus de camps que l'autre jungler"}
VERDICT = {"creuse": "creusé", "garde": "gardé", "rendu": "rendu", "inconnu": "suite inconnue"}
#: ce qui va avec une avance rendue, dit comme un constat
LOST_WITH = {
    "mort_or": "tu meurs avec ton or en poche", "mort": "tu meurs juste après", "rien_pris": "rien n'est pris ensuite",
    "ganks_sans": "tu enchaînes des passages sans élimination", "camps": "tes camps attendent",
    "creux": "tu passes du temps sans camp ni combat", "objectif_contre": "l'objectif se joue loin de toi",
    "equipe": "ton équipe recule ailleurs"}

SILENT = {
    "role": "Les axes n'existent que pour la jungle.",
    "ancienne": "Cette partie a été lue avec une ancienne version : les étapes ne s'y mesurent pas.",
    "trop_court": "Moins de 10 minutes de jeu : trop court pour mesurer cette étape.",
    "coupe": "L'enregistrement est coupé ou figé pendant ce passage : on ne dit rien.",
    "rythme": "Cette partie suit un rythme plus rapide que la normale : le retour des camps ne se compte pas pareil.",
    "trop_peu_vu": "Ton icône n'est pas assez visible sur la minimap de cette partie : on ne dit rien de tes camps.",
    "camps_differents": "Les deux premiers tours ne se comparent pas dans cette partie.",
    "sans_farm": "Le nombre de monstres et l'attente de tes camps manquent dans cette partie.",
    "peu_de_passages": "Trop peu de passages en lane pour en dire quelque chose.",
    "sans_morts": "Le nombre exact de morts n'est pas connu pour cette partie.",
    "sans_evenements": "Les éliminations et les objectifs manquent : tes avantages ne se suivent pas.",
    "sans_avantage": "Aucun avantage pris face à {foe} : il faut d'abord en prendre un, avec les étapes 1 à 3.",
    "deja_derriere": "Tes avantages arrivent quand {foe} est déjà devant : le premier travail est de rester au contact, avec les "
                     "étapes 1 à 3.",
    "un_avantage": "Un seul avantage à suivre : trop peu pour en dire quelque chose.",
    "peu_objectifs": "Trop peu d'objectifs où ta position est connue.",
    "illisible": "Cette mesure n'a pas pu être lue.",
}


# ---------------------------------------------------------------------------
# Petits outils
# ---------------------------------------------------------------------------

def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def foe_name(name: str | None) -> str:
    return name or "l'autre jungler"


def ordinal(n: int) -> str:
    return "1er" if n == 1 else "%de" % n


def about(seconds: float) -> str:
    """« environ 45 s », « environ 6 min »."""
    return "environ %d s" % seconds if seconds < 120 else "environ %d min" % round(seconds / 60.0)


def camps_wait(n: int) -> str:
    return "un camp t'attend" if n == 1 else "%d camps t'attendent" % n


def advice(step: str, cause: str | None, level: str) -> str:
    """Le conseil d'une cause à ce niveau. Cause inconnue ou absente : le conseil général de l'étape."""
    if step == "ganks" and cause == "suivi":
        step, cause = "pister", "reparti"
    rows = CONSEILS[step].get(cause or "") or CONSEILS[step][GENERAL[step]]
    return rows[LEVELS.index(level) if level in LEVELS else 0]


def title(step: str, cause: str | None, state: str, facts: dict | None = None) -> str:
    if state == "egal" and not cause:
        f = facts or {}
        uneven = f.get("behind") if step == "camps" else abs(f.get("mine", 0) - f.get("theirs", 0)) > 1 if step == "vie" else \
            f.get("lost", 0) > f.get("taken", 0) + 1 if step == "objectif" else False
        if step == "objectif" and f.get("ahead"):
            return AHEAD_OBJECTIVES
        return UNEVEN_TITLES[step] if uneven else EVEN_TITLES[step]
    return TITLES[step].get(cause) or TITLES[step][None]


def silent(step: str, why: str | None, foe: str | None) -> str:
    if why == "rival_non_vu":
        return "%s n'est pas assez visible sur la minimap de cette partie : on ne dit rien de son %s." % (
            cap(foe_name(foe)), "premier tour" if step == "clear" else "trajet")
    return SILENT.get(why or "", SILENT["illisible"]).format(foe=foe_name(foe))


# ---------------------------------------------------------------------------
# Le constat d'une étape : une ou deux phrases, d'après les chiffres de `axes.states`
# ---------------------------------------------------------------------------

def say(step: str, row: dict, foe: str | None = None, win: bool | None = None) -> str:
    """`row` : l'état rendu par `axes.states`. `win` : pour une avance rendue dans une partie gagnée."""
    if row["state"] == "muet":
        return silent(step, row.get("why"), foe)
    f = row["facts"]
    f = dict(f, n=(f.get("per") or {}).get(row["cause"], 0))       # combien de fois cette cause-là est vue
    return _say_avance(row, f, foe_name(foe), win) if step == "avance" else _SAY[step](row, f, foe_name(foe))


def _say_clear(row: dict, f: dict, foe: str) -> str:
    gap, state = f["gap"], row["state"]
    if state == "rate":
        text = "À 4:00, %s a fait six camps, pas toi." % foe if f["late"] else \
            "Au %s camp, %s a environ %d s d'avance sur toi." % (ordinal(f["at"]), foe, gap) if f["at"] else \
            "%s finit son premier tour environ %d s avant toi." % (cap(foe), gap)
        more = {"trou": "Ton plus long trajet sans camp dure environ %d s." % (f["hole"] or 0),
                "interrompu": "Ton tour s'arrête après %s, pour %s sans élimination." % (
                    _pl(f["count"] or 0, "camp", "camps"), "une lane" if f["stopped"] == "lane" else "un combat"),
                "mort_avant": "Tu meurs avant la fin de ton tour.",
                "lent": "Pas de trou, mais chaque camp te prend plus de temps."}.get(row["cause"] or "")
        return text + (" " + more if more else "")
    if state == "tenu":
        if gap is None:
            return "Tu fais six camps avant 4:00%s." % (
                ", pas encore %s" % foe if f["rival_count"] and f["rival_done"] is False else "")
        return "Tu finis ton premier tour à %s, environ %d s avant %s." % (fmt_time(f["end"]), -gap, foe) \
            if not f["at"] else "Au %s camp, tu as environ %d s d'avance sur %s." % (ordinal(f["at"]), -gap, foe)
    if gap is not None and gap >= 10:
        return "Environ %d s de retard sur %s au premier tour : c'est peu, moins d'un camp." % (gap, foe)
    if gap is not None and gap <= -10:
        return "Environ %d s d'avance sur %s, mais sans finir tes six camps." % (-gap, foe)
    return "Même vitesse %s sur le premier tour." % _que(foe)


def _waiting(f: dict, foe: str) -> str | None:
    """« environ 5 min, contre 3 », si les deux nombres se distinguent."""
    if f["wait"] is None or f["rival_wait"] is None:
        return None
    a, b = round(f["wait"] / 60.0), round(f["rival_wait"] / 60.0)
    if a == b:
        return None
    return "environ %d min avant %s, contre %d pour %s" % (a, fmt_time(f["until"]), b, foe)


def farm_when(f: dict) -> str:
    """Quand le nombre de monstres est relevé. Entre 13:00 et 14:00 de jeu, le résumé ne dit pas lequel des deux relevés sert."""
    return "sur toute la partie" if f["whole"] else "à %s" % fmt_time(f["when"]) if f["when"] else "en début de partie"


def _monsters(f: dict, foe: str) -> str | None:
    if not f["farm"]:
        return None
    return "%s %s, contre %d pour %s" % (_pl(int(f["farm"][0]), "monstre", "monstres"), farm_when(f), f["farm"][1], foe)


def _say_camps(row: dict, f: dict, foe: str) -> str:
    wait, farm = _waiting(f, foe), _monsters(f, foe)
    if row["state"] == "rate":
        if not f["sure"]:
            return cap(farm or "") + "."
        text = "Tes camps attendent %s." % wait if wait and f["wait"] > f["rival_wait"] else cap(farm or "") + "."
        more = {"creux": "%d fois, tu passes du temps sans rien faire alors qu'un camp est là." % f["n"],
                "retour": "%d fois, au moins deux camps reviennent pendant que tu rentres." % f["n"],
                "ganks_trop": "%d passages en lane sans élimination, pendant que des camps attendent." % f["n"],
                "cote": "Le côté %s attend deux fois plus que l'autre." % ("du haut" if f["side"] == "top" else "du bas")}
        return text + (" " + more[row["cause"]] if row["cause"] else "")
    if row["state"] == "tenu":
        if f["ratio"] is not None and f["ratio"] > 0 and farm and f["ahead"]:
            return "Ta jungle tourne : %s." % farm
        return "Tes camps attendent moins que ceux de l'autre jungler%s." % (" : " + wait if wait else "")
    if f["ratio"] is None:
        return "Tes camps attendent %s." % wait if wait else "Tes camps attendent autant que ceux de l'autre jungler."
    if f["behind"]:
        return "%s. Mais tes camps n'attendent pas nettement plus que les siens." % cap(farm)
    if f["ratio"] < -SMALL:
        return "Un peu moins de monstres %s : %d contre %d. L'écart se fera sur le tour d'après." % (
            _que(foe), f["farm"][0], f["farm"][1])
    much = "Autant" if f["farm"][0] == f["farm"][1] else "Un peu plus" if f["ratio"] > SMALL else "À peu près autant"
    return "%s de monstres %s : %d contre %d. C'est propre. L'écart se fera sur le tour d'après." % (
        much, _que(foe), f["farm"][0], f["farm"][1])


def _say_ganks(row: dict, f: dict, foe: str) -> str:
    if row["state"] == "rate":
        text = "%s passages en lane finissent sans élimination%s." % (
            "Tes %d" % f["all"] if f["bad"] == f["all"] else "%d de tes %d" % (f["bad"], f["all"]),
            ", avec des camps qui attendent" if row["cause"] == "camps_laisses" else "")
        more = {"trop_longtemps": "%d fois, tu restes plus de 25 s sur place." % f["n"],
                "meme_lane": "%d fois, c'est la même lane, %s." % (f["n"], LANE_AT.get(f["lane"] or "", "")),
                "suivi": "%d fois, %s arrive après ton départ et un allié tombe." % (f["n"], foe)}.get(row["cause"] or "")
        return text + (" " + more if more else "")
    if row["state"] == "tenu":
        return "%d de tes %d passages en lane rapportent une élimination." % (f["paid"], f["all"])
    if not f["paid"]:
        return "Aucun de tes %d passages en lane n'a vraiment payé." % f["all"]
    return "%d %s sur %d %s payé. Choisis-en un de moins, et mieux." % (
        f["paid"], "passage" if f["paid"] < 2 else "passages", f["all"], "a" if f["paid"] < 2 else "ont")


def _deaths(n: int) -> str:
    return _pl(n, "mort", "morts") if n else "Aucune mort"


def _say_vie(row: dict, f: dict, foe: str) -> str:
    a, b = f["mine"], f["theirs"]
    end = "contre %s pour %s" % (b or "aucune", foe)
    if row["state"] == "rate":
        more = {"seul": ", dont %d sans allié à côté" % f["n"], "tourelle": ", dont %d sous leurs tourelles" % f["n"],
                "or": ", dont %d avec au moins 1\u202f000 po en poche" % f["n"],
                "premier": ", dont %d en tombant avant les autres" % f["n"]}.get(row["cause"] or "", "")
        return "%s, %s%s." % (_deaths(a), end, more)
    if row["state"] == "tenu":
        return "%s%s, %s." % (_deaths(a), " seulement" if a else "", end)
    if f["elsewhere"]:
        return "%s, %s. Presque toutes suivent un avantage ou font manquer un objectif." % (_deaths(a), end)
    return "Autant de morts %s : %d." % (_que(foe), a) if a == b else "%s, %s." % (_deaths(a), end)


def _of(n: int, whole: int, many: str) -> str:
    """« Tes 3 avantages » si tous y passent, sinon « 3 avantages sur 5 »."""
    return "Tes %d %s" % (n, many) if n == whole else "%d %s sur %d" % (n, many, whole)


def _say_avance(row: dict, f: dict, foe: str, win: bool | None = None) -> str:
    lead = _descent_text(f, foe) if f["descent"] else None
    lone = bool(f["peak"] and f["peak"][3])        # toi devant, ton équipe non
    if row["state"] == "rate":
        when = LOST_WITH.get(row["cause"] or "")
        if _melts(row, f):
            return _descent_text(f, foe, lone) + (" : %s." % when if when else ".")
        text = "%s sont rendus dans les 3 minutes." % _of(f["lost"], f["all"], "avantages")
        if win:
            text = "Même en gagnant, %s%s" % (text[0].lower(), text[1:])
        if when:
            often = "À chaque fois" if f["n"] >= f["lost"] else "Le plus souvent" if 2 * f["n"] > f["lost"] else \
                "%d fois" % f["n"] if f["n"] > 1 else "Une fois"
            text += " %s, %s." % (often, when)
        return (carry(f["peak"]) + " " if lone else "") + text
    if row["state"] == "tenu":
        return "Sur %s, %s et %s." % (_pl(f["all"], "avantage pris", "avantages pris"),
                                      "%d creusé%s" % (f["dug"], "s" if f["dug"] > 1 else "") if f["dug"] else "aucun creusé",
                                      "%d rendu%s" % (f["lost"], "s" if f["lost"] > 1 else "") if f["lost"] else "aucun rendu")
    if row["cause"] == "chez_lui":
        n, all_ = f["left"], f["left"] + f["taken"]
        return "%s meurt et un de ses camps est sans doute à ta portée : %s." % (
            cap(foe), "%d fois, et tu n'y vas jamais" % n if n == all_ else "%d fois sur %d, tu n'y vas pas" % (n, all_))
    if row["cause"] == "inconnue":
        return lead + ", sans cause nette." if f["by"] == "descente" and lead else \
            "%s repartent dans les 3 minutes, sans cause nette." % _of(f["lost"], f["all"], "avantages")
    if 3 * f["lost"] > f["all"]:
        return "%s sur %d repart%s dans les 3 minutes : pas assez pour en faire une habitude." % (
            _pl(f["lost"], "avantage", "avantages"), f["all"], "" if f["lost"] < 2 else "ent")
    return "Tu prends l'avantage et tu le gardes, tu ne le creuses pas encore."


def _melts(row: dict, f: dict) -> bool:
    """La phrase raconte la descente après ton plus haut, et non la liste des avantages rendus."""
    return bool(f["descent"]) and f["by"] == "descente" and row["cause"] in (None, "inconnue", f["descent"][4])


def _descent_text(f: dict, foe: str, lone: bool = False) -> str:
    t0, t1, g0, g1 = f["descent"][:4]
    team = " et ton équipe est %s : c'est toi qui donnes le rythme" % _team_is(f["peak"]) if lone else ""
    return "À %s, tu as %s po d'avance sur %s%s. À %s, %s" % (
        fmt_time(t0), _po(g0), foe, team, fmt_time(t1), "il en reste %s" % _po(g1) if g1 > 0 else "il n'en reste rien")


def carry(peak: list) -> str:
    """Toi devant, ton équipe non : c'est le moment où tu peux donner le rythme."""
    return "À %s, tu es devant et ton équipe est %s : c'est toi qui donnes le rythme." % (
        fmt_time(peak[0]), _team_is(peak))


def _team_is(peak: list) -> str:
    return "derrière" if (peak[2] or 0) <= -1000 else "à égalité"


def _say_objectif(row: dict, f: dict, foe: str) -> str:
    if row["state"] == "rate":
        if max(f["per"].values()) < 2:
            return "%s objectifs perdus : tu n'étais pas en place à temps, chaque fois pour une autre raison." % (
                "Les %d" % f["lost"] if f["bad"] == f["lost"] else "%d des %d" % (f["bad"], f["lost"]))
        kind, t, state = f["first"][row["cause"]]
        now = {"inferieur": "tu y étais, avec une personne de moins",
               "place_perdu": "tu étais en place, et c'est perdu quand même"}
        what = now.get(row["cause"] or "") or STATE_AT[state]
        return "%s de %s : %s. C'est le cas pour %s objectifs perdus." % (
            cap(OBJECTIVE.get(kind, "objectif")), fmt_time(t), what,
            "les %d" % f["n"] if f["n"] == f["lost"] else "%d des %d" % (f["n"], f["lost"]))
    if f.get("ahead"):
        score = "%s pour ton équipe, %s pour l'autre." % (_pl(f["taken"], "objectif", "objectifs"), f["lost"] or "aucun")
        if f.get("shared"):
            score = score[:-1] + ", des larves partagées."
        return score + (" Tu es en place à temps pour %d sur %d." % (f["there"], f["known"]) if row["state"] == "tenu" else
                        " Mais tu n'es en place à temps que pour %d sur %d." % (f["there"], f["known"]) if f["there"] else
                        " Mais tu n'es jamais en place à temps.")
    if row["state"] == "tenu":
        return "En place pour %d des %d objectifs." % (f["there"], f["known"])
    if row["cause"] == "place_perdu":
        return "%d objectifs perdus alors que tu étais en place, en vie et à égalité." % f["n"]
    if row["cause"] == "inferieur":
        return "%d objectifs perdus alors que tu étais là, avec une personne de moins en vie." % f["n"]
    if f["taken"] == f["lost"]:
        return "%s chacun. Pour prendre le prochain, sois sur place une minute avant." % _pl(f["taken"], "objectif", "objectifs")
    return "%s pour ton équipe, %d pour l'autre. Pour prendre le prochain, sois sur place une minute avant." % (
        _pl(f["taken"], "objectif", "objectifs") if f["taken"] else "Aucun objectif", f["lost"])


def _say_pister(row: dict, f: dict, foe: str) -> str:
    if row["state"] == "rate":
        return "%d fois, %s arrive après ton départ et un allié tombe." % (f["back"], foe)
    if row["state"] == "tenu":
        return "%d passages en lane, et %s ne passe jamais juste après toi." % (f["passes"], foe)
    return "Une seule fois, %s arrive après ton départ : c'est un moment, pas une habitude." % foe


_SAY = {"clear": _say_clear, "camps": _say_camps, "ganks": _say_ganks, "vie": _say_vie,
        "objectif": _say_objectif, "pister": _say_pister}


# ---------------------------------------------------------------------------
# Un moment : « heure, fait : ce qui a suivi »
# ---------------------------------------------------------------------------

def moment(e: dict, foe: str | None = None) -> str:
    """`e` : un événement daté de `axes.states` (sa clé `kind` dit lequel), complété si possible par l'analyse."""
    foe, at = foe_name(foe), fmt_time(e["t"])
    kind = e["kind"]
    if kind == "clear":
        gap = e.get("gap")
        if gap is None:
            return "%s, fin de ton premier tour : %s." % (at, _pl(e.get("count") or 0, "camp fait", "camps faits"))
        return "%s, fin de ton premier tour : %s%s." % (
            at, "au %s camp, " % ordinal(e["at"]) if e.get("at") else "", "à la même vitesse %s" % _que(foe) if abs(gap) < 10 else
            "environ %d s %s %s" % (abs(gap), "après" if gap > 0 else "avant", foe))
    if kind == "creux":
        return "%s, environ %d s sans camp ni combat%s." % (at, e["dur"], " : " + camps_wait(e["up"]) if e["up"] else "")
    if kind == "retour":
        return "%s, retour en base : %d camps reviennent pendant ce temps." % (at, e["missed"])
    if kind == "attente":
        return "%s, %s %s : %s d'attente." % (at, e["name"], LANE_AT.get(e["side"], ""), about(e["dur"]))
    if kind == "gank":
        tail = "%s arrive environ %d s après ton départ" % (foe, e["after"]) if e.get("after") else \
            camps_wait(e["up"]) if e["up"] else "environ %d s sur place" % e["dur"] if e["dur"] > 25 else None
        return "%s, gank %s : %s%s." % (at, LANE_AT.get(e["lane"], ""), RESULT.get(e["result"], ""), ", " + tail if tail else "")
    if kind == "mort":
        parts = [say for ok, say in ((e.get("alone"), "sans allié à côté"), (e.get("tower"), "sous leur tourelle"),
                                     (e.get("gold"), "avec au moins 1\u202f000 po en poche"),
                                     (e.get("first"), "avant les autres")) if ok]
        return "%s, tu meurs%s." % (at, " : " + _join(parts[:2]) if parts else "")
    if kind == "avantage":
        what = e.get("label") or ADVANTAGE.get(e["from"], "avantage")
        then = {"mort_or": "tu meurs%s avec ton or en poche", "mort": "tu meurs%s"}.get(e["cause"] or "")
        if then:
            then = then % (" à " + fmt_time(e["died"]) if e.get("died") else " dans les 3 minutes")
        then = then or {"rien_pris": "rien de pris ensuite", "ganks_sans": "puis des passages sans élimination",
                        "camps": "puis tes camps attendent", "creux": "puis du temps sans camp ni combat",
                        "objectif_contre": "puis un objectif part loin de toi",
                        "equipe": "puis ton équipe recule ailleurs"}.get(e["cause"] or "")
        verdict = "avantage " + VERDICT[e["verdict"]] if e["verdict"] != "inconnu" else VERDICT["inconnu"]
        return "%s, %s : %s." % (at, what, then or verdict)
    if kind == "chez_lui":
        what = _join(e["camps"][:2]) if e.get("camps") else "un de ses camps"
        return "%s, %s meurt : %s %s sans doute là, tu n'y vas pas." % (at, foe, what, "sont" if len(e.get("camps") or []) > 1 else "est")
    if kind == "pic":
        text = "%s, ton plus haut : +%s po" % (at, _po(e["gold"]))
        return text + (", %s à %s." % ("il en reste %s" % _po(e["left"]) if e["left"] > 0 else "plus rien", fmt_time(e["until"]))
                       if e.get("until") else ".")
    if kind == "objectif":
        what = cap(OBJECTIVE.get(e["type"], "objectif")) if e["type"] == "Atakhan" else OBJECTIVE.get(e["type"], "objectif")
        say = "tu étais là, à %d contre %d" % (e["us"], e["them"]) if e["state"] == "place" and e["us"] is not None \
            and e["them"] is not None and e["us"] < e["them"] else STATE_AT[e["state"]]
        return "%s, %s %s : %s." % (at, what, "pour ton équipe" if e["ours"] else "pour l'autre équipe", say)
    victim = e.get("victim") or "un allié"
    late = " environ %d s après ton départ" % e["left"] if e.get("left") else " après ton départ"
    return "%s, %s arrive%s : %s tombe%s." % (at, foe, late, victim, " " + LANE_AT[e["lane"]] if e.get("lane") in LANE_AT else "")
