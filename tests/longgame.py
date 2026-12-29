"""Une longue partie fabriquée (analyse/tests/partie.py), écrite dans un dossier de capture comme le plugin le fait."""
from __future__ import annotations

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for folder in (os.path.join(ROOT, "analyse", "tests"), os.path.join(ROOT, "plugin"), ROOT):
    if folder not in sys.path:
        sys.path.insert(0, folder)

from jungledebrief import settings      # noqa: E402
from partie import PLAYERS, LongGame      # noqa: E402,F401


def make_base(d) -> str:
    """Le minimum qu'une capture analysée contient : les joueurs, et de quoi situer la minimap."""
    os.makedirs(str(d), exist_ok=True)
    settings.write_json(os.path.join(str(d), "analysis.json"), {"players": PLAYERS, "calibration": {"quality": 0.9}})
    settings.write_json(os.path.join(str(d), "meta.json"), {"created": 1.8e9, "simulated": True})
    return str(d)


def write_session(base_dir: str, out_dir: str, seed: int = 1, minutes: float = 30.0, client: bool = True,
                  blue_win_rate: float = 0.4, diver: tuple[str, int] | None = None) -> LongGame:
    """Crée dans `out_dir` une capture « longue partie » à partir d'une capture simulée déjà analysée."""
    analysis = settings.read_json(os.path.join(base_dir, "analysis.json"))
    meta = settings.read_json(os.path.join(base_dir, "meta.json"))
    game = LongGame(analysis["players"], seed=seed, minutes=minutes, blue_win_rate=blue_win_rate, diver=diver)
    os.makedirs(out_dir, exist_ok=True)
    for name in ("map.jpg", "screenshot.jpg"):
        if os.path.exists(os.path.join(base_dir, name)):
            shutil.copy(os.path.join(base_dir, name), os.path.join(out_dir, name))
    meta.update({"id": os.path.basename(os.path.normpath(out_dir)), "simulated": True, "status": "done",
                 "length": game.length, "replay_length": game.length, "players": game.players,
                 "replay": {"game_length": game.length, "game_version": "16.24.1", "game_id": 7000000999,
                            "players": game.players}})
    meta.pop("client_data", None)
    settings.write_json(os.path.join(out_dir, "meta.json"), meta)
    seen = {}
    for champ, tr in game.tracks.items():
        seen[champ] = round(sum(1 for v in tr["x"] if v is not None) / max(1, len(tr["x"])), 3)
    settings.write_json(os.path.join(out_dir, "analysis.json"), {
        "players": game.players, "seen": seen, "calibration": analysis.get("calibration") or {},
        "frames": int(game.length), "detection_warnings": []})
    settings.write_json(os.path.join(out_dir, "tracks.json"),
                        {"step": 1.0, "length": game.length, "champions": game.tracks})
    if client:
        settings.write_json(os.path.join(out_dir, "client_game.json"), game.client_game())
        settings.write_json(os.path.join(out_dir, "client_timeline.json"), game.client_timeline())
    return game
