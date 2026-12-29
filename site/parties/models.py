"""Les tables du site : comptes, parties reçues, ce qu'on en tire, images dédoublonnées et appareils.

Le débrief compressé (`Game.payload`) est la source. `PlayerStat`, `Moment` et `Game.digest` en sont tirés ici, dans la
même transaction que la partie, et se refont à tout moment (commande `refaire_calculs`).

Les règles importantes sont aussi écrites dans la base (contraintes) : une erreur de code ne peut pas y ranger n'importe
quoi. Un index n'existe que s'il sert à une requête du site ; ceux des contraintes d'unicité remplacent celui de la clé
étrangère quand elle vient en premier.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
import zlib

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Exists, F, OuterRef, Q, Sum

TEAMS = ("blue", "red")
ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
KINDS = ("fight", "objective", "building")
VERDICTS = ("good", "bad", "even")
CASES = ("died", "died_first", "died_late", "present", "absent_near", "absent_far", "dead_before", "unknown")
MAX_LENGTH = 4 * 3600               # secondes de jeu
MAX_LEVEL = 40
HEX64 = r"^[0-9a-f]{64}$"
CHAMPION = r"^[A-Za-z0-9]{1,30}$"


def _between(field: str, low, high) -> Q:
    """Vrai aussi quand le chiffre est inconnu (nul) : en SQL, une comparaison avec nul ne refuse rien."""
    return Q(**{field + "__gte": low, field + "__lte": high})


class User(AbstractUser):
    """Un compte. Le site n'a pas besoin d'adresse e-mail et n'en demande pas."""
    #: posé avec un mot de passe provisoire : rien d'autre n'est possible tant qu'il n'a pas été changé
    must_change_password = models.BooleanField("mot de passe à changer", default=False)
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        verbose_name = "compte"

    def lock(self) -> None:
        """À appeler dans une transaction : les écritures d'un même compte passent l'une après l'autre."""
        User.objects.select_for_update(of=("self",)).only("pk").get(pk=self.pk)

    def usage(self) -> dict:
        games = self.games.aggregate(n=models.Count("pk"), size=Sum("size"))
        pictures = self.pictures.aggregate(size=Sum("size"))
        return {"games": games["n"], "bytes": (games["size"] or 0) + (pictures["size"] or 0)}


class Picture(models.Model):
    """Une image (fond de carte ou portrait), gardée une seule fois par compte."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="pictures", db_index=False)
    sha256 = models.CharField(max_length=64)
    mime = models.CharField(max_length=20)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    size = models.PositiveIntegerField()
    data = models.BinaryField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "sha256"], name="image_unique_par_compte"),
            models.CheckConstraint(condition=Q(mime__in=("image/jpeg", "image/png")), name="image_format"),
            models.CheckConstraint(condition=Q(sha256__regex=HEX64), name="image_empreinte"),
            models.CheckConstraint(condition=_between("width", 16, 2048) & _between("height", 16, 2048),
                                   name="image_dimensions"),
            models.CheckConstraint(condition=Q(size__gt=0), name="image_poids"),
        ]

    @classmethod
    def keep(cls, user: User, image) -> "Picture":
        digest = hashlib.sha256(image.data).hexdigest()
        return cls.objects.get_or_create(user=user, sha256=digest, defaults={
            "mime": image.mime, "width": image.width, "height": image.height,
            "size": len(image.data), "data": image.data})[0]

    @classmethod
    def drop_orphans(cls, user: User) -> int:
        """Efface les images de ce compte qui ne servent plus à aucune partie."""
        used = Exists(Game.objects.filter(map=OuterRef("pk"))) | Exists(Portrait.objects.filter(picture=OuterRef("pk")))
        return cls.objects.filter(~used, user=user).delete()[0]


class Game(models.Model):
    """Une partie analysée sur le Mac, telle qu'elle a été reçue. Qui l'a jouée est dans `PlayerStat` (is_me)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="games", db_index=False)
    uid = models.CharField(max_length=64)                      # empreinte choisie par l'appli, la même à chaque renvoi
    order = models.BigIntegerField(null=True)                  # numéro de partie du jeu, s'il est connu
    simulated = models.BooleanField(default=False)
    created = models.DateTimeField()                           # date de la capture
    received = models.DateTimeField()
    app_version = models.CharField(max_length=20)              # version de l'appli qui a fait l'analyse
    win = models.BooleanField(null=True)                       # nul : résultat inconnu
    length = models.FloatField()                               # secondes de jeu
    digest = models.JSONField(null=True)                       # résumé de jungledebrief.style, calculé ici
    skipped = models.CharField(max_length=20, blank=True)      # pourquoi elle ne compte pas dans le style de jeu
    computed_version = models.CharField(max_length=20, blank=True)     # version du site qui a fait les calculs
    payload = models.BinaryField()                             # {"meta", "analysis", "tracks"} compressé
    size = models.PositiveIntegerField()
    map = models.ForeignKey(Picture, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "uid"], name="partie_unique_par_compte"),
            models.CheckConstraint(condition=Q(uid__regex=HEX64), name="partie_empreinte"),
            models.CheckConstraint(condition=Q(length__gt=0, length__lte=MAX_LENGTH), name="partie_duree"),
            models.CheckConstraint(condition=Q(order__gte=0), name="partie_numero"),
            models.CheckConstraint(condition=Q(size__gt=0), name="partie_poids"),
        ]
        indexes = [models.Index(fields=["user", "-created", "-id"], name="partie_par_date")]

    def payload_bytes(self) -> bytes:
        return zlib.decompress(self.payload)

    def documents(self) -> dict:
        return json.loads(self.payload_bytes())


