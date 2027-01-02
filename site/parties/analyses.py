"""L'analyse des relevés : la file d'attente, le calcul dans un processus à part, et ce qui est rangé ensuite.

Une partie reçue attend dans `Releve`. Le service `jungle-analyse` (commande `travailler`) la prend, l'analyse et range le
débrief. Tant qu'il n'a pas réussi, le débrief d'avant reste en place. Aucune analyse ne se fait dans une requête web.
"""
from __future__ import annotations

import hashlib
import json
import logging
import subprocess
import sys
import zlib
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.db import InterfaceError, OperationalError, transaction
from django.db.models import Case, F, Q, Value, When
from django.utils import timezone

import analyse
from analyse import releve as reader, run

from . import notifications, tables
from .models import Game, Releve, State

log = logging.getLogger(__name__)
SOURCE = Path(analyse.__file__).resolve().parent
MAX_TRIES = 3                       # essais d'une analyse dont le service s'est arrêté net en cours de route
SPARE_S = 60                        # au-delà du temps permis, une analyse « en cours » est considérée comme abandonnée
SLOW_S = 180                        # une attente plus longue que ça se dit sur la page
#: ce que la page dit quand une analyse a échoué
ERRORS = {
    "time": "L'analyse de cette partie prend trop de temps : elle a été arrêtée.",
    "memory": "L'analyse de cette partie demande trop de mémoire : elle a été arrêtée.",
    "partial": "La nouvelle analyse est moins complète que la précédente : elle n'a pas été gardée.",
    "failed": "L'analyse de cette partie a échoué.",
}


class Failed(Exception):
    """Une analyse qui n'a rien donné : clé de ERRORS, et détail pour le journal (jamais une donnée de la partie)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


@lru_cache
def version() -> str:
    """Ce qui a servi à analyser : la version de `analyse`, et une empreinte de son code, de ses données et des tables.

    L'empreinte suffit à voir qu'une règle a changé, même si personne n'a pensé à changer le numéro.
    """
    digest = hashlib.sha256()
    here = Path(__file__).resolve().parent
    for path in [*sorted(SOURCE.glob("*.py")), *sorted(SOURCE.glob("roles/*.py")), *sorted(SOURCE.glob("data/*")),
                 here / "style.py", here / "tables.py"]:
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return f"{analyse.__version__}+{digest.hexdigest()[:8]}"


# ---------------------------------------------------------------- mettre dans la file
def ask(releves, background: bool = False) -> int:
    """Demande une nouvelle analyse de ces relevés. `background` : personne ne l'attend, les autres passent devant."""
    return releves.update(state=State.WAITING, ticket=F("ticket") + 1, background=background, asked=timezone.now(),
                          started=None, tries=0, error="")


def outdated():
    """Les relevés dont le dernier essai date d'une autre version de l'analyse (ou de l'ancien site, après un retour)."""
    return Releve.objects.filter(state__in=(State.DONE, State.FAILED)).filter(
        ~Q(version=version()) | Q(state=State.DONE) & ~Q(game__computed_version=F("version")))


def refresh(alive=lambda: None) -> tuple[int, int]:
    """Après une mise à jour : (analyses redemandées, parties sans relevé dont les tables ont été refaites)."""
    asked = ask(outdated(), background=True)
    return asked, refill(Game.objects.filter(releve=None).exclude(computed_version=version()), alive)


def refill(games, alive=lambda: None) -> int:
    """Refait les tables de ces parties reçues avant la version 0.7, à partir de leur débrief, seul gardé.

    `alive` est appelée à chaque partie : des milliers de parties prennent plus d'une minute."""
    done = 0
    for pk in list(games.values_list("pk", flat=True)):
        alive()
        try:
            with transaction.atomic():
                game = Game.objects.select_for_update().filter(pk=pk).first()     # un renvoi peut arriver en même temps
                if game and not Releve.objects.filter(pk=pk).exists():
                    docs = game.documents()
                    tables.fill(game, docs["meta"], docs["analysis"], version())
                    done += 1
        except Exception as e:                  # une partie illisible n'empêche pas de refaire les autres
            log.error("Partie %s : calcul impossible (%s).", pk, type(e).__name__)
    return done


