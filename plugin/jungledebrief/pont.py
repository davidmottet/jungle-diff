"""La seule passerelle entre le plugin et l'analyse. Aucun autre fichier du plugin n'importe `analyse`.

Quand le dossier `analyse/` est là (à côté de `plugin/`), les débriefs s'affichent sur cet ordinateur, avec le même code
et les mêmes pages que sur le site. Quand il n'y est pas, `present()` répond non : le plugin enregistre et envoie, et
le site fait l'analyse. Tout passe par le relevé, jamais par un autre chemin.
"""
from __future__ import annotations

import importlib.util
import os
import sys

from . import releve, settings

HERE = os.path.dirname(os.path.abspath(__file__))
_modules: dict | None = None

#: ce qu'une analyse réécrit ; les images et les données de la partie ne sont jamais modifiées
WRITTEN = ("facts.json", "tracks.json", "analysis.json", "meta.json")


class NoAnalysis(Exception):
    """Le dossier `analyse/` n'est pas là."""


def _load() -> dict:
    """Les modules de l'analyse, cherchés une fois ; vide si elle n'est pas là."""
    global _modules
    if _modules is None:
        root = os.path.dirname(os.path.dirname(HERE))          # le dépôt : plugin/ et analyse/ y sont côte à côte
        if importlib.util.find_spec("analyse") is None and os.path.exists(os.path.join(root, "analyse", "run.py")):
            sys.path.append(root)
        if importlib.util.find_spec("analyse") is None:
            _modules = {}
        else:
            from analyse import brief, geo, rules, run, style
            from analyse import releve as reader
            _modules = {"brief": brief, "geo": geo, "rules": rules, "run": run, "style": style, "releve": reader}
    return _modules


def _need(name: str):
    found = _load().get(name)
    if found is None:
        raise NoAnalysis("Sur cet ordinateur, l'analyse n'est pas installée : c'est ton site qui la fait.")
    return found


def close() -> None:
    """La petite appli ne montre aucun résultat : elle se passe de l'analyse, même quand le dossier est là."""
    global _modules
    _modules = {}


def present() -> bool:
    return bool(_load())


def version() -> str | None:
    return sys.modules["analyse"].__version__ if present() else None


def web_dir() -> str | None:
    """Les pages du débrief."""
    return os.path.join(os.path.dirname(sys.modules["analyse"].__file__), "web") if present() else None


def camps() -> list[dict]:
    return _need("geo").load_camps() if present() else []


def rules() -> dict:
    return _need("rules").build()


# -------------------------------------------------------------- le débrief
def debrief(session_dir: str, tables, log=lambda m: None) -> dict:
    """Écrit le relevé en mémoire, lance l'analyse et range le débrief dans le dossier de la capture.

    Si l'analyse échoue, le débrief d'avant est remis en place. Les pseudos ne sont pas dans le relevé : ils sont
    remis ici, pour l'affichage sur cet ordinateur seulement.
    """
    run, reader = _need("run"), _need("releve")
    sid = os.path.basename(os.path.normpath(session_dir))
    doc = releve.write(sid, session_dir, tables, images=False)
    before = _snapshot(session_dir)
    try:
        out = run.analyse(reader.check(doc), log)
        meta = settings.read_json(os.path.join(session_dir, "meta.json"), {}) or {}
        analysis, base = out["analysis"], releve.recognised(session_dir)
        listed = {p.get("champion"): p for p in base["players"]}
        analysis["players"] = [dict(listed.get(p["champion"]) or {}, **p) for p in analysis["players"]]
        summary = out["meta"]["summary"]
        if summary.get("champion"):
            summary["name"] = (listed.get(summary["champion"]) or {}).get("name")
        settings.write_json(os.path.join(session_dir, "facts.json"), out["facts"])
        settings.write_json(os.path.join(session_dir, "tracks.json"), out["tracks"])
        settings.write_json(os.path.join(session_dir, "analysis.json"), analysis)
        meta.update(status="done", players=analysis["players"], length=analysis["length"], summary=summary)
        settings.write_json(os.path.join(session_dir, "meta.json"), meta)
        return analysis
    except BaseException:
        _restore(session_dir, before)
        raise


def _snapshot(session_dir: str) -> dict[str, bytes | None]:
    out: dict[str, bytes | None] = {}
    for name in WRITTEN:
        try:
            with open(os.path.join(session_dir, name), "rb") as f:
                out[name] = f.read()
        except FileNotFoundError:
            out[name] = None
    return out


def _restore(session_dir: str, files: dict[str, bytes | None]) -> None:
    """Remet le débrief d'avant, fichier par fichier, sans jamais en laisser un à moitié écrit."""
    for name, data in files.items():
        path = os.path.join(session_dir, name)
        if data is None:
            if os.path.exists(path):
                os.remove(path)
            continue
        with open(path + ".tmp", "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)


# ------------------------------------------- le style de jeu et le résumé court
_cache: dict[str, tuple] = {}         # dossier → (dates des fichiers, ligne) : changer de filtre ne relit pas tout


def _rows(session_dirs: list[str], demo: bool) -> list[dict]:
    """Une ligne par débrief de cet ordinateur. Les parties simulées ne comptent qu'en mode test."""
    style, out = _need("style"), []
    for d in session_dirs:
        try:
            stamp = tuple((s.st_mtime_ns, s.st_size) for s in (os.stat(os.path.join(d, n))
                                                              for n in ("meta.json", "analysis.json")))
        except OSError:
            continue                   # pas encore analysée
        if d not in _cache or _cache[d][0] != stamp:
            meta = settings.read_json(os.path.join(d, "meta.json"))
            done = isinstance(meta, dict) and meta.get("status") == "done"
            _cache[d] = (stamp, style.row(os.path.basename(os.path.normpath(d)), meta, settings.read_json(
                os.path.join(d, "analysis.json"))) if done else None)
        row = _cache[d][1]
        if row and (demo or not row["simulated"]):
            out.append(row)
    return out


def style(session_dirs: list[str], champion: str | None = None, role: str = "jungle", demo: bool = False) -> dict:
    """La réponse de /api/style."""
    return _need("style").from_rows(_rows(session_dirs, demo), champion, role)


def brief(session_dir: str, session_dirs: list[str], demo: bool = False) -> dict:
    """La réponse de /api/brief/<id>."""
    history = [{"id": r["id"], "digest": r["digest"]} for r in _rows(session_dirs, demo) if r["digest"]]
    return _need("brief").payload(os.path.basename(os.path.normpath(session_dir)),
                                  settings.read_json(os.path.join(session_dir, "meta.json")),
                                  settings.read_json(os.path.join(session_dir, "analysis.json")), history)
