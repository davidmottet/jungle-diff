"""Le top : sept étapes, avec ses conseils et ses titres. Ce qui vaut aussi pour le mid est repris du mid."""
from __future__ import annotations

from .lane import Lane
from .mid import Mid

_MID, _TITLES = Mid.CONSEILS, Mid.TITLES


class Top(Lane):
    role, foe, sector = "TOP", "le top d'en face", "top"
    OPPOSITE = ("Dragon",)
    CONSEILS = {
        "farm": dict(
            _MID["farm"],
            mort=("Tu viens de mourir ? Reviens sous ta tourelle et prends seulement les sbires sûrs.",
                  "Vie basse : pousse la vague, puis rentre. Une mort coûte plus cher qu'un retour.",
                  "Quand tu es derrière, garde la vague juste devant ta tourelle : en face, il faut venir la chercher."),
            base=("Avant de rentrer, pousse toute la vague sous leur tourelle.",
                  "Ne rentre pas quand la vague arrive vers toi : elle mourrait sur ta tourelle.",
                  "Prépare ton retour : pousse deux vagues lentement, la troisième jusqu'à leur tourelle, puis rentre."),
            rates=("En outil d'entraînement, 10 minutes de sbires seuls, sans sorts. Vise 80.",
                   "Regarde d'abord la vie des sbires, l'adversaire ensuite.",
                   "Tiens la vague devant ta tourelle : en face, il faut avancer pour avoir ses sbires.")),
        "lane": {
            "avance": ("Ta lane est longue : tant que tu ne vois pas leur jungler, reste de ton côté.",
                       "Balise la rivière avant de pousser, pas après.",
                       "Avance seulement quand leur jungler vient d'être vu en bas."),
            "gank": ("Balise dans le buisson de la rivière vers 2:45, avant le premier gank.",
                     "Garde ton sort de fuite tant que tu ne sais pas où est leur jungler.",
                     "Garde la vague près de ta tourelle : il n'y a plus la place pour un gank."),
            "duel": ("L'autre est plus fort au début ? Laisse-lui quelques sbires et garde ta vie.",
                     "Attends que son sort principal soit passé, puis échange et recule.",
                     "Compte les sbires avant d'échanger : s'il y en a plus en face, attends."),
        },
        "decale": {
            "sbires": ("Ta vague d'abord. Tu pars seulement quand elle est chez eux.",
                       "Partir du top prend du temps : garde-le pour un objectif ou un combat sûr.",
                       "Pousse lentement une grosse vague, puis pars : elle travaille pendant ton absence."),
            "long": ("Rien ne s'ouvre en arrivant ? Retourne tout de suite à ta lane.",
                     "Si tu as la téléportation, elle sert à revenir, ou à aller au dragon. Pas aux deux.",
                     "Montre-toi, fais reculer, et rentre : ta lane passe avant."),
            "mort": ("N'entre pas le premier : attends que ton allié engage.",
                     "Avant d'arriver, compte ceux que tu ne vois pas en face.",
                     "Arrive par derrière ou par le côté, jamais tout droit."),
            "inconnue": ("Un seul départ à la fois, et seulement quand ta vague est sous leur tourelle.",) * 3,
        },
        "vie": {
            "seul": ("Seul sur une lane, recule dès que deux adversaires ne se voient plus.",
                     "Après la lane, pousse jusqu'à la rivière. Plus loin, il te faut une balise derrière toi.",
                     "Pousse à l'opposé de ton équipe, et pars dès qu'ils viennent à deux."),
            "tourelle": _MID["vie"]["tourelle"],
            "or": _MID["vie"]["or"],
            "premier": ("Entre quand ton équipe est juste derrière toi, pas avant.",
                        "Avant d'entrer, regarde qui peut te suivre tout de suite.",
                        "Entre par le côté, une fois leurs sorts de contrôle passés."),
        },
        "avance": dict(
            _MID["avance"],
            rien_pris=("Après un doublé, prends quelque chose qui reste : tourelle, objectif, ou leurs camps.",
                       "Avant la fin du combat, choisis déjà quoi prendre.",
                       "Leur top est mort : tape sa tourelle, puis prépare l'objectif du haut."),
            camps=("Un avantage pris, c'est le moment de prendre toutes tes vagues.",
                   "Devant, tiens la vague près de ta tourelle : en face, il n'y a plus de sbires sans risque.",
                   "Prends ta vague, puis celle d'une lane vide en allant vers le prochain objectif."),
            objectif_contre=("Le dragon se joue sans toi ? Prends une tourelle en haut pendant ce temps.",
                             "Une minute avant l'objectif, pousse la lane opposée : quelqu'un doit venir te voir.",
                             "Choisis tôt : rejoindre ton équipe, ou pousser à l'opposé. Jamais entre les deux.")),
        "objectif": dict(
            _MID["objectif"],
            retard=("Pousse ta vague 90 secondes avant, puis pars tout de suite.",
                    "Rentre acheter deux minutes avant l'objectif, pas une.",
                    "Garde ta téléportation pour l'objectif, si tu l'as prise."),
            loin=("Après chaque objectif, mets l'heure du prochain dans ta tête.",
                  "Après la lane, sois du côté du prochain objectif une minute avant.",
                  "Trop loin pour arriver à temps ? Prends une tourelle là où tu es.")),
        "suivre": {
            "reste": ("La lane se vide en face ? Signale-le tout de suite à tes alliés.",
                      "Plus personne en face : pousse ta vague et tape la tourelle.",
                      "Un combat part ailleurs : rejoins-le tout de suite, ou prends la tourelle. L'un des deux."),
        },
    }
    TITLES = dict(
        _TITLES,
        vie=dict(_TITLES["vie"], seul="Pousse sans te faire prendre", premier="Entre quand ton équipe suit"),
        avance=dict(_TITLES["avance"], objectif_contre="L'objectif est loin : prends autre chose"))
    EVEN_TITLES, UNEVEN_TITLES, HELD_TITLES = Mid.EVEN_TITLES, Mid.UNEVEN_TITLES, Mid.HELD_TITLES
    ADVANTAGE = dict(Mid.ADVANTAGE, farm="plus de sbires que le top d'en face")


TOP = Top()
