"""Le workflow qui fabrique l'appli : aucun droit de trop, et des actions épinglées par leur empreinte complète."""
from __future__ import annotations

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_workflow_has_few_rights_and_pinned_actions():
    folder = os.path.join(ROOT, ".github", "workflows")
    for name in os.listdir(folder):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            script = f.read()
        uses = re.findall(r"uses:\s*(\S+)", script)
        assert uses and all(re.match(r"^actions/[\w-]+@[0-9a-f]{40}$", u) for u in uses), uses
        assert re.findall(r"(?m)^ *permissions:\n((?: +\S.*\n)+)", script) == ["  contents: read\n"]
        assert not re.search(r"pull_request_target|workflow_run|contents: write|gh release", script)
        assert script.count("actions/checkout@") == script.count("persist-credentials: false")
