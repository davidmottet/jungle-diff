"""Le jungler : sept étapes, du premier tour à l'autre jungler, avec leurs seuils, leurs conseils et leurs mots."""
from __future__ import annotations

from .. import avance, geo, invasion, mesures, saison
from ..conseils import LANE_AT, RESULT, about, camps_wait, cap, ordinal
from ..geo import fmt_time
from ..jungle import EARLY_END
from ..story import _join, _pl, _que
from .commun import (
    NO_ADVANTAGE, TIMES, UNSEEN, Role, _at, _back, _block, _blocked, _mute, _ratio, _row, _rows,
    _top, _why)

# Étape 1 : le premier tour (secondes d'écart avec l'autre jungler)
CLEAR_SAME = 10              # la mesure est juste à 3 à 5 s près : en dessous de 10 s, c'est la même vitesse
CLEAR_BEHIND = 15            # à peu près un camp
CLEAR_UNDONE = 1.5           # ampleur, quand l'autre a ses six camps à 4:00 et pas toi
HOLE = 12                    # un trajet plus long que ça entre deux camps est un trou
SLOW = 1.2                   # des camps 1,2 fois plus longs que les siens
# Étape 2 : les camps
FARM_GAP = 0.15              # écart de monstres
STAND_LESS, STAND_MORE = 0.85, 1.15          # part du temps où tes camps attendent, face à la sienne
IDLE_LEAST, IDLE_TIMES = 25, 2
BACK_CAMPS, BACK_TIMES = 2, 2
CAMP_GANKS = 3               # passages sans élimination pendant que des camps attendent
ONE_SOURCE = 1.5             # farm de fin seul, sans rien pour confirmer : l'ampleur ne va pas plus haut
# Étape 3 : les passages en lane avant 14:00
GANKS_LEAST = 3
GANKS_BAD = 0.6              # part de passages sans élimination ou où tu meurs
GANKS_PAID = 0.5
GANK_UP = 2                  # camps qui attendent quand tu entres en lane
GANK_LONG = 25
# Étape 7 : l'autre jungler
RIVAL_SEEN = mesures.RIVAL_SEEN
BACK_REPEAT = 2
LANES = ("top", "mid", "bot")
_T = (0, 36000)              # une heure de la partie, en secondes
SMALL = 0.05                 # monstres : en dessous de 5 % d'écart, « presque autant »


def _early_ganks(mes: dict) -> list[list]:
    return [r for r in _rows(mes, "ganks", 5) if r[0] < EARLY_END]


def _gank(r: list, **more) -> dict:
    return dict({"t": r[0], "kind": "gank", "lane": r[1], "result": r[2], "up": r[3] or 0, "dur": round(r[4] or 0)}, **more)


