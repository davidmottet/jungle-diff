"""La frontière : le plugin et l'analyse ne se connaissent que par une passerelle, et le plugin vit très bien seul."""
from __future__ import annotations

import ast
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

import pytest

from analyse import releve as reader, run
from faux_site import FakeSite

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRIDGE = os.path.join("plugin", "jungledebrief", "pont.py")
SCREEN = {"cv2", "numpy", "mss"}
OUTSIDE = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "asyncio", "subprocess", "requests", "django"}


def modules(folder: str) -> list[str]:
    out = []
    for d, dirs, files in os.walk(os.path.join(ROOT, folder)):
        dirs[:] = [n for n in dirs if n not in ("__pycache__", ".venv")]
        out += [os.path.relpath(os.path.join(d, n), ROOT) for n in files if n.endswith(".py")]
    return sorted(out)


def tree(path: str) -> ast.AST:
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return ast.parse(f.read(), path)


def imported(path: str) -> set[str]:
    """Les premiers mots de tous les imports absolus, y compris ceux faits dans une fonction ou par leur nom."""
    out = set()
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and not node.level:
            out.add((node.module or "").split(".")[0])
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) \
                and getattr(node.func, "attr", getattr(node.func, "id", "")) in ("import_module", "__import__", "find_spec"):
            out.add(str(node.args[0].value).split(".")[0])
    return out


# ------------------------------------------------------------ qui importe quoi
def test_the_plugin_knows_the_analysis_through_one_file_only():
    code = [p for p in modules("plugin")]
    assert BRIDGE in code and len(code) > 25
    assert [p for p in code if "analyse" in imported(p)] == [BRIDGE]
    assert [p for p in code if "parties" in imported(p) or "django" in imported(p)] == []


def test_the_analysis_knows_nothing_of_the_plugin_of_the_screen_or_of_the_network():
    code = modules("analyse")
    assert len(code) > 25
    for path in code:
        test = os.sep + "tests" + os.sep in path                             # un test a le droit de lancer un autre Python
        assert not imported(path) & ({"jungledebrief", "parties"} | SCREEN | (set() if test else OUTSIDE)), path


def test_the_site_never_imports_the_plugin():
    for path in modules("site"):
        assert not imported(path) & ({"jungledebrief"} | SCREEN), path


def test_what_depends_on_the_system_is_in_one_module():
    """Préparer Windows, c'est écrire ses réponses à un seul endroit."""
    here = os.path.join("plugin", "jungledebrief", "systeme.py")
    for path in modules(os.path.join("plugin", "jungledebrief")):
        found = {ast.unparse(n) for n in ast.walk(tree(path)) if isinstance(n, ast.Attribute)}
        words = {n.value for n in ast.walk(tree(path)) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        if path != here:
            assert not found & {"sys.platform", "os.name", "platform.system"}, path
            assert not {"subprocess", "ctypes", "platform"} & imported(path), path
            assert not words & {"osascript", "darwin", "win32"}, path


def web(*parts: str) -> str:
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def test_what_the_pages_share_stays_the_same_on_both_sides():
    """Le plugin a sa copie des aides et des formes communes, pour pouvoir partir seul. Elle ne doit pas diverger."""
    base, app = web("plugin", "jungledebrief", "web", "base.js"), web("analyse", "web", "app.js")
    names = re.findall(r"^function (\w+)\(", base, re.M)
    assert {"h", "put", "fmt", "plural", "list", "face"} <= set(names)
    for name in names:
        one = re.search(r"^function %s\(.*?(?:^}|}$)" % name, base, re.S | re.M).group(0)
        assert one in app, name
    style = web("analyse", "web", "style.css").splitlines()
    for line in web("plugin", "jungledebrief", "web", "base.css").splitlines()[1:]:
        assert not line or line in style, line


def test_the_site_does_not_need_the_home_page_of_the_plugin():
    for name in ("app.js", "style.js", "brief.js"):
        script = web("analyse", "web", name)
        assert "accueil.css" not in script and "renderHome()" not in script
    assert not os.path.exists(os.path.join(ROOT, "analyse", "web", "index.html"))


# ------------------------------------------------------------ le plugin seul, pour de vrai
@pytest.fixture
def alone(tmp_path):
    """Une copie de plugin/ sans rien d'autre autour, et de quoi y lancer du Python qui ne voit pas ce dépôt."""
    shutil.copytree(os.path.join(ROOT, "plugin"), str(tmp_path / "plugin"), ignore=shutil.ignore_patterns("__pycache__", ".venv"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "JUNGLEDEBRIEF"))}
    env.update(PYTHONPATH=str(tmp_path / "plugin"), JUNGLEDEBRIEF_HOME=str(tmp_path / "donnees"), PYTHONDONTWRITEBYTECODE="1")
    return {"dir": str(tmp_path), "env": env}


