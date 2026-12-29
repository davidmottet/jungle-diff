"""Parties fabriquées autour du bot, pour éprouver le verdict de duo.py. Ce ne sont pas de vraies parties.

Deux usages :
- un scénario dont la vérité est connue (« le support tombe seul devant, trois fois ») ;
- des parties au hasard, sans aucune cause : qui gagne, qui tombe, qui est là et à quelle distance se tirent
  séparément. Tout ce que l'appli y « trouve » est une fausse accusation.

Les icônes se cachent comme sur la minimap : quand deux champions sont à moins de `HIDDEN` unités, l'un des deux peut
prendre la position de l'autre, marquée « déduite ».
"""
from __future__ import annotations

import random

from jungledebrief import geo, jungle, lineup
from jungledebrief.locate import STRUCTURES

LENGTH = 1500
SPEED = 390.0
HIDDEN = 700.0
CHAMPS = {("blue", "TOP"): "Garen", ("blue", "JUNGLE"): "Evelynn", ("blue", "MIDDLE"): "Ahri",
          ("blue", "BOTTOM"): "Jinx", ("blue", "UTILITY"): "Thresh", ("red", "TOP"): "Darius",
          ("red", "JUNGLE"): "LeeSin", ("red", "MIDDLE"): "Zed", ("red", "BOTTOM"): "Caitlyn", ("red", "UTILITY"): "Lulu"}
ROLE = {c: r for (_t, r), c in CHAMPS.items()}
TEAM = {c: t for (t, _r), c in CHAMPS.items()}
ADC = {"blue": "Jinx", "red": "Caitlyn"}
SUP = {"blue": "Thresh", "red": "Lulu"}
JUN = {"blue": "Evelynn", "red": "LeeSin"}
OTHER = {"blue": "red", "red": "blue"}
RIVER = (4600.0, 10200.0)
#: tourelle extérieure bot de chaque équipe
TOWER = {t: tuple(float(v) for v in STRUCTURES[t][2]) for t in ("blue", "red")}
PTS = geo.LANES["bot"]


def on_lane(share: float) -> tuple[float, float]:
    """Un point de la bot lane : 0 à la base bleue, 1 à la base rouge."""
    sizes = [geo.dist(a, b) for a, b in zip(PTS, PTS[1:])]
    left = max(0.0, min(1.0, share)) * sum(sizes)
    for a, b, size in zip(PTS, PTS[1:], sizes):
        if left <= size:
            return a[0] + (b[0] - a[0]) * left / size, a[1] + (b[1] - a[1]) * left / size
        left -= size
    return PTS[-1]


SIZE = sum(geo.dist(a, b) for a, b in zip(PTS, PTS[1:]))


def spot(team: str, ahead: float) -> tuple[float, float]:
    """`ahead` unités au-delà du milieu de la lane, vu de cette équipe (négatif : dans sa moitié)."""
    k = 0.5 + ahead / SIZE
    return on_lane(k if team == "blue" else 1.0 - k)


