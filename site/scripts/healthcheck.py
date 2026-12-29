"""Le service va-t-il bien ? Lancé par Docker depuis l'intérieur du conteneur.

    healthcheck.py             le site : interroge /sante/
    healthcheck.py analyse     le service d'analyse : a-t-il regardé sa file il y a peu ? (parties/…/travailler.py)
"""
import http.client
import os
import sys
import time

if sys.argv[1:] == ["analyse"]:
    longest = 3 * int(os.environ.get("JD_ANALYSE_SECONDS") or 30) + 60        # une partie trop longue est arrêtée avant
    try:
        sys.exit(0 if time.time() - os.path.getmtime("/tmp/vivant") < longest else 1)
    except OSError:
        sys.exit(1)

local = os.environ.get("JD_ENV", "local") == "local"
host = "localhost" if local else os.environ.get("JD_HOSTS", "").split(",")[0].strip()
try:
    c = http.client.HTTPConnection("127.0.0.1", 8000, timeout=4)
    c.request("GET", "/sante/", headers={"Host": host})
    sys.exit(0 if c.getresponse().status == 200 else 1)
except OSError:
    sys.exit(1)
