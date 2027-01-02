"""L'ADC : six étapes. Pas de départs à juger, mais une étape de plus que les autres lanes : ce que tu pèses dans les combats."""
from __future__ import annotations

from ..story import _po
from .commun import DEATHS_SHARE, TIMES, _mute, _row, _top
from .lane import Lane
from .mid import Mid

# Peser dans les combats : les dégâts pour 1 000 po gagnés, face à l'ADC d'en face
HITS_LESS = 0.75             # au moins un quart de moins
HITS_MORE = 1.25             # au moins un quart de plus
PART_GAP = 0.15              # part des éliminations : quinze points de moins
HITS_LEAST = 4000            # dégâts de l'un des deux : en dessous, la partie n'a presque pas eu de combats
_MID, _TITLES = Mid.CONSEILS, Mid.TITLES
_LADDER = {row[0]: row for row in Lane.LADDER}


class Adc(Lane):
    role, foe, sector = "BOTTOM", "l'ADC d'en face", "bot"
    OPPOSITE = ("Horde", "Herald")
    DUEL = " %d fois, le duo d'en face prend le dessus."
    LADDER = (
        _LADDER["farm"], _LADDER["lane"], _LADDER["vie"],
        ("poids", "Peser dans les combats", "Avec le même or, fais-tu autant de dégâts que {foe} ?", "lane"),
        _LADDER["avance"], _LADDER["objectif"],
    )
    JUDGES = (("farm", "_farm"), ("lane", "_falls"), ("objectif", "_objective"), ("avance", "_kept"), ("vie", "_alive"), ("poids", "_hits"))
    GENERAL = {"farm": "rates", "lane": "gank", "vie": "premier", "poids": "proche", "avance": "camps", "objectif": "retard"}
    MINOR = ()
    BY_NUMBERS = dict(Lane.BY_NUMBERS, poids=("absent",))
    ONE = dict(Lane.ONE, hits=[(0, 1e6), (0, 1e6), (0, 2e5), (0, 2e5), (0, 1), (0, 1)])
    SILENT = dict(Lane.SILENT, sans_chiffres="Les dégâts de fin de partie manquent.", peu_de_combats="Trop peu de dégâts des deux côtés pour comparer.")
    CONSEILS = {
        "farm": dict(
            _MID["farm"],
            decale=("Finis ta vague avant de bouger. Pas de vague finie, pas de départ.",
                    "Un départ à deux laisse une vague entière : il faut qu'il rapporte.",
                    "Pars quand ta vague entre sous leur tourelle, et reviens pour la suivante."),
            base=("Avant de rentrer, poussez toute la vague sous leur tourelle.",
                  "Rentre quand tu peux acheter un objet complet, pas avant.",
                  "Rentrez à deux, juste après la vague avec le canon."),
            absent=("Après chaque action ailleurs, retourne tout droit à la vague la plus proche.",
                    "Une vague arrive toutes les 30 secondes : pense à elle avant de bouger.",
                    "Après la première tourelle, prends la lane où ton équipe peut te protéger."),
            rates=("En outil d'entraînement, 10 minutes de sbires seuls, sans sorts. Vise 80.",
                   "Sous ta tourelle, laisse-la frapper deux fois les sbires de mêlée, puis prends-les.",
                   "Tape l'ADC d'en face au moment où il prend un sbire : là, il ne peut pas répondre.")),
        "lane": {
            "avance": ("Vous ne voyez pas leur jungler ? Restez de votre côté de la rivière.",
                       "Ne dépasse pas le milieu de la lane sans balise dans la rivière.",
                       "Avancez seulement quand leur jungler vient d'être vu en haut."),
            "gank": ("Une balise dans la rivière avant de pousser, à chaque fois.",
                     "Garde ton sort de fuite tant que tu ne sais pas où est leur jungler.",
                     "Tiens-toi du côté opposé à la rivière : ça te laisse une seconde de plus."),
            "duel": ("Leur niveau 2 arrive avant le vôtre ? Reculez.",
                     "Échange seulement quand ton support est à côté de toi.",
                     "Regarde le sort principal de leur support : une fois passé, c'est à vous."),
        },
        "vie": {
            "seul": ("Ne va pas prendre une vague sans allié après la rivière.",
                     "Après la lane, prends tes sbires là où un allié peut te rejoindre.",
                     "Deux adversaires ne se voient plus ? Recule, même si la vague est belle."),
            "tourelle": _MID["vie"]["tourelle"],
            "or": _MID["vie"]["or"],
            "premier": ("Reste derrière ceux qui prennent les coups.",
                        "Attends leur gros sort de contrôle avant d'avancer.",
                        "Place-toi pour voir venir la personne qui te cherche, et garde ta fuite pour elle."),
        },
        "poids": {
            "premier": ("Commence le combat un pas plus loin : en vie, tu tapes plus longtemps.",
                        "Laisse l'autre équipe venir à toi, et tape ce qui arrive.",
                        "Recule d'abord, tape ensuite : un combat se gagne dans ses dernières secondes."),
            "absent": ("Ton équipe se bat ? Laisse la vague et rejoins-la.",
                       "Regarde la carte entre deux sbires : le prochain combat s'y prépare.",
                       "Prends la vague la plus proche de ton équipe, pas la plus lointaine."),
            "proche": ("Tape la personne la plus proche, pas la plus importante.",
                       "Entre deux sorts, tape : chaque seconde sans tir est perdue.",
                       "Ta cible s'éloigne ? Change de cible, ne la poursuis pas."),
        },
        "avance": dict(
            _MID["avance"],
            rien_pris=("Après un doublé, prends quelque chose qui reste : tourelle ou dragon.",
                       "Avant la fin du combat, choisis déjà quoi prendre.",
                       "Leur duo est mort : tapez la tourelle du bas, puis allez au dragon."),
            objectif_contre=("Après un avantage en lane, regarde l'heure du dragon.",
                             "Pousse ta vague une minute avant l'objectif, puis rejoins ton équipe.",
                             "Trop loin ? Prends une tourelle pendant que l'autre équipe fait l'objectif.")),
        "objectif": dict(
            _MID["objectif"],
            retard=("Pousse ta vague 90 secondes avant, puis pars tout de suite.",
                    "Rentre acheter deux minutes avant l'objectif, pas une.",
                    "Pars avec ton support : à deux, vous arrivez avant eux."),
            loin=("Après chaque objectif, mets l'heure du prochain dans ta tête.",
                  "Après la lane, sois du côté du prochain objectif une minute avant.",
                  "Trop loin pour arriver à temps ? Prends une tourelle là où tu es.")),
    }
    TITLES = dict(
        {k: v for k, v in _TITLES.items() if k in ("farm", "lane", "avance", "objectif")},
        vie=dict(_TITLES["vie"], premier="Reste derrière ton équipe"),
        poids={"premier": "Tape plus longtemps en combat", "absent": "Sois là quand ton équipe se bat", "proche": "Tape plus souvent en combat",
               None: "Tape plus souvent en combat"})
    EVEN_TITLES = dict({k: v for k, v in Mid.EVEN_TITLES.items() if k not in ("decale", "suivre")}, poids="Autant de poids dans les combats")
    UNEVEN_TITLES = Mid.UNEVEN_TITLES
    HELD_TITLES = dict({k: v for k, v in Mid.HELD_TITLES.items() if k not in ("decale", "suivre")}, poids="Tu pèses dans les combats")
    ADVANTAGE = dict(Mid.ADVANTAGE, farm="plus de sbires que l'ADC d'en face")

    def measures(self, a: dict, me: str, team: str) -> dict | None:
        out = super().measures(a, me, team)
        if out:
            hits = self.block(a, "measures", team)["hits"]
            out["hits"] = [hits[key][who] for key in ("damage", "gold", "part") for who in ("me", "rival")]
        return out

    def _hits(self, mes: dict, d: dict, done: dict) -> dict:
        """Des dégâts seuls ne disent rien : qui a plus d'or en fait plus. On compare donc ce que chacun tire de son or."""
        row = list(mes.get("hits") or []) + [None] * 6
        if self._stuck(mes) == "trop_court":
            return _mute("trop_court")
        if None in row[:4] or not row[1] or not row[2] or not row[3]:
            return _mute("sans_chiffres")
        if max(row[0], row[1]) < HITS_LEAST:
            return _mute("peu_de_combats")
        each = (1000.0 * row[0] / row[2], 1000.0 * row[1] / row[3])
        ratio, part = each[0] / each[1], row[4:6] if None not in row[4:6] else None
        facts = {"damage": row[:2], "each": [round(v) for v in each], "part": part}
        if ratio <= HITS_LESS and row[0] < row[1]:
            # Tes morts en premier, sauf si l'étape d'avant les raconte déjà.
            first = [e for e in done["vie"]["events"] if "premier" in e["why"]] if done["vie"]["state"] not in ("rate", "muet") else []
            counts = {"premier": len(first) if len(first) >= TIMES and len(first) >= DEATHS_SHARE * len(done["vie"]["events"]) else 0,
                      "absent": 0.5 if part and part[1] - part[0] >= PART_GAP else 0}
            proven = _top(counts, self.CONSEILS["poids"])
            return _row("rate", HITS_LESS / max(0.1, ratio), proven[0] if proven else None, first, causes=proven, **dict(facts, per=counts))
        return _row("tenu" if ratio >= HITS_MORE and row[0] > row[1] else "egal", **facts)

    def _say_poids(self, row: dict, f: dict, foe: str) -> str:
        text = "%s dégâts pour 1\u202f000 po gagnés, contre %s pour %s." % (_po(f["each"][0]), _po(f["each"][1]), foe)
        share = lambda v: "%d %%" % round(100 * v)                                                                         # noqa: E731
        if row["state"] == "egal":
            return text + (" C'est proche." if self.level_with("poids", f) else "")
        return text + ({"premier": " %d fois, tu tombes avant les autres." % f["n"],
                        "absent": " Tu prends part à %s des éliminations, contre %s." % tuple(map(share, f["part"])) if f["part"] else ""}.get(row["cause"] or "", "")
                       if row["state"] == "rate" else "")

    def level_with(self, step: str, f: dict) -> bool:
        return abs(f["each"][0] - f["each"][1]) <= 0.1 * f["each"][1] if step == "poids" else super().level_with(step, f)

    def pairs(self, step: str, f: dict, analysis: dict, digest: dict, team: str | None) -> list[tuple]:
        if step == "poids":
            share = lambda v: "%d %%" % round(100 * v)                                                                     # noqa: E731
            return [("Dégâts aux champions", *(_po(v) for v in f["damage"])), ("Dégâts pour 1\u202f000 po", *(_po(v) for v in f["each"]))] + (
                [("Part des éliminations", *map(share, f["part"]))] if f["part"] else [])
        return super().pairs(step, f, analysis, digest, team)


ADC = Adc()