# ---------------------------------------------------------------- en attendant l'analyse
def stand_in(releve: dict, me: str) -> dict:
    """Ce qui tient lieu de débrief avant la première analyse : la partie, ses joueurs et leurs chiffres de fin."""
    capture, end = releve["capture"], releve["end"] or {}
    players = [dict({k: v for k, v in p.items() if k != "items"},
                    **{k: v for k, v in end.get(p["champion"], {}).items() if k != "items"}) for p in releve["players"]]
    mine = next((p for p in players if p["champion"] == me), None)
    if mine:
        mine["me"] = True
    summary = {"length": capture["length"]}
    if mine:
        summary.update({k: mine.get(k) for k in ("champion", "champion_name", "team", "win", "kills", "deaths",
                                                 "assists")})
    return {"meta": {
        "created": releve["created"], "app_version": releve["plugin"], "simulated": releve["simulated"],
        "length": capture["length"], "game_length": capture["game_length"], "replay_length": capture["replay_length"],
        "game_version": capture["game_version"], "players": players, "summary": summary}, "analysis": None, "tracks": None}


def pack(docs: dict) -> bytes:
    return zlib.compress(json.dumps(docs, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(), 6)


def put_stand_in(game: Game, job: Releve) -> None:
    """Range ce qui tient lieu de débrief. À appeler dans une transaction."""
    docs = stand_in(reader.read(bytes(job.data)), job.me)
    game.payload = pack(docs)
    game.size, game.win = len(game.payload), docs["meta"]["summary"].get("win")
    game.save(update_fields=["payload", "size", "win"])
    tables.wait(game, docs["meta"]["players"], job.me)


# ---------------------------------------------------------------- calculer
def compute(data: bytes, me: str) -> dict:
    """Le débrief de ce relevé, calculé dans un processus à part, sous limite de temps et de mémoire (calcul.py)."""
    seconds = settings.JD_ANALYSE_SECONDS
    command = [sys.executable, "-I", "-S", "-B", str(Path(__file__).with_name("calcul.py")), str(SOURCE.parent),
               str(settings.JD_ANALYSE_MB), str(seconds), *([me] if me else [])]
    try:
        # Le temps compté est celui du processeur ; sur une machine chargée, l'analyse a le droit de durer davantage.
        done = subprocess.run(command, input=data, capture_output=True, timeout=_wall(), env={}, cwd="/")
    except subprocess.TimeoutExpired:
        raise Failed("time") from None
    if done.returncode == 0:
        try:
            return json.loads(done.stdout)
        except ValueError:
            raise Failed("failed", "réponse illisible") from None
    code = {3: "memory", -9: "memory", -24: "time"}.get(done.returncode, "failed")        # 9 : tué ; 24 : SIGXCPU
    detail = done.stderr[-300:].decode("utf-8", "replace") if done.returncode == 4 else f"code {done.returncode}"
    raise Failed(code, detail)


def _wall() -> int:
    return 3 * settings.JD_ANALYSE_SECONDS + 10


# ---------------------------------------------------------------- la file
@transaction.atomic
def claim(last_user: int | None = None) -> Releve | None:
    """Prend la prochaine analyse, ou rien. Plusieurs services peuvent la lancer ensemble : chacun a la sienne.

    `last_user` : le compte servi juste avant. Un autre passe d'abord, pour qu'un gros envoi ne bloque pas tout le monde,
    pas même les analyses que personne n'attend. Dans un même compte, ce qui est attendu passe devant.
    """
    now = timezone.now()
    dropped = Q(state=State.RUNNING, started__lt=now - timedelta(seconds=_wall() + SPARE_S))
    job = Releve.objects.select_for_update(skip_locked=True, of=("self",)).select_related("game").defer(
        "game__payload", "game__digest").filter(Q(state=State.WAITING) | dropped).order_by(
        Case(When(game__user=last_user, then=Value(1)), default=Value(0)), "background", "asked", "pk").first()
    if job is None:
        return None
    if job.tries >= MAX_TRIES:
        job.state, job.error, job.version = State.FAILED, "memory", version()
        notifications.announce(job)
    else:
        job.state, job.started, job.tries = State.RUNNING, now, job.tries + 1
    job.save(update_fields=["state", "error", "version", "started", "tries"])
    return job


def release(job: Releve, counted: bool = False) -> None:
    """Rend une analyse interrompue : le service s'arrête, une autre fois sera la bonne.

    `counted` : l'essai compte. Une partie qui ferait échouer la base à chaque fois ne tourne donc pas sans fin."""
    _mine(job).update(state=State.WAITING, started=None, tries=job.tries if counted else max(0, job.tries - 1))


def work(job: Releve) -> bool:
    """Fait l'analyse prise par `claim` et range le résultat. Rend faux si elle a échoué.

    Lève seulement l'erreur d'une base qui ne répond plus : la partie n'y est pour rien, elle est à reprendre (`release`)."""
    if job.state == State.FAILED:
        return False
    try:
        docs = compute(bytes(job.data), job.me)
        return _keep(job, docs)
    except Failed as e:
        code, detail = e.code, e.detail
    except (OperationalError, InterfaceError):
        raise
    except Exception as e:                      # l'enregistrement a échoué : le type suffit, le message citerait la partie
        code, detail = "failed", type(e).__name__
    log.error("Partie %s : analyse en échec (%s%s).", job.pk, code, detail and " ; " + detail)
    with transaction.atomic():
        if _mine(job).update(state=State.FAILED, error=code, version=version()):
            notifications.announce(job)
    return False


def _mine(job: Releve):
    """Cette analyse, si personne n'en a demandé une autre entre-temps."""
    return Releve.objects.filter(pk=job.pk, ticket=job.ticket, state=State.RUNNING)


@transaction.atomic
def _keep(job: Releve, docs: dict) -> bool:
    job.game.user.lock()
    if not _mine(job).select_for_update().exists():
        return True                             # relevé renvoyé, joueur changé ou partie supprimée : une autre suivra
    game = Game.objects.get(pk=job.pk)
    meta, new, old = docs["meta"], docs["analysis"], game.documents()["analysis"]
    if old and (old.get("me") or {}).get("champion") == (new.get("me") or {}).get("champion") \
            and set(run.missing(new)) - set(run.missing(old)):
        _mine(job).update(state=State.FAILED, error="partial", version=version())
        notifications.announce(job)
        log.error("Partie %s : analyse incomplète (%s), la précédente reste.", job.pk, ", ".join(run.missing(new)))
        return False
    game.payload = pack(docs)
    game.size, game.length = len(game.payload), new["length"]
    win = meta["summary"].get("win")
    game.win = win if isinstance(win, bool) else None
    game.save(update_fields=["payload", "size", "length", "win"])
    tables.fill(game, meta, new, version())
    _mine(job).update(state=State.DONE, error="", version=version())
    notifications.announce(job)
    return True


def drain() -> int:
    """Vide la file, sur place. Pour les tests et les commandes."""
    count = 0
    while job := claim():
        work(job)
        count += 1
    return count


# ---------------------------------------------------------------- ce que la page en dit
def status(game: Game, job: Releve | None) -> dict:
    """Où en est l'analyse de cette partie. « stamp » change quand il y a autre chose à lire."""
    if job is None:                             # reçue avant la version 0.7 : seul son débrief existe
        return {"state": "alone", "stamp": "alone", "text": None, "late": False}
    late = job.state in (State.WAITING, State.RUNNING) and timezone.now() - job.asked > timedelta(seconds=SLOW_S)
    return {"state": job.state, "stamp": f"{job.ticket}-{job.state}", "late": late,
            "text": ERRORS.get(job.error, ERRORS["failed"]) if job.state == State.FAILED else None}


def pending(user) -> int:
    return Releve.objects.filter(game__user=user, state__in=(State.WAITING, State.RUNNING)).count()
