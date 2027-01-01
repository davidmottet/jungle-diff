"""La story : la partie en quelques écrans, dans l'ordre du temps. Un avantage, puis ce que tu en fais.

Ce module choisit et rédige, il ne mesure rien : tout vient de `measures`, `advantage`, `scenes`, des moments clés et du bloc
`axes` du résumé. Il tourne quand on demande le résumé, donc sans toucher à l'analyse gardée. Un bloc absent retire ses
écrans ; sous trois écrans, il n'y a pas de story et `why` le dit.
"""
from __future__ import annotations

from .geo import fmt_time
from .story import _join, _pl, _po

VERSION = 1
MOST = 10                    # écrans au plus : la story se lit entre deux parties
LEAST = 3
ADVANTAGES = 4
SAME_TIME = 45.0             # secondes : deux écrans si proches racontent la même action
GONE, NEARLY = 0.1, 0.35    # part de ton plus haut qui reste : disparue, presque toute partie, ou fondue de moitié
SAME_CLEAR = 10              # secondes : en dessous, même vitesse au premier tour
NONE = "Pas assez d'éléments pour raconter cette partie."
BROKEN = (KeyError, TypeError, ValueError, IndexError, AttributeError)

_NTH = {3: "Troisième", 4: "Quatrième", 5: "Cinquième"}
_SIZE = {"double": 3, "objectif": 2, "kill": 1, "farm": 0, "clear": 0}
_TONE = {"creuse": "good", "rendu": "bad"}
_STATE = {"place": "Tu es en place une demi-minute avant.", "retard": "Tu arrives, mais tard.", "loin": "Tu es loin à ce moment-là.",
          "mort": "Tu attendais de réapparaître.", "inconnu": None}
_TAKEN = {"place": "Tu es en place une demi-minute avant.", "retard": "Tu arrives pour la fin.", "loin": "Ton équipe le prend sans toi.",
          "mort": "Ton équipe le prend pendant que tu attends de réapparaître.", "inconnu": None}
_WEIGHT = {"Baron": 3, "Atakhan": 2, "Dragon": 2, "Herald": 1, "Horde": 1}


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _death(r: dict) -> dict | None:
    return next((x for x in r["left"] if x["kind"] == "death"), None)


