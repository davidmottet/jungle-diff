"""Réglages Django du site. Tout ce qui change d'une installation à l'autre vient des variables `JD_*`."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from . import env

BASE_DIR = Path(__file__).resolve().parent.parent
if importlib.util.find_spec("analyse") is None:            # hors conteneur : l'analyse est à la racine du dépôt
    sys.path.append(str(BASE_DIR.parent))

JD_ENV = env.mode()
LOCAL = JD_ENV == "local"
HTTPS = not LOCAL                                          # hors local, le site n'est servi qu'en HTTPS

DEBUG = False                                              # jamais, même en local : une page d'erreur bavarde fuit
SECRET_KEY = env.secret_key(JD_ENV)
ALLOWED_HOSTS = env.hosts(JD_ENV)
JD_TRUSTED_PROXIES = env.trusted_proxies(JD_ENV)
JD_ADMIN = env.flag("JD_ADMIN")

# ---- l'appli à installer (page /appli/)
APP_GUIDE = "https://github.com/davidmottet/jungle-diff/blob/main/plugin/INSTALLER.md"
JD_APP_URL = env.web_address("JD_APP_URL")                 # le fichier à télécharger ; vide : le bouton ouvre APP_GUIDE

# ---- notifications
#: la norme veut un contact dans chaque envoi, au cas où le site en abuserait. Par défaut, un contact neutre : il ne dit rien de toi
JD_PUSH_CONTACT = env.contact("JD_PUSH_CONTACT") or "mailto:contact@example.com"

# ---- limites
JD_MAX_GAMES = env.number("JD_MAX_GAMES", 1000, 1, 100_000)            # parties gardées par compte
JD_MAX_BYTES = env.number("JD_MAX_MB", 500, 1, 100_000) * 1_000_000    # place par compte
JD_UPLOADS_PER_HOUR = env.number("JD_UPLOADS_PER_HOUR", 240, 1, 100_000)   # envois par appareil
JD_MAX_DEVICES = env.number("JD_MAX_DEVICES", 10, 1, 1000)             # appareils actifs par compte
JD_ANALYSE_SECONDS = env.number("JD_ANALYSE_SECONDS", 30, 1, 3600)     # processeur permis à l'analyse d'une partie
JD_ANALYSE_MB = env.number("JD_ANALYSE_MB", 256, 64, 16_384)           # mémoire permise à l'analyse d'une partie
JD_ACTIONS_PER_HOUR = env.number("JD_ACTIONS_PER_HOUR", 120, 1, 100_000)   # analyses demandées depuis la page, par compte

INSTALLED_APPS = [
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "django.contrib.messages",
    "django.contrib.staticfiles", "parties",
    "django.contrib.admin",                                # sans adresse tant que JD_ADMIN est éteint (config/urls.py)
]

MIDDLEWARE = [
    "parties.middleware.VisitorMiddleware",                # adresse du visiteur et HTTPS, avant tout le reste
    "parties.middleware.SecurityHeadersMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "parties.middleware.LoginRequired",                    # toute page est fermée, sauf exception écrite sur la vue
    "parties.middleware.PasswordChangeRequired",           # et presque tout l'est avec un mot de passe provisoire
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages", "parties.shell.shell"]},
}]

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": env._read("JD_DB_HOST", "db"), "PORT": env._read("JD_DB_PORT", "5432"),
    "NAME": env._read("JD_DB_NAME", "jungle"), "USER": env._read("JD_DB_USER", "jungle_app"),
    "PASSWORD": env.db_password(JD_ENV),
    "CONN_MAX_AGE": 60, "CONN_HEALTH_CHECKS": True,
    "OPTIONS": {"connect_timeout": 5},                     # délais des requêtes : posés sur le rôle (roles.sh)
}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---- comptes et sessions
AUTH_USER_MODEL = "parties.User"
LOGIN_URL = "/connexion/"
LOGIN_REDIRECT_URL = "/"
PASSWORD_HASHERS = ["parties.hashers.SiteArgon2Hasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
     "OPTIONS": {"user_attributes": ("username",)}},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
_PREFIX = "__Host-" if HTTPS else ""
SESSION_COOKIE_NAME = _PREFIX + "jd_session"
SESSION_COOKIE_AGE = 14 * 86400
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_NAME = _PREFIX + "jd_csrf"
CSRF_COOKIE_HTTPONLY = True                                # la page donne le jeton dans une balise <meta>
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = HTTPS
CSRF_FAILURE_VIEW = "parties.errors.csrf_failure"
JD_KNOWN_COOKIE_NAME = _PREFIX + "jd_connu"
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

# ---- HTTPS (les autres en-têtes sont dans parties/middleware.py)
SECURE_SSL_REDIRECT = HTTPS
SECURE_REDIRECT_EXEMPT = [r"^sante/$"]
SECURE_HSTS_SECONDS = 365 * 86400 if JD_ENV == "production" else 0
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Les formulaires sont courts ; l'envoi d'une partie lit le corps lui-même, avec sa propre limite.
DATA_UPLOAD_MAX_MEMORY_SIZE = 64_000
DATA_UPLOAD_MAX_NUMBER_FIELDS = 50
DATA_UPLOAD_MAX_NUMBER_FILES = 0

# ---- fichiers de l'interface : ceux de l'appli Mac, plus ceux du site
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
_WEB = Path(importlib.util.find_spec("analyse").submodule_search_locations[0]) / "web"
STATICFILES_DIRS = [BASE_DIR / "static", _WEB]
STORAGES = {"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
            "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}}

LANGUAGE_CODE = "fr"
TIME_ZONE = "Europe/Paris"
USE_TZ = True

# ---- journaux : ni adresse, ni nom, ni jeton, ni contenu envoyé
LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "formatters": {"court": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "court"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        "django.security": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        "django.security.DisallowedHost": {"handlers": [], "level": "CRITICAL", "propagate": False},
        "parties": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
