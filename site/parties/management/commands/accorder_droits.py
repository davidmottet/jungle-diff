"""Donne au rôle du site (jungle_app) ses droits sur les tables, et rien de plus. À lancer avec le rôle propriétaire.

Le site lit et écrit ses données ; il ne peut ni créer, ni modifier, ni supprimer une table, et ne fait que lire les
tables de Django qui décrivent le schéma. Sans effet si les droits sont déjà en place.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import connection, transaction
from psycopg import sql

READ_ONLY = ("django_migrations", "django_content_type", "auth_permission", "auth_group", "auth_group_permissions")


class Command(BaseCommand):
    help = "Donne au rôle d'exécution ses droits sur les tables du site."

    def add_arguments(self, parser):
        parser.add_argument("--role", default="jungle_app")

    @transaction.atomic
    def handle(self, *args, role, **options):
        who = sql.Identifier(role)
        with connection.cursor() as cur:

            def run(text, **names):
                cur.execute(sql.SQL(text).format(role=who, **names))

            base = sql.Identifier(connection.settings_dict["NAME"])
            run("REVOKE ALL ON DATABASE {base} FROM PUBLIC", base=base)  # dont les tables temporaires
            run("GRANT CONNECT ON DATABASE {base} TO {role}", base=base)
            run("REVOKE ALL ON SCHEMA public FROM PUBLIC")
            run("GRANT USAGE ON SCHEMA public TO {role}")
            run("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}")
            run("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}")
            run("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
            present = set(connection.introspection.table_names(cur))
            for table in READ_ONLY:
                if table in present:
                    run("REVOKE INSERT, UPDATE, DELETE ON {table} FROM {role}", table=sql.Identifier(table))
        self.stdout.write(f"Droits du rôle « {role} » en place.")
