"""Dossiers et réglages de l'appli."""
from __future__ import annotations

import json
import os
import threading
import time

from . import systeme

APP_NAME = "JungleDebrief"      # nom d'origine, gardé pour que les débriefs déjà faits restent en place

MIN_PARTIAL_S = 120.0      # replay fermé avant la fin : temps de jeu qu'il faut avoir pour en faire un débrief

DEFAULTS = {
    "speed": 8,            # vitesse de lecture du replay pendant la capture
    "sample_dt": 1.0,      # une image toutes les N secondes de jeu
    "replays_dir": None,   # dossier des replays, si différent du dossier habituel
    "lol_app": None,       # chemin de l'appli League of Legends, si différent
    "game_cfg": None,      # chemin de game.cfg, si différent
    "me": None,            # ton nom en jeu, retenu après ton premier choix
    "api_url": "https://127.0.0.1:2999",
    "client_data": False,  # lire aussi la chronologie de la partie dans le client LoL (à activer soi-même)
    "frames_days": 7,      # les images filmées sont effacées après ce nombre de jours (1 à 60)
    "chain": False,        # mode « J'enchaîne » : un replay téléchargé puis lancé s'enregistre tout seul
    "follow_me": True,     # au début, on te laisse choisir ton champion dans le replay : la caméra le suit
    "auto_start": True,    # petite appli : un replay ouvert est filmé sans attendre ton clic
    "replay_back": False,  # une fois filmé, le replay revient au début, à vitesse normale et en pause
    "announce": "voix",    # notifications de l'ordinateur : « voix », « texte » ou « rien »
    "site_ca": None,       # certificat d'autorité à accepter en plus (.pem), pour un site qui a le sien
    "site_address": None,  # adresse de ton site, retenue quand tu la donnes à la petite appli
    "old_offered": False,  # la petite appli a déjà proposé d'envoyer les parties faites avant elle
    "minimap_toggle_ok": False,   # constaté sur ce Mac : le jeu masque bien sa minimap quand l'appli le demande
}

_lock = threading.Lock()


def app_dir() -> str:
    path = os.environ.get("JUNGLEDEBRIEF_HOME") or systeme.data_dir(APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def sub_dir(name: str) -> str:
    path = os.path.join(app_dir(), name)
    os.makedirs(path, exist_ok=True)
    return path


def sessions_dir() -> str:
    return sub_dir("sessions")


def config_path() -> str:
    return os.path.join(app_dir(), "config.json")


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(config_path(), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return cfg


def save_config(changes: dict) -> dict:
    with _lock:
        cfg = load_config()
        cfg.update({k: v for k, v in changes.items() if k in DEFAULTS})
        tmp = config_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, config_path())
        return cfg


def session_log(session_dir: str):
    """Fonction qui ajoute une ligne horodatée au journal d'une capture (log.txt, repris dans le diagnostic)."""
    def log(message: str) -> None:
        try:
            with open(os.path.join(session_dir, "log.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S") + "  " + message + "\n")
        except OSError:
            pass
    return log


def write_json(path: str, data) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def read_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default
