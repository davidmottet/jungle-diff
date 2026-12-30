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
        for line in re.findall(r".*secrets\..*", script):                  # un secret : seulement sur main, ou après ce test
            assert "github.ref == 'refs/heads/main'" in line or re.match(r"^ {10}MAC_\w+: \$\{\{ secrets\.\w+ \}\}$", line), line
        assert script.count("${{ secrets.") == 5 and script.count("if: env.SIGNER == 'true'") == 2
        assert "\"$GITHUB_REF\" != refs/heads/main ]; then version=\"$version-essai\"" in script      # code pas relu : c'est écrit
        assert script.count("actions/checkout@") == script.count("persist-credentials: false")
