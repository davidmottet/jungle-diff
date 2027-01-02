"""Le support : sept étapes. Pas de sbires à compter : à la place, son ADC, ses balises et ses départs."""
from __future__ import annotations

from ..conseils import cap
from ..geo import fmt_time
from ..story import _pl
from .commun import TIMES, _at, _mute, _ratio, _row, _rows, _top, _why
from .lane import Lane, _times
from .mid import Mid

# Couvrir ton ADC
ALONE = 2                    # fois où il tombe dans la lane pendant que tu es loin, sans rien prendre ailleurs
# Voir avant les autres : le score de vision de fin de partie, face au support d'en face
VISION_GAP = 0.25
VISION_LEAST = 10            # …et au moins autant de points d'écart
CONTROL_LESS = 2             # balises de contrôle achetées en moins
PLACED_GAP = 0.2             # balises posées en moins
_MID, _TITLES = Mid.CONSEILS, Mid.TITLES
_LADDER = {row[0]: row for row in Lane.LADDER}


class Support(Lane):
    role, foe, sector = "UTILITY", "le support d'en face", "bot"
    OPPOSITE = ("Horde", "Herald")
    DUEL = " %d fois, le duo d'en face prend le dessus."
    LADDER = (
        _LADDER["lane"],
        ("adc", "Couvrir ton ADC", "Quand ton ADC tombe dans la lane, es-tu à côté ?", "lane"),
        ("vision", "Voir avant les autres", "As-tu autant de vision que {foe} ?", "lane"),
        ("decale", "Décaler au bon moment", "Quand tu quittes ta lane, ça rapporte quelque chose ?", "lane"),
        _LADDER["vie"], _LADDER["avance"], _LADDER["objectif"],
    )
    JUDGES = (("lane", "_falls"), ("adc", "_cover"), ("vision", "_vision"), ("decale", "_roams"), ("objectif", "_objective"),
              ("avance", "_kept"), ("vie", "_alive"))
    GENERAL = {"lane": "gank", "adc": "loin", "vision": "posees", "decale": "adc", "vie": "seul", "avance": "equipe", "objectif": "retard"}
    MINOR = ()
    BY_NUMBERS = {"vision": ("controle", "posees")}
    SCENES = dict(Lane.SCENES, couvre="couvre")
    NEEDED = ("src",)
    # score de vision puis balises posées : toi, et en face ; les fois où l'ADC d'en face tombe sans son support
    ONE = dict(Lane.ONE, vision=[(0, 1000), (0, 1000), (0, 500), (0, 500)], foe_cover=[(0, 60)])
    MANY = dict(Lane.MANY, cover=(12, [(0, 36000), ("mort", "inconnu", "pres", "base", "aide", "loin")], 2))
    SILENT = dict(Lane.SILENT, sans_vision="Le score de vision manque dans cette partie.")
    CONSEILS = {
        "lane": {
            "avance": ("Vous ne voyez pas leur jungler ? Restez de votre côté de la rivière.",
                       "Balise le buisson avant d'y entrer.",
                       "Avancez seulement quand leur jungler vient d'être vu en haut."),
            "gank": ("Balise la rivière avant que ton ADC pousse.",
                     "Une balise vient de disparaître ? Remets-en une, ou reculez.",
                     "Pose ta balise au début d'une vague, quand l'autre duo prend ses sbires."),
            "duel": ("Attaque seulement quand ton ADC peut te suivre.",
                     "Leur niveau 2 arrive avant le vôtre ? Reculez tous les deux.",
                     "Attends que leur support ait utilisé son sort principal, puis attaque."),
        },
        "adc": {
            "depart": ("Ton ADC est avancé ? Fais-le reculer avant de partir.",
                       "Pars quand la vague est sous leur tourelle, ou quand ton ADC rentre.",
                       "Reviens pour la vague suivante : c'est là que l'autre duo attaque."),
            "loin": ("En lane, reste à portée de ton ADC.",
                     "Tu rentres ? Préviens, et rentrez ensemble.",
                     "Tu reviens de la base sans lui ? Signale-lui de t'attendre sous la tourelle."),
        },
        "vision": {
            "controle": ("À chaque retour en base, achète une balise de contrôle.",
                         "Garde toujours une balise de contrôle sur la carte. Elle tombe ? Rachète.",
                         "Une minute avant l'objectif, pose-la dans la rivière et enlève les leurs."),
            "posees": ("Pose tes balises dès qu'elles reviennent : dans ta poche, elles ne voient rien.",
                       "Avant chaque objectif, balise le chemin par où l'autre équipe arrive.",
                       "Balise là où ton équipe va jouer dans une minute, pas là où elle est."),
        },
        "decale": {
            "adc": ("Ta lane d'abord : pars quand ton ADC est à l'abri.",
                    "Préviens avant de partir, pour que ton ADC recule.",
                    "Pars pendant que ton ADC rentre : personne ne reste exposé."),
            "long": ("Rien ne s'ouvre en arrivant ? Pose une balise et rentre.",
                     "Pars pour une lane où l'adversaire est déjà avancé.",
                     "Un départ, une action, puis retour : n'attends pas dans un buisson."),
            "mort": ("N'entre pas le premier : attends que ton allié soit prêt.",
                     "Avant d'arriver, compte ceux que tu ne vois pas en face.",
                     "Passe par ta jungle plutôt que par la rivière."),
            "inconnue": ("Un seul départ à la fois, vers la lane où l'adversaire est le plus avancé.",) * 3,
        },
        "vie": {
            "seul": ("Ne va pas poser une balise sans allié près de toi.",
                     "Balise quand ton équipe avance, pas quand elle recule.",
                     "Pour baliser chez eux, passe avec ton jungler."),
            "tourelle": _MID["vie"]["tourelle"],
            "or": ("Plus de 1\u202f000 po ? Rentre avant le prochain combat.",
                   "Après chaque avantage, va dépenser ton or et reprends des balises.",
                   "Va acheter assez tôt pour baliser une minute avant l'objectif."),
            "premier": ("Avant d'attaquer, vérifie que deux alliés peuvent te suivre.",
                        "Reste à côté de ton ADC : c'est souvent là qu'on vient.",
                        "Attaque quand leur meilleur sort est passé, pas avant."),
        },
        "avance": dict(
            _MID["avance"],
            mort_or=("Après une élimination : poussez la vague, rentrez et achetez.",
                     "Va acheter avant de repartir : ton or ne sert qu'une fois dépensé.",
                     "Rentre en même temps que ton équipe, et reviens avec des balises."),
            mort=("Vous venez de gagner ? Pas de deuxième combat. Poussez la vague.",
                  "Regarde avec Tab dans combien de temps les morts reviennent. C'est bientôt ? Partez.",
                  "Devant, ce sont les autres qui doivent venir : balise, et attendez-les."),
            rien_pris=("Après un doublé, prenez quelque chose qui reste : tourelle ou dragon.",
                       "Avant la fin du combat, signale déjà quoi prendre.",
                       "Leur duo est mort : tapez la tourelle du bas, puis allez au dragon."),
            ganks_sans=("Un départ a payé : retourne d'abord auprès de ton ADC.",
                        "Un avantage, des balises, puis le prochain départ.",
                        "Repars là où l'adversaire n'a plus ses sorts."),
            camps=("Un avantage pris, aide ton ADC à prendre toutes ses vagues.",
                   "Après chaque avantage, poussez la vague la plus proche avant de bouger.",
                   "Accompagne ton ADC sur la lane vide la plus proche de l'objectif."),
            objectif_contre=("Après un avantage en lane, regarde l'heure du dragon.",
                             "Une minute avant l'objectif, pars le baliser.",
                             "Trop loin ? Prenez une tourelle pendant que l'autre équipe fait l'objectif.")),
        "objectif": dict(
            _MID["objectif"],
            retard=("Pars avant les autres : les balises se posent une minute et demie avant.",
                    "Rentre acheter deux minutes avant l'objectif, pas une.",
                    "Arrive avec ton jungler, balise un côté, puis l'autre."),
            loin=("Après chaque objectif, mets l'heure du prochain dans ta tête.",
                  "Après la lane, sois du côté du prochain objectif une minute avant.",
                  "Trop loin pour arriver à temps ? Signale de laisser, et prenez autre chose."),
            place_perdu=("Achète une balise de contrôle et pose-la dans la rivière une minute avant.",
                         "Enlève leurs balises avant que l'objectif commence.",
                         "Garde ton sort de contrôle pour la personne qui vient le voler.")),
    }
    TITLES = {
        "lane": dict(_TITLES["lane"], duel="Attaquez à deux, ou pas du tout"),
        "adc": {"depart": "Mets ton ADC à l'abri avant de partir", "loin": "Reste près de ton ADC en lane", None: "Reste près de ton ADC en lane"},
        "vision": {"controle": "Achète plus de balises de contrôle", "posees": "Pose plus de balises", None: "Pose plus de balises"},
        "decale": {"adc": "Pars quand ton ADC est à l'abri", "long": "Reviens plus vite", "mort": "Arrive après ton allié",
                   "inconnue": "Choisis mieux tes départs", None: "Choisis mieux tes départs"},
        "vie": dict(_TITLES["vie"], seul="Balise avec un allié", premier="Attaque quand ton équipe suit"),
        "avance": dict(_TITLES["avance"], ganks_sans="Après un départ qui paye, ton ADC", camps="Après un avantage, aidez-vous sur les vagues"),
        "objectif": _TITLES["objectif"],
    }
    EVEN_TITLES = dict({k: v for k, v in Mid.EVEN_TITLES.items() if k not in ("farm", "suivre")},
                       adc="Ton ADC tombe une fois sans toi", vision="À égalité sur la vision")
    UNEVEN_TITLES = Mid.UNEVEN_TITLES
    HELD_TITLES = dict({k: v for k, v in Mid.HELD_TITLES.items() if k not in ("farm", "suivre")},
                       adc="Tu es là pour ton ADC", vision="Tu vois plus que l'autre support")
    ADVANTAGE = dict(Mid.ADVANTAGE, farm="plus d'or que le support d'en face")

    def measures(self, a: dict, me: str, team: str) -> dict | None:
        out = super().measures(a, me, team)
        if out:
            m = self.block(a, "measures", team)
            out["vision"] = [m["wards"][key][who] for key in ("score", "placed") for who in ("me", "rival")]
            cover = m["cover"] or {}
            out["cover"] = [[r["t"], r["case"]] for r in cover.get("me") or []][:12]
            out["foe_cover"] = [None if cover.get("rival") is None else sum(1 for r in cover["rival"] if r["case"] == "loin")]
            if cover.get("me") is None:
                out["foe_cover"] = None                # ton ADC n'est pas connu : l'étape se tait
        return out

    # ------------------------------------------------------------ les étapes
    def _cover(self, mes: dict, d: dict, _done: dict) -> dict:
        if self._stuck(mes) or not self._events_known(mes) or mes.get("foe_cover") is None:
            return _mute(self._stuck(mes) or "sans_evenements")
        rows, theirs = _rows(mes, "cover", 2), _at(mes["foe_cover"], 0)
        trips = [(r[0], r[0] + (r[4] or 0) + 15) for r in _rows(mes, "roams", 5)]
        label = lambda t: "depart" if any(a <= t <= b for a, b in trips) else "loin"                                       # noqa: E731
        events = [{"t": r[0], "kind": "couvre", "why": (label(r[0]),)} for r in rows if r[1] == "loin"]
        known = [r for r in rows if r[1] not in ("inconnu", "mort")]
        facts = {"all": len(rows), "known": len(known), "far": len(events), "theirs": theirs}
        if len(events) >= ALONE and len(events) > (theirs or 0):
            counts = {c: sum(1 for e in events if c in e["why"]) for c in self.CONSEILS["adc"]}
            proven = _top({c: n for c, n in counts.items() if n >= TIMES}, self.CONSEILS["adc"]) or ["loin"]
            if proven == ["loin"]:
                events = [dict(e, why=("loin",)) for e in events]              # une fois pendant un départ, une fois non : loin
                counts = {"loin": len(events)}
            return _row("rate", len(events) / float(ALONE), proven[0], events, causes=proven, **dict(facts, per=counts))
        if rows and not known:
            return _mute("trop_peu_vu")
        return _row("egal" if events else "tenu", events=events, **facts)

    def _vision(self, mes: dict, d: dict, _done: dict) -> dict:
        row, control = list(mes.get("vision") or []) + [None] * 4, list(mes.get("wards") or []) + [None] * 2
        ratio = _ratio(row[:2])
        if _why(mes, "lane") == "trop_court" or ratio is None:
            return _mute("trop_court" if _why(mes, "lane") == "trop_court" else "sans_vision")
        gap, placed = row[0] - row[1], _ratio(row[2:4])
        facts = {"score": row[:2], "placed": row[2:4], "control": control[:2]}
        if ratio <= -VISION_GAP and -gap >= VISION_LEAST:
            counts = {"controle": 1 if None not in control[:2] and control[1] - control[0] >= CONTROL_LESS else 0,
                      "posees": 1 if placed is not None and placed <= -PLACED_GAP else 0}
            proven = _top(counts, self.CONSEILS["vision"])
            return _row("rate", -ratio / VISION_GAP, proven[0] if proven else None, causes=proven, **dict(facts, per=counts))
        return _row("tenu" if ratio >= VISION_GAP and gap >= VISION_LEAST else "egal", **facts)

    # ------------------------------------------------------------ les mots
    def _say_adc(self, row: dict, f: dict, foe: str) -> str:
        if row["state"] == "rate":
            return "%d fois, ton ADC tombe dans la lane pendant que tu es loin, sans rien prendre ailleurs. En face, c'est arrivé %s." % (
                f["far"], _times(f["theirs"])) if f["theirs"] else \
                "%d fois, ton ADC tombe dans la lane pendant que tu es loin, sans rien prendre ailleurs." % f["far"]
        if row["state"] == "egal":
            return "%s, ton ADC tombe dans la lane pendant que tu es loin." % cap(_times(f["far"]))
        return "Ton ADC tombe %s dans la lane avant 14:00, jamais pendant que tu es loin sans raison." % _times(f["all"]) if f["all"] else \
            "Ton ADC ne tombe pas dans la lane avant 14:00."

    def _say_vision(self, row: dict, f: dict, foe: str) -> str:
        text = "Score de vision de %d, contre %d pour %s." % (f["score"][0], f["score"][1], foe)
        if row["state"] == "rate":
            return text + {"controle": " %s, contre %d." % (cap(_bought(f["control"][0])), f["control"][1]) if None not in f["control"] else "",
                           "posees": " %s, contre %d." % (cap(_laid(f["placed"][0])), f["placed"][1]) if None not in f["placed"] else ""}.get(row["cause"] or "", "")
        return text

    def moment(self, e: dict, foe: str | None = None) -> str:
        if e["kind"] == "couvre":
            return "%s, ton ADC tombe dans la lane : tu es loin%s." % (fmt_time(e["t"]), ", en plein départ" if "depart" in e["why"] else "")
        return super().moment(e, foe)

    def level_with(self, step: str, f: dict) -> bool:
        if step == "vision":
            return abs(f["score"][0] - f["score"][1]) < VISION_LEAST
        return step != "adc" and super().level_with(step, f)

    def pairs(self, step: str, f: dict, analysis: dict, digest: dict, team: str | None) -> list[tuple]:
        if step == "adc":
            return [("Fois où l'ADC tombe sans son support", f["far"], f["theirs"])]
        if step == "vision":
            return [("Score de vision", *(int(v) for v in f["score"])), ("Balises posées", *f["placed"]), ("Balises de contrôle achetées", *f["control"])]
        return super().pairs(step, f, analysis, digest, team)


def _bought(n: int) -> str:
    return _pl(int(n), "balise de contrôle achetée", "balises de contrôle achetées") if n else "aucune balise de contrôle achetée"


def _laid(n: int) -> str:
    return _pl(int(n), "balise posée", "balises posées") if n else "aucune balise posée"


SUPPORT = Support()