def ask(url: str, body=None, timeout: float = 20.0):
    headers = {"X-Jungle-Debrief": "1", "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(urllib.request.Request(url, data, headers), timeout=timeout) as r:
        raw = r.read()
        return json.loads(raw) if "json" in r.headers.get("Content-Type", "") else raw.decode("utf-8")


def until(test, timeout: float, what: str):
    t0 = time.time()
    while time.time() - t0 < timeout:
        got = test()
        if got:
            return got
        time.sleep(0.2)
    raise AssertionError("trop long : " + what)


def test_the_plugin_alone_starts_films_and_sends(alone):
    """Ni analyse/, ni site/ : il démarre, filme le replay simulé, lit les images, et le relevé arrive sur le site."""
    out = subprocess.run([sys.executable, "-c", "import jungledebrief.pont as p; print(p.present()); import analyse"],
                         cwd=alone["dir"], env=alone["env"], capture_output=True, text=True)
    assert out.stdout.strip() == "False" and "ModuleNotFoundError" in out.stderr
    site = FakeSite()
    log = open(os.path.join(alone["dir"], "sortie.txt"), "w+")
    with FreePort() as port:
        base = "http://127.0.0.1:%d" % port
        app = subprocess.Popen([sys.executable, "-m", "jungledebrief", "--demo", "--no-browser", "--port", str(port)],
                               cwd=alone["dir"], env=alone["env"], stdout=log, stderr=subprocess.STDOUT)
    try:
        def up():
            assert app.poll() is None, open(log.name).read()
            try:
                return ask(base + "/api/state")
            except OSError:
                return None
        state = until(up, 30, "le démarrage")
        assert state["analysis"] is False and state["demo"] is True
        assert "accueil.js" in ask(base + "/") and "app.js" not in ask(base + "/")
        assert ask(base + "/api/site/connect", {"code": site.code})["ok"]
        assert ask(base + "/api/record/start", {"mode": "auto", "simulated": True, "speed": 40})["ok"]
        done = until(lambda: next((s for s in ask(base + "/api/state")["sessions"] if s["status"] == "done"), None), 240,
                     "la capture")
        assert done["summary"]["champion"]
        sid = done["id"]
        ask(base + "/api/session/%s/send" % sid, {})
        until(lambda: site.posts, 30, "l'envoi")
    finally:
        app.terminate()
        app.wait(20)
        log.close()
        site.stop()
    # la même partie, lue par l'analyse comme le fera le site
    body = gzip.compress(json.dumps(site.posts[0]).encode("utf-8"))
    a = run.analyse(reader.read(body))["analysis"]
    assert run.missing(a) == [] and a["teams"]["blue"]["first_clear"]["full"]
    kept = os.listdir(os.path.join(alone["dir"], "donnees", "sessions", sid))
    assert "positions.json" in kept and "analysis.json" not in kept


class FreePort:
    """Un port libre au moment où on le demande."""

    def __enter__(self) -> int:
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def __exit__(self, *_):
        return False
