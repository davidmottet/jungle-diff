"""Le site répond-il ? Interroge /sante/ depuis l'intérieur du conteneur."""
import http.client
import os
import sys

local = os.environ.get("JD_ENV", "local") == "local"
host = "localhost" if local else os.environ.get("JD_HOSTS", "").split(",")[0].strip()
try:
    c = http.client.HTTPConnection("127.0.0.1", 8000, timeout=4)
    c.request("GET", "/sante/", headers={"Host": host})
    sys.exit(0 if c.getresponse().status == 200 else 1)
except OSError:
    sys.exit(1)
