"""Les tables du site : comptes, parties reçues, ce qu'on en tire, images dédoublonnées et appareils.

Le relevé (`Releve.data`), ce que le plugin a mesuré, est la source. L'analyse en tire le débrief (`Game.payload`), et le
débrief donne `PlayerStat`, `Moment` et `Game.digest`, dans la même transaction. Tout se refait à tout moment, sans le
plugin (commande `reanalyser`). Les parties reçues avant la version 0.7 n'ont pas de relevé : leur débrief reste lisible,
et seules leurs tables se refont.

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
RANKS = [("iron", "Fer"), ("bronze", "Bronze"), ("silver", "Argent"), ("gold", "Or"), ("platinum", "Platine"),
         ("emerald", "Émeraude"), ("diamond", "Diamant"), ("master", "Maître et plus")]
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
    #: choisi à la main, vide si la personne ne l'a pas dit : ne sert qu'à choisir des conseils à sa portée
    rank = models.CharField("rang", max_length=10, blank=True, default="", db_default="", choices=RANKS)
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        verbose_name = "compte"
        constraints = [models.CheckConstraint(condition=Q(rank__in=["", *(code for code, _name in RANKS)]),
                                              name="compte_rang")]

    def lock(self) -> None:
        """À appeler dans une transaction : les écritures d'un même compte passent l'une après l'autre."""
        User.objects.select_for_update(of=("self",)).only("pk").get(pk=self.pk)

    def usage(self) -> dict:
        games = self.games.aggregate(n=models.Count("pk"), size=Sum("size"))
        releves = Releve.objects.filter(game__user=self).aggregate(size=Sum("size"))
        pictures = self.pictures.aggregate(size=Sum("size"))
        return {"games": games["n"], "bytes": sum(part["size"] or 0 for part in (games, releves, pictures))}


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
    """Une partie et son débrief. Ce que le plugin a envoyé est dans `Releve` ; qui a joué, dans `PlayerStat` (is_me)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="games", db_index=False)
    uid = models.CharField(max_length=64)                      # empreinte choisie par l'appli, la même à chaque renvoi
    order = models.BigIntegerField(null=True)                  # numéro de partie du jeu, s'il est connu
    simulated = models.BooleanField(default=False)
    created = models.DateTimeField()                           # date de la capture
    received = models.DateTimeField()
    app_version = models.CharField(max_length=20)              # version du plugin qui l'a envoyée
    win = models.BooleanField(null=True)                       # nul : résultat inconnu
    length = models.FloatField()                               # secondes de jeu
    digest = models.JSONField(null=True)                       # résumé de analyse.style, calculé ici
    skipped = models.CharField(max_length=20, blank=True)      # pourquoi elle ne compte pas dans le style de jeu
    computed_version = models.CharField(max_length=20, blank=True)     # l'analyse d'où viennent les calculs ; vide : aucune
    payload = models.BinaryField()                             # {"meta", "analysis", "tracks"} compressé (analyses.py)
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


class State(models.TextChoices):
    WAITING = "waiting", "en attente"
    RUNNING = "running", "en cours"
    DONE = "done", "faite"
    FAILED = "failed", "ratée"


class Releve(models.Model):
    """Ce que le plugin a mesuré pendant une partie, sans les images, et où en est son analyse : c'est la file d'attente.

    Une table à part : la version 0.6 du site, qui ne la connaît pas, marche encore après un retour en arrière. C'est
    pour la même raison que la base efface elle-même un relevé avec sa partie (ON DELETE CASCADE, dans la migration).
    """
    game = models.OneToOneField(Game, primary_key=True, on_delete=models.CASCADE, related_name="releve",
                                db_constraint=False)
    plugin = models.CharField(max_length=20)                   # version du plugin
    data = models.BinaryField()                                # docs/RELEVE.md, compressé, sans carte ni portraits
    size = models.PositiveIntegerField()
    sent_me = models.CharField(max_length=30, blank=True)      # le joueur désigné par le plugin ; vide : personne
    chosen = models.CharField(max_length=30, blank=True)       # celui choisi sur le site, qui passe avant
    state = models.CharField(max_length=7, choices=State.choices, default=State.WAITING)
    ticket = models.PositiveIntegerField(default=1)            # change à chaque demande : un résultat périmé est jeté
    background = models.BooleanField(default=False)            # personne n'attend : les autres passent devant
    asked = models.DateTimeField()
    started = models.DateTimeField(null=True)
    tries = models.PositiveSmallIntegerField(default=0)
    version = models.CharField(max_length=20, blank=True)      # l'analyse du dernier essai, réussi ou non
    error = models.CharField(max_length=10, blank=True)        # clé de analyses.ERRORS
    #: vient d'arriver de l'appli : la fin de cette analyse se dit sur les téléphones du compte (parties/notifications.py)
    announce = models.BooleanField(default=False, db_default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=State.values), name="releve_etat"),
            models.CheckConstraint(condition=Q(size__gt=0), name="releve_poids"),
            models.CheckConstraint(condition=Q(sent_me="") | Q(sent_me__regex=CHAMPION), name="releve_joueur"),
            models.CheckConstraint(condition=Q(chosen="") | Q(chosen__regex=CHAMPION), name="releve_choix"),
        ]
        indexes = [models.Index(fields=["background", "asked"], name="releve_file",
                                condition=Q(state__in=("waiting", "running")))]

    @property
    def me(self) -> str:
        return self.chosen or self.sent_me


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
    def issue(cls, user: User, name: str, token: str = "") -> tuple["Device", str]:
        """Crée un appareil et rend son jeton, qui ne pourra plus être retrouvé ensuite."""
        token = token or "jd_" + secrets.token_urlsafe(32)
        return cls.objects.create(user=user, name=name, token_hash=cls.fingerprint(token), prefix=token[:7]), token


class PairingState(models.TextChoices):
    WAITING = "waiting", "en attente"
    REFUSED = "refused", "refusée"
    GRANTED = "granted", "accordée"


class Pairing(models.Model):
    """Un ordinateur qui demande à être relié, le temps que quelqu'un réponde sur la page /relier/ (parties/appairage.py).

    Ni la demande secrète, ni le code court, ni le jeton ne sont ici : seulement des empreintes. Une table à part, pour la
    même raison que `Releve` : la version d'avant ne la connaît pas, et c'est donc la base qui efface ces lignes avec le
    compte ou l'appareil (ON DELETE CASCADE, dans la migration).
    """
    secret_hash = models.CharField(max_length=64, primary_key=True)
    code_hash = models.CharField(max_length=64)                # avec la clé du site : le code court, lui, se devinerait
    name = models.CharField(max_length=40)                     # ce que l'appli dit d'elle : jamais vérifié
    system = models.CharField(max_length=40, blank=True)
    network = models.CharField(max_length=49, blank=True)      # réseau de l'appli, comme dans SecurityEvent
    created = models.DateTimeField()
    expires = models.DateTimeField()                           # au-delà, plus rien n'est possible, quel que soit l'état
    state = models.CharField(max_length=7, choices=PairingState.choices, default=PairingState.WAITING)
    user = models.ForeignKey(User, null=True, on_delete=models.CASCADE, related_name="pairings", db_constraint=False)
    #: créé quand l'appli vient chercher son jeton, pas avant
    device = models.OneToOneField(Device, null=True, on_delete=models.CASCADE, related_name="pairing", db_constraint=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["code_hash"], name="appairage_code_unique"),
            models.CheckConstraint(condition=Q(secret_hash__regex=HEX64) & Q(code_hash__regex=HEX64),
                                   name="appairage_empreintes"),
            models.CheckConstraint(condition=Q(state__in=PairingState.values), name="appairage_etat"),
            # Une réponse a toujours un auteur, et seul un accord donne un appareil.
            models.CheckConstraint(condition=Q(state="waiting", user=None) | ~Q(state="waiting") & Q(user__isnull=False),
                                   name="appairage_auteur"),
            models.CheckConstraint(condition=Q(device=None) | Q(state="granted"), name="appairage_appareil"),
        ]
        indexes = [models.Index(fields=["expires"], name="appairage_menage")]


class PushTarget(models.Model):
    """Un téléphone ou un navigateur qui veut savoir quand une partie est analysée (parties/notifications.py).

    L'adresse est donnée par le navigateur, chez Apple, Google, Mozilla ou Microsoft : `webpush.py` refuse les autres. Deux tables à
    part, effacées par la base avec le compte ou la partie, pour la même raison que `Releve`.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="push_targets", db_constraint=False)
    endpoint = models.CharField(max_length=1000)
    endpoint_hash = models.CharField(max_length=64)
    p256dh = models.BinaryField()                              # la clé publique du navigateur, et le secret partagé avec lui :
    auth = models.BinaryField()                                # le message est chiffré pour lui seul
    name = models.CharField(max_length=40)
    site = models.CharField(max_length=300)                    # l'adresse du site vue par ce navigateur : un appui y mène
    created = models.DateTimeField()
    last_ok = models.DateTimeField(null=True)
    error = models.CharField(max_length=10, blank=True)        # clé de notifications.ERRORS ; vide : le dernier envoi est passé

    class Meta:
        ordering = ["created", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["endpoint_hash"], name="notif_adresse_unique"),
            models.CheckConstraint(condition=Q(endpoint_hash__regex=HEX64), name="notif_empreinte"),
            models.CheckConstraint(condition=Q(endpoint__startswith="https://"), name="notif_https"),
        ]