class Portrait(models.Model):
    """Quel portrait va avec quel champion, dans une partie."""
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="portraits", db_index=False)
    champion = models.CharField(max_length=30)
    picture = models.ForeignKey(Picture, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["game", "champion"], name="portrait_unique_par_partie"),
            models.CheckConstraint(condition=Q(champion__regex=CHAMPION), name="portrait_champion"),
        ]


def _count(**kwargs):
    return models.PositiveIntegerField(null=True, **kwargs)


class PlayerStat(models.Model):
    """Les chiffres de fin d'un des dix joueurs, sans pseudo. Nul : le chiffre n'est pas connu."""
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="players", db_index=False)
    champion = models.CharField(max_length=30)
    champion_name = models.CharField(max_length=60)
    team = models.CharField(max_length=4)
    role = models.CharField(max_length=7, blank=True)          # vide : rôle non connu
    is_me = models.BooleanField(default=False)                 # le joueur du compte
    level = models.PositiveSmallIntegerField(null=True)
    kills = _count()
    deaths = _count()
    assists = _count()
    deaths_exact = models.BooleanField(default=False)          # faux : morts déduites de la minimap
    kp = models.FloatField(null=True)                          # participation aux éliminations, de 0 à 1
    gold = _count()
    cs = _count()                                              # sbires et monstres
    jungle_cs = _count()
    jungle_cs_enemy = _count()                                 # dont dans la jungle d'en face
    damage_champions = _count()
    damage_objectives = _count()
    damage_turrets = _count()
    damage_taken = _count()
    cc_time = _count()                                         # secondes de contrôle infligé
    vision = _count()
    wards_placed = _count()
    wards_killed = _count()
    control_wards = _count()
    time_dead = _count()                                       # secondes
    time_dead_exact = models.BooleanField(default=False)       # faux : estimé d'après la minimap

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["game", "champion"], name="joueur_unique_par_partie"),
            models.UniqueConstraint(fields=["game"], condition=Q(is_me=True), name="joueur_un_seul_toi"),
            models.CheckConstraint(condition=Q(champion__regex=CHAMPION), name="joueur_champion"),
            models.CheckConstraint(condition=Q(team__in=TEAMS), name="joueur_equipe"),
            models.CheckConstraint(condition=Q(role__in=("",) + ROLES), name="joueur_role"),
            models.CheckConstraint(condition=_between("level", 1, MAX_LEVEL), name="joueur_niveau"),
            models.CheckConstraint(condition=_between("kp", 0, 1), name="joueur_participation"),
            models.CheckConstraint(condition=Q(time_dead__lte=MAX_LENGTH), name="joueur_temps_mort"),
        ]


