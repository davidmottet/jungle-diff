"""Réglages de gunicorn. Le HTTPS est l'affaire du reverse proxy placé devant."""
import os

bind = "0.0.0.0:8000"
workers = int(os.environ.get("JD_WORKERS") or 2)
threads = 4
worker_class = "gthread"
worker_tmp_dir = "/tmp"
timeout = 60
graceful_timeout = 20
keepalive = 5
max_requests = 2000                 # un processus est renouvelé de temps en temps
max_requests_jitter = 200
limit_request_line = 2048
limit_request_fields = 50
limit_request_field_size = 8190
forwarded_allow_ips = ""            # les en-têtes X-Forwarded-* sont lus par parties/middleware.py, et lui seul
accesslog = None                    # pas de journal des visites : le reverse proxy a le sien
errorlog = "-"
loglevel = "warning"
control_socket_disable = True


def on_starting(server):
    """Une fois par démarrage, dans le journal du conteneur."""
    from config import env
    warning = env.proxy_warning(env.trusted_proxies(env.mode()))
    if warning:
        server.log.warning(warning)
