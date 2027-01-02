"""La page des règles décrit ce qui est appliqué : ses nombres viennent des modules qui calculent."""
from __future__ import annotations

import json
import re

from analyse import avance, axes, economy, jungle, lineup, rules, scoreboard, story, style
from analyse.roles import ALL, JUNGLE, commun, jungle as role_jungle, lane as role_lane
from test_longgame import BAD_TEXT, strings


def _section(sid):
    return json.dumps(next(s for s in rules.build()["sections"] if s["id"] == sid), ensure_ascii=False)


def test_the_page_is_complete_and_clean():
    page = rules.build()
    ids = [s["id"] for s in page["sections"]]
    assert len(ids) == len(set(ids)) and all(re.match(r"^[a-z]+$", i) for i in ids)
    for s in page["sections"]:
        assert s["title"] and s["items"]
        for item in s["items"]:
            assert item["q"] and item["a"]
            for block in item["a"]:
                assert isinstance(block, str) or block.get("list") or all(len(r) == len(block["head"]) for r in block["rows"])
    for path, text in strings(page):
        assert not BAD_TEXT.search(text), (path, text)


def test_every_link_from_the_debrief_leads_to_a_section():
    wanted = set()
    for name in ("app.js", "carte.js", "resume.js", "style.js"):
        with open(rules.__file__.replace("rules.py", "web/" + name), encoding="utf-8") as f:
            wanted |= set(re.findall(r'ruleLink\("([a-z]+)"', f.read()))
    assert "style" in wanted and "bref" in wanted
    assert len(wanted) >= 6 and wanted <= {s["id"] for s in rules.build()["sections"]}


def test_changing_a_threshold_changes_the_page(monkeypatch):
    for module, name, sid, value, shown in (
            (economy, "UNSPENT", "or", 1750, "1\u202f750 po"), (story, "GAP_FIGHT", "moments", 37.0, "37 s"),
            (jungle, "CAMP_CLEAR_STAY", "jungle", 9.0, "9 s"), (lineup, "THROW", "conclusion", 4321, "4\u202f321 po"),
            (lineup, "TOWER_RANGE", "morts", 777.0, "777 unités"), (scoreboard, "SAME", "bilan", 0.17, "17\u00a0%"),
            (lineup, "DEATHS_CAP", "duels", 6.5, "6,5 points"), (style, "OFTEN", "style", 0.83, "83\u00a0%"),
            (style, "SPLIT_SHARE", "style", 0.91, "91\u00a0%"), (style, "MIN_GAMES", "style", 23, "Sous 23 parties"),
            (role_jungle, "GANKS_BAD", "echelle", 0.77, "77\u00a0%"), (axes, "GOAL_STREAK", "echelle", 13, "Tenue 13 fois de suite"),
            (axes, "LEVEL_GAMES", "niveau", 17, "au moins 17"), (avance, "MOVE", "avance", 456, "456 po"),
            (commun, "LEAD", "avance", 1234, "1\u202f234 po"), (role_lane, "ROAM_COST", "lane", 19, "au moins 19 sbires")):
        assert shown not in _section(sid)
        monkeypatch.setattr(module, name, value)
        assert shown in _section(sid), name


def test_the_seven_steps_are_all_explained_with_their_sources():
    text = _section("echelle")
    assert all("%d. %s" % (JUNGLE.NUMBER[s], JUNGLE.NAME[s]) in text for s in JUNGLE.STEPS)
    lanes = _section("lane")
    assert all("%d. %s" % (R.NUMBER[s], R.NAME[s]) in lanes for R in ALL if R is not JUNGLE for s in R.STEPS) and "http" not in lanes
    told = _section("conseils")
    assert all(name in told for name in ("Fogbreak", "PerryJG", "Rift Kingdom", "eXyu", "MrBridge", "Wiki officiel"))
    assert "http" not in told and "%" not in told and "www" not in told      # leur nom seulement : ni adresse, ni chiffre


def test_each_key_figure_is_explained():
    text = _section("bilan")
    for key in scoreboard.KEYS_JUNGLE:
        assert scoreboard.ROWS[key][0] in text and scoreboard.WHY[key] in text
