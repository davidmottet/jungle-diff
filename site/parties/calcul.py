"""L'analyse d'un relevé, dans un processus à part : `python -I -S calcul.py DOSSIER MÉMOIRE SECONDES [CHAMPION]`.

Le relevé vient de quelqu'un d'autre. Ce processus ne reçoit donc que lui, sur l'entrée standard : ni base de données, ni
secret, ni bibliothèque. Il se fixe une limite de mémoire et de calcul avant de le lire, et rend le débrief sur la sortie
standard. En cas d'échec, il n'écrit que le genre d'erreur et l'endroit du code, jamais une donnée de la partie.
"""
import sys

MEMORY, FAILED = 3, 4               # codes de sortie
MAX_RESULT = 10 * 1024 * 1024       # un débrief d'une heure pèse environ 1 Mo ; le plus gros vu, sur un relevé piégé, 7,4 Mo


def debrief(data: bytes, me: str = "") -> bytes:
    """Le relevé rangé → le débrief : {"meta", "analysis", "tracks"} en JSON."""
    import json

    from analyse import releve, run
    game = releve.read(data)
    out = run.analyse(releve.with_me(game, me) if me and (game["me"] or {}).get("champion") != me else game)
    text = json.dumps({k: out[k] for k in ("meta", "analysis", "tracks")}, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")
    if len(text) > MAX_RESULT:
        raise ValueError
    return text


def limit(megabytes: int, seconds: int) -> None:
    import os
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))                       # aucun fichier écrit
    if megabytes:
        resource.setrlimit(resource.RLIMIT_AS, (megabytes * 1024 * 1024,) * 2)
    os.nice(10)
    try:                                    # si la machine manque de mémoire, c'est ce processus qui part, pas un autre
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("1000")
    except OSError:
        pass


def main(folder: str, megabytes: str, seconds: str, me: str = "") -> int:
    limit(int(megabytes), int(seconds))
    sys.path.insert(0, folder)
    try:
        sys.stdout.buffer.write(debrief(sys.stdin.buffer.read(), me))
        return 0
    except MemoryError:
        return MEMORY
    except Exception as e:
        at = e.__traceback__
        while at.tb_next:
            at = at.tb_next
        name = at.tb_frame.f_code.co_filename.replace("\\", "/").rsplit("/", 1)[-1]
        sys.stderr.write(f"{type(e).__name__}, {name} ligne {at.tb_lineno}")
        return FAILED


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
