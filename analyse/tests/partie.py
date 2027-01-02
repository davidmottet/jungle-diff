"""Longue partie synthétique pour éprouver l'analyse : une demi-heure, des dizaines d'éliminations.

Ce n'est pas une vraie partie. Les trajets, les combats, l'or et les achats sont tirés au hasard (de façon
reproductible, à partir d'une graine). `releve(partie)` les met dans la forme que le plugin envoie (docs/RELEVE.md) ;
`debrief(partie)` lance l'analyse dessus. tests/test_ensemble.py vérifie que le plugin écrirait bien la même chose.
"""
from __future__ import annotations

import math
import random

from analyse import geo, releve as reader, run
from analyse.structures import STRUCTURES

SPEED = 400.0
XP_LEVELS = [0, 280, 660, 1140, 1720, 2400, 3180, 4060, 5040, 6120, 7300, 8580, 9960, 11440, 13020, 14700, 16480, 18360]
LANE_OF = {"TOP": "top", "MIDDLE": "mid", "BOTTOM": "bot", "UTILITY": "bot"}
LANE_SPOT = {"top": (2300.0, 12600.0), "mid": (7400.0, 7400.0), "bot": (12600.0, 2300.0)}
SPOTS = {
    "top": LANE_SPOT["top"], "mid": LANE_SPOT["mid"], "bot": LANE_SPOT["bot"],
    "river_top": (4700.0, 9700.0), "river_bot": (10200.0, 5100.0),
    "jungle_blue_top": (3800.0, 7900.0), "jungle_blue_bot": (7700.0, 3900.0),
    "jungle_red_top": (7200.0, 10900.0), "jungle_red_bot": (11000.0, 7000.0),
}
CHAMPION_KEYS = {"Evelynn": 28, "LeeSin": 64, "Garen": 86, "Darius": 122, "Ahri": 103, "Zed": 238,
                 "Jinx": 222, "Thresh": 412, "Caitlyn": 51, "Lulu": 117}
#: les dix joueurs d'une partie, quand un test n'en donne pas d'autres
PLAYERS = [{"champion": c, "name": n, "team": t, "position": p, "me": c == "Evelynn"} for c, n, t, p in (
    ("Evelynn", "Moi#EUW", "blue", "JUNGLE"), ("LeeSin", "Adverse#EUW", "red", "JUNGLE"),
    ("Garen", "TopBleu#1", "blue", "TOP"), ("Darius", "TopRouge#1", "red", "TOP"),
    ("Ahri", "MidBleu#1", "blue", "MIDDLE"), ("Zed", "MidRouge#1", "red", "MIDDLE"),
    ("Jinx", "AdcBleu#1", "blue", "BOTTOM"), ("Thresh", "SupBleu#1", "blue", "UTILITY"),
    ("Caitlyn", "AdcRouge#1", "red", "BOTTOM"), ("Lulu", "SupRouge#1", "red", "UTILITY"))]


def _item(name: str, total: int, kind: str = "") -> dict:
    return {"name": name, "total": total, "consumable": kind == "consumable", "trinket": kind == "trinket",
            "boots_done": kind == "boots_done", "completed": kind == "completed"}


#: table d'objets (les prix sont indicatifs)
ITEMS = {
    3340: _item("Balise furtive", 0, "trinket"), 2003: _item("Potion de soin", 50, "consumable"),
    1101: _item("Bébé Brûlegriffe", 450), 1102: _item("Bébé Marchebrise", 450),
    1054: _item("Bouclier de Doran", 450), 1055: _item("Lame de Doran", 450), 1056: _item("Anneau de Doran", 400),
    3865: _item("Atlas mondial", 400), 1001: _item("Bottes", 300), 1036: _item("Épée longue", 350),
    1052: _item("Tome d'amplification", 400), 1026: _item("Baguette explosive", 850),
    3020: _item("Chaussures du sorcier", 1100, "boots_done"),
    3142: _item("Lame spectrale de Youmuu", 2800, "completed"),
}
#: achats dans l'ordre, selon le rôle
BUILD = {
    "JUNGLE": [1036, 1001, 1026, 3020, 3142, 1052, 3142, 3142, 3142],
    "UTILITY": [1001, 1052, 3020, 1026, 3142, 3142],
    "": [1036, 1001, 1052, 1026, 3020, 3142, 3142, 3142, 3142, 3142],
}
STARTER = {"JUNGLE": {"blue": 1101, "red": 1102}, "UTILITY": 3865, "TOP": 1054, "MIDDLE": 1056, "BOTTOM": 1055}
TIERS = ["outer", "inner", "base"]
TOWER_INDEX = {("outer", "top"): 0, ("outer", "mid"): 1, ("outer", "bot"): 2, ("inner", "top"): 3,
               ("inner", "mid"): 4, ("inner", "bot"): 5, ("base", "top"): 6, ("base", "mid"): 7, ("base", "bot"): 8}


