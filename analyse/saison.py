"""Ce qui change d'une version du jeu à l'autre : camps, horaires, monstres épiques.

Une fiche par version, dans `data/saison_*.json` (docs/SAISONS.md). L'analyse prend la plus récente qui n'est pas plus
jeune que la partie : une vieille partie garde donc les horaires de son époque, même réanalysée un an plus tard. Une
fiche qui suit une autre (`"comme"`) n'écrit que ce qui change.

Le reste du moteur ne cite jamais un monstre par son nom pour savoir quoi en faire : il le demande ici.
"""
from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar

_DATA = os.path.join(os.path.dirname(__file__), "data")
_VERSION = re.compile(r"(\d{1,3})\.(\d{1,3})")
#: un monstre qu'aucune fiche ne décrit encore se montre quand même, sous le nom que le jeu lui donne
UNKNOWN = {"client": None, "nom": None, "article": None, "court": "objectif", "fosse": None, "stat": None, "bilan": None,
           "poids": 1.0, "scene": 1.0, "recit": 1, "sortes": {}, "poids_sortes": {}, "groupe_s": 0, "jamais_avant": None,
           "jamais_apres": None}


def number(version) -> tuple[int, int] | None:
    """« 16.24.1 » → (26, 24) : le jeu dit 16 ou 17 quand les notes de version disent 26 ou 27."""
    m = _VERSION.match(str(version or ""))
    if not m:
        return None
    major, minor = int(m.group(1)), int(m.group(2))
    return (major + 10 if major < 20 else major), minor


class Season:
    def __init__(self, doc: dict):
        self.since: tuple[int, int] = number(doc["depuis"])
        self.name: str = doc["nom"]
        self.camps: list[dict] = doc["camps"]
        self.objectives: dict[str, dict] = {k: dict(UNKNOWN, **v) for k, v in doc["objectifs"].items()}
        self.by_client = {o["client"]: k for k, o in self.objectives.items()}


def _follow(before: dict, doc: dict) -> dict:
    """Une fiche qui en suit une autre : un camp ou un monstre cité est modifié ou ajouté, mis à null il disparaît."""
    out = dict(before, **{k: v for k, v in doc.items() if k not in ("camps", "objectifs")})
    camps = {c["id"]: c for c in before["camps"]}
    for cid, change in (doc.get("camps") or {}).items():
        camps[cid] = dict(camps.get(cid) or {"id": cid}, **change) if change else None
    objectives = dict(before["objectifs"])
    for key, change in (doc.get("objectifs") or {}).items():
        objectives[key] = dict(objectives.get(key) or {}, **change) if change else None
    out["camps"] = [c for c in camps.values() if c]
    out["objectifs"] = {k: o for k, o in objectives.items() if o}
    return out


def build(docs: list[dict]) -> list[Season]:
    """Les fiches, de la plus ancienne à la plus récente."""
    whole: dict = {}
    for doc in sorted(docs, key=lambda d: number(d["depuis"])):
        whole[doc["depuis"]] = _follow(whole[doc["comme"]], doc) if doc.get("comme") else doc
    return [Season(d) for d in whole.values()]


def _read() -> list[dict]:
    docs = []
    for name in sorted(os.listdir(_DATA)):
        if name.startswith("saison_") and name.endswith(".json"):
            with open(os.path.join(_DATA, name), encoding="utf-8") as f:
                docs.append(json.load(f))
    return docs


ALL = build(_read())                    # lu au chargement : le calcul, lui, n'ouvre aucun fichier
_current: ContextVar[Season] = ContextVar("saison", default=ALL[-1])


def of(version) -> Season:
    """La fiche d'une version du jeu. Version inconnue : la dernière ; plus vieille que toutes : la première."""
    v = number(version)
    if v is None:
        return ALL[-1]
    return next((s for s in reversed(ALL) if s.since <= v), ALL[0])


def undescribed(version) -> str | None:
    """Une partie d'une année que personne n'a encore décrite : il faut le dire, les horaires ont pu changer."""
    v, last = number(version), ALL[-1]
    if v is None or v[0] <= last.since[0]:
        return None
    return ("Cette partie vient de la saison %d, que l'analyse ne connaît pas encore : elle utilise les camps et les horaires de "
            "%s. Ce qui parle des camps et des objectifs peut être décalé." % (2000 + v[0], last.name))


def current() -> Season:
    return _current.get()


@contextmanager
def playing(version):
    """Le temps d'une analyse, tout le moteur lit la fiche de cette version."""
    token = _current.set(of(version))
    try:
        yield current()
    finally:
        _current.reset(token)


def _everywhere():
    """La fiche du moment d'abord, puis les autres, les plus récentes d'abord : un vieux résumé garde ses noms."""
    now = current()
    yield now
    yield from (s for s in reversed(ALL) if s is not now)


def camp(camp_id: str) -> dict | None:
    return next((c for s in _everywhere() for c in s.camps if c["id"] == camp_id), None)


def objective(kind: str) -> dict:
    """Tout ce qu'on sait d'un monstre épique : nom, fosse, poids…"""
    for s in _everywhere():
        if kind in s.objectives:
            return s.objectives[kind]
    return dict(UNKNOWN, nom=kind, article=kind, bilan=kind)


def label(kind: str, sort: str | None = None) -> str:
    o = objective(kind)
    return o["sortes"].get(sort or "") or o["nom"]


def weight(kind: str, sort: str | None = None) -> float:
    o = objective(kind)
    return o["poids_sortes"].get(sort or "", o["poids"])


def pit(kind: str) -> dict | None:
    """La fosse où ce monstre apparaît, ou None si son endroit change d'une partie à l'autre."""
    return camp(objective(kind)["fosse"] or "")


def from_client(name) -> str | None:
    """Le nom que le client donne à un monstre (« BARON_NASHOR ») → le nôtre."""
    name = str(name or "").upper()
    for s in _everywhere():
        if name in s.by_client:
            return s.by_client[name]
    return "".join(w.capitalize() for w in name.split("_")) or None


def kinds() -> tuple[str, ...]:
    """Tous les monstres épiques de toutes les fiches."""
    return tuple(dict.fromkeys(k for s in ALL for k in s.objectives))
