"""Un genre d'événement de plus dans l'activité du compte : des parties remplacées."""

from django.db import migrations, models

KINDS = [
    ("login", "Connexion"),
    ("login_failed", "Connexion refusée"),
    ("password", "Mot de passe changé"),
    ("device_new", "Code de connexion créé"),
    ("device_off", "Appareil révoqué"),
    ("export", "Données exportées"),
    ("game_deleted", "Partie supprimée"),
    ("replaced", "Parties remplacées"),
]


class Migration(migrations.Migration):

    dependencies = [
        ("parties", "0001_initial"),
    ]

    operations = [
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
