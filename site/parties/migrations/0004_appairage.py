"""Relier un ordinateur sans rien copier : les demandes en cours, et ce que l'activité du compte en dit.

Rien ne change dans les tables d'avant : l'ancienne version du site marche encore sur cette base après un retour en
arrière. Elle ne connaît pas cette table ; c'est donc la base qui efface une demande avec son compte ou son appareil.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

HEX64 = r"^[0-9a-f]{64}$"
STATES = [("waiting", "en attente"), ("refused", "refusée"), ("granted", "accordée")]
KINDS = [
    ("login", "Connexion"),
    ("login_failed", "Connexion refusée"),
    ("password", "Mot de passe changé"),
    ("device_new", "Code de connexion créé"),
    ("device_off", "Appareil révoqué"),
    ("paired", "Ordinateur autorisé"),
    ("pair_refused", "Ordinateur refusé"),
    ("unlinked", "Ordinateur délié depuis l'appli"),
    ("unused", "Ordinateur retiré, jamais utilisé"),
    ("export", "Données exportées"),
    ("game_deleted", "Partie supprimée"),
    ("replaced", "Parties remplacées"),
]
CASCADE = """
ALTER TABLE parties_pairing
    ADD CONSTRAINT appairage_compte FOREIGN KEY (user_id) REFERENCES parties_user (id)
        ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    ADD CONSTRAINT appairage_ordinateur FOREIGN KEY (device_id) REFERENCES parties_device (id)
        ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED
"""
BACK = "ALTER TABLE parties_pairing DROP CONSTRAINT appairage_compte, DROP CONSTRAINT appairage_ordinateur"


class Migration(migrations.Migration):

    dependencies = [
        ("parties", "0003_releves"),
    ]

    operations = [
        migrations.CreateModel(
            name="Pairing",
            fields=[
                ("secret_hash", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("code_hash", models.CharField(max_length=64)),
                ("name", models.CharField(max_length=40)),
                ("system", models.CharField(blank=True, max_length=40)),
                ("network", models.CharField(blank=True, max_length=49)),
                ("created", models.DateTimeField()),
                ("expires", models.DateTimeField()),
                ("state", models.CharField(choices=STATES, default="waiting", max_length=7)),
                (
                    "user",
                    models.ForeignKey(
                        db_constraint=False,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pairings",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "device",
                    models.OneToOneField(
                        db_constraint=False,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pairing",
                        to="parties.device",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("code_hash",), name="appairage_code_unique"),
                    models.CheckConstraint(
                        condition=models.Q(("secret_hash__regex", HEX64), ("code_hash__regex", HEX64)),
                        name="appairage_empreintes",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("state__in", [state for state, _label in STATES])), name="appairage_etat"
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("state", "waiting"), ("user", None)),
                            models.Q(models.Q(("state", "waiting"), _negated=True), ("user__isnull", False)),
                            _connector="OR",
                        ),
                        name="appairage_auteur",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("device", None), ("state", "granted"), _connector="OR"),
                        name="appairage_appareil",
                    ),
                ],
                "indexes": [models.Index(fields=["expires"], name="appairage_menage")],
            },
        ),
        migrations.RunSQL(CASCADE, BACK),
        migrations.RemoveConstraint(model_name="securityevent", name="evenement_genre"),
        migrations.AlterField(
            model_name="securityevent",
            name="kind",
            field=models.CharField(choices=KINDS, max_length=12),
        ),
        migrations.AddConstraint(
            model_name="securityevent",
            constraint=models.CheckConstraint(
                condition=models.Q(("kind__in", [kind for kind, _label in KINDS])), name="evenement_genre"
            ),
        ),
    ]
