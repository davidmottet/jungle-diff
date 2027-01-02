"""Compare deux versions de l'analyse sur les parties capturées par cet ordinateur.

    python outils/comparer.py AVANT [APRES] [--moi champion|tous] [--detail N]

AVANT et APRES sont des dossiers du dépôt (un `git worktree` fait l'affaire ; APRES : celui-ci). Rien n'est écrit dans les
captures, rien ne part sur le réseau sauf le nom des objets et des runes s'il n'est pas déjà là. Le résultat ne cite que des champions.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: une version à la fois, dans son propre processus : les deux modules s'appellent pareil
RUN = """
import glob, json, os, sys
sys.path.insert(0, sys.argv[1])
from analyse import brief, releve, run, style
past = []
for path in sorted(glob.glob(os.path.join(sys.argv[2], "*.releve.json"))):
    doc = releve.check(json.load(open(path, encoding="utf-8")))
    who = [p["champion"] for p in doc["players"]] if sys.argv[4] == "tous" else [(doc["me"] or {}).get("champion")]
    out, mine = {}, None
    for me in who:
        r = run.analyse(releve.with_me(doc, me))
        r["analysis"].pop("app_version", None)
        digest = style.digest(r["meta"], r["analysis"])
        out[me or "personne"] = dict(r, digest=digest, brief=brief.build(r["meta"], r["analysis"], past[-10:]))
        if digest and doc["me"] and me == doc["me"]["champion"]:
            mine = dict(digest, id=os.path.basename(path)[:-12])
    if doc["me"] and me and mine:
        past.append(mine)
    with open(path.replace(".releve.json", sys.argv[3]), "w", encoding="utf-8") as f:
        json.dump(out, f, sort_keys=True, default=sorted)
"""


def gaps(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            yield from gaps(a.get(k, "(absent)"), b.get(k, "(absent)"), "%s.%s" % (path, k))
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from gaps(x, y, "%s[%d]" % (path, i))
    elif a != b:
        yield path, a, b


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("avant")
    ap.add_argument("apres", nargs="?", default=HERE)
    ap.add_argument("--moi", choices=("champion", "tous"), default="champion")
    ap.add_argument("--detail", type=int, default=5)
    args = ap.parse_args()
    sys.path.insert(0, os.path.join(HERE, "plugin"))
    from jungledebrief import pipeline, releve, settings
    with tempfile.TemporaryDirectory() as tmp:
        runes = count = 0
        for sid in sorted(os.listdir(settings.sessions_dir())):
            d = os.path.join(settings.sessions_dir(), sid)
            try:
                doc = releve.write(sid, d, pipeline.game_tables, images=False)
                releve.pack(doc, releve.names_of(d, settings.load_config().get("me")))
            except (releve.ReleveError, NotADirectoryError) as e:
                print(sid, ":", e)
                continue
            count += 1
            runes += all(len((p.get("runes") or {}).get("picks") or []) == 6 for p in doc["players"])
            with open(os.path.join(tmp, sid + ".releve.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        print("%d parties, dont %d avec les runes complètes des dix joueurs" % (count, runes))
        env = dict(os.environ, PYTHONHASHSEED="0")
        jobs = [subprocess.Popen([sys.executable, "-c", RUN, os.path.abspath(root), tmp, end, args.moi], env=env)
                for root, end in ((args.avant, ".avant.json"), (args.apres, ".apres.json"))]
        if any([j.wait() for j in jobs]):
            return 1
        same, where, new = 0, Counter(), Counter()
        for name in sorted(n for n in os.listdir(tmp) if n.endswith(".avant.json")):
            a, b = (json.load(open(os.path.join(tmp, n), encoding="utf-8")) for n in (name, name.replace(".avant.", ".apres.")))
            found = list(gaps(a, b))
            new.update(".".join(p.split("[")[0].split(".")[2:5]) for p, x, _y in found if x == "(absent)")
            found = [g for g in found if g[1] != "(absent)"]
            same += not found
            for path, x, y in found[:args.detail]:
                print(name.split(".")[0], path, ":", json.dumps(x, ensure_ascii=False)[:150], "→", json.dumps(y, ensure_ascii=False)[:150])
            where.update(".".join(p.split("[")[0].split(".")[2:5]) for p, _x, _y in found)
        print("%d parties identiques sur %d" % (same, count))
        for place, n in where.most_common(20):
            print("  %5d  %s" % (n, place))
        if new:
            print("ajouté, sans rien changer au reste :", ", ".join(k for k, _n in new.most_common(20)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