class Game:
    """`fights` : [{t, loser, dead: [champions], at: {champion: (x, y)}, killer}] ; ceux qui ne sont pas dans `at` restent
    où ils sont. `script` ajoute des combats connus ; `chance` en tire au hasard."""

    def __init__(self, seed: int = 1, length: int = LENGTH, hide: bool = True):
        self.rnd = random.Random(seed)
        self.length, self.hide = length, hide
        self.fights: list[dict] = []
        self.pace = {c: self.rnd.uniform(0.94, 1.06) for c in TEAM}
        self.stats = {c: self._stats(c) for c in TEAM}
        self.extra_gold = dict.fromkeys(TEAM, 0.0)
        self.buildings: list[dict] = []
        self.objectives: list[dict] = []
        self.moves: list[tuple] = []        # (début, fin, champion, lieu) : où il est avant de rejoindre le combat
        self.secret: list[tuple] = []       # (champion, début, fin) : icône jamais vraiment vue

    def _stats(self, champ: str) -> dict:
        r = self.rnd
        sup = ROLE[champ] == "UTILITY"
        magic = champ in ("Ahri", "Evelynn", "Lulu")
        return {"per_gold": r.uniform(1.1, 2.1), "cc": r.uniform(12, 45) if sup else r.uniform(4, 20),
                "protect": r.uniform(3000, 9000) if sup else 0, "vision": r.uniform(35, 65) if sup else r.uniform(12, 28),
                "magic": 0.85 if magic else 0.1, "taken": r.uniform(12000, 24000)}

    # ------------------------------------------------------------- combats
    def fight(self, t: float, loser: str, dead: list[str], at: dict, killer: str | None = None) -> "Game":
        self.fights.append({"t": float(t), "loser": loser, "dead": list(dead), "at": dict(at),
                            "killer": killer or ADC[OTHER[loser]]})
        return self

    def both(self, around: float, gap: float = 700.0) -> dict:
        """Les deux duos face à face, le front à `around` unités au-delà du milieu (vu des bleus)."""
        out = {}
        for team, sign in (("blue", 1.0), ("red", -1.0)):
            a, s = self.rnd.uniform(500, 800), self.rnd.uniform(250, 450)
            out[ADC[team]] = spot(team, sign * around - a)
            out[SUP[team]] = spot(team, sign * around - s)
        return out

    def plain(self, t: float, loser: str, who: str = "adc", around: float = 0.0) -> "Game":
        """Un 2 contre 2 perdu, sans rien de particulier."""
        return self.fight(t, loser, [(ADC if who == "adc" else SUP)[loser]], self.both(around))

    def support_ahead(self, t: float, team: str, tower: bool = False) -> "Game":
        at = self.both(1500.0 if team == "blue" else -1500.0)
        at[SUP[team]] = TOWER[OTHER[team]] if tower else spot(team, 1500)
        at[ADC[team]] = spot(team, -1700)
        return self.fight(t, team, [SUP[team]], at)

    def adc_ahead(self, t: float, team: str) -> "Game":
        at = self.both(1500.0 if team == "blue" else -1500.0)
        at[ADC[team]], at[SUP[team]] = spot(team, 1500), spot(team, -1700)
        return self.fight(t, team, [ADC[team]], at)

    def adc_left(self, t: float, team: str, useful: bool = False) -> "Game":
        """L'ADC tombe dans sa moitié, son support est parti en rivière (et y prend une élimination si `useful`)."""
        at = self.both(-1500.0 if team == "blue" else 1500.0)
        at[SUP[team]] = (8300.0, 6300.0)
        self.fight(t, team, [ADC[team]], at)
        if useful:
            mid = CHAMPS[(OTHER[team], "MIDDLE")]
            self.fight(t + 6, OTHER[team], [mid], {mid: (8000.0, 6900.0), SUP[team]: (8300.0, 6300.0)}, SUP[team])
        return self

    def covers(self, t: float, team: str, who: str = "support") -> "Game":
        """Les deux sont devant ensemble ; l'un reste pendant que l'autre recule, et c'est celui qui reste qui tombe."""
        stays, runs = (SUP, ADC) if who == "support" else (ADC, SUP)
        at = self.both(1500.0 if team == "blue" else -1500.0)
        at[stays[team]], at[runs[team]] = spot(team, 1200), spot(team, -2600)
        self.moves += [(t - 14, t - 9, runs[team], spot(team, 1100)), (t - 14, t - 9, stays[team], spot(team, 1200))]
        return self.fight(t, team, [stays[team]], at)

    def back_from_base(self, t: float, team: str) -> "Game":
        """L'ADC tombe dans sa moitié pendant que son support revient de la base."""
        at = self.both(-1500.0 if team == "blue" else 1500.0)
        at[SUP[team]] = spot(team, -5200)
        self.moves.append((t - 34, t - 18, SUP[team], geo.FOUNTAIN[team]))
        return self.fight(t, team, [ADC[team]], at)

    def at_the_dragon(self, t: float, team: str) -> "Game":
        """L'ADC tombe pendant que son support est au dragon que son équipe prend, sans être cité par le jeu."""
        self.adc_left(t, team)
        self.fights[-1]["at"][SUP[team]] = (9500.0, 4100.0)
        self.objectives.append({"t": t + 9.0, "type": "Dragon", "subtype": "Fire", "team": team, "killer": JUN[team],
                                "assisters": [], "x": 9866.0, "y": 4414.0, "stolen": False})
        return self

    def with_jungler(self, t: float, team: str, foe: bool = False) -> "Game":
        """Le support tombe devant avec le jungler de son équipe à côté (`foe` : c'est celui d'en face, icône cachée)."""
        self.support_ahead(t, team)
        champ = JUN[OTHER[team] if foe else team]
        x, y = self.fights[-1]["at"][SUP[team]]
        self.fights[-1]["at"][champ] = (x - 500.0, y + 500.0)
        self.fights[-1]["silent"] = champ
        if foe:
            self.secret.append((champ, int(t) - 16, int(t) + 8))
        return self

    def gank(self, t: float, team: str, who: str = "adc") -> "Game":
        at = self.both(0.0)
        x, y = at[ADC[team]]
        at[JUN[OTHER[team]]] = (x - 500.0, y + 900.0)
        at[JUN[team]] = RIVER
        return self.fight(t, team, [(ADC if who == "adc" else SUP)[team]], at, JUN[OTHER[team]])

    def dive(self, t: float, team: str) -> "Game":
        """Les deux sous la tourelle adverse."""
        x, y = TOWER[OTHER[team]]
        at = self.both(3000.0 if team == "blue" else -3000.0)
        at[ADC[team]], at[SUP[team]] = (x - 300, y - 300), (x - 250, y + 350)
        return self.fight(t, team, [ADC[team], SUP[team]], at)

    def chance(self, first: float = 110.0, last: float = 840.0, away_rate: float = 0.22) -> "Game":
        """Des combats au hasard : aucune des situations tirées ne change qui gagne ni qui tombe."""
        r, t = self.rnd, first + self.rnd.uniform(0, 60)
        while t < last:
            loser = r.choice(("blue", "red"))
            at = self.both(r.gauss(0, 1700))
            for team in ("blue", "red"):
                if r.random() < away_rate:              # l'un des deux est ailleurs : base, rivière, ou loin derrière
                    away = r.choice((ADC, SUP, SUP))[team]
                    at[away] = r.choice((geo.FOUNTAIN[team], (8300.0, 6300.0), spot(team, -r.uniform(2500, 4000))))
                if r.random() < 0.3:
                    x, y = spot(team, r.uniform(-900, 900))
                    at[JUN[team]] = (x + r.uniform(-700, 300), y + r.uniform(200, 1200))
            there = lambda tm: [c for c in at if TEAM[c] == tm and geo.dist(at[c], spot("blue", 0)) < 5200]     # noqa: E731
            dead = r.sample(there(loser), min(len(there(loser)), 2 if r.random() < 0.35 else 1))
            if there(OTHER[loser]) and r.random() < 0.25:
                dead.append(r.choice(there(OTHER[loser])))
            r.shuffle(dead)
            foes = there(OTHER[loser])
            if dead and foes:
                self.fight(t, loser, dead, at, r.choice(foes))
            t += r.uniform(50, 130)
        return self

    # ------------------------------------------------------------- trajets
    def _home(self, champ: str, t: float) -> tuple[float, float]:
        team, role = TEAM[champ], ROLE[champ]
        if role == "TOP":
            return (2100.0, 12300.0) if team == "blue" else (2700.0, 12900.0)
        if role == "MIDDLE":
            return (6900.0, 6900.0) if team == "blue" else (7900.0, 7900.0)
        if role == "JUNGLE":
            own = [c for c in geo.load_camps() if c.get("team") == team and c.get("kind") in ("camp", "buff")]
            c = own[int(t // 25) % len(own)]
            return float(c["x"]), float(c["y"])
        return spot(team, -750.0 if role == "BOTTOM" else -450.0)

    def build(self) -> "Game":
        r = self.rnd
        self.fights.sort(key=lambda f: f["t"])
        self.kills, busy, until = [], {c: [] for c in TEAM}, dict.fromkeys(TEAM, -1.0)
        for f in self.fights:
            for c, p in f["at"].items():
                busy[c].append((f["t"], p))
            for i, c in enumerate(f["dead"]):
                t = f["t"] + 3.0 * i
                if until[c] > t - 15 or t >= self.length - 40:
                    continue
                x, y = f["at"][c]
                foe = f["killer"] if TEAM[f["killer"]] != TEAM[c] else ADC[OTHER[TEAM[c]]]
                until[c] = t + geo.respawn_seconds(t)
                helpers = [m for m in f["at"] if m != f.get("silent") and TEAM[m] == TEAM[foe] and m != foe and geo.dist(f["at"][m], (x, y)) < 2000]
                self.kills.append({"t": t, "victim": c, "killer": foe, "assisters": helpers, "x": x, "y": y,
                                   "until": until[c], "source": "client"})
        self.kills.sort(key=lambda k: k["t"])
        self.tracks = {}
        for champ, team in TEAM.items():
            pos, xs, ys, wob = list(geo.FOUNTAIN[team]), [], [], [0.0, 0.0]
            downs = [(k["t"], k["until"]) for k in self.kills if k["victim"] == champ]
            for k in range(self.length):
                if any(a <= k < b for a, b in downs):
                    xs.append(None), ys.append(None)
                    pos = list(geo.FOUNTAIN[team])
                    continue
                goal = next((p for t, p in busy[champ] if t - 16 <= k <= t + 6), None)
                goal = next((p for a, b, c, p in self.moves if c == champ and a <= k <= b), goal)
                if goal in (geo.FOUNTAIN["blue"], geo.FOUNTAIN["red"]):
                    pos = list(goal)
                wob = [0.8 * w + r.gauss(0, 90) for w in wob]
                if goal is None:
                    x, y = self._home(champ, float(k))
                    goal = (x + wob[0], y + wob[1])
                d = geo.dist(tuple(pos), goal)
                step = min(d, SPEED * (2.5 if d > 6000 and goal in [p for _t, p in busy[champ]] else 1.0))
                if d > 1:
                    pos = [pos[0] + (goal[0] - pos[0]) * step / d, pos[1] + (goal[1] - pos[1]) * step / d]
                xs.append(round(pos[0] + r.gauss(0, 60))), ys.append(round(pos[1] + r.gauss(0, 60)))
            self.tracks[champ] = {"x": xs, "y": ys, "inf": [0] * self.length}
        if self.hide:
            self._hide()
        for champ, a, b in self.secret:
            self.tracks[champ]["inf"][a:b] = [1] * (b - a)
        return self

    def _hide(self) -> None:
        """Deux icônes trop proches : pendant quelques secondes, l'une prend la place de l'autre."""
        names = list(TEAM)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                A, B, k = self.tracks[a], self.tracks[b], 0
                while k < self.length:
                    if A["x"][k] is not None and B["x"][k] is not None and not A["inf"][k] and not B["inf"][k] \
                            and geo.dist((A["x"][k], A["y"][k]), (B["x"][k], B["y"][k])) < HIDDEN and self.rnd.random() < 0.3:
                        under, over = (A, B) if self.rnd.random() < 0.5 else (B, A)
                        for j in range(k, min(self.length, k + self.rnd.randint(2, 9))):
                            if under["x"][j] is None or over["x"][j] is None:
                                break
                            under["x"][j], under["y"][j], under["inf"][j] = over["x"][j], over["y"][j], 1
                        k += 9
                    k += 1

    # ------------------------------------------------------------- données et analyse
    def _gold(self, champ: str, t: float) -> int:
        role = ROLE[champ]
        rate = {"UTILITY": 4.4, "JUNGLE": 6.0}.get(role, 6.8) * self.pace[champ]
        dead = sum(min(t, k["until"]) - k["t"] for k in self.kills if k["victim"] == champ and k["t"] <= t)
        return int(500 + rate * max(0.0, t - 90 - 1.5 * dead) + self.extra_gold[champ] * min(1.0, t / 840.0)
                   + sum(300 for k in self.kills if k["killer"] == champ and k["t"] <= t)
                   + sum(150 for k in self.kills if champ in k["assisters"] and k["t"] <= t))

    def _level(self, champ: str, t: float) -> int:
        dead = sum(min(t, k["until"]) - k["t"] for k in self.kills if k["victim"] == champ and k["t"] <= t)
        x = max(0.0, (t - 60 - dead) * self.pace[champ])
        return max(1, min(18, 1 + int((x / 60.0) ** 0.85)))

    def players(self, me: str = "Evelynn") -> list[dict]:
        return [{"champion": c, "champion_name": "Lee Sin" if c == "LeeSin" else c, "team": t, "position": ROLE[c],
                 "me": c == me} for c, t in TEAM.items()]

    def facts(self, mode: str = "client") -> dict:
        """`mode` : « client » (chronologie), « live » (données du jeu, lieux lus sur la minimap), « minimap »."""
        out = {"kills": None, "objectives": None, "buildings": None, "minutes": None, "samples": None, "final": {}}
        lost = {t: sum(1 for k in self.kills if TEAM[k["victim"]] == t) for t in ("blue", "red")}
        gold = {t: sum(self._gold(c, self.length) for c in TEAM if TEAM[c] == t) for t in ("blue", "red")}
        winner = "blue" if gold["blue"] - 300 * lost["blue"] >= gold["red"] - 300 * lost["red"] else "red"
        for c, t in TEAM.items():
            s, g = self.stats[c], self._gold(c, self.length)
            dmg = int(g * s["per_gold"])
            out["final"][c] = {
                "gold": g, "win": t == winner, "damage_champions": dmg, "damage_magic": int(dmg * s["magic"]),
                "damage_physical": int(dmg * (1 - s["magic"])), "damage_true": 0, "cc_time": int(s["cc"]),
                "heal_team": int(s["protect"]), "shield_team": 0, "vision": int(s["vision"]), "damage_taken": int(s["taken"]),
                "kills": sum(1 for k in self.kills if k["killer"] == c), "deaths": sum(1 for k in self.kills if k["victim"] == c),
                "assists": sum(1 for k in self.kills if c in k["assisters"]), "cs": 40 if ROLE[c] == "UTILITY" else 170}
        if mode == "client":
            ts = [float(t) for t in range(0, self.length + 1, 60)]
            out["minutes"] = {"t": ts, "gold": {c: [self._gold(c, t) for t in ts] for c in TEAM},
                              "level": {c: [self._level(c, t) for t in ts] for c in TEAM}}
        if mode == "live":
            ts = [float(t) for t in range(0, self.length, 5)]
            out["samples"] = {"t": ts, "level": {c: [self._level(c, t) for t in ts] for c in TEAM}}
        if mode != "minimap":
            out["kills"] = [dict({k: v for k, v in q.items() if k != "until"}, source=mode,
                                 **({} if mode == "client" else {"x": None, "y": None})) for q in self.kills]
            out["objectives"], out["buildings"] = list(self.objectives), list(self.buildings)
        return out

    def analyse(self, mode: str = "client", me: str = "Evelynn") -> dict:
        """Le même enchaînement que l'appli, sans les images ni le récit : lineup.build sur ces données."""
        players, facts = self.players(me), self.facts(mode)
        j = jungle.analyse(players, self.tracks, float(self.length), kills=facts["kills"], objectives=facts["objectives"])
        self.deaths = j["deaths"]
        return lineup.build(players, self.tracks, float(self.length), j["deaths"], j["junglers"], facts, j["teams"], None,
                            {t: JUN[t] if TEAM[me] != t else me for t in ("blue", "red")})
