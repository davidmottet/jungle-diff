"""Fabrique de quoi remplir une base d'essai : plusieurs comptes et leurs parties, à partir de tes débriefs.

    python outils/base_essai.py                     tes débriefs : le compte « joueur », et ceux des junglers d'en face
    python outils/base_essai.py --fabriquees 20     aucun débrief réel : des parties inventées, toujours les mêmes
    python outils/base_essai.py --debriefs DOSSIER  un autre dossier que celui de l'appli

Chaque partie est racontée deux fois : de ton point de vue, puis de celui du jungler d'en face, avec l'analyse refaite
comme par « Changer de joueur ». Le même adversaire croisé deux fois donne le même compte (« adverse-01 »,
« adverse-02 »…).

Les débriefs d'origine sont seulement lus : tout se passe sur une copie temporaire, sans les images. Le fichier produit
passe par le même filtre que l'envoi au site (plugin/jungledebrief/sync.py) : aucun pseudo dedans. Le numéro de la partie chez
Riot, qui mènerait aux dix joueurs, est remplacé par un simple rang. Le fichier vient quand même de vraies parties : il
est lisible par toi seul, et l'outil refuse de l'écrire à un endroit que git pourrait envoyer.

Le fichier : du JSON compressé, une ligne par partie, {"compte":"joueur","partie":{…}}, où « partie » a la forme de ce
que l'appli envoie au site. « partie » vaut null pour un compte sans partie. Il se charge avec la commande
`charger_essai` du site.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import hmac
import os
import random
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "plugin")]

from jungledebrief import __version__, pipeline, settings, sync      # noqa: E402

OUTPUT = os.path.join(ROOT, "base-essai.jsonl.gz")
LAST = 40                       # les parties les plus récentes suffisent pour développer
MAX_MADE = 60
NOTHING = 3                     # code de sortie : aucun débrief utilisable
BASE, EMPTY, OTHER_ROLE = "joueur", "vide", "autre-role"
#: ce qui n'est jamais copié : les images, et le lien avec le vrai site
LEFT = shutil.ignore_patterns("frames", "screenshot.jpg", "sent.json", "*.tmp")
MARK = ".copie-d-essai"         # posé dans chaque débrief copié : lui seul peut être remplacé plus tard


# ------------------------------------------------------------ où l'on écrit
def refused_by_git(path: str) -> bool:
    """Vrai si ce chemin est dans un dépôt git qui ne l'ignore pas (ou si git ne peut pas le dire)."""
    folder = os.path.dirname(os.path.realpath(path))
    while not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    above = folder
    while not os.path.exists(os.path.join(above, ".git")):
        if above == os.path.dirname(above):
            return False
        above = os.path.dirname(above)
    try:
        return subprocess.run(["git", "-C", folder, "check-ignore", "-q", os.path.realpath(path)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0
    except OSError:
        return True


class Output:
    """Le fichier compressé, lisible par toi seul dès sa création, et mis en place seulement s'il est complet."""

    def __init__(self, path: str):
        self.path, self.lines = os.path.abspath(path), 0

    def __enter__(self) -> "Output":
        fd, self.tmp = tempfile.mkstemp(prefix=os.path.basename(self.path), suffix=".jsonl.gz",
                                        dir=os.path.dirname(self.path))              # mkstemp crée en 0600
        self.raw = os.fdopen(fd, "wb")
        self.zip = gzip.GzipFile(filename="", mode="wb", compresslevel=6, fileobj=self.raw, mtime=0)
        return self

    def add(self, account: str, package: bytes) -> None:
        self.zip.write(b'{"compte":"%s","partie":%s}\n' % (account.encode("ascii"), package))
        self.lines += 1

    def __exit__(self, kind, *_) -> None:
        self.zip.close()
        self.raw.close()
        if kind is None and self.lines:
            os.replace(self.tmp, self.path)
        else:
            os.remove(self.tmp)


# ------------------------------------------------------------ les débriefs
def sources(root: str, last: int, simulated: bool = False) -> tuple[list[str], list[tuple[str, str]]]:
    """(débriefs utilisables, du plus ancien au plus récent ; débriefs écartés, avec la raison)."""
    kept, skipped, seen = [], [], set()
    for sid in sorted(os.listdir(root), reverse=True):          # le nom du dossier est la date : récents d'abord
        d = os.path.join(root, sid)
        if sid.startswith(".") or not os.path.isdir(d):
            continue
        meta = settings.read_json(os.path.join(d, "meta.json"))
        why = None
        if not isinstance(meta, dict):
            why = "débrief illisible"
        elif meta.get("status") != "done":
            why = "la capture ou l'analyse n'est pas allée au bout"
        elif meta.get("simulated") and not simulated:
            why = "partie simulée"
        elif not sync.me_known(meta):
            why = "personne n'est choisi : dis dans l'appli quel joueur tu es"
        elif sync.uid_for(sid, meta) in seen:
            why = "même partie capturée à nouveau depuis"
        elif len(kept) >= last:
            why = "plus ancienne que les %d dernières (--dernieres)" % last
        else:
            seen.add(sync.uid_for(sid, meta))
            kept.append(sid)
        if why:
            skipped.append((sid, why))
    return kept[::-1], skipped[::-1]


def ranks(root: str, sids: list[str]) -> dict[str, int]:
    """La place de chaque partie dans l'ordre où elles ont été jouées, pour ne pas donner son numéro chez Riot."""
    numbers = {sid: sync.game_number(settings.read_json(os.path.join(root, sid, "meta.json"))) for sid in sids}
    return {sid: i for i, sid in enumerate(sorted((s for s in sids if numbers[s]), key=numbers.get), 1)}


class Opponents:
    """Qui est qui, d'une partie à l'autre. Les pseudos restent ici, en mémoire : ni écrits, ni affichés."""

    def __init__(self):
        self.known: list[tuple[str, str, str]] = []             # nom, tag, compte
        self.count = 0

    def account(self, player: dict) -> str:
        full = unicodedata.normalize("NFC", str(player.get("name") or ""))      # « é » s'écrit de deux façons
        name, _, tag = full.partition("#")
        name = "".join(name.split()).casefold()
        tag = (tag or str(player.get("tag") or "")).strip().casefold()
        # Comme dans l'appli, le tag ne départage que s'il est connu des deux côtés ; dans le doute, deux comptes.
        same = {a for n, t, a in self.known if name and n == name and (t == tag or not t or not tag)}
        if len(same) == 1:
            return same.pop()
        self.count += 1
        account = "adverse-%02d" % self.count
        self.known.append((name, tag, account))
        return account


def point_of_view(d: str, champion: str) -> dict:
    """Refait le débrief `d` vu de ce joueur, comme « Changer de joueur », sans toucher aux réglages de l'appli."""
    analysis = settings.read_json(os.path.join(d, "analysis.json"))
    meta = settings.read_json(os.path.join(d, "meta.json"))
    for p in analysis["players"]:
        p["me"] = p["champion"] == champion
    meta.update(me_source="choice", me=None, players=analysis["players"])
    settings.write_json(os.path.join(d, "analysis.json"), analysis)
    settings.write_json(os.path.join(d, "meta.json"), meta)
    done = pipeline.reanalyse(d, keep_better=True)
    if (done.get("me") or {}).get("champion") != champion:
        raise pipeline.PipelineError("Le changement de joueur n'a pas été pris en compte.")
    return done


def portraits_of(meta: dict):
    """La fonction qui donne le portrait d'un champion, dessiné pour une partie simulée, sinon pris chez Data Dragon."""
    if meta.get("simulated"):
        import cv2
        from jungledebrief import sim
        return lambda champion: cv2.imencode(".png", sim.synthetic_portrait(champion))[1].tobytes()

    def portrait(champion: str) -> bytes | None:
        from jungledebrief import ddragon
        try:
            with open(ddragon.portrait_path(meta["ddragon_version"], champion), "rb") as f:
                return f.read()
        except Exception:                       # pas de réseau, version inconnue : le site s'en passe
            return None
    return portrait


def _why(e: Exception) -> str:
    """La raison d'un échec. Hors des messages de l'appli, le type seulement : le reste pourrait citer un pseudo."""
    return str(e) if isinstance(e, (sync.SyncError, pipeline.PipelineError)) else "erreur %s" % type(e).__name__


class Builder:
    """Raconte chaque débrief du point de vue de chaque compte, et tient les comptes pour le résumé."""

    def __init__(self, out: Output, work: str, my_name=None, order: dict[str, int] | None = None):
        self.out, self.work, self.my_name, self.order = out, work, my_name, order or {}
        self.key = secrets.token_bytes(32)      # jamais gardée
        self.opponents = Opponents()
        self.games: dict[str, int] = {}
        self.skipped: list[tuple[str, str]] = []
        self.notes: list[tuple[str, str]] = []

    def add(self, src: str, sid: str, others=()) -> None:
        """`others` : (compte, rôle) dont le point de vue est ajouté, pris dans ton équipe."""
        d = os.path.join(self.work, sid)
        try:
            shutil.copytree(src, d, ignore=LEFT)
            views = self._views(sid, d, others)
        except Exception as e:                  # un débrief abîmé n'empêche pas de préparer les autres
            self.skipped.append((sid, "débrief illisible (%s)" % _why(e)))
            views = []
        for account, champion in views:
            try:
                if champion:
                    point_of_view(d, champion)
                meta = settings.read_json(os.path.join(d, "meta.json"))
                package, _key, scrub = sync.build(sid, d, portraits_of(meta), self.my_name)
                if not meta.get("simulated"):
                    # L'empreinte d'un numéro de partie se retrouve en les essayant tous ; avec une clé jetée, non.
                    package["uid"] = hmac.new(self.key, sid.encode("utf-8"), hashlib.sha256).hexdigest()
                    package["order"] = self.order.get(sid)
                raw = gzip.decompress(sync.pack(package, scrub))                    # refuse s'il reste un pseudo
            except Exception as e:
                self.skipped.append((sid, "%s : %s" % (account, _why(e))))
                continue
            self.out.add(account, raw)
            self.games[account] = self.games.get(account, 0) + 1
        shutil.rmtree(d, ignore_errors=True)

    def _views(self, sid: str, d: str, others) -> list[tuple[str, str | None]]:
        """Les points de vue à raconter : (compte, champion), ou None pour le joueur déjà choisi."""
        analysis = settings.read_json(os.path.join(d, "analysis.json"))
        if analysis.get("app_version") != __version__:
            try:
                analysis = pipeline.reanalyse(d, keep_better=True)
            except Exception as e:
                self.notes.append((sid, "analyse d'une ancienne version gardée telle quelle (%s)" % _why(e)))
        mine, foe = analysis["me"]["team"], "red" if analysis["me"]["team"] == "blue" else "blue"
        junglers = {t: ((analysis.get("teams") or {}).get(t) or {}).get("champion") for t in (mine, foe)}
        players = {p["champion"]: p for p in analysis["players"]}
        if analysis["me"]["champion"] != junglers[mine]:
            self.notes.append((sid, "« %s » n'y était pas jungler : gardée, et le jungler d'en face aussi" % BASE))
        views: list[tuple[str, str | None]] = [(BASE, None)]
        if junglers[foe] in players:
            views.append((self.opponents.account(players[junglers[foe]]), junglers[foe]))
        else:
            self.skipped.append((sid, "jungler d'en face inconnu"))
        return views + [(account, p["champion"]) for account, role in others for p in analysis["players"]
                        if p["team"] == mine and p.get("position") == role]


# ------------------------------------------------------------ les parties fabriquées
#: qui est en face, partie après partie : un adversaire croisé 8 fois sur 20, un autre 3 fois, les autres moins
RIVALS = "ABACADABAEAFCAGABDHI"
MADE_ROLES = {4: "MIDDLE", 11: "MIDDLE", 16: "TOP"}     # les parties où « joueur » n'est pas jungler
MADE_WITH_PARTNER = (1, 5, 8, 14)       # le compte « autre-role » : le botlane de ton équipe
MADE_BLIND = 6                          # sans les données du client : la minimap seule, donc des chiffres absents
MADE_SHORT = 13                         # trop courte pour compter dans le style de jeu
MADE_START = 1_767_290_400              # 1er janvier 2026 : des dates fixes, pour un fichier toujours identique


def _made_players(rnd: random.Random, i: int) -> list[dict]:
    """Dix joueurs inventés. Le simulateur ne connaît que dix champions : les quatre premiers changent de rôle."""
    flex = ["Evelynn", "LeeSin", "Zed", "Darius"]
    mine = rnd.choice(["Evelynn"] * 5 + ["LeeSin"] * 3 + ["Zed"] * 2)
    foe = rnd.choice([c for c in flex if c != mine])
    top, mid = [c for c in reversed(flex) if c not in (mine, foe)]
    side, other = ("blue", "red") if rnd.random() < 0.5 else ("red", "blue")
    rows = [(mine, side, "JUNGLE"), (foe, other, "JUNGLE")]
    for pair, role in (((top, "Garen"), "TOP"), ((mid, "Ahri"), "MIDDLE"), (("Jinx", "Caitlyn"), "BOTTOM"),
                       (("Thresh", "Lulu"), "UTILITY")):
        rows += zip(rnd.sample(pair, 2), (side, other), (role, role))
    players = []
    for k, (champion, team, role) in enumerate(rows):
        me = team == side and role == MADE_ROLES.get(i, "JUNGLE")
        name = "PseudoFabrique%d-%d" % (i, k)
        if me:
            name = "PseudoFabriqueMoi"
        elif role == "JUNGLE" and team == other:
            name = "PseudoFabriqueRival" + RIVALS[i % len(RIVALS)]
        elif role == "BOTTOM" and team == side:
            name = "PseudoFabriqueDuo"
        players.append({"champion": champion, "name": name + "#ESSAI", "team": team, "position": role, "me": me})
    order = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
    return sorted(players, key=lambda p: (p["team"], order.index(p["position"])))


def fabricate(root: str, count: int) -> dict[str, list[tuple[str, str]]]:
    """Écrit `count` débriefs inventés dans `root`. Renvoie les points de vue à ajouter, débrief par débrief."""
    import cv2
    from jungledebrief import sim
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import longgame
    base = os.path.join(root, ".base")
    os.makedirs(base)
    cv2.imwrite(os.path.join(base, "map.jpg"), sim.make_map_art(640), [cv2.IMWRITE_JPEG_QUALITY, 88])
    others = {}
    for i in range(count):
        rnd = random.Random(1000 + i)
        created = MADE_START + i * 86_400 + rnd.randrange(0, 14_400)
        sid = time.strftime("%Y%m%d-%H%M%S", time.gmtime(created))
        settings.write_json(os.path.join(base, "analysis.json"), {
            "players": _made_players(rnd, i), "calibration": {"quality": round(rnd.uniform(0.75, 0.95), 2)}})
        settings.write_json(os.path.join(base, "meta.json"), {
            "created": float(created), "app_version": __version__, "game_version": "16.24.1", "sample_dt": 1.0,
            "speed": 8, "mode": "auto", "minimap": {"verified": True}, "players_source": "simulation"})
        d = os.path.join(root, sid)
        longgame.write_session(base, d, seed=100 + i, minutes=9 if i == MADE_SHORT else rnd.uniform(19, 41),
                               client=i != MADE_BLIND, blue_win_rate=rnd.uniform(0.25, 0.75),
                               diver=(rnd.choice(["blue", "red"]), 4) if i % 7 == 2 else None)
        pipeline.reanalyse(d)
        others[sid] = [(OTHER_ROLE, "BOTTOM")] if i in MADE_WITH_PARTNER else []
    shutil.rmtree(base)
    return others


# ------------------------------------------------------------ copies pour l'appli
def copy_sessions(root: str, sids: list[str], home: str) -> tuple[int, int]:
    """Remplit un autre dossier de l'appli avec ces débriefs, sans leurs images. (copiés, laissés car déjà là)."""
    target = os.path.join(home, "sessions")
    os.makedirs(target, mode=0o700, exist_ok=True)
    for name in os.listdir(target):                             # les copies de la fois d'avant, et elles seules
        if os.path.exists(os.path.join(target, name, MARK)):
            shutil.rmtree(os.path.join(target, name))
    done = 0
    for sid in sids:
        d = os.path.join(target, sid)
        if os.path.exists(d):
            continue
        shutil.copytree(os.path.join(root, sid), d, ignore=LEFT)
        with open(os.path.join(d, MARK), "w"):
            done += 1
    return done, len(sids) - done


# ------------------------------------------------------------ commande
def _sessions_in(folder: str) -> str:
    """Accepte le dossier de l'appli ou, dedans, celui des débriefs."""
    inside = os.path.join(folder, "sessions")
    return inside if os.path.isdir(inside) else folder


def summary(builder: Builder, skipped: list[tuple[str, str]]) -> None:
    print("\nComptes :")
    for account, n in builder.games.items():
        print("  %-12s %d partie%s" % (account, n, "s" if n > 1 else ""))
    for title, rows in (("Parties écartées", skipped), ("À savoir", builder.notes)):
        if rows:
            print("%s :" % title)
            for sid, why in rows:
                print("  %s  %s" % (sid, why))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Fabrique le fichier d'une base d'essai, sans aucun pseudo.")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--debriefs", metavar="DOSSIER", help="dossier des débriefs (par défaut, celui de l'appli)")
    where.add_argument("--fabriquees", metavar="N", type=int, help="N parties inventées, sans aucun débrief réel")
    parser.add_argument("--sortie", metavar="FICHIER", default=OUTPUT, help="fichier à écrire (%(default)s)")
    parser.add_argument("--copies", metavar="DOSSIER",
                        help="copie aussi tes débriefs, sans images, dans ce dossier de l'appli")
    parser.add_argument("--dernieres", metavar="N", type=int, default=LAST,
                        help="ne prend que les N parties les plus récentes (%(default)s)")
    args = parser.parse_args(argv)
    if args.fabriquees is not None and not 1 <= args.fabriquees <= MAX_MADE:
        parser.error("--fabriquees : entre 1 et %d parties." % MAX_MADE)
    if args.dernieres < 1:
        parser.error("--dernieres : au moins 1.")
    if args.debriefs and not os.path.isdir(args.debriefs):
        parser.error("--debriefs : ce dossier n'existe pas.")
    if not os.path.isdir(os.path.dirname(os.path.abspath(args.sortie))):
        parser.error("--sortie : le dossier de ce fichier n'existe pas.")
    for path in filter(None, (args.sortie, args.copies and os.path.join(args.copies, "sessions"))):
        if refused_by_git(path):
            parser.error("%s est dans un dépôt git qui ne l'ignore pas : ces données pourraient être publiées. "
                         "Choisis un autre endroit." % path)

    with tempfile.TemporaryDirectory(prefix="jungle-essai-") as tmp:
        others: dict[str, list[tuple[str, str]]] = {}
        if args.fabriquees:
            print("Fabrication de %d parties inventées…" % args.fabriquees, flush=True)
            root = os.path.join(tmp, "fabriquees")
            os.mkdir(root)
            others = fabricate(root, args.fabriquees)
            sids, skipped, my_name = sorted(others), [], None
        else:
            root = _sessions_in(args.debriefs) if args.debriefs else settings.sessions_dir()
            sids, skipped = sources(root, args.dernieres)
            my_name = settings.load_config().get("me")
        if args.copies and os.path.realpath(_sessions_in(args.copies)) == os.path.realpath(root):
            parser.error("--copies : c'est le dossier des débriefs d'origine.")
        if not sids:
            print("Aucun débrief réel utilisable ici : %s" % root)
            for sid, why in skipped:
                print("  %s  %s" % (sid, why))
            print("Pour une base remplie de parties inventées : --fabriquees 20")
            return NOTHING
        work = os.path.join(tmp, "travail")
        os.mkdir(work)
        with Output(args.sortie) as out:
            builder = Builder(out, work, my_name, ranks(root, sids))
            for i, sid in enumerate(sids):
                print("Partie %d/%d : %s" % (i + 1, len(sids), sid), flush=True)
                builder.add(os.path.join(root, sid), sid, others.get(sid, ()))
            if args.fabriquees:
                out.add(EMPTY, b"null")
                builder.games[EMPTY] = 0
        summary(builder, skipped + builder.skipped)
        if not out.lines:
            print("Aucune partie n'a pu être préparée : rien n'a été écrit.")
            return NOTHING
        if args.copies:
            done, left = copy_sessions(root, sids, args.copies)
            print("Débriefs copiés pour l'appli, sans images : %d.%s" % (
                done, " Déjà là, laissés tels quels : %d." % left if left else ""))
    print("Fichier : %s (%.1f Mo, lisible par toi seul)" % (os.path.abspath(args.sortie),
                                                             os.path.getsize(args.sortie) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
