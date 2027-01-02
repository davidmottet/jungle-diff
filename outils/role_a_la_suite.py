"""Lit les parties capturées par cet ordinateur comme si un même joueur tenait toujours ce rôle.

    python outils/role_a_la_suite.py middle [--camp tien|face|tous] [--textes]

Sert à essayer les étapes d'un rôle sur de vraies parties sans attendre d'y jouer. Rien n'est écrit dans les captures, rien ne
part sur le réseau sauf le nom des objets et des runes s'il n'est pas déjà là. Le résultat ne cite que des champions.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "plugin")]


def read(job: tuple) -> list[tuple]:
    """Les analyses d'une partie, une par joueur de ce rôle : (camp, partie, méta, analyse, résumé)."""
    from analyse import releve as reader, run, style
    from jungledebrief import pipeline, releve, settings
    sid, role, side = job
    try:
        doc = releve.write(sid, os.path.join(settings.sessions_dir(), sid), pipeline.game_tables, images=False)
        doc = reader.check(json.loads(json.dumps(doc)))
    except (releve.ReleveError, reader.Refused, NotADirectoryError):
        return []
    mine = next((p["team"] for p in doc["players"] if p["champion"] == (doc.get("me") or {}).get("champion")), "blue")
    out = []
    first = run.analyse(doc)["analysis"]
    for champ, row in ((first.get("lineup") or {}).get("players") or {}).items():
        team = next(p["team"] for p in doc["players"] if p["champion"] == champ)
        camp = "tien" if team == mine else "face"
        if row.get("role") == role and side in (camp, "tous"):
            r = run.analyse(reader.with_me(doc, champ))
            out.append((camp, sid, r["meta"], r["analysis"], style.digest(r["meta"], r["analysis"])))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("role")
    ap.add_argument("--camp", choices=("tien", "face", "tous"), default="tous")
    ap.add_argument("--textes", action="store_true", help="toutes les phrases de chaque partie")
    args = ap.parse_args()
    from analyse import brief, roles, style
    from jungledebrief import settings
    role = roles.named(args.role.upper())
    if role is None:
        ap.error("ce rôle n'a pas encore son module")
    jobs = [(sid, role.role, args.camp) for sid in sorted(os.listdir(settings.sessions_dir()))]
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 1)) as pool:
        rows = [r for found in pool.map(read, jobs) for r in found]
    for camp in ("tien", "face"):
        past, main_, states, broken = [], Counter(), {s: Counter() for s in role.STEPS}, []
        for _camp, sid, meta, a, d in (r for r in rows if r[0] == camp):
            broken += ["%s %s" % (sid, k) for k in a if k.endswith("_error")]
            told = brief.payload(sid, dict(meta, status="done"), a, past)["brief"]
            axes = told.get("axes")
            if not d or not axes:
                print("  %s : pas d'étapes (%s)" % (a["me"]["champion"], told.get("missing") or "résumé absent"))
                continue
            for s, r in role.states(d.get("mes"), d).items():
                states[s][r["state"] + (" " + r["cause"] if r.get("cause") else "")] += 1
            m = axes["main"] or {}
            main_["%s %s %s" % (m.get("id"), m.get("state"), m.get("cause") or "")] += 1
            print("%s contre %s (%s) | %s | %s %s %s | %s %s" % (
                d["champion_name"], d.get("rival_name"), {True: "gagnée", False: "perdue"}.get(d.get("win"), "?"), axes["verdict"]["title"],
                m.get("id"), m.get("state"), m.get("cause") or "", m.get("title"), m.get("why")))
            if args.textes:
                print("     conseil :", (m.get("do") or {}).get("text"))
                for e in m.get("moments") or []:
                    print("     moment :", e["text"])
                for key in ("good", "bad", "even", "silent"):
                    print("     %s :" % key, " / ".join(x["text"] for x in axes[key]))
                for x in (told.get("story") or {}).get("slides") or []:
                    print("     story : %s | %s | %s" % (x["kicker"], x["title"], x.get("text")))
            past.append({"id": sid, "digest": d})
        if past:
            print("== ton équipe" if camp == "tien" else "== en face", len(past), "parties")
            print("   axe principal :", dict(main_.most_common()))
            for s in role.STEPS:
                print("   %s :" % s, dict(states[s].most_common()))
            shown = style.report(past, role=role.role.lower())["style"]
            print("   style :", shown["portrait"]["text"] if shown.get("portrait") else "trop peu de parties")
            print("   erreurs :", broken or "aucune")
    return 0


if __name__ == "__main__":
    sys.exit(main())
