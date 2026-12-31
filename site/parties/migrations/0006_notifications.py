"""Les notifications : les téléphones à prévenir, et la file des envois.

Rien ne disparaît des tables d'avant : l'ancienne version du site marche encore sur cette base après un retour en arrière. Elle ne
connaît pas ces deux tables ; c'est donc la base qui les vide avec le compte ou la partie.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

CASCADE = """
ALTER TABLE parties_pushtarget
    ADD CONSTRAINT notif_compte FOREIGN KEY (user_id) REFERENCES parties_user (id)
        ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE parties_pushnote
    ADD CONSTRAINT notif_appareil FOREIGN KEY (target_id) REFERENCES parties_pushtarget (id)
        ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    ADD CONSTRAINT notif_partie FOREIGN KEY (game_id) REFERENCES parties_game (id)
        ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED
"""
BACK = """
ALTER TABLE parties_pushnote DROP CONSTRAINT notif_appareil, DROP CONSTRAINT notif_partie;
ALTER TABLE parties_pushtarget DROP CONSTRAINT notif_compte
"""


class Migration(migrations.Migration):

    dependencies = [
        ("parties", "0005_rang"),
    ]

    operations = [
        migrations.CreateModel(
            name="PushNote",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created", models.DateTimeField()),
                ("after", models.DateTimeField()),
                ("tries", models.PositiveSmallIntegerField(default=0)),
            ],
        ),
        migrations.CreateModel(
            name="PushTarget",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("endpoint", models.CharField(max_length=1000)),
                ("endpoint_hash", models.CharField(max_length=64)),
                ("p256dh", models.BinaryField()),
                ("auth", models.BinaryField()),
                ("name", models.CharField(max_length=40)),
                ("site", models.CharField(max_length=300)),
                ("created", models.DateTimeField()),
                ("last_ok", models.DateTimeField(null=True)),
                ("error", models.CharField(blank=True, max_length=10)),
            ],
            options={
                "ordering": ["created", "pk"],
            },
        ),
        migrations.RemoveConstraint(
            model_name="securityevent",
            name="evenement_genre",
        ),
        migrations.AddField(
            model_name="releve",
            name="announce",
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.AlterField(
            model_name="securityevent",
            name="kind",
            field=models.CharField(
                choices=[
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
                    ("push_on", "Notifications activées"),
                    ("push_off", "Notifications coupées"),
                ],
                max_length=12,
            ),
        ),
        migrations.AddConstraint(
            model_name="securityevent",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "kind__in",
                        [
                            "login",
                            "login_failed",
                            "password",
                            "device_new",
                            "device_off",
                            "paired",
                            "pair_refused",
                            "unlinked",
                            "unused",
                            "export",
                            "game_deleted",
                            "replaced",
                            "push_on",
                            "push_off",
                        ],
                    )
                ),
                name="evenement_genre",
            ),
        ),
        migrations.AddField(
            model_name="pushnote",
            name="game",
            field=models.ForeignKey(
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="parties.game",
            ),
        ),
        migrations.AddField(
            model_name="pushtarget",
            name="user",
            field=models.ForeignKey(
                db_constraint=False,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="push_targets",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="pushnote",
            name="target",
            field=models.ForeignKey(
                db_constraint=False,
                db_index=False,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="notes",
                to="parties.pushtarget",
            ),
        ),
        migrations.AddConstraint(
            model_name="pushtarget",
            constraint=models.UniqueConstraint(
                fields=("endpoint_hash",), name="notif_adresse_unique"
            ),
        ),
        migrations.AddConstraint(
            model_name="pushtarget",
            constraint=models.CheckConstraint(
                condition=models.Q(("endpoint_hash__regex", "^[0-9a-f]{64}$")),
                name="notif_empreinte",
            ),
        ),
        migrations.AddConstraint(
            model_name="pushtarget",
            constraint=models.CheckConstraint(
                condition=models.Q(("endpoint__startswith", "https://")),
                name="notif_https",
            ),
        ),
        migrations.AddIndex(
            model_name="pushnote",
            index=models.Index(fields=["after"], name="notif_file"),
        ),
        migrations.AddConstraint(
            model_name="pushnote",
            constraint=models.UniqueConstraint(
                fields=("target", "game"), name="notif_une_par_partie"
            ),
        ),
        migrations.AddConstraint(
            model_name="pushnote",
            constraint=models.UniqueConstraint(
                condition=models.Q(("game", None)),
                fields=("target",),
                name="notif_un_seul_essai",
            ),
        ),
        migrations.RunSQL(CASCADE, BACK),
    ]
