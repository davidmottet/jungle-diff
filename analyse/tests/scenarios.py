"""Des parties écrites à la main, dont on connaît la bonne réponse : qui est où, qui tue qui, qui gagne quoi.

Ce ne sont pas de vraies parties. Chacun attend sur sa lane, les deux junglers suivent un trajet donné, et l'or par minute
est celui qu'on veut. `Scene(...).measures()` et `.advantage()` rendent ce que l'analyse en dit.
"""
from __future__ import annotations

from analyse import avance, geo, invasion, jungle, lane, lineup, mesures, story

ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
SPOT = {"TOP": (1500, 12500), "MIDDLE": (7000, 7000), "BOTTOM": (12700, 1900), "UTILITY": (12500, 1700)}
TEAMS = {"blue": ("Garen", "Evelynn", "Ahri", "Jinx", "Thresh"), "red": ("Darius", "LeeSin", "Zed", "Caitlyn", "Lulu")}
ME, RIVAL = "Evelynn", "LeeSin"
MID, FOE = "Ahri", "Zed"
ROUTE = ("gromp", "blue", "wolves", "raptors", "red", "krugs")
DRAGON, BARON = (9866.0, 4414.0), (5007.0, 10471.0)


def camp(name: str, team: str = "blue", dx: float = 0, dy: float = 0) -> tuple[float, float]:
    c = geo.camp_by_id("%s_%s" % (team, name))
    return c["x"] + dx, c["y"] + dy


def clear(start: float, team: str = "blue", stay: float = 14, walk: float = 8, route=ROUTE) -> list[tuple]:
    """Un tour de jungle : [(arrivée, départ, lieu)…]."""
    out, t = [], start
    for name in route:
        out.append((t, t + stay, camp(name, team)))
        t += stay + walk
    return out


