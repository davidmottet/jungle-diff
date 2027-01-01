"""Des résumés de partie écrits à la main, ou tirés au sort, dans la forme que garde le site (`mes`)."""
from __future__ import annotations

import random

LANES = ("top", "mid", "bot")
CAUSES = ("mort_or", "mort", "rien_pris", "ganks_sans", "camps", "creux", "objectif_contre", "equipe")


def lap(t1, count, r_t1, r_count, gap, hole=8, stopped=None, mine=15.0, theirs=15.0, done=None, r_done=None) -> list:
    """La ligne `clear` : ton tour, le sien, l'écart et ce qui l'explique."""
    at = min(count, r_count) if gap is not None else None
    return [t1, count, count == 6 if done is None else done, r_t1, r_count, r_count == 6 if r_done is None else r_done,
            gap, hole, stopped, at, mine, theirs]


def mes(**more) -> dict:
    """Une partie à égalité partout, sans rien de notable, mais où tout se mesure."""
    out = {"v": 1, "src": ["minutes", 0.8, True], "clear": lap(195, 6, 197, 6, -2),
           "camps": [0.4, 0.4, 60, 60, 20, 20, None], "idle": [], "backs": [], "deaths": [],
           "ganks": [[300, "top", "elimination", 0, 15], [420, "mid", "sans", 0, 12], [600, "bot", "sans", 0, 10]],
           "behind": [[640, "reparti", 14]],
           "obj": [[500, "Dragon", 1, "place", 5, 5, None], [900, "Dragon", 0, "retard", 5, 5, None]], "inv": [],
           "adv": [[310, "kill", "garde", None, 100, 0, 0], [800, "kill", "garde", None, -50, 0, 100]],
           "peak": None, "descent": None, "lead": [100, -100], "wards": [2, 2],
           "why": {"camps": None, "rival": None, "or": None, "clear": None}}
    out.update(more)
    return out


def digest(m: dict | None = None, n: int = 0, **more) -> dict:
    """Le résumé complet d'une partie de jungle. `m` : son `mes` (par défaut, tout à égalité)."""
    out = {"v": 2, "order": 7000000000 + n, "created": 1.8e9 + n, "length": 1800.0, "champion": "LeeSin",
           "champion_name": "Lee Sin", "role": "JUNGLE", "jungle": True, "win": False, "rival": "Vi", "rival_name": "Vi",
           "exact": True, "cut": False, "kda": [4, 4, 6],
           "axes": {"farm": [150, 150], "farm_all": [5.0, 5.0], "gold": [350, 350], "early": [100, 0], "kp": [0.5, 0.5],
                    "objectives": [12000, 12000], "vision": [0.9, 0.9], "survival": [4, 4], "counter": [8, 8]},
           "deaths": [], "rival_deaths": [0, 0], "lost": [], "won": [], "paid": [], "rival_paid": 0, "rival_lost": [0, 0],
           "unspent": [], "path": {"rival_contacts": 3}, "mes": mes() if m is None else m}
    axes = more.pop("axes", {})
    out.update(more)
    out["axes"].update(axes)
    return out


#: chaque étape réussie : rien à travailler
HELD = {"clear": lap(180, 6, 205, 6, -25, 6), "camps": [0.3, 0.5, 80, 60, 24, 19, None],
        "ganks": [[300, "top", "elimination", 0, 15], [420, "mid", "assistance", 0, 12], [600, "bot", "elimination", 0, 10]],
        "behind": [], "adv": [[310, "kill", "creuse", None, 500, 0, 0], [610, "kill", "creuse", None, 600, 0, 500]],
        "obj": [[500, "Dragon", 1, "place", 5, 5, None], [900, "Dragon", 1, "place", 5, 5, None],
                [1300, "Baron", 1, "place", 5, 5, None]]}


def held(n: int = 0, win: bool | None = True, **more) -> dict:
    """Une partie dominée partout."""
    return digest(mes(**dict(HELD, **more)), n, win=win, axes={"survival": [1, 5], "gold": [450, 350], "early": [900, 0]})