class PushNote(models.Model):
    """Une notification à envoyer à un téléphone : c'est la file d'attente du service `jungle-notifs`. Effacée une fois partie."""
    target = models.ForeignKey(PushTarget, on_delete=models.CASCADE, related_name="notes", db_index=False, db_constraint=False)
    #: nul : un essai demandé depuis la page « Compte »
    game = models.ForeignKey(Game, null=True, on_delete=models.CASCADE, related_name="+", db_constraint=False)
    created = models.DateTimeField()
    after = models.DateTimeField()                             # pas avant : repoussé à chaque essai
    tries = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["target", "game"], name="notif_une_par_partie"),
            models.UniqueConstraint(fields=["target"], condition=Q(game=None), name="notif_un_seul_essai"),
        ]
        indexes = [models.Index(fields=["after"], name="notif_file")]


class EventKind(models.TextChoices):
    LOGIN = "login", "Connexion"
    LOGIN_FAILED = "login_failed", "Connexion refusée"
    PASSWORD = "password", "Mot de passe changé"
    DEVICE_NEW = "device_new", "Code de connexion créé"
    DEVICE_OFF = "device_off", "Appareil révoqué"
    PAIRED = "paired", "Ordinateur autorisé"
    PAIR_REFUSED = "pair_refused", "Ordinateur refusé"
    UNLINKED = "unlinked", "Ordinateur délié depuis l'appli"
    UNUSED = "unused", "Ordinateur retiré, jamais utilisé"
    EXPORT = "export", "Données exportées"
    GAME_DELETED = "game_deleted", "Partie supprimée"
    GAME_REPLACED = "replaced", "Parties remplacées"
    PUSH_ON = "push_on", "Notifications activées"
    PUSH_OFF = "push_off", "Notifications coupées"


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