class Moment(models.Model):
    """Un moment clé de la partie, lu du point de vue du joueur du compte."""
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="moments", db_index=False)
    rank = models.PositiveSmallIntegerField()                  # sa place dans la partie, à partir de 0
    t0 = models.FloatField()                                   # début et fin, en secondes de jeu
    t1 = models.FloatField()
    kind = models.CharField(max_length=10)
    verdict = models.CharField(max_length=4)
    case = models.CharField(max_length=12, blank=True)         # où était le joueur ; vide : sans objet
    weight = models.FloatField(null=True)                      # écart entre les deux équipes, en points

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["game", "rank"], name="moment_unique_par_partie"),
            models.CheckConstraint(condition=Q(kind__in=KINDS), name="moment_genre"),
            models.CheckConstraint(condition=Q(verdict__in=VERDICTS), name="moment_verdict"),
            models.CheckConstraint(condition=Q(case__in=("",) + CASES), name="moment_cas"),
            models.CheckConstraint(condition=Q(t0__gte=0, t1__gte=F("t0"), t1__lte=MAX_LENGTH), name="moment_duree"),
            models.CheckConstraint(condition=_between("weight", 0, 1000), name="moment_poids"),
        ]


class Device(models.Model):
    """Un Mac autorisé à envoyer des parties. Seule l'empreinte de son jeton est gardée."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")
    name = models.CharField(max_length=40)
    token_hash = models.CharField(max_length=64)
    prefix = models.CharField(max_length=8)                    # les premiers caractères, pour s'y retrouver
    created = models.DateTimeField(auto_now_add=True)
    last_used = models.DateTimeField(null=True)
    revoked = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(fields=["token_hash"], name="appareil_jeton_unique"),
            models.CheckConstraint(condition=Q(token_hash__regex=HEX64), name="appareil_empreinte"),
        ]

    @staticmethod
    def fingerprint(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    @classmethod
    def issue(cls, user: User, name: str) -> tuple["Device", str]:
        """Crée un appareil et rend son jeton, qui ne pourra plus être retrouvé ensuite."""
        token = "jd_" + secrets.token_urlsafe(32)
        return cls.objects.create(user=user, name=name, token_hash=cls.fingerprint(token), prefix=token[:7]), token


class EventKind(models.TextChoices):
    LOGIN = "login", "Connexion"
    LOGIN_FAILED = "login_failed", "Connexion refusée"
    PASSWORD = "password", "Mot de passe changé"
    DEVICE_NEW = "device_new", "Code de connexion créé"
    DEVICE_OFF = "device_off", "Appareil révoqué"
    EXPORT = "export", "Données exportées"
    GAME_DELETED = "game_deleted", "Partie supprimée"
    GAME_REPLACED = "replaced", "Parties remplacées"


class SecurityEvent(models.Model):
    """Le journal de sécurité d'un compte. Ni mot de passe, ni jeton, ni adresse complète (parties/journal.py)."""
    #: nul : quelqu'un a essayé un compte qui n'existe pas
    user = models.ForeignKey(User, null=True, on_delete=models.CASCADE, related_name="events", db_index=False)
    at = models.DateTimeField()
    kind = models.CharField(max_length=12, choices=EventKind.choices)
    network = models.CharField(max_length=49, blank=True)      # réseau du visiteur : /24 en IPv4, /48 en IPv6
    detail = models.CharField(max_length=40, blank=True)       # nom de l'appareil

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(kind__in=EventKind.values), name="evenement_genre")]
        indexes = [models.Index(fields=["user", "-at"], name="evenement_par_date"),
                   models.Index(fields=["at"], name="evenement_menage")]


class Throttle(models.Model):
    """Un compteur d'essais. La clé est une empreinte : ni nom de compte ni adresse en clair."""
    key = models.CharField(max_length=64, primary_key=True)
    count = models.PositiveIntegerField()
    expires = models.DateTimeField(db_index=True)
