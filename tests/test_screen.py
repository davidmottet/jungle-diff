"""Capture d'écran réelle, seulement quand un écran X11 est disponible (jamais sur Mac : pas de fenêtre d'autorisation pendant les tests)."""
from __future__ import annotations

import os
import sys

import pytest

from jungledebrief import screen


@pytest.mark.skipif(sys.platform == "darwin" or not os.environ.get("DISPLAY"), reason="pas d'écran X11")
def test_mss_capture_returns_bgr_pixels():
    cap = screen.open_capturer()
    try:
        assert cap.name == "mss"
        mon = cap.monitors()[0]
        assert mon["width"] > 100 and mon["height"] > 100
        img = cap.grab({"left": mon["left"] + 10, "top": mon["top"] + 20, "width": 300, "height": 200})
        assert img.shape == (200, 300, 3) and str(img.dtype) == "uint8"
        assert abs(screen.scale_of(img, {"width": 300}) - 1.0) < 1e-6
    finally:
        cap.close()


def test_permission_state_is_unknown_outside_macos():
    if sys.platform != "darwin":
        assert screen.permission_state() is None and screen.request_permission() is None
