from __future__ import annotations

import os

import pytest

from jungledebrief import lol


def test_adds_line_in_general_section():
    text = "[General]\r\nWindowMode=1\r\n\r\n[HUD]\r\nMinimapScale=1.0\r\n"
    out = lol.with_replay_api_enabled(text)
    assert out == "[General]\r\nEnableReplayApi=1\r\nWindowMode=1\r\n\r\n[HUD]\r\nMinimapScale=1.0\r\n"
    assert lol.replay_api_enabled_in(out) and not lol.replay_api_enabled_in(text)
    assert lol.with_replay_api_enabled(out) == out


def test_turns_existing_line_on():
    text = "[HUD]\nA=1\n[General]\nenablereplayapi = 0\nB=2\n"
    out = lol.with_replay_api_enabled(text)
    assert out == "[HUD]\nA=1\n[General]\nEnableReplayApi=1\nB=2\n"


def test_creates_section_when_missing():
    out = lol.with_replay_api_enabled("[HUD]\nA=1\n")
    assert out.startswith("[HUD]\nA=1\n") and "[General]\nEnableReplayApi=1" in out
    assert lol.replay_api_enabled_in(out)
    # la ligne dans une autre section ne compte pas
    assert not lol.replay_api_enabled_in("[HUD]\nEnableReplayApi=1\n")


def test_enable_on_fake_install(fake_install):
    cfg = fake_install["config"]
    assert lol.find_app(cfg) == fake_install["app"]
    assert lol.find_game_cfg(cfg) == fake_install["cfg"]
    before = open(fake_install["cfg"], "rb").read()
    assert lol.cfg_state(cfg)["enabled"] is False
    state = lol.enable_replay_api(cfg)
    assert state["enabled"] is True
    after = open(fake_install["cfg"], "rb").read()
    assert after == before.replace(b"[General]\r\n", b"[General]\r\nEnableReplayApi=1\r\n")
    backup = fake_install["cfg"] + lol.BACKUP_SUFFIX
    assert open(backup, "rb").read() == before
    lol.enable_replay_api(cfg)                       # une deuxième fois : rien ne change
    assert open(fake_install["cfg"], "rb").read() == after
    assert open(backup, "rb").read() == before


def test_refuses_other_files(tmp_path):
    other = tmp_path / "autre.cfg"
    other.write_text("[General]\n")
    with pytest.raises((ValueError, FileNotFoundError)):
        lol.enable_replay_api({"game_cfg": str(other)})
    assert other.read_text() == "[General]\n"


def test_finds_moved_config(tmp_path):
    app = tmp_path / "League of Legends.app"
    moved = app / "Contents" / "Ailleurs" / "Config"
    moved.mkdir(parents=True)
    (moved / "game.cfg").write_text("[General]\n")
    assert lol.find_game_cfg({"lol_app": str(app)}) == str(moved / "game.cfg")


def test_lists_replays_newest_first(fake_install):
    found = lol.list_replays(fake_install["config"])
    assert [os.path.basename(r["path"]) for r in found] == ["EUW1-7000000002.rofl", "EUW1-7000000001.rofl"]


def test_replay_path_in_command_line(fake_install):
    cmd = ("/Applications/League of Legends.app/Contents/LoL/Game/LeagueofLegends.app/Contents/MacOS/LeagueofLegends "
           + fake_install["new"] + " -GameBaseDir=/x -Locale=fr_FR")
    assert " " in fake_install["new"]
    assert lol._rofl_in_command(cmd) == fake_install["new"]
    assert lol._rofl_in_command("LeagueofLegends -Locale=fr_FR") is None


def test_a_failed_search_for_game_cfg_is_not_repeated_at_once(tmp_path, monkeypatch):
    app = tmp_path / "League of Legends.app"
    (app / "Contents" / "LoL").mkdir(parents=True)
    monkeypatch.setattr(lol, "CFG_SEARCH_ROOTS", [])
    cfg = {"lol_app": str(app)}
    assert lol.find_game_cfg(cfg) is None
    walks = []
    monkeypatch.setattr(lol.os, "walk", lambda *a, **k: walks.append(a) or iter(()))
    assert lol.find_game_cfg(cfg) is None and walks == []            # pas de nouvelle recherche tout de suite
    # un chemin indiqué à la main est pris sans attendre
    manual = tmp_path / "game.cfg"
    manual.write_text("[General]\n")
    assert lol.find_game_cfg(dict(cfg, game_cfg=str(manual))) == str(manual)
    # et le fichier à son emplacement habituel aussi
    (app / "Contents" / "LoL" / "Config").mkdir()
    (app / "Contents" / "LoL" / "Config" / "game.cfg").write_text("[General]\n")
    assert lol.find_game_cfg(cfg) == str(app / "Contents" / "LoL" / "Config" / "game.cfg")