def _camp_xy(team: str, k: int) -> tuple[float, float]:
    """Le k-ième camp de la jungle de cette équipe (identifiants lus dans la fiche de la saison)."""
    own = [c for c in geo.load_camps() if c.get("team") == team and c.get("kind") in ("camp", "buff")]
    c = own[k % len(own)]
    return float(c["x"]), float(c["y"])


def _pit(name: str) -> tuple[float, float]:
    c = geo.camp_by_id(name)
    return float(c["x"]), float(c["y"])


def _level(xp: float) -> int:
    lvl = 1
    for i, need in enumerate(XP_LEVELS):
        if xp >= need:
            lvl = i + 1
    return min(18, lvl)


class LongGame:
    def __init__(self, players: list[dict] = PLAYERS, seed: int = 1, minutes: float = 30.0, blue_win_rate: float = 0.4,
                 diver: tuple[str, int] | None = None):
        """`diver` : (équipe, nombre) — le support de cette équipe meurt ce nombre de fois, seul, sous la première
        tourelle bot adverse, au profit du duo bot d'en face."""
        self.rnd = random.Random(seed)
        self.length = float(int(minutes * 60))
        self.players = [{"champion": p["champion"], "champion_name": p.get("champion_name", p["champion"]),
                         "name": p.get("name", ""), "team": p["team"], "position": p.get("position", ""),
                         "me": bool(p.get("me"))} for p in players]
        self.team_of = {p["champion"]: p["team"] for p in self.players}
        self.role = {p["champion"]: p["position"] for p in self.players}
        self.kills: list[dict] = []
        self.objectives: list[dict] = []
        self.buildings: list[dict] = []
        self.purchases: dict[str, list[tuple[float, int]]] = {c: [] for c in self.team_of}
        self.fights: list[dict] = []
        self.blue_win_rate = blue_win_rate
        self.diver = diver
        self._plan()
        self._move()
        self._economy()

    # ------------------------------------------------------------------ combats
    def _members(self, team: str) -> list[str]:
        return [c for c, t in self.team_of.items() if t == team]

    def _plan(self) -> None:
        rnd = self.rnd
        dead_until = {c: 0.0 for c in self.team_of}
        towers = {"blue": {"top": 0, "mid": 0, "bot": 0}, "red": {"top": 0, "mid": 0, "bot": 0}}
        last_dragon, t = 0.0, 150.0 + rnd.uniform(0, 40)
        while t < self.length - 70:
            early = t < 840
            roll = rnd.random()
            if early:
                spot = rnd.choice(["top", "mid", "bot"]) if roll < 0.55 else (
                    "dragon" if roll < 0.7 and t > 300 else rnd.choice(list(SPOTS)))
            else:
                spot = "dragon" if roll < 0.2 else "baron" if roll < 0.35 and t > 1200 else rnd.choice(list(SPOTS))
            xy = _pit(spot) if spot in ("dragon", "baron") else SPOTS[spot]
            sides = {}
            for team in ("blue", "red"):
                alive = [c for c in self._members(team) if dead_until[c] < t - 12]
                if early and spot in LANE_SPOT:
                    group = [c for c in alive if LANE_OF.get(self.role[c]) == spot]
                    group += [c for c in alive if self.role[c] == "JUNGLE" and rnd.random() < 0.5]
                else:
                    rnd.shuffle(alive)
                    group = alive[:rnd.randint(2, 3) if early else rnd.randint(3, 5)]
                sides[team] = group
            if not sides["blue"] or not sides["red"]:
                t += rnd.uniform(30, 60)
                continue
            winner = "blue" if rnd.random() < self.blue_win_rate else "red"
            loser = "red" if winner == "blue" else "blue"
            n_lost = rnd.randint(1, min(len(sides[loser]), 2 if early else 4))
            n_back = rnd.randint(0, max(0, min(len(sides[winner]), n_lost) - 1)) if rnd.random() < 0.45 else 0
            deaths = [(loser, c) for c in rnd.sample(sides[loser], n_lost)] + \
                     [(winner, c) for c in rnd.sample(sides[winner], n_back)]
            rnd.shuffle(deaths)
            when = sorted(t + rnd.uniform(0, 4 + 3 * len(deaths)) for _ in deaths)
            fallen: set[str] = set()
            fight = {"t": t, "spot": spot, "xy": xy, "sides": sides, "winner": winner, "deaths": []}
            for (team, victim), td in zip(deaths, when):
                foes = [c for c in sides["red" if team == "blue" else "blue"] if c not in fallen]
                if not foes:
                    continue
                killer = rnd.choice(foes)
                assisters = [c for c in foes if c != killer and rnd.random() < 0.6]
                px = (xy[0] + rnd.uniform(-700, 700), xy[1] + rnd.uniform(-700, 700))
                minute = td / 60.0
                dead_until[victim] = td + 8 + 1.6 * minute
                fallen.add(victim)
                kill = {"t": round(td, 1), "victim": victim, "killer": killer, "assisters": assisters,
                        "x": px[0], "y": px[1], "until": dead_until[victim]}
                self.kills.append(kill)
                fight["deaths"].append(kill)
            self.fights.append(fight)
            end = max([k["t"] for k in fight["deaths"]] or [t])
            left = [c for c in sides[winner] if c not in fallen]
            if left:
                if spot == "dragon" and t - last_dragon > 300 and t > 300:
                    last_dragon = t
                    self.objectives.append({"t": round(end + rnd.uniform(12, 30), 1), "type": "DRAGON", "killer": left[0],
                                            "sub": rnd.choice(["FIRE", "WATER", "EARTH", "AIR"]), "xy": xy})
                elif spot == "baron":
                    self.objectives.append({"t": round(end + rnd.uniform(15, 35), 1), "killer": left[0], "xy": xy,
                                            "type": "BARON_NASHOR" if t > 1200 else "RIFTHERALD", "sub": ""})
                elif spot in LANE_SPOT and (not early or rnd.random() < 0.35) and towers[loser][spot] < 3:
                    tier = TIERS[towers[loser][spot]]
                    towers[loser][spot] += 1
                    self.buildings.append({"t": round(end + rnd.uniform(18, 45), 1), "team": loser, "lane": spot,
                                           "tier": tier, "killer": left[0],
                                           "xy": STRUCTURES[loser][TOWER_INDEX[(tier, spot)]]})
            t = end + rnd.uniform(45, 130 if early else 100)
        if self.diver:
            self._dive(*self.diver)
        self.kills.sort(key=lambda k: k["t"])
        self.objectives = [o for o in self.objectives if o["t"] < self.length - 5]
        self.buildings = [b for b in self.buildings if b["t"] < self.length - 5]

    def _dive(self, team: str, count: int) -> None:
        foe = "red" if team == "blue" else "blue"
        who = {(self.team_of[c], self.role[c]): c for c in self.team_of}
        sup, adc = who[(foe, "UTILITY")], who[(foe, "BOTTOM")]
        victim = who[(team, "UTILITY")]
        x, y = STRUCTURES[foe][TOWER_INDEX[("outer", "bot")]]
        self.buildings = [b for b in self.buildings if not (b["team"] == foe and b["lane"] == "bot")]
        for i in range(count):
            t = 200.0 + i * 85.0
            for k in [k for k in self.kills if k["victim"] == victim and abs(k["t"] - t) < 60]:
                self.kills.remove(k)
                for f in self.fights:
                    f["deaths"] = [d for d in f["deaths"] if d is not k]
            self.kills.append({"t": t, "victim": victim, "killer": adc, "assisters": [sup], "x": x - 150.0, "y": y + 100.0,
                               "until": t + 8 + 1.6 * t / 60.0})

    # ------------------------------------------------------------------ trajets
    def _home(self, champ: str, t: float) -> tuple[float, float]:
        team, role = self.team_of[champ], self.role[champ]
        if role == "JUNGLE":
            return _camp_xy(team, int(t // 22))
        lane = LANE_OF.get(role, "mid")
        x, y = LANE_SPOT[lane]
        push = -500.0 if team == "blue" else 500.0
        if lane == "top":
            return x + push * 0.3, y + push
        if lane == "bot":
            return x + push, y + push * 0.3
        return x + push * 0.7, y + push * 0.7

    def _move(self) -> None:
        rnd = self.rnd
        n = int(self.length)
        self.tracks = {c: {"x": [None] * n, "y": [None] * n, "inf": [0] * n} for c in self.team_of}
        self.recalls: dict[str, list[float]] = {c: [] for c in self.team_of}
        for champ, team in self.team_of.items():
            pos = list(geo.FOUNTAIN[team])
            deaths = sorted((k["t"], k["until"], k["x"], k["y"]) for k in self.kills if k["victim"] == champ)
            dates = sorted((f["t"], f["xy"]) for f in self.fights if champ in f["sides"][team])
            next_recall = rnd.uniform(200, 300)
            offset = (rnd.uniform(-450, 450), rnd.uniform(-450, 450))
            dead_to = -1.0
            for i in range(n):
                t = float(i)
                hit = next((d for d in deaths if d[0] <= t < d[1]), None)
                if hit:
                    if t - hit[0] < 1.0:
                        pos = [hit[2], hit[3]]
                    dead_to = hit[1]
                    continue                                   # mort : pas d'icône sur la minimap
                if dead_to >= 0:
                    pos, dead_to = list(geo.FOUNTAIN[team]), -1.0
                    self.recalls[champ].append(t)
                    next_recall = t + rnd.uniform(200, 300)
                date = next((d for d in dates if d[0] + 14 >= t and d[0] - t <= geo.dist(tuple(pos), d[1]) / SPEED + 22), None)
                if date is None and t >= next_recall:
                    pos = list(geo.FOUNTAIN[team])              # retour à la base, hors combat
                    self.recalls[champ].append(t)
                    next_recall = t + rnd.uniform(200, 300)
                goal = (date[1][0] + offset[0], date[1][1] + offset[1]) if date else self._home(champ, t)
                due = next((d for d in deaths if 0 <= d[0] - t <= 12), None)
                if due:
                    goal = (due[2], due[3])
                dx, dy = goal[0] - pos[0], goal[1] - pos[1]
                d = math.hypot(dx, dy)
                step = min(d, SPEED)
                if d > 1:
                    pos[0] += dx / d * step
                    pos[1] += dy / d * step
                self.tracks[champ]["x"][i] = round(pos[0] + rnd.uniform(-25, 25), 1)
                self.tracks[champ]["y"][i] = round(pos[1] + rnd.uniform(-25, 25), 1)

    # ------------------------------------------------------------------ or, expérience, achats
    def _economy(self) -> None:
        rnd = self.rnd
        marks = list(range(0, int(self.length) + 1, 60))
        if marks[-1] < self.length:
            marks.append(int(self.length))
        self.marks = marks
        self.frames: dict[str, list[dict]] = {}
        self.final: dict[str, dict] = {}
        for p in self.players:
            champ, team, role = p["champion"], p["team"], p["position"]
            rate = {"JUNGLE": 5.4, "UTILITY": 0.9}.get(role, 6.6) * rnd.uniform(0.85, 1.12)
            xp_rate = {"JUNGLE": 430.0, "UTILITY": 300.0}.get(role, 480.0) * rnd.uniform(0.9, 1.1)
            build = list(BUILD.get(role, BUILD[""]))
            starter = STARTER.get(role, 1055)
            starter = starter[team] if isinstance(starter, dict) else starter
            self.purchases[champ].append((rnd.uniform(4, 14), starter))
            spent = ITEMS[starter]["total"]
            visits = sorted(self.recalls[champ])
            frames, bought_to = [], 0
            for t in marks:
                kills = sum(1 for k in self.kills if k["killer"] == champ and k["t"] <= t)
                assists = sum(1 for k in self.kills if champ in k["assisters"] and k["t"] <= t)
                dead = sum(min(t, k["until"]) - k["t"] for k in self.kills if k["victim"] == champ and k["t"] <= t)
                active = max(0.0, t - 90 - dead)
                cs = int(rate * active / 60.0)
                towers = sum(1 for b in self.buildings if b["team"] != team and b["t"] <= t)
                total = int(500 + 2.04 * max(0, t - 110) + cs * 21 + kills * 300 + assists * 130 + towers * 90)
                while bought_to < len(visits) and visits[bought_to] <= t:
                    when = visits[bought_to]
                    bought_to += 1
                    # ce passage à la base : acheter la suite du build tant que l'or disponible le permet
                    have = int(total * min(1.0, (when + 30) / max(60.0, t))) - spent
                    k = 0
                    while build and ITEMS[build[0]]["total"] <= have:
                        item = build.pop(0)
                        have -= ITEMS[item]["total"]
                        spent += ITEMS[item]["total"]
                        self.purchases[champ].append((when + 3 + 2 * k, item))
                        k += 1
                xp = xp_rate * active / 60.0 + 140 * (kills + assists)
                i = min(int(t), int(self.length) - 1)
                x, y = self.tracks[champ]["x"][i], self.tracks[champ]["y"][i]
                if x is None:
                    x, y = geo.FOUNTAIN[team]
                frames.append({"t": t, "total": total, "current": max(0, total - spent), "xp": int(xp),
                               "level": _level(xp), "cs": cs, "x": x, "y": y})
            self.frames[champ] = frames
            last = frames[-1]
            items = [3340] + [i for _, i in self.purchases[champ]][-6:]
            self.final[champ] = {
                "kills": sum(1 for k in self.kills if k["killer"] == champ),
                "deaths": sum(1 for k in self.kills if k["victim"] == champ),
                "assists": sum(1 for k in self.kills if champ in k["assisters"]),
                "gold": last["total"], "gold_spent": spent, "level": last["level"], "cs": last["cs"], "items": items}

    # ------------------------------------------------------------------ fichiers du client
    def client_game(self) -> dict:
        blue_kills = sum(1 for k in self.kills if self.team_of[k["killer"]] == "blue")
        blue_win = blue_kills * 2 >= len(self.kills)
        identities, participants = [], []
        for i, p in enumerate(self.players):
            f, role = self.final[p["champion"]], p["position"]
            jungle = f["cs"] if role == "JUNGLE" else 0
            stats = {"kills": f["kills"], "deaths": f["deaths"], "assists": f["assists"], "goldEarned": f["gold"],
                     "goldSpent": f["gold_spent"], "champLevel": f["level"], "totalMinionsKilled": f["cs"] - jungle,
                     "neutralMinionsKilled": jungle, "win": (p["team"] == "blue") == blue_win, "visionScore": 20 + i,
                     "totalDamageDealtToChampions": 9000 + 1500 * f["kills"],
                     "damageDealtToObjectives": 12000 if role == "JUNGLE" else 4000, "wardsPlaced": 9,
                     "visionWardsBoughtInGame": 2, "totalDamageTaken": 15000 + 900 * f["deaths"],
                     "timeCCingOthers": 14 + 2 * f["assists"] if role == "UTILITY" else 8,
                     "damageSelfMitigated": 11000, "totalDamageDealt": 60000 + 400 * f["cs"],
                     "damageDealtToTurrets": 1500, "wardsKilled": 3, "largestMultiKill": min(3, f["kills"]),
                     "neutralMinionsKilledTeamJungle": f["cs"] - 9 if role == "JUNGLE" else 0,
                     "neutralMinionsKilledEnemyJungle": 9 if role == "JUNGLE" else 0}
            for slot in range(7):
                stats["item%d" % slot] = f["items"][slot] if slot < len(f["items"]) else 0
            name, _, tag = (p["name"] or "Joueur#SIM").partition("#")
            identities.append({"participantId": i + 1, "player": {"gameName": name, "tagLine": tag}})
            participants.append({"participantId": i + 1, "teamId": 100 if p["team"] == "blue" else 200,
                                 "championId": CHAMPION_KEYS[p["champion"]], "stats": stats,
                                 "timeline": {"lane": role, "participantId": i + 1}})
        return {"gameId": 7000000999, "gameDuration": int(self.length), "gameVersion": "16.24.1", "mapId": 11,
                "queueId": 420, "gameMode": "CLASSIC", "participantIdentities": identities, "participants": participants,
                "teams": [{"teamId": 100, "win": "Win" if blue_win else "Fail"},
                          {"teamId": 200, "win": "Fail" if blue_win else "Win"}]}

    def client_timeline(self) -> dict:
        ids = {p["champion"]: i + 1 for i, p in enumerate(self.players)}
        events: list[dict] = []
        for champ, rows in self.purchases.items():
            for when, item in rows:
                events.append({"type": "ITEM_PURCHASED", "timestamp": int(when * 1000), "participantId": ids[champ],
                               "itemId": item})
        for k in self.kills:
            events.append({"type": "CHAMPION_KILL", "timestamp": int(k["t"] * 1000), "killerId": ids[k["killer"]],
                           "victimId": ids[k["victim"]], "assistingParticipantIds": [ids[a] for a in k["assisters"]],
                           "position": {"x": int(k["x"]), "y": int(k["y"])}})
        for o in self.objectives:
            events.append({"type": "ELITE_MONSTER_KILL", "timestamp": int(o["t"] * 1000), "killerId": ids[o["killer"]],
                           "monsterType": o["type"], "monsterSubType": (o["sub"] + "_DRAGON") if o["sub"] else "",
                           "position": {"x": int(o["xy"][0]), "y": int(o["xy"][1])}})
        for b in self.buildings:
            events.append({"type": "BUILDING_KILL", "timestamp": int(b["t"] * 1000), "killerId": ids[b["killer"]],
                           "teamId": 100 if b["team"] == "blue" else 200, "buildingType": "TOWER_BUILDING",
                           "laneType": b["lane"].upper() + "_LANE", "towerType": b["tier"].upper() + "_TURRET",
                           "assistingParticipantIds": [], "position": {"x": b["xy"][0], "y": b["xy"][1]}})
        frames = []
        for n, t in enumerate(self.marks):
            since = self.marks[n - 1] if n else -1
            frame = {"timestamp": t * 1000, "participantFrames": {}, "events": sorted(
                (e for e in events if since * 1000 < e["timestamp"] <= t * 1000), key=lambda e: e["timestamp"])}
            for p in self.players:
                f, role = self.frames[p["champion"]][n], p["position"]
                jungle = f["cs"] if role == "JUNGLE" else 0
                frame["participantFrames"][str(ids[p["champion"]])] = {
                    "participantId": ids[p["champion"]], "totalGold": f["total"], "currentGold": f["current"],
                    "xp": f["xp"], "level": f["level"], "minionsKilled": f["cs"] - jungle,
                    "jungleMinionsKilled": jungle, "position": {"x": int(f["x"]), "y": int(f["y"])}}
            frames.append(frame)
        return {"frames": frames}


# ---------------------------------------------------------------- le relevé
def releve(game: LongGame, client: bool = True, me: str | None = "", calibration: dict | None = None,
           created: float = 1.8e9, until: float | None = None) -> dict:
    """Le relevé de cette partie, tel qu'il arrive du plugin (JSON, sans aucun pseudo).

    `me` : le champion suivi (celui de la partie par défaut, None pour personne) ; `until` : capture arrêtée là."""
    length = game.length if until is None else float(until)
    n = int(length)
    champions = [p["champion"] for p in game.players]
    if me == "":
        me = next((p["champion"] for p in game.players if p["me"]), None)
    told = None
    if client:
        raw = game.client_game()
        told = {"champions": {str(i + 1): c for i, c in enumerate(champions)}, "participants": [
            {"participantId": p["participantId"], "stats": p["stats"]} for p in raw["participants"]],
            "frames": game.client_timeline()["frames"]}
    used = {i for rows in game.purchases.values() for _t, i in rows} | {3340}
    return {
        "format": reader.FORMAT, "plugin": "0.0.0", "uid": "0" * 64, "created": float(created), "order": None,
        "simulated": True,
        "capture": {
            "length": length, "game_version": None, "game_length": game.length, "replay_length": game.length,
            "captured_until": None if until is None else length, "sample_dt": None, "speed": None, "mode": None,
            "frames": int(game.length), "players_source": None, "still_spans": [],
            "minimap": {"verified": False, "ambiguous": False, "candidates": 0}, "calibration": calibration or {"quality": 0.9},
            "seen": {c: round(sum(v is not None for v in tr["x"]) / max(1, len(tr["x"])), 3) for c, tr in game.tracks.items()}},
        "players": [{k: p[k] for k in ("champion", "champion_name", "team", "position")} for p in game.players],
        "me": {"champion": me, "source": "name"} if me else None, "end": None,
        "tracks": {"step": 1.0, "champions": {c: {k: tr[k][:n] for k in ("x", "y", "inf")} for c, tr in game.tracks.items()}},
        "buildings": None, "live": None, "client": told,
        "items": {str(i): ITEMS[i] for i in sorted(used)} if client else {}, "map": None, "portraits": None}


def full(doc: dict, log=None) -> dict:
    """Contrôle le relevé comme à l'arrivée d'un envoi, puis l'analyse : les quatre documents."""
    return run.analyse(reader.check(doc), log)


def debrief(game: LongGame, log=None, **kw) -> dict:
    return full(releve(game, **kw), log)["analysis"]
