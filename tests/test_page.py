"""La page d'une partie : une seule carte, un seul Résumé, et des adresses qui mènent toujours quelque part."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = ("app.js", "carte.js", "resume.js", "style.js")


def read(*parts: str) -> str:
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def test_both_sides_load_the_same_page():
    site = re.findall(r"static '([\w-]+\.(?:js|css))'", read("site", "parties", "templates", "appli.html"))
    local = re.findall(r'"/static/([\w-]+\.(?:js|css))"', read("plugin", "jungledebrief", "web", "complet.html"))
    shared = [n for n in local if n not in ("style.css", "accueil.css", "accueil.js")]
    assert shared == [n for n in site if n != "site.js"]
    assert [n for n in site if n in PAGES][0] == "app.js"            # les autres reprennent ses fonctions
    for name in shared:
        assert os.path.exists(os.path.join(ROOT, "analyse", "web", name)), name


def test_only_one_map():
    """Toute carte passe par carte.js : même fond, même atténuation, mêmes trajets."""
    for name in PAGES:
        script = read("analyse", "web", name)
        assert ("/map.jpg" in script) == (name == "carte.js"), name
        assert name == "carte.js" or "MAP_COLOR" not in script, name


def test_the_short_summary_is_gone():
    for parts in [("analyse", "web", n) for n in PAGES] + [("site", "static", "site.js"),
                  ("plugin", "jungledebrief", "web", "accueil.js"), ("plugin", "jungledebrief", "web", "base.js")]:
        script = read(*parts)
        assert "ésumé court" not in script and '"#/bref/' not in script and "briefSwitch" not in script, parts
        assert "innerHTML" not in script and "insertAdjacentHTML" not in script and "eval(" not in script, parts


ROUTES = {
    "#/d/abc-1": {"view": "resume"},
    "#/d/r-7000000001": {"view": "resume"},
    "#/bref/abc-1": {"view": "resume", "to": "#/d/abc-1"},
    "#/d/abc-1/story": {"view": "story", "slide": 0},
    "#/d/abc-1/story/3": {"view": "story", "slide": 3},
    "#/d/abc-1/avance": {"view": "avance", "tab": None, "scene": None},
    "#/d/abc-1/avance/or": {"view": "avance", "tab": "or", "scene": None},
    "#/d/abc-1/avance/jungle/g2": {"view": "avance", "tab": "jungle", "scene": "g2"},
    "#/d/abc-1/avance/inconnu/g2": {"view": "avance", "tab": None, "scene": None},
    "#/d/abc-1/moments": {"view": "avance", "tab": "moments", "scene": None, "to": "#/d/abc-1/avance/moments"},
    "#/d/abc-1/moments/4": {"view": "avance", "tab": "moments", "scene": "m4", "to": "#/d/abc-1/avance/moments/m4"},
    "#/d/abc-1/inconnu": {"view": "resume", "to": "#/d/abc-1"},
    "#/style": None, "#/": None, "": None,
}


@pytest.mark.skipif(not shutil.which("node"), reason="Node n'est pas installé")
def test_every_address_leads_to_a_view():
    app = read("analyse", "web", "app.js")
    code = re.search(r"^const GAME_TABS = .*?\];$", app, re.S | re.M).group(0) + "\n" \
        + re.search(r"^function gameRoute\(.*?^}", app, re.S | re.M).group(0)
    code += "\nconsole.log(JSON.stringify(%s.map(gameRoute)));" % json.dumps(list(ROUTES))
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    for (address, wanted), found in zip(ROUTES.items(), json.loads(out.stdout)):
        if found:
            assert found.pop("id") == address.split("/")[2]
        assert found == wanted, address


def test_the_phone_layer_covers_the_three_sheets():
    """Le Résumé et la liste se lisent d'abord au téléphone, debout ou couché : même seuil dans les trois feuilles."""
    for parts in (("analyse", "web", "style.css"), ("analyse", "web", "resume.css"), ("site", "static", "site.css")):
        assert "@media (max-width: 620px), (max-height: 500px) {" in read(*parts), parts
