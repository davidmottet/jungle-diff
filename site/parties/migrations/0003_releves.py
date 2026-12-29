"""Le relevé de chaque partie, gardé sur le site, et la file des analyses.

Rien ne change dans les tables d'avant : l'ancienne version du site marche encore sur cette base après un retour en
arrière. Elle ne connaît pas cette table ; c'est donc la base qui efface un relevé avec sa partie.
"""

import django.db.models.deletion
from django.db import migrations, models

STATES = [("waiting", "en attente"), ("running", "en cours"), ("done", "faite"), ("failed", "ratée")]
CHAMPION = r"^[A-Za-z0-9]{1,30}$"
CASCADE = """
ALTER TABLE parties_releve ADD CONSTRAINT releve_partie FOREIGN KEY (game_id) REFERENCES parties_game (id)
    ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED
"""


class Migration(migrations.Migration):

    dependencies = [
        ("parties", "0002_evenement_parties_remplacees"),
    ]

    operations = [
        migrations.CreateModel(
            name="Releve",
            fields=[
                (
                    "game",
                    models.OneToOneField(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.CASCADE,
                        primary_key=True,
                        related_name="releve",
                        serialize=False,
                        to="parties.game",
                    ),
                ),
                ("plugin", models.CharField(max_length=20)),
                ("data", models.BinaryField()),
                ("size", models.PositiveIntegerField()),
                ("sent_me", models.CharField(blank=True, max_length=30)),
                ("chosen", models.CharField(blank=True, max_length=30)),
                ("state", models.CharField(choices=STATES, default="waiting", max_length=7)),
                ("ticket", models.PositiveIntegerField(default=1)),
                ("background", models.BooleanField(default=False)),
                ("asked", models.DateTimeField()),
                ("started", models.DateTimeField(null=True)),
                ("tries", models.PositiveSmallIntegerField(default=0)),
                ("version", models.CharField(blank=True, max_length=20)),
                ("error", models.CharField(blank=True, max_length=10)),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("state__in", [state for state, _label in STATES])), name="releve_etat"
                    ),
                    models.CheckConstraint(condition=models.Q(("size__gt", 0)), name="releve_poids"),
                    models.CheckConstraint(
                        condition=models.Q(("sent_me", ""), ("sent_me__regex", CHAMPION), _connector="OR"),
                        name="releve_joueur",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("chosen", ""), ("chosen__regex", CHAMPION), _connector="OR"),
                        name="releve_choix",
                    ),
                ],
                "indexes": [
                    models.Index(
                        condition=models.Q(("state__in", ("waiting", "running"))),
                        fields=["background", "asked"],
                        name="releve_file",
                    )
                ],
            },
        ),
        migrations.RunSQL(CASCADE, "ALTER TABLE parties_releve DROP CONSTRAINT releve_partie"),
    ]
