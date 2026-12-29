"""L'appli lancée pour de vrai sur un port libre, et de quoi lui parler."""
from __future__ import annotations

import http.client
import json
import os
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from jungledebrief import lol, server, settings


@pytest.fixture
def running(fake_install, monkeypatch):
    monkeypatch.setattr(lol, "notify", lambda *a, **k: None)
    settings.save_config(fake_install["config"])
    app = server.App(demo=False)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield {"port": httpd.server_address[1], "app": app, "install": fake_install}
    httpd.shutdown()
    httpd.server_close()


def call(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    h = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=data, headers=h)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    ctype = resp.getheader("Content-Type") or ""
    return resp.status, (json.loads(raw) if "json" in ctype else raw)


POST = {"X-Jungle-Debrief": "1"}


# ---------------------------------------------------------------------------
# Version 0.2 : option « chronologie du client », ré-analyse légère, point de vue
# ---------------------------------------------------------------------------

def put_session(sim_run, sid, simulated=True, frames=False):
    """La capture simulée, copiée dans le dossier de l'appli (comme une capture du Mac si `simulated` est faux)."""
    import shutil
    dst = os.path.join(settings.sessions_dir(), sid)
    shutil.copytree(sim_run["dir"], dst, ignore=None if frames else shutil.ignore_patterns("frames"))
    meta = settings.read_json(os.path.join(dst, "meta.json"))
    meta["simulated"] = simulated
    if not simulated:
        from simulation import fake_ddragon
        fake_ddragon("16.24.1")
        meta["ddragon_version"] = "16.24.1"
    settings.write_json(os.path.join(dst, "meta.json"), meta)
    return dst


def wait_job(port, sid, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        status, payload = call(port, "GET", "/api/session/" + sid)
        assert status == 200
        if payload.get("job") and not payload["job"]["running"]:
            return payload
        time.sleep(0.05)
    raise AssertionError("l'analyse ne s'est pas terminée")