class Scene:
    def __init__(self, minutes: float = 16, me=None, rival=None, lead=None, team_lead=None, kills=(), objectives=(),
                 jungle_cs=None, pocket=None, gold: bool = True, events: bool = True, hidden=(),
                 mid=None, foe=None, mid_cs=None):
        """`me`, `rival` : [(arrivée, départ, lieu)…]. `lead(minute)` : l'avance d'or. `hidden` : [(champion, de, à)…].
        `mid`, `foe` : les trajets des deux mids, sinon ils restent dans leur lane. `mid_cs(minute)` : leurs sbires."""
        n = int(minutes * 60)
        self.length = float(n)
        self.players = [{"champion": c, "champion_name": c, "team": t, "position": r, "me": c == ME}
                        for t in TEAMS for c, r in zip(TEAMS[t], ROLES)]
        self.tracks = {}
        for p in self.players:
            x, y = SPOT.get(p["position"], (0, 0))
            shift = 0 if p["team"] == "blue" else 900
            stops = {ME: me or [], RIVAL: rival or [], **{c: s for c, s in ((MID, mid), (FOE, foe)) if s}}.get(p["champion"], [(0, n, (x + shift, y + shift))])
            self.tracks[p["champion"]] = self._track(n, p["team"], stops)
        self.kills = [{"t": float(t), "victim": v, "killer": k, "assisters": list(a), "x": float(p[0]), "y": float(p[1])}
                      for t, v, k, a, p in kills]
        for k in self.kills:                       # le mort disparaît de la carte, puis revient à la fontaine
            tr, team = self.tracks[k["victim"]], next(p["team"] for p in self.players if p["champion"] == k["victim"])
            back = k["t"] + geo.respawn_seconds(k["t"])
            i, here = int(k["t"]) + 1, (tr["x"][int(k["t"])], tr["y"][int(k["t"])])
            while i < n and (i < back + 6 or (k["victim"] in (ME, RIVAL) and (tr["x"][i], tr["y"][i]) == here)):
                tr["x"][i], tr["y"][i] = (None, None) if i < back else geo.FOUNTAIN[team]
                i += 1
        for champ, a, b in hidden:
            for i in range(int(a), min(n, int(b))):
                self.tracks[champ]["x"][i] = self.tracks[champ]["y"][i] = None
        self.objectives = [{"t": float(t), "type": kind, "subtype": None, "team": team, "killer": k, "assisters": [],
                            "x": (DRAGON if kind == "Dragon" else BARON)[0], "y": (DRAGON if kind == "Dragon" else BARON)[1]}
                           for t, kind, team, k in objectives]
        self.facts = {"kills": self.kills if events else None, "objectives": self.objectives if events else None,
                      "buildings": [], "minutes": self._minutes(lead, team_lead, jungle_cs, pocket, mid_cs) if gold else None,
                      "final": {}, "purchases": None, "samples": None}

    @staticmethod
    def _track(n: int, team: str, stops: list[tuple]) -> dict:
        x, y = [0.0] * n, [0.0] * n
        t, here = 0, geo.FOUNTAIN[team]
        for a, b, p in stops:
            a, b = int(a), min(n, int(b))
            # de la fontaine, il part juste à temps ; ensuite il marche d'un lieu à l'autre sans s'arrêter
            go = max(t, a - max(1, int(geo.dist(here, p) / 400.0))) if t == 0 else t
            for i in range(t, min(a, n)):
                k = max(0, i - go) / max(1, a - go)
                x[i], y[i] = here[0] + k * (p[0] - here[0]), here[1] + k * (p[1] - here[1])
            for i in range(a, b):
                x[i], y[i] = float(p[0]), float(p[1])
            t, here = max(t, b), p
        home = geo.FOUNTAIN[team]                  # fini : à pied jusqu'à la fontaine, puis plus rien
        walk = geo.dist(here, home) / 400.0
        for i in range(t, n):
            k = min(1.0, (i - t) / max(1.0, walk))
            x[i], y[i] = here[0] + k * (home[0] - here[0]), here[1] + k * (home[1] - here[1])
        return {"x": x, "y": y, "inf": [0] * n}

    def _minutes(self, lead, team_lead, jungle_cs, pocket, mid_cs=None) -> dict:
        ts = [60.0 * i for i in range(int(self.length // 60) + 1)]
        champs = [p["champion"] for p in self.players]
        gold = {c: [500 + 350 * i for i in range(len(ts))] for c in champs}
        for i in range(len(ts)):
            gold[ME][i] += round(lead(i)) if lead else 0
            gold["Garen"][i] += round(team_lead(i) - (lead(i) if lead else 0)) if team_lead else 0
        cs = {c: [0] * len(ts) for c in champs}
        for champ, side in ((ME, 0), (RIVAL, 1)):
            cs[champ] = [round(jungle_cs(i)[side]) if jungle_cs else 6 * i for i in range(len(ts))]
        for champ, side in ((MID, 0), (FOE, 1)) if mid_cs else ():
            cs[champ] = [round(mid_cs(i)[side]) for i in range(len(ts))]
        return {"t": ts, "gold": gold, "gold_now": {c: [round(pocket(i)) if pocket and c == ME else 300 for i in range(len(ts))]
                                                    for c in champs},
                "level": {c: [min(18, 1 + i // 2) for i in range(len(ts))] for c in champs}, "cs": cs, "jungle_cs": cs}

    def run(self) -> dict:
        j = jungle.analyse(self.players, self.tracks, self.length, kills=self.facts["kills"], objectives=self.facts["objectives"])
        args = (self.players, self.tracks, self.length, j["deaths"], j["junglers"], self.facts)
        told = story.build(*args, {"champion": ME, "team": "blue"})
        line = lineup.build(*args, j["teams"], told, told["heroes"])
        ctx = story.Ctx(*args)
        counted = mesures.build(ctx, j["teams"], line)
        return {**j, "measures": counted, "advantage": avance.build(ctx, counted, j["teams"], told),
                "invasions": invasion.build(ctx, counted, j["teams"]), "lanes": lane.build(ctx, line, told)}

    def measures(self, team: str = "blue") -> dict:
        return self.run()["measures"]["teams"][team]

    def lane(self, team: str = "blue") -> dict:
        return self.run()["lanes"]["MIDDLE"]["measures"]["teams"][team]

    def advantage(self, team: str = "blue") -> dict:
        return self.run()["advantage"]["teams"][team]

    def invasions(self, team: str = "blue") -> dict:
        return self.run()["invasions"]["teams"][team]