class Jungle(Role):
    role, foe, sector = "JUNGLE", "l'autre jungler", "jungle"
    LADDER = (
        ("clear", "Ton premier tour", "Tu finis tes six camps vite et sans trou ?", "jungle"),
        ("camps", "Garder ta jungle en route", "Tes camps attendent-ils pendant que tu fais autre chose ?", "jungle"),
        ("ganks", "Choisir tes ganks", "Tes passages en lane rapportent-ils plus que les camps laissés ?", "jungle"),
        ("vie", "Rester en vie", "Tes morts sont-elles évitables, et que coûtent-elles ?", "moments"),
        ("avance", "Transformer ton avance", "Une fois devant, tu creuses ou tu rends ?", "or"),
        ("objectif", "Être là pour l'objectif", "En vie et en place une minute avant ?", "moments"),
        ("pister", "Suivre l'autre jungler", "Il arrive après toi : l'avais-tu en tête ?", "jungle"),
    )
    JUDGES = (("clear", "_clear"), ("camps", "_camps"), ("pister", "_track"), ("ganks", "_ganks"),
              ("objectif", "_objective"), ("avance", "_advantage"), ("vie", "_alive"))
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
            "suivi": None,                         # le conseil est celui de « pister » (voir `advice`)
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
    GENERAL = {"clear": "trou", "camps": "creux", "ganks": "camps_laisses", "vie": "seul", "avance": "camps", "objectif": "retard",
               "pister": "reparti"}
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
    HELD_TITLES = {"clear": "Ton premier tour est bon", "camps": "Ta jungle tourne", "ganks": "Tes ganks rapportent",
                   "vie": "Tu restes en vie", "avance": "Tu transformes ton avance", "objectif": "Les objectifs sont pour vous",
                   "pister": "L'autre jungler ne te suit pas"}
    UNEVEN_TITLES = {"camps": "Moins de monstres que l'autre jungler", "vie": "Pas d'écart net sur les morts",
                     "objectif": "Sois là avant le prochain objectif"}
    LOST_WITH = {
        "mort_or": "tu meurs avec ton or en poche", "mort": "tu meurs juste après", "rien_pris": "rien n'est pris ensuite",
        "ganks_sans": "tu enchaînes des passages sans élimination", "camps": "tes camps attendent",
        "creux": "tu passes du temps sans camp ni combat", "objectif_contre": "l'objectif se joue loin de toi",
        "equipe": "ton équipe recule ailleurs"}
    THEN = {"rien_pris": "rien de pris ensuite", "ganks_sans": "puis des passages sans élimination",
            "camps": "puis tes camps attendent", "creux": "puis du temps sans camp ni combat",
            "objectif_contre": "puis un objectif part loin de toi", "equipe": "puis ton équipe recule ailleurs"}
    ADVANTAGE = {"clear": "premier tour plus rapide", "kill": "élimination", "double": "doublé", "objectif": "objectif pris",
                 "farm": "plus de camps que l'autre jungler"}
    SCENES = dict(Role.SCENES, clear="clear", creux="creux", retour="creux", attente="creux", gank="gank", chez_lui="invasion",
                  derriere="derriere")
    ALONE = ("clear", "pic")
    SOLID, MINOR = ("clear",), ("pister",)
    OTHER = {"pister": "meme_cote"}              # « ganks » renvoie déjà à « pister » : pas deux fois le même conseil
    UNSEEN_OF = {"clear": "premier tour"}
    MONSTERS = "Monstres"
    STORY_AFTER = {"ganks_sans": "Ensuite, des ganks sans élimination", "camps": "Moins de monstres que {foe} ensuite",
                   "creux": "Ensuite, du temps sans camp ni combat"}
    STORY_TURN = {"camps": "Puis tes camps attendent.", "ganks_sans": "Puis des ganks sans élimination."}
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
    REFERRAL = "Un avantage repart aussi quand l'autre jungler passe derrière toi : c'est compté dans « %s »." % "Suivre l'autre jungler"

    def _clear(self, mes: dict, d: dict, _done: dict) -> dict:
        row = mes.get("clear")
        if _blocked(mes) or not row:
            return _mute(_blocked(mes) or "trop_peu_vu")
        end, count, done, r_end, r_count, r_done, gap, hole, stopped, at, mine, theirs = (list(row) + [None] * 12)[:12]
        told = _why(mes, "clear")                      # pourquoi les deux tours ne se comparent pas
        if stopped == "capture" or told == "coupe":
            return _mute("coupe")
        if end is None or count is None:
            return _mute("trop_peu_vu")
        facts = {"end": end, "count": count, "rival_count": r_count, "rival_done": r_done, "gap": gap, "hole": hole,
                 "stopped": stopped, "rival_end": r_end, "late": False, "at": at if count != r_count else None}
        event = [{"t": end, "kind": "clear", "gap": gap, "count": count, "at": facts["at"]}]
        # Ton icône trop peu vue : un tour qui paraît incomplet ne prouve rien.
        if gap is None and (told or _why(mes, "camps")) in UNSEEN:
            return _mute(told or _why(mes, "camps"))
        # Devant au même camp : s'arrêter là est un choix, pas un tour raté. Mourir avant la fin, si.
        ahead = gap is not None and gap <= -CLEAR_SAME and not (stopped == "mort" and count < mesures.FULL)
        late = done is False and r_done is True and not ahead and (gap is not None or abs(count - (r_count or 0)) > 1)
        behind = gap is not None and gap >= CLEAR_BEHIND
        if behind or late:
            facts["late"] = not behind
            paid = any(r[2] in ("elimination", "assistance", "echange") and r[0] <= end + 60 for r in _rows(mes, "ganks", 5))
            slow = mine is not None and theirs is not None and hole is not None and hole <= HOLE and mine > SLOW * theirs
            proven = [c for c, ok in (
                ("mort_avant", stopped == "mort" and count < mesures.FULL),
                ("interrompu", stopped in ("lane", "combat") and count < mesures.FULL and not paid),
                ("trou", hole is not None and hole > HOLE),
                ("lent", slow)) if ok]
            return _row("rate", max(gap / float(CLEAR_BEHIND) if behind else 0.0, CLEAR_UNDONE if late else 0.0),
                        proven[0] if proven else None, event, causes=proven, **facts)
        if gap is None:
            unseen = r_end is None or told == "rival_non_vu"
            if done and (unseen or r_done is False):   # l'autre pas assez vu : on ne dit rien de son tour, seulement du tien
                return _row("tenu", events=event, **dict(facts, rival_done=None if unseen else r_done))
            return _mute("rival_non_vu" if unseen else "camps_differents")
        if ahead and (count >= mesures.FULL or (count == mesures.FULL - 1 and gap <= -CLEAR_BEHIND)):
            return _row("tenu", events=event, **facts)
        return _row("egal", events=event, **facts)

    def _camps(self, mes: dict, d: dict, _done: dict) -> dict:
        why = _why(mes, "camps")
        if why in UNSEEN or why == "rythme":
            return _mute(why)
        row = list(mes.get("camps") or []) + [None] * 7
        stand, rival_stand, side = row[0], row[1], row[6]
        farm, whole = [row[2], row[3]], False          # au relevé de 14:00, ou de 10:00 si la partie s'arrête avant
        if None in farm:
            farm, whole = (d.get("axes") or {}).get("farm"), True
        ratio = _ratio(farm)
        share = None if stand is None or rival_stand is None else stand / max(rival_stand, 0.01)
        if ratio is None and share is None:
            return _mute(why or "sans_farm")
        length = d.get("length") or EARLY_END
        until = min(EARLY_END, length)
        start = _at(mes.get("clear"), 0) or 200
        span = max(0.0, until - start)
        idle = [{"t": r[0], "kind": "creux", "dur": round(r[1]), "up": r[2], "why": ("creux",)} for r in _rows(mes, "idle", 3)
                if r[1] >= IDLE_LEAST and r[2] and r[0] < EARLY_END]
        backs = [{"t": r[0], "kind": "retour", "missed": r[2], "why": ("retour",)} for r in _rows(mes, "backs", 3)
                 if (r[2] or 0) >= BACK_CAMPS and r[0] < EARLY_END]
        dry = [_gank(r, why=("ganks_trop",)) for r in _early_ganks(mes) if r[2] == "sans" and r[3]]
        facts = {"farm": farm if ratio is not None else None, "whole": whole, "ratio": ratio, "until": until, "side": side,
                 "when": None if whole else EARLY_END if length >= EARLY_END else 600 if length < EARLY_END - 60 else 0,
                 "wait": None if share is None else stand * span, "rival_wait": None if share is None else rival_stand * span,
                 "sure": True, "ahead": ratio is not None and ratio >= FARM_GAP, "behind": ratio is not None and ratio <= -FARM_GAP,
                 "stand": [stand, rival_stand]}
        if facts["behind"]:
            less = share is not None and share <= STAND_LESS       # moins de monstres, mais des camps moins en attente : rien de net
            backed = share is not None and share >= STAND_MORE or len(idle) >= IDLE_TIMES
            alone = share is None and not backed       # l'autre jungler pas assez vu : le farm est seul à parler
            if (backed and not less) or alone:
                counts = {"creux": len(idle) if len(idle) >= IDLE_TIMES else 0,
                          "retour": len(backs) if len(backs) >= BACK_TIMES else 0,
                          "ganks_trop": len(dry) if len(dry) >= CAMP_GANKS else 0, "cote": 0.5 if side in ("top", "bot") else 0}
                proven = _top(counts, self.CONSEILS["camps"])
                cause = proven[0] if proven else None
                size = -ratio / FARM_GAP
                return _row("rate", min(size, ONE_SOURCE) if alone else size, cause, idle + backs + dry, causes=proven,
                            **dict(facts, per=counts, sure=not alone))
            return _row("egal", events=idle, **facts)
        if facts["ahead"] or (share is not None and share <= STAND_LESS):
            return _row("tenu", **facts)
        return _row("egal", events=idle, **facts)

    def _track(self, mes: dict, d: dict, _done: dict) -> dict:
        seen = _at(mes.get("src"), 1)
        if _blocked(mes) or _why(mes, "rival") or seen is None or seen < RIVAL_SEEN:
            return _mute(_blocked(mes) or "rival_non_vu")
        ganks, back = _early_ganks(mes), _back(mes)
        events = [{"t": r[0], "kind": "derriere", "left": round(r[2]) if r[2] else None, "why": ("reparti",)} for r in back]
        facts = {"back": len(back), "passes": len(ganks)}
        if len(back) >= BACK_REPEAT:
            return _row("rate", len(back) / float(BACK_REPEAT), "reparti", events, **facts)
        if back:
            return _row("egal", events=events, **facts)
        return _row("tenu", **facts) if len(ganks) >= GANKS_LEAST else _mute("peu_de_passages")

    def _ganks(self, mes: dict, d: dict, done: dict) -> dict:
        rows = _early_ganks(mes)
        if _blocked(mes) or len(rows) < GANKS_LEAST:
            return _mute(_blocked(mes) or "peu_de_passages")
        bad = [r for r in rows if r[2] in ("sans", "mort")]
        paid = sum(1 for r in rows if r[2] in ("elimination", "assistance"))
        dry = [r for r in bad if r[2] == "sans"]
        after = {}                                     # passage → secondes entre ton départ et l'arrivée de l'autre jungler
        for r in _back(mes):
            near = [g for g in bad if r[2] is not None and abs(g[0] + (g[4] or 0) - (r[0] - r[2])) <= 10]
            if near:
                after[min(near, key=lambda g: abs(g[0] + (g[4] or 0) - (r[0] - r[2])))[0]] = round(r[2])
        left = [r for r in bad if (r[3] or 0) >= GANK_UP]
        long = [r for r in dry if (r[4] or 0) > GANK_LONG]
        lanes = [r[1] for r in dry]
        lane = max(LANE_AT, key=lanes.count)
        facts = {"all": len(rows), "bad": len(bad), "paid": paid, "lane": lane}

        def events(cause: str | None = None) -> list[dict]:
            return [_gank(r, after=after.get(r[0]) if cause in (None, "suivi") else None, why=tuple(c for c, ok in (
                ("camps_laisses", r in left), ("trop_longtemps", r in long), ("meme_lane", r[2] == "sans" and r[1] == lane),
                ("suivi", r[0] in after), ("inconnue", True)) if ok)) for r in bad]
        if len(bad) >= GANKS_LEAST and len(bad) >= GANKS_BAD * len(rows) - 1e-9:
            counts = {"camps_laisses": len(left) if 2 * len(left) >= len(bad) else 0,
                      "trop_longtemps": len(long) if len(long) >= TIMES else 0,
                      "meme_lane": lanes.count(lane) if lanes.count(lane) >= GANKS_LEAST else 0}
            proven = _top(counts, self.CONSEILS["ganks"])
            if len(after) >= BACK_REPEAT and done["pister"]["state"] == "rate":
                proven.insert(0, "suivi")              # c'est l'autre jungler qui en profite : ce conseil-là passe devant
                counts["suivi"] = len(after)
            cause = proven[0] if proven else "inconnue"
            return _row("rate", len(bad) / float(GANKS_LEAST), cause, events(cause), causes=proven or ["inconnue"],
                        **dict(facts, per=counts))
        good = paid >= GANKS_PAID * len(rows) - 1e-9 and sum(1 for r in dry if (r[3] or 0) >= GANK_UP) < 2
        return _row("tenu" if good else "egal", events=events(), **facts)

    def holds(self, digest) -> bool:
        return isinstance(digest, dict) and digest.get("jungle") is True

    def nudge(self, rows: dict) -> str | None:
        return "avance" if rows["avance"]["cause"] == "chez_lui" else None

    def _advantage(self, mes: dict, d: dict, done: dict) -> dict:
        """Ce que deviennent tes avantages. Rien à y corriger, mais ses camps laissés quand il meurt : c'est là que tu peux passer devant."""
        row, seen = self._kept(mes, d, done), _rows(mes, "inv", 4)
        left, taken = [r for r in seen if r[1] == "laisse"], sum(1 for r in seen if r[1] == "pris")
        if len(left) < TIMES or len(left) <= taken or not (
                row["state"] == "egal" or row["why"] in ("sans_avantage", "un_avantage")):
            return row
        events = [{"t": r[0], "kind": "chez_lui", "weight": r[2], "why": ("chez_lui",)} for r in left]
        return _row("egal", 0, "chez_lui", events + row["events"], **dict(row["facts"] or NO_ADVANTAGE, left=len(left), taken=taken))

    def _say_clear(self, row: dict, f: dict, foe: str) -> str:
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

    def _say_camps(self, row: dict, f: dict, foe: str) -> str:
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

    def _say_ganks(self, row: dict, f: dict, foe: str) -> str:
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

    def _say_pister(self, row: dict, f: dict, foe: str) -> str:
        if row["state"] == "rate":
            return "%d fois, %s arrive après ton départ et un allié tombe." % (f["back"], foe)
        if row["state"] == "tenu":
            return "%d passages en lane, et %s ne passe jamais juste après toi." % (f["passes"], foe)
        return "Une seule fois, %s arrive après ton départ : c'est un moment, pas une habitude." % foe

    def _say_avance(self, row: dict, f: dict, foe: str, win: bool | None = None) -> str:
        if row["cause"] != "chez_lui":
            return super()._say_avance(row, f, foe, win)
        n, all_ = f["left"], f["left"] + f["taken"]
        return "%s meurt et un de ses camps est sans doute à ta portée : %s." % (
            cap(foe), "%d fois, et tu n'y vas jamais" % n if n == all_ else "%d fois sur %d, tu n'y vas pas" % (n, all_))

    def advice(self, step: str, cause: str | None, level: str) -> str:
        if step == "ganks" and cause == "suivi":
            step, cause = "pister", "reparti"
        return super().advice(step, cause, level)

    def moment(self, e: dict, foe: str | None = None) -> str:
        kind = e["kind"]
        if kind in Role.SCENES:
            return super().moment(e, foe)
        foe, at = self.foe_name(foe), fmt_time(e["t"])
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
        if kind == "chez_lui":
            what = _join(e["camps"][:2]) if e.get("camps") else "un de ses camps"
            return "%s, %s meurt : %s %s sans doute là, tu n'y vas pas." % (at, foe, what, "sont" if len(e.get("camps") or []) > 1 else "est")
        victim = e.get("victim") or "un allié"
        late = " environ %d s après ton départ" % e["left"] if e.get("left") else " après ton départ"
        return "%s, %s arrive%s : %s tombe%s." % (at, foe, late, victim, " " + LANE_AT[e["lane"]] if e.get("lane") in LANE_AT else "")

    # ------------------------------------------------------------ la page
    def enrich(self, e: dict, analysis: dict, team: str | None) -> dict:
        e = super().enrich(e, analysis, team)
        if e["kind"] == "chez_lui":
            row = next((r for r in _block(analysis, "invasions", team).get("list") or [] if abs(r.get("t", -99) - e["t"]) <= 1), None) or {}
            e["camps"] = [c["nom"] for c in (geo.camp_by_id(x) for x in row.get("near") or []) if c]
        elif e["kind"] == "derriere":
            row = next((r for r in _block(analysis, "measures", team).get("behind") or []
                        if abs(r.get("t", -99) - e["t"]) <= 1), None)
            names = {p.get("champion"): p.get("champion_name") for p in analysis.get("players") or [] if isinstance(p, dict)}
            if row:
                e.update(victim=names.get(row.get("victim")) or row.get("victim"), lane=row.get("lane"))
        return e

    def shown(self, step: str, row: dict, analysis: dict, team: str | None) -> list[dict]:
        if step == "camps" and row["cause"] == "cote":
            return [{"t": w["t0"], "kind": "attente", "name": w["name"], "side": w["side"], "dur": w["t1"] - w["t0"],
                     "weight": w["t1"] - w["t0"]} for w in (_block(analysis, "measures", team).get("camps") or {}).get("waits") or []
                    if w.get("side") == row["facts"]["side"]]
        return super().shown(step, row, analysis, team)

    def pairs(self, step: str, f: dict, analysis: dict, digest: dict, team: str | None) -> list[tuple]:
        share = lambda v: None if v is None else "%d %%" % round(100 * v)                                     # noqa: E731
        if step == "clear":
            return [("Fin du premier tour", fmt_time(f["end"]), None if f["rival_end"] is None else fmt_time(f["rival_end"])),
                    ("Camps du premier tour", f["count"], f["rival_count"])]
        if step == "camps":
            return ([("Monstres de jungle, %s" % farm_when(f), int(f["farm"][0]), int(f["farm"][1]))] if f["farm"] else []) + [
                ("Temps où tes camps attendent, puis les siens", share(f["stand"][0]), share(f["stand"][1]))]
        if step == "ganks":
            return [("Passages en lane avant %s" % fmt_time(EARLY_END), f["all"], (digest.get("path") or {}).get("rival_contacts"))]
        return super().pairs(step, f, analysis, digest, team)

    def level_with(self, step: str, f: dict) -> bool:
        if step == "camps":
            return not f["behind"]
        return f["paid"] > 0 if step == "ganks" else super().level_with(step, f)

    def uneven(self, step: str, f: dict) -> bool:
        return bool(f.get("behind")) if step == "camps" else super().uneven(step, f)

    def tone(self, e: dict) -> str:
        if e["kind"] == "clear":
            gap = e.get("gap")
            return "even" if gap is None or abs(gap) < CLEAR_SAME else "bad" if gap > 0 else "good"
        if e["kind"] == "gank":
            return "bad" if e["result"] == "mort" or e["up"] >= GANK_UP or e.get("after") else "even"
        return super().tone(e)

    # ------------------------------------------------------------ ce que le résumé garde
    _CUTS = ("lane", "combat", "mort", "base", "capture")
    NEEDED, WHY_OF = ("src", "clear", "camps"), ("camps", "rival", "or", "clear")
    WHYS = ("rival_non_vu", "trop_peu_vu", "coupe", "camps_differents", "rythme", "trop_court", "sans_or", "sans_evenements")
    _RUN = [_T, (1, 6), bool]
    ONE = {
        "src": [("minutes", "events", "none"), (0, 1), bool],
        "clear": _RUN + _RUN + [(-600, 600), _T, _CUTS, (1, 6), _T, _T],
        "camps": [(0, 1), (0, 1), (0, 1000), (0, 1000), (0, 200), (0, 200), ("top", "bot")],
        "peak": [_T, (0, 1e5), (-2e5, 2e5), (0, 1)], "descent": [_T, _T, (-1e5, 1e5), (-1e5, 1e5), avance.CAUSES],
        "lead": [(-1e5, 1e5), (-1e5, 1e5)], "wards": [(0, 200), (0, 200)],
    }
    MANY = {
        "idle": (6, [_T, _T, (0, 6)], 2), "backs": (12, [_T, (0, 1e5), (0, 6)], 1),
        "deaths": (24, [_T, (0, 1e5)], 1),
        "ganks": (16, [_T, LANES, ("elimination", "assistance", "echange", "mort", "sans"), (0, 6), _T], 4),
        "behind": (8, [_T, ("reparti", "sur_place", "pas_venu", "mort", "inconnu"), _T], 2),
        "obj": (14, [_T, saison.kinds(), (0, 2), ("place", "retard", "loin", "mort", "inconnu"),
                     (0, 5), (0, 5), _T], 4),
        "inv": (16, [_T, invasion.CASES, (0, 6), (0, 6)], 4),
        "adv": (16, [_T, avance.KINDS, ("creuse", "garde", "rendu", "inconnu"), avance.CAUSES, (-1e5, 1e5), (0, 1), (-1e5, 1e5)], 3),
    }
    def measures(self, a: dict, me: str, team: str) -> dict | None:
        """Les mesures de la jungle, réduites à ce qu'il faut pour choisir quoi travailler (voir `mesures` et `avance`)."""
        m = ((a.get("measures") or {}).get("teams") or {}).get(team) or {}
        v = ((a.get("advantage") or {}).get("teams") or {}).get(team) or {}
        if m.get("who") != me:
            return None
        dead = ((a.get("invasions") or {}).get("teams") or {}).get(team) or {}
        clear, camps, series = m["clear"], m["camps"], v.get("series")
        run = lambda r: [r["t1"], r["count"], r["done4"]] if r else [None, None, None]                    # noqa: E731
        waits = {"top": 0.0, "bot": 0.0}
        for w in camps["waits"]:
            waits[w["side"]] += w["t1"] - w["t0"]
        side = max(waits, key=waits.get)
        farm = camps["cs14"] if None not in camps["cs14"].values() else camps["cs10"]
        lead = [None, None]
        if series:
            at = [g for t, g in zip(series["t"], series["gold"]) if t <= EARLY_END + 1]
            lead = [at[-1] if series["t"][-1] >= EARLY_END - 1 else None, series["gold"][-1]]
        peak, fall = v.get("peak"), v.get("descent")
        mine, theirs = clear["me"] or {}, clear["rival"] or {}
        gaps = (a["measures"]["rhythm"] != "normal", (m["seen"]["rival"] or 0) < RIVAL_SEEN)
        return {
            "v": 1, "src": [v.get("source") or "none", m["seen"]["rival"], bool(a.get("exact_deaths"))],
            "clear": run(mine) + run(theirs) + [clear["gap"], mine.get("gap_max"), mine.get("stopped_by"), clear["at"],
                                                mine.get("camp_time"), theirs.get("camp_time")],
            "camps": [camps["standing"]["me"], camps["standing"]["rival"], farm["me"], farm["rival"], camps["done"]["me"],
                      camps["done"]["rival"], side if waits[side] >= 2 * min(waits.values()) and waits[side] >= 180 else None],
            "idle": [[i["t0"], i["t1"] - i["t0"], len(i["up"])] for i in m["idle"] if i["t0"] < EARLY_END][:6],
            "backs": [[b["t"], b["gold"], b["missed"]] for b in m["backs"] if b["t"] < EARLY_END][:12],
            "deaths": [[d["t"], d["gold"]] for d in m["deaths"]][:24],
            "ganks": [[g["t0"], g["lane"], g["result"], len(g["up"]), round(g["t1"] - g["t0"])]
                      for g in m["ganks"] if g["t0"] < EARLY_END][:16],
            "behind": [[b["t"], b["case"], b["left"]] for b in m["behind"]][:8],
            "obj": [[o["t"], o["type"], 2 if o.get("shared") else int(o["ours"]), o["me"]["state"], o["alive"]["us"], o["alive"]["them"], o["me"]["died"]]
                    for o in m["objectives"]][:14],                 # 2 : partagé, une larve chacun
            "adv": [[g["t1"], g["from"], g["verdict"], g["cause"], g["delta"], int(g["costly"]), g["gold0"]] for g in v.get("list") or []][:16],
            "inv": [[r["t"], r["case"], len(r["near"]), len(r["taken"])] for r in dead.get("list") or []][:16],
            "peak": [peak["t"], peak["gold"], peak["team_gold"], int(peak["carry"])] if peak else None,
            "descent": [fall["t0"], fall["t1"], fall["gold0"], fall["gold1"], fall["cause"]] if fall else None,
            "lead": lead, "wards": [m["wards"]["control"]["me"], m["wards"]["control"]["rival"]],
            "why": {"camps": "rythme" if gaps[0] else camps["why"], "rival": "rival_non_vu" if gaps[1] else None, "or": v.get("why"),
                    "clear": clear["why"]},
        }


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


JUNGLE = Jungle()
