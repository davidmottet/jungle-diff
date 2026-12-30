"""La recette de l'appli installable, relue sans la fabriquer : ce qui se tromperait en silence."""
from __future__ import annotations

import os
import plistlib
import re
import struct
import subprocess
import sys

from jungledebrief import appairage, settings

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(PLUGIN, "paquet")


def text(*parts: str) -> str:
    with open(os.path.join(PLUGIN, *parts), encoding="utf-8") as f:
        return f.read()


def test_every_library_is_locked():
    for name in ("exigences.txt", "exigences-outils.txt"):
        blocks = re.split(r"\n(?=\S)", re.sub(r"(?m)^#.*\n", "", text("paquet", name)).strip())
        assert blocks
        for block in blocks:
            assert re.match(r"[a-z0-9-]+==[0-9][\w.]*", block) and "--hash=sha256:" in block, block[:60]
    setuptools = re.search(r"setuptools==\S+", text("paquet", "exigences-outils.txt")).group(0)
    assert setuptools in text("paquet", "exigences.txt")
    for name in re.findall(r"(?m)^([\w-]+)", text("requirements.txt")):               # rien d'oublié dans l'appli
        assert re.search(r"(?m)^%s==" % name, text("paquet", "exigences.txt")), name


def test_the_package_knows_the_link_and_no_site():
    recipe = text("paquet", "jungle-diff.spec")
    assert '"CFBundleURLSchemes": ["%s"]' % appairage.LINK_SCHEME in recipe
    assert settings.read_json(os.path.join(PLUGIN, "jungledebrief", "data", "fabrication.json")) == {"site": ""}
    with open(os.path.join(PACK, "droits.plist"), "rb") as f:
        assert plistlib.load(f) == {"com.apple.security.cs.allow-unsigned-executable-memory": True}


def test_nobody_is_told_to_switch_off_the_protections():
    """La première ouverture passe par les Réglages, jamais par une commande qui contourne macOS."""
    for name in (["INSTALLER.md"], ["README.md"], ["paquet", "README.md"], ["paquet", "Lis-moi si macOS bloque.txt"]):
        assert not re.search(r"xattr|quarantine|spctl|master-disable", text(*name)), name


def test_the_icon_is_a_real_icns(tmp_path):
    subprocess.run([sys.executable, "-B", os.path.join(PACK, "icone.py"), str(tmp_path)], check=True, stdout=subprocess.DEVNULL)
    with open(str(tmp_path / "Jungle Diff.icns"), "rb") as f:
        data = f.read()
    assert data[:4] == b"icns" and struct.unpack(">I", data[4:8])[0] == len(data)
    at, sides = 8, {}
    while at < len(data):
        kind, size = data[at:at + 4], struct.unpack(">I", data[at + 4:at + 8])[0]
        image = data[at + 8:at + size]
        assert image[:8] == b"\x89PNG\r\n\x1a\n"
        sides[kind] = struct.unpack(">I", image[16:20])[0]
        at += size
    assert sides == {b"ic11": 32, b"ic12": 64, b"ic07": 128, b"ic13": 256, b"ic08": 256, b"ic14": 512, b"ic09": 512, b"ic10": 1024}
