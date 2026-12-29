"""Écrit docs/REGLES.md à partir de analyse/rules.py, donc des seuils réellement appliqués.

    python outils/regles_en_markdown.py            écrit le fichier
    python outils/regles_en_markdown.py --verifier  échoue s'il n'est plus à jour
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "plugin")]

from analyse import rules      # noqa: E402

PATH = os.path.join(ROOT, "docs", "REGLES.md")
HEAD = """# Les règles et le système de notation

> Ce fichier est écrit par `outils/regles_en_markdown.py` à partir du code : ne le modifie pas à la main.
> Pour proposer un autre barème, voir [CONTRIBUTING.md](../CONTRIBUTING.md).

C'est le contenu de la page « Règles et FAQ » de l'appli : ce qu'elle regarde, les seuils qu'elle applique et ce qu'elle
ne sait pas.
"""


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _block(block) -> str:
    if isinstance(block, str):
        return block
    if "list" in block:
        return "\n".join("- " + line for line in block["list"])
    rows = [block["head"], ["---"] * len(block["head"])] + block["rows"]
    return "\n".join("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows)


def render() -> str:
    sections = rules.build()["sections"]
    parts = [HEAD, "\n".join('- [%s](#%s)' % (s["title"], s["id"]) for s in sections)]
    for s in sections:
        parts.append('<a id="%s"></a>\n\n## %s' % (s["id"], s["title"]))
        for item in s["items"]:
            parts.append("### " + item["q"])
            parts.extend(_block(b) for b in item["a"])
    return "\n\n".join(p.strip("\n") for p in parts) + "\n"


def main() -> int:
    text = render()
    if "--verifier" in sys.argv[1:]:
        try:
            with open(PATH, encoding="utf-8") as f:
                same = f.read() == text
        except OSError:
            same = False
        print("docs/REGLES.md est à jour." if same else "docs/REGLES.md n'est plus à jour : relance ce script.")
        return 0 if same else 1
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(text)
    print("écrit :", PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