def drawn(rnd: random.Random, n: int = 0) -> dict:
    """Une partie tirée au sort : tout peut manquer, tout peut être énorme."""
    maybe = lambda v, p=0.12: None if rnd.random() < p else v                                       # noqa: E731
    length = rnd.uniform(600, 3000)
    late = lambda: rnd.randint(200, int(length))                                                    # noqa: E731
    gap = maybe(rnd.randint(-60, 60))
    count, theirs = rnd.randint(3, 6), rnd.randint(3, 6)
    stopped = rnd.choice([None, None, "lane", "combat", "mort", "base", "capture"])
    clear = lap(rnd.randint(170, 330), count, rnd.randint(170, 330), theirs, gap, rnd.randint(0, 29), stopped, rnd.randint(9, 25),
                rnd.randint(9, 25), done=count == 6 and rnd.random() < 0.7)
    told = maybe(rnd.choice(["rival_non_vu", "trop_peu_vu", "coupe", "camps_differents"]), 0.4) if gap is None else None
    if told == "rival_non_vu" and rnd.random() < 0.5:
        clear[3:6] = [None] * 3                    # l'autre jungler jamais vu
    camps = [maybe(round(rnd.random(), 2)), maybe(round(rnd.random(), 2)),
             maybe(rnd.randint(20, 90)), maybe(rnd.randint(20, 90)), 18, 19,
             rnd.choice([None, "top", "bot"])]
    ganks = [[t, rnd.choice(LANES), rnd.choice(["elimination", "assistance", "echange", "mort", "sans", "sans", "sans"]),
              rnd.randint(0, 5), rnd.randint(4, 50)] for t in sorted(late() for _ in range(rnd.randint(0, 9)))]
    behind = [[g[0] + g[4] + 12, rnd.choice(["reparti", "sur_place", "pas_venu", "mort", "inconnu"]), 12]
              for g in ganks if rnd.random() < 0.3]
    deaths = sorted(late() for _ in range(rnd.randint(0, 12)))
    obj = [[t, rnd.choice(["Dragon", "Horde", "Herald", "Baron", "Atakhan"]), rnd.randint(0, 1),
            rnd.choice(["mort", "place", "retard", "loin", "inconnu"]), rnd.randint(1, 5), rnd.randint(1, 5),
            rnd.choice(deaths) if deaths else None] for t in sorted(late() for _ in range(rnd.randint(0, 9)))]
    adv = []
    for t in sorted(late() for _ in range(rnd.randint(0, 9))):
        kind = rnd.choice(["creuse", "garde", "rendu", "rendu", "inconnu"])
        adv.append([float(t), rnd.choice(["clear", "kill", "double", "objectif", "farm"]), kind,
                    rnd.choice(CAUSES + (None,)) if kind == "rendu" else None, maybe(rnd.randint(-1500, 1500)),
                    rnd.randint(0, 1), rnd.randint(-3000, 3000)])
    peak = maybe([late(), rnd.randint(500, 4000), rnd.randint(-5000, 5000), rnd.randint(0, 1)], 0.4)
    fall = [peak[0], peak[0] + rnd.randint(60, 600), peak[1], rnd.randint(-800, peak[1] // 2),
            maybe(rnd.choice(CAUSES), 0.3)] if peak and rnd.random() < 0.7 else None
    m = mes(src=[rnd.choice(["minutes", "events", "none"]), maybe(round(rnd.random(), 2)), True], clear=clear, camps=camps,
            idle=[[late(), rnd.randint(25, 90), rnd.randint(0, 5)] for _ in range(rnd.randint(0, 6))],
            backs=[[late(), maybe(rnd.randint(100, 3000)), rnd.randint(0, 4)] for _ in range(rnd.randint(0, 6))],
            ganks=ganks, behind=behind, obj=obj, adv=adv,
            inv=[[late(), rnd.choice(["pris", "laisse", "laisse", "loin", "autre"]), rnd.randint(0, 5), rnd.randint(0, 3)]
                 for _ in range(rnd.randint(0, 5))], peak=peak, descent=fall,
            lead=[maybe(rnd.randint(-2500, 2500)), maybe(rnd.randint(-6000, 6000))], wards=[maybe(rnd.randint(0, 9)), 3],
            why={"camps": maybe(rnd.choice(["trop_peu_vu", "rythme", "trop_court", "coupe"]), 0.9),
                 "rival": maybe("rival_non_vu", 0.85), "or": None, "clear": told})
    mine, theirs = len(deaths), rnd.randint(0, 12)
    return digest(maybe(m, 0.05), n, win=rnd.choice([True, False, None]), length=length, exact=rnd.random() < 0.8,
                  rival_name=rnd.choice(["Vi", "Evelynn", "Kha'Zix", None]),
                  deaths=[[t, "river", rnd.random() < 0.5, rnd.random() < 0.3, rnd.random() < 0.3] for t in deaths],
                  unspent=[t for t in deaths if rnd.random() < 0.2],
                  axes={"survival": maybe([mine, theirs]), "farm": maybe([rnd.randint(40, 220), rnd.randint(40, 220)]),
                        "gold": maybe([rnd.randint(250, 500), rnd.randint(250, 500)]),
                        "early": maybe([rnd.randint(-2000, 2000), 0]), "kp": maybe([rnd.random(), rnd.random()])})


def analysis(d: dict, sector: str | None = None, confidence: str = "clear", team_gold=None, **teams) -> dict:
    """Le peu d'analyse que lit le verdict. `teams` : les blocs `measures` et `advantage` de ton équipe."""
    out = {"me": {"champion": d["champion"], "team": "blue"}, "length": d["length"],
           "players": [{"champion": "LeeSin", "champion_name": "Lee Sin"}, {"champion": "Garen", "champion_name": "Garen"}],
           "lineup": {"teams": {"blue": {"conclusion": {"sector": sector, "confidence": confidence}}}},
           "economy": {"blue": {"lead": {"gold": {"t": [], "v": team_gold or []}}}}}
    out.update({k: {"v": 1, "teams": {"blue": v}} for k, v in teams.items()})
    return out
