"""Relit « Jungle Diff.app » avant de la donner : ce qui marcherait ici et casserait sur un autre Mac.

    python plugin/paquet/controle.py "dist/Jungle Diff.app" arm64        (ou x86_64)

Chaque programme du paquet doit être fait pour cette puce, accepter la version de macOS annoncée, et n'appeler que des
bibliothèques du paquet ou du système : une bibliothèque de l'ordinateur qui fabrique n'existe pas sur le tien.
"""
from __future__ import annotations

import json
import os
import plistlib
import sys

from macholib import mach_o
from macholib.MachO import MachO

CPUS = {"arm64": 0x0100000C, "x86_64": 0x01000007}
SYSTEM = ("/usr/lib/", "/System/Library/", "@")             # « @ » : à côté du programme, dans le paquet
MAGIC = {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"}


def programs(root: str) -> list[str]:
    """Tous les programmes et bibliothèques du dossier, sans compter deux fois ce qui n'est qu'un lien."""
    out = []
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            if not os.path.islink(path) and os.path.isfile(path):
                with open(path, "rb") as f:
                    if f.read(4) in MAGIC:
                        out.append(path)
    return sorted(out)


def version(number: int) -> tuple:
    return number >> 16, number >> 8 & 0xFF


def read(path: str, cpu: str) -> tuple[tuple | None, list[str]]:
    """(plus vieille version de macOS acceptée, bibliothèques appelées) pour cette puce ; ValueError si elle manque."""
    header = next((h for h in MachO(path).headers if h.header.cputype & 0xFFFFFFFF == CPUS[cpu]), None)
    if header is None:
        raise ValueError("pas fait pour " + cpu)
    least = None
    for load, command, _ in header.commands:
        if load.cmd == mach_o.LC_BUILD_VERSION:
            least = version(int(command.minos))
        elif load.cmd == mach_o.LC_VERSION_MIN_MACOSX:
            least = version(int(command.version))
    return least, [name for _, _, name in header.walkRelocatables()]


def problems(root: str, cpu: str, most: tuple) -> tuple[int, list[str]]:
    """Combien de programmes lus, et ce qui ne va pas."""
    found, wrong = programs(root), []
    for path in found:
        name = os.path.relpath(path, root)
        try:
            least, libraries = read(path, cpu)
        except ValueError as e:
            wrong.append("%s : %s" % (name, e))
            continue
        if least and least > most:
            wrong.append("%s : demande macOS %d.%d, l'appli annonce %d.%d" % (name, *least, *most))
        wrong += ["%s : appelle %s, qui n'est pas dans le paquet" % (name, x) for x in libraries if not x.startswith(SYSTEM)]
    return len(found), wrong


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[2] not in CPUS:
        raise SystemExit(__doc__)
    app, cpu = sys.argv[1:]
    with open(os.path.join(app, "Contents", "Info.plist"), "rb") as f:
        info = plistlib.load(f)
    most = tuple(int(x) for x in info["LSMinimumSystemVersion"].split("."))[:2]
    count, wrong = problems(os.path.join(app, "Contents"), cpu, most)
    links = [s for kind in info.get("CFBundleURLTypes", []) for s in kind.get("CFBundleURLSchemes", [])]
    if "jungle-diff" not in links:
        wrong.append("Info.plist : le lien jungle-diff:// n'est pas déclaré")
    with open(os.path.join(app, "Contents", "Resources", "jungledebrief", "data", "fabrication.json"), encoding="utf-8") as f:
        site = json.load(f)["site"]
    print("%s %s, %s, macOS %d.%d au moins, %d programmes relus." % (info["CFBundleName"], info["CFBundleShortVersionString"], cpu, *most, count))
    print("Adresse de site dans le paquet : " + ("OUI (il ne doit pas être public)" if site else "aucune"))
    if count < 20:
        wrong.append("seulement %d programmes trouvés : le paquet est incomplet" % count)
    for line in wrong:
        print("À CORRIGER   " + line)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