class _Story:
    def __init__(self, a: dict, digest: dict, axes: dict | None) -> None:
        self.d, self.axes = digest, axes or {}
        self.team = a["me"]["team"]
        row = lambda key: (((a.get(key) or {}).get("teams") or {}).get(self.team)) or {}                      # noqa: E731
        self.m, self.adv, self.inv = row("measures"), row("advantage"), row("invasions")
        if self.m.get("who") != a["me"]["champion"]:           # tu ne tenais pas la jungle : ces mesures parlent d'un autre
            self.m, self.adv, self.inv = {}, {}, {}
        self.moments = (a.get("story") or {}).get("moments") or []
        self.length = a["length"]
        self.foe = digest.get("rival_name") or "l'autre jungler"
        self.scenes = {}
        for s in ((a.get("scenes") or {}).get("list")) or []:
            for sid in [s["id"]] + (s.get("also") or []):
                self.scenes[sid] = s["id"]
        self.shown: set[str] = set()
        self.slides: list[dict] = []

    def add(self, sid: str, tone: str, kicker: str | None, title: str, text: str | None = None, visual: str = "champion",
            scene: str | None = None, at: float | None = None, twin: bool = False, **more) -> bool:
        """`at` : l'instant raconté. Faux si la story montre déjà cette scène, ou la même action (sauf `twin`)."""
        real = self.scenes.get(scene) if scene else None
        if real and real in self.shown:
            return False
        if at is not None and not twin and any(abs(at - s["at"]) < SAME_TIME for s in self.slides if s["at"] is not None and not s["twin"]):
            return False
        if real:
            self.shown.add(real)
        elif visual == "carte":
            visual = "champion"
        self.slides.append(dict({"id": sid, "tone": tone, "kicker": kicker, "title": title, "text": text, "visual": visual,
                                 "scene": real, "figures": [], "at": at, "twin": twin}, **more))
        return True

    # -- les écrans, dans l'ordre
    def opening(self) -> None:
        kda, win = self.d.get("kda"), self.d.get("win")
        title = "%d minutes" % round(self.length / 60) + (", %d/%d/%d" % tuple(kda) if kda else "")
        said = {True: "Victoire. ", False: "Défaite. "}.get(win, "")
        self.add("ouverture", "even", "Ta partie avec %s" % self.d["champion_name"], title, said + "Voilà le fil.")

    def first_clear(self) -> None:
        c = self.m["clear"]
        me, foe, gap, at = c["me"], c["rival"], c["gap"], c["at"]
        if gap is None or not me or not foe:
            return
        # au même camp : le sixième contre le sixième, ou le cinquième si l'un des deux en saute un
        mine = me["t1"] if me["count"] == at else foe["t1"] + gap
        theirs = foe["t1"] if foe["count"] == at else me["t1"] - gap
        tone = "even" if abs(gap) < SAME_CLEAR else "good" if gap < 0 else "bad"
        title = {"good": "Tu démarres plus vite.", "bad": "%s démarre plus vite." % _cap(self.foe),
                 "even": "Même vitesse au départ."}[tone]
        what = "Premier tour fini" if at >= 6 else "%s camp fini" % _NTH.get(at, "Dernier")
        text = "%s à %s, " % (what, fmt_time(mine))
        text += "comme %s." % self.foe if tone == "even" else "environ %d s %s %s." % (
            abs(gap), "avant" if gap < 0 else "après", self.foe)
        self.add("tour", tone, "Premier tour", title, text, "course", "clear",
                 race=[{"label": "Toi", "t": round(mine), "me": True}, {"label": self.foe, "t": round(theirs), "me": False}])

    def advantages(self) -> None:
        told = any(s["id"] == "tour" for s in self.slides)
        fall = self.adv.get("descent") if self.adv["peak"] else None
        rows = [r for r in self.adv["list"] if r["verdict"] != "inconnu" and not (told and r["from"] == "clear")
                and not self.later(r, fall)]
        clear = [r for r in rows if r["verdict"] != "rendu" or r["cause"]]
        rows = clear or rows                       # un avantage rendu sans raison connue n'apprend rien : seulement faute de mieux
        if not rows:
            return
        size = lambda r: (_SIZE.get(r["from"], 0), r["delta"] or 0)                                            # noqa: E731
        kept = [rows[0], max(rows, key=size)]
        kept += sorted((r for r in rows if r["verdict"] == "creuse"), key=lambda r: -(r["delta"] or 0))[:1]
        kept += sorted((r for r in rows if r["verdict"] == "rendu"), key=lambda r: r["delta"] or 0)[:1]
        ids = {r["id"] for r in kept}
        for r in rows:
            if r["id"] in ids:
                self.add("avantage%d" % r["id"], _TONE.get(r["verdict"], "even"), fmt_time(r["t1"]), _cap(r["label"]) + ".",
                         self.after(r), "carte", "a%d" % r["id"], at=r["t1"], weight=abs(r["delta"] or 0))

    def later(self, r: dict, fall: dict | None) -> bool:
        """Rendu par une mort que la chute de ton avance raconte déjà, ou arrivée après l'avantage suivant : une mort, un seul écran."""
        dead = _death(r)
        if r["verdict"] != "rendu" or r["cause"] not in ("mort", "mort_or") or not dead:
            return False
        main = self.axes.get("main") or {}
        if fall and main.get("id") == "avance" and main.get("cause") == r["cause"] != fall["cause"]:
            return False                           # la chute dit autre chose : cet écran est celui qui montre le point à travailler
        return bool(fall and fall["t0"] <= dead["t"] <= fall["t1"]) or any(r["t1"] < x["t1"] <= dead["t"] for x in self.adv["list"])

    def after(self, r: dict) -> str:
        """Ce que l'avantage est devenu, en une phrase ou deux."""
        dead, cause, fell = _death(r), r["cause"], "Tu tombes dans l'action. " if r.get("costly") else ""
        if r["verdict"] != "rendu":
            took = [x["text"] for x in r["took"] if x["kind"] != "kill"][:2] or [x["text"] for x in r["took"]][:1]
            end = "cet avantage est creusé." if r["verdict"] == "creuse" else "tu gardes cet avantage."
            fell = "À %s, tu meurs. " % fmt_time(dead["t"]) if dead and dead["t"] - r["t1"] <= SAME_TIME else fell     # juste après : on la dit
            return fell + ("%s : %s" % (_cap(_join([t.split(", environ")[0] for t in took])), end) if took else _cap(end))
        if cause in ("mort", "mort_or") and dead:
            return "%sÀ %s, %s : cet avantage est rendu." % (fell, fmt_time(dead["t"]), dead["text"])
        waits = r["camps"]["up"]
        said = {"rien_pris": "Ni objectif ni tourelle derrière", "ganks_sans": "Ensuite, des ganks sans élimination",
                "camps": "Pendant ce temps, %d de tes camps attendent" % waits if waits >= 2 else "Moins de monstres que %s ensuite" % self.foe,
                "creux": "Ensuite, du temps sans camp ni combat",
                "objectif_contre": "L'autre équipe prend un objectif loin de toi",
                "equipe": "Pendant ce temps, ton équipe recule"}.get(cause or "")
        return "%s : cet avantage est rendu." % said if said else \
            "L'écart recule de %s po en trois minutes, sans raison nette." % _po(abs(r["delta"])) if r["delta"] else "Cet avantage est rendu."

    def peak(self) -> None:
        p = self.adv["peak"]
        if not p:
            return
        text = "+%s po sur %s. " % (_po(p["gold"]), self.foe)
        text += "Ton équipe est devant aussi." if p["team_state"] == "devant" else \
            "Ton équipe est %s : là, c'est toi qui donnes le rythme." % ("à égalité" if p["team_state"] == "egalite" else "derrière")
        self.add("sommet", "good", fmt_time(p["t"]), "Ton plus haut.", text, "carte", "pic", at=p["t"], twin=True)

    def turn(self) -> None:
        f = self.adv.get("descent")
        if f:
            cs, dead = f["cs"], f["deaths"]
            title = {"camps": "Puis tes camps attendent.", "mort": "Puis tu tombes.", "mort_or": "Puis tu tombes, l'or en poche.",
                     "ganks_sans": "Puis des ganks sans élimination."}.get(f["cause"] or "", "Puis l'avance s'en va.")
            text = "%s monstres contre %s. " % (cs["me"], cs["rival"]) if cs and cs["me"] < cs["rival"] else ""
            kept = f["gold1"] / f["gold0"]
            gone = "l'avance disparaît" if kept < GONE else "presque toute l'avance s'en va" if kept <= NEARLY else "l'avance fond de moitié"
            text += "%s, et %s." % (_cap(_pl(dead, "mort", "morts")), gone) if dead else "%s, sans une seule mort." % _cap(gone)
            self.add("bascule", "bad", "%s à %s" % (fmt_time(f["t0"]), fmt_time(f["t1"])), title, text, "courbe",
                     at=f["t0"], twin=True, span=[f["t0"], f["t1"]])
        elif self.d.get("win") is False:
            lost = [m for m in self.moments if m["views"][self.team]["verdict"] == "bad"]
            if lost:
                m = max(lost, key=lambda m: abs(m["views"][self.team]["swing"]))
                self.add("bascule", "bad", fmt_time(m["t0"]), "Le moment qui coûte le plus.", m["views"][self.team]["title"] + ".",
                         "carte", "m%d" % m["id"], at=m["t0"])

    def work(self) -> None:
        """Le point à travailler se montre : si aucun écran ne montre un de ses moments, le premier qui le peut."""
        main = self.axes.get("main")
        if not main or main.get("more"):
            return
        rows = [e for e in main.get("moments") or [] if self.scenes.get(e.get("scene"))]
        if any(self.scenes[e["scene"]] in self.shown for e in rows):
            return
        for e in sorted(rows, key=lambda e: e.get("tone") != "bad"):
            title, _, rest = e["text"].split(", ", 1)[1].partition(" : ")
            text = (_cap(rest) + " " if rest else "") + "C'est le point à travailler."
            if self.add("travail", "bad", fmt_time(e["t"]), _cap(title).rstrip(".") + ".", text, "carte", e["scene"], at=e["t"]):
                return

    def his_camps(self) -> None:
        """L'autre jungler meurt : tu vas chez lui, ou pas. Un seul écran, et d'abord ce qui est réussi."""
        rows = [r for r in self.inv["list"] if r["case"] in ("pris", "laisse")]
        for r in sorted(rows, key=lambda r: (r["case"] != "pris", -len(r["taken"] or r["near"]), r["t"])):
            good = r["case"] == "pris"
            text = "Tu prends %s chez lui avant son retour." % _pl(len(r["taken"]), "camp", "camps") if good else \
                "Au moins un de ses camps est sans doute à ta portée. Tu n'y vas pas."
            if self.add("chez_lui", "good" if good else "bad", fmt_time(r["t"]), "%s meurt." % _cap(self.foe), text, "carte",
                        "v%d" % r["id"], at=r["t"]):
                return

    def objective(self) -> None:
        rows = list(enumerate(self.m["objectives"]))
        if not rows or ((self.axes.get("main") or {}).get("id") == "objectif" and any(s["id"] == "travail" for s in self.slides)):
            return
        missed = lambda o: not o["ours"] and o["me"]["state"] in ("mort", "loin", "retard")                    # noqa: E731
        for i, o in sorted((r for r in rows if not r[1].get("shared")), key=lambda r: (-_WEIGHT.get(r[1]["type"], 1) - missed(r[1]), r[1]["t"])):
            tone = "bad" if missed(o) else "good" if o["ours"] and o["me"]["state"] in ("place", "retard") else "even"
            if self.add("objectif", tone, fmt_time(o["t"]), "%s pour %s." % (o["label"], "ton équipe" if o["ours"] else "l'autre équipe"),
                        (_TAKEN if o["ours"] else _STATE).get(o["me"]["state"]), "carte", "o%d" % i, at=o["t"]):
                return

    def best(self) -> None:
        rows = [m for m in self.moments if m["views"][self.team]["verdict"] == "good" and m["views"][self.team]["case"] == "present"]
        for i, m in enumerate(sorted(rows, key=lambda m: -abs(m["views"][self.team]["swing"]))):
            if self.add("moment", "good", fmt_time(m["t0"]), "Un autre bon moment." if i else "Ton meilleur moment.", m["views"][self.team]["title"] + ".", "carte",
                        "m%d" % m["id"], at=m["t0"]):
                return

    def balance(self) -> None:
        v = self.axes.get("verdict") or {}
        if v.get("case") in ("ailleurs", "equipe_seule"):
            self.add("equilibre", "even", "Le reste de la partie", v["title"], "Ça n'explique pas tout. La suite dépend de toi.",
                     "bilan", figures=v.get("figures") or [])

    def last(self) -> None:
        lines, main = [], self.axes.get("main")
        good, even = self.axes.get("good") or [], self.axes.get("even") or []
        if good:
            lines.append({"tone": "good", "label": "À garder", "text": good[0]["text"]})
        elif even:                                 # rien de mieux qu'une égalité : on la dit telle quelle
            lines.append({"tone": "even", "label": "À égalité", "text": even[0]["text"]})
        if main:
            if not main.get("more"):               # rien à corriger : la ligne « À garder » dit déjà ce qui est réussi
                lines.append({"tone": "bad", "label": "À travailler", "text": main["title"] + "."})
            lines.append({"tone": "next", "label": main["do"].get("label") or "La prochaine fois", "text": main["do"]["text"]})
        self.add("garder", "even", "Et maintenant", "C'était ta partie." if len(lines) < 2 else "Rien à corriger ici." if main and main.get("more") else
                 "Ce que tu gardes, ce que tu travailles.",
                 None if lines else "Le détail est dans la vue Avancé.", "bilan", lines=lines)

    @staticmethod
    def place(s: dict) -> tuple[int, float]:
        """L'ouverture et le premier tour, puis la partie dans l'ordre du temps, puis ce qu'il en reste."""
        ends = {"ouverture": 0, "tour": 1, "equilibre": 3, "garder": 4}
        return ends.get(s["id"], 2), s["at"] or 0.0

    def cut(self) -> None:
        """Trop long : ses camps puis l'objectif partent d'abord, puis le meilleur moment s'il reste un autre bon écran, puis les petits avantages."""
        drop = lambda s: self.slides.remove(s)                                                                 # noqa: E731
        for sid in ("chez_lui", "objectif", "moment"):
            s = next((s for s in self.slides if s["id"] == sid), None)
            others = [x for x in self.slides if x is not s and x["tone"] == "good"]
            if len(self.slides) > MOST and s and (s["tone"] != "good" or others):
                drop(s)
        while len(self.slides) > MOST:
            rows = [s for s in self.slides if s["id"].startswith("avantage")]
            if len(rows) < 2:
                break
            drop(min(rows, key=lambda s: s["weight"]))


def build(analysis: dict | None, digest: dict | None, axes: dict | None) -> dict:
    """`digest` et `axes` : le résumé gardé de cette partie et le bloc `axes` de la réponse. Ne lève rien."""
    try:
        s = _Story(analysis, digest, axes)
        s.opening()
    except BROKEN:
        return {"v": VERSION, "slides": [], "why": NONE}
    for part in (s.first_clear, s.advantages, s.peak, s.turn, s.work, s.objective, s.best, s.his_camps, s.balance, s.last):
        try:
            part()
        except BROKEN:                             # bloc absent : ses écrans manquent, pas les autres
            continue
    s.cut()
    s.slides.sort(key=s.place)                     # tri stable : le plus haut reste devant ce qui le suit
    for slide in s.slides:
        for key in ("weight", "at", "twin"):
            slide.pop(key, None)
    if len(s.slides) < LEAST:
        return {"v": VERSION, "slides": [], "why": NONE}
    return {"v": VERSION, "slides": s.slides, "why": None}
