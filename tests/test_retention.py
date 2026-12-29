"""Durée de vie des images filmées : ce qui est effacé, quand, et ce qui ne l'est jamais."""
from __future__ import annotations

import os
import threading
import time

import pytest

from jungledebrief import retention, server, settings

DAY = retention.DAY_S


def capture(sid: str, age_days: float = 0.0, status: str = "done", frames: bool = True, shot: bool = True,
            now: float | None = None) -> str:
    d = os.path.join(settings.sessions_dir(), sid)
    os.makedirs(os.path.join(d, "frames"))
    if frames:
        for i in range(3):
            with open(os.path.join(d, "frames", "%06d.jpg" % i), "wb") as f:
                f.write(b"x")
    for name in ("map.jpg",) + (("screenshot.jpg",) if shot else ()):
        with open(os.path.join(d, name), "wb") as f:
            f.write(b"x")
    for name in ("tracks.json", "analysis.json", "facts.json", "structs.json"):
        settings.write_json(os.path.join(d, name), {})
    created = (time.time() if now is None else now) - age_days * DAY
    settings.write_json(os.path.join(d, "meta.json"), {"status": status, "created": created, "gardé": 1})
    return d


def test_days_stay_within_limits():
    assert settings.DEFAULTS["frames_days"] == 7 and retention.days(settings.load_config()) == 7
    assert [retention.days({"frames_days": v}) for v in (0, 1, 60, 61, "12", None, "x")] == [1, 1, 60, 60, 12, 7, 7]


def test_old_images_go_and_everything_else_stays():
    now = time.time()
    d = capture("20260101-100000", age_days=8, now=now)
    young = capture("20260108-100000", age_days=6.9, now=now)
    app = server.App()
    assert app.clean_images(now) == ["20260101-100000"]
    assert sorted(os.listdir(d)) == ["analysis.json", "facts.json", "log.txt", "map.jpg", "meta.json", "structs.json",
                                     "tracks.json"]
    meta = settings.read_json(os.path.join(d, "meta.json"))
    assert meta["frames_deleted"] == now and meta["gardé"] == 1 and meta["status"] == "done"
    assert retention.has_frames(young) and os.path.exists(os.path.join(young, "screenshot.jpg"))
    assert app.clean_images(now) == []                                 # rien à refaire, la date n'est pas réécrite
    settings.save_config({"frames_days": 3})
    assert app.clean_images(now) == ["20260108-100000"]


def test_only_the_last_debriefs_keep_their_images():
    for i in range(5):
        capture("20260101-10000%d" % i)
        capture("20260102-10000%d" % i, status="error")
    app = server.App()
    app.clean_images()
    kept = sorted(s["id"] for s in app.sessions() if s["has_frames"])
    assert kept == ["20260101-100003", "20260101-100004", "20260102-100003", "20260102-100004"]
    assert len(app.sessions()) == 10                                   # aucun débrief n'est supprimé


def test_a_debrief_without_frames_does_not_take_a_place():
    capture("20260101-100001")
    capture("20260101-100002")
    capture("20260101-100003", frames=False, shot=False)
    app = server.App()
    assert app.clean_images() == []


def test_current_capture_and_running_analysis_are_never_touched():
    app = server.App()
    now = time.time()
    a, b, c = (capture("20260101-10000%d" % i, age_days=30, now=now) for i in range(3))

    class Recording:
        session_id = "20260101-100000"

        def alive(self):
            return True

    app.recorder = Recording()
    app._jobs["20260101-100001"] = {"running": True}
    with app.working("20260101-100002"):
        assert app.clean_images(now) == []
        for i, word in enumerate(("capture", "analyse", "analyse")):
            out = app.delete_images("20260101-10000%d" % i)
            assert out["ok"] is False and word in out["error"]
    assert all(retention.has_frames(d) and "frames_deleted" not in settings.read_json(d + "/meta.json")
               for d in (a, b, c))
    app._jobs.clear()
    assert app.clean_images(now) == ["20260101-100002", "20260101-100001"]


def test_an_analysis_cannot_start_during_the_deletion(monkeypatch):
    app = server.App()
    capture("20260101-100000", age_days=30)
    order, inside = [], threading.Event()
    real = retention.delete_images

    def slow(d, now=None):
        inside.set()
        time.sleep(0.2)
        order.append("effacé")
        return real(d, now)

    monkeypatch.setattr(retention, "delete_images", slow)
    thread = threading.Thread(target=app.clean_images)
    thread.start()
    assert inside.wait(5)
    with app.working("20260101-100000"):
        order.append("analyse")
    thread.join(5)
    assert order == ["effacé", "analyse"]


def test_images_outside_the_app_folder_are_never_followed(tmp_path):
    outside = tmp_path / "ailleurs"
    outside.mkdir()
    (outside / "photo.jpg").write_bytes(b"x")
    d = capture("20260101-100000", age_days=30, frames=False)
    os.rmdir(os.path.join(d, "frames"))
    os.symlink(str(outside), os.path.join(d, "frames"))
    os.symlink(str(outside), os.path.join(settings.sessions_dir(), "20260101-110000"))
    server.App().clean_images()
    assert (outside / "photo.jpg").exists() and not os.path.lexists(os.path.join(d, "frames"))


def test_a_damaged_capture_is_cleaned_too():
    d = capture("20260101-100000")
    with open(os.path.join(d, "meta.json"), "w") as f:
        f.write("{abîmé")
    os.utime(d, (time.time() - 30 * DAY,) * 2)
    assert server.App().clean_images() == ["20260101-100000"]
    assert not retention.has_images(d) and open(os.path.join(d, "meta.json")).read() == "{abîmé"


def test_info_says_when_images_go_and_when_they_went():
    d = capture("20260101-100000")
    meta = settings.read_json(os.path.join(d, "meta.json"))
    info = retention.info(d, meta, 7)
    assert info["present"] and abs(info["expires"] - meta["created"] - 7 * DAY) < 1 and info["deleted"] is None
    assert retention.delete_images(d, 1234.5)
    info = retention.info(d, settings.read_json(os.path.join(d, "meta.json")), 7)
    assert info["present"] is False and info["expires"] is None and info["deleted"] == 1234.5


@pytest.mark.parametrize("value", [0, 61, "7", True, None, 2.5])
def test_setting_refuses_other_values(value):
    out = server.App().update_config({"frames_days": value})
    assert out["ok"] is False and "entre 1 et 60" in out["error"]
    assert settings.load_config()["frames_days"] == 7


def test_the_app_cleans_at_startup_then_every_hour(monkeypatch):
    app = server.App()
    naps, done = [], threading.Event()

    def sleep(seconds):
        naps.append(seconds)
        if len(naps) == 2:
            done.set()
            threading.Event().wait()            # le fil de fond en reste là (il ne retient pas l'arrêt des tests)

    calls = []
    monkeypatch.setattr(app, "clean_images", lambda now=None: calls.append(1))
    monkeypatch.setattr(server.time, "sleep", sleep)
    app.start_background()
    assert done.wait(5) and calls == [1, 1] and naps == [3600.0, 3600.0]
