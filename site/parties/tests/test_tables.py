"""Joueurs et moments tirés des débriefs, contraintes de la base, et droits des rôles PostgreSQL."""

from __future__ import annotations

import os
from datetime import datetime, timezone as tz
from unittest import mock

import psycopg
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.test import Client, TransactionTestCase

from parties import tables
from parties.models import Device, Game, Moment, Picture, PlayerStat, Releve, User

from .tools import PASSWORD, SiteTest, analyse_all, debrief, packed, releve


class Computed(SiteTest):
    def test_ten_players_and_the_moments(self):
        game = self.stored()
        self.assertEqual(game.players.count(), 10)
        me = game.players.get(is_me=True)
        self.assertEqual(
            (
                me.champion,
                me.team,
                me.role,
                me.kills,
                me.deaths,
                me.assists,
                me.gold,
                me.cs,
                me.jungle_cs,
                me.level,
                me.kp,
                me.time_dead,
                me.time_dead_exact,
                me.vision,
            ),
            ("Evelynn", "blue", "JUNGLE", 3, 1, 7, 9000, 150, 120, 14, 0.5, 40, False, None),
        )
        self.assertEqual(
            list(game.moments.order_by("rank").values_list("rank", "t0", "t1", "kind", "verdict", "case", "weight")),
            [
                (0, 200.0, 210.0, "fight", "good", "present", 2.0),
                (1, 600.0, 600.0, "objective", "bad", "absent_far", 1.3),
            ],
        )
        self.enter()
        self.assertEqual(self.client.get("/api/games").json()["games"][0]["moments"], {"won": 1, "lost": 1})

    def test_from_a_releve(self):
        game = Game.objects.get(pk=self.sent())
        self.assertEqual((game.players.count(), game.moments.count()), (10, 4))
        me = game.players.get(is_me=True)
        self.assertEqual((me.champion, me.role, me.kills, me.gold, me.cs, me.vision), ("Evelynn", "JUNGLE", 3, 9000, 150, 20))
        self.assertEqual((game.digest["champion"], game.skipped), ("Evelynn", ""))

    def test_doing_it_again_replaces_them(self):
        game, docs = self.stored(), debrief()
        docs["analysis"]["me"] = {"champion": "LeeSin", "team": "red"}
        docs["analysis"]["story"]["moments"].pop()
        tables.fill(game, docs["meta"], docs["analysis"], "autre")
        self.assertEqual((PlayerStat.objects.count(), PlayerStat.objects.get(is_me=True).champion), (10, "LeeSin"))
        self.assertEqual(list(Moment.objects.values_list("verdict", "case")), [("bad", "absent_far")])

    def test_nothing_is_guessed(self):
        """Des chiffres absents, absurdes ou d'un autre type : nuls, et la partie est gardée quand même."""
        bad = ("beaucoup", -1, 1e14, [1], {"a": 1}, True, None)
        for n, value in enumerate(bad, 1):
            data = debrief(n)
            a = data["analysis"]
            a["scoreboard"] = {"players": {"Evelynn": dict.fromkeys((*tables.COUNTS, "level", "kp"), value)}}
            a["lineup"] = {"roles": value, "players": value}
            a["story"] = {
                "moments": [
                    value,
                    {"t0": value, "t1": 5, "kind": "fight", "views": value},
                    {"t0": 9, "t1": 5, "kind": "fight", "views": {"blue": {"verdict": "good"}}},
                    {"t0": 1, "t1": 5, "kind": value, "views": {"blue": {"verdict": value}}},
                    {
                        "t0": 1,
                        "t1": 5,
                        "kind": "fight",
                        "views": {"blue": {"verdict": "good", "case": value, "swing": value}},
                    },
                ]
            }
            a["final_stats"] = {"Evelynn": value}
            game = self.stored(n, data)
            me = game.players.get(is_me=True)
            self.assertEqual({getattr(me, c) for c in tables.COUNTS} | {me.level, me.kp}, {None}, value)
            self.assertFalse(me.deaths_exact or me.time_dead_exact)
            self.assertEqual((me.role, game.moments.count()), ("", 1))
        for n, part in enumerate(("scoreboard", "lineup", "story", "final_stats", "me"), 50):
            data = debrief(n)
            data["analysis"][part] = None
            self.stored(n, data)

    def test_a_huge_story_does_not_fill_the_base(self):
        data = debrief()
        data["analysis"]["story"]["moments"] = data["analysis"]["story"]["moments"][:1] * 3000
        self.stored(1, data)
        self.assertEqual(Moment.objects.count(), tables.MAX_MOMENTS)


class Constraints(SiteTest):
    """La base refuse d'elle-même ce que le code n'écrit pas."""

    def refused(self, action):
        with self.assertRaises(IntegrityError), transaction.atomic():
            action()

    def test_players_and_moments(self):
        game = self.stored()
        other = game.players.filter(is_me=False).first()
        change = lambda **values: lambda: PlayerStat.objects.filter(pk=other.pk).update(**values)  # noqa: E731
        for values in (
            {"is_me": True},
            {"champion": "Evelynn"},
            {"champion": "<b>"},
            {"team": "vert"},
            {"role": "ROI"},
            {"kp": 1.5},
            {"kp": -0.1},
            {"level": 0},
            {"level": 99},
            {"time_dead": 100_000},
        ):
            self.refused(change(**values))
        with connection.cursor() as cur:
            self.refused(lambda: cur.execute("UPDATE parties_playerstat SET gold = -1"))
            self.refused(lambda: cur.execute("UPDATE parties_game SET size = 0"))
        for values in (
            {"rank": 1},
            {"kind": "danse"},
            {"verdict": "bof"},
            {"case": "ailleurs"},
            {"t1": 1.0},
            {"t0": -1.0},
            {"t1": 1e9},
            {"weight": -1.0},
        ):
            self.refused(lambda: Moment.objects.filter(rank=0).update(**values))  # noqa: B023

    def test_games_devices_pictures_events(self):
        self.sent()
        self.sent(releve(2))
        first = Game.objects.order_by("created").first()
        for values in ({"uid": releve(2)["uid"]}, {"uid": "x"}, {"length": 0}, {"length": 1e6}, {"order": -1}):
            self.refused(lambda: Game.objects.filter(pk=first.pk).update(**values))  # noqa: B023
        self.refused(lambda: Device.objects.update(token_hash="a" * 64))
        self.refused(lambda: Device.objects.filter(pk=self.device.pk).update(token_hash=self.token))
        for values in ({"state": "perdue"}, {"size": 0}, {"chosen": "<b>"}, {"sent_me": "../x"}):
            self.refused(lambda: Releve.objects.filter(pk=first.pk).update(**values))  # noqa: B023
        for values in ({"mime": "image/svg+xml"}, {"width": 5000}, {"size": 0}):
            self.refused(lambda: Picture.objects.update(**values))  # noqa: B023
        self.refused(lambda: self.me.events.create(at=datetime.now(tz.utc), kind="autre"))

    def test_no_orphan_rows(self):
        self.sent()
        with connection.cursor() as cur:
            for table in ("parties_game", "parties_user", "parties_picture"):

                def remove():
                    cur.execute(f"DELETE FROM {table}")  # noqa: B023,S608
                    connection.check_constraints()

                self.refused(remove)


    def test_the_migrations_follow_the_models(self):
        call_command("makemigrations", "--check", "--dry-run", stdout=mock.Mock())

    def test_the_base_itself_removes_the_releve_with_its_game(self):
        """La version 0.6 ne connaît pas cette table : après un retour en arrière, elle doit pouvoir effacer une partie."""
        pk = self.sent()
        with connection.cursor() as cur:
            for table in ("playerstat", "moment", "portrait"):
                cur.execute(f"DELETE FROM parties_{table}")  # noqa: S608
            cur.execute("DELETE FROM parties_game WHERE id = %s", [pk])
            connection.check_constraints()
        self.assertFalse(Releve.objects.exists())


class Roles(TransactionTestCase):
    """Le rôle du site, avec les droits posés par `accorder_droits` : tout ce qu'il faut, et rien d'autre."""

    def setUp(self):
        self.password = os.environ.get("JD_TEST_APP_PASSWORD")
        if not self.password:
            self.skipTest("à lancer avec : docker compose --profile tests run --rm tests")
        call_command("accorder_droits", stdout=mock.Mock())

    def as_site(self, base=None):
        s = connection.settings_dict
        return psycopg.connect(
            host=s["HOST"],
            port=s["PORT"],
            dbname=base or s["NAME"],
            user="jungle_app",
            password=self.password,
            autocommit=True,
        )

    def test_nothing_that_would_break_the_backups(self):
        """Un « grand objet » à lui ferait échouer pg_dump. Dans la base « jungle », préparée par roles.sh."""
        with self.as_site("jungle") as db:
            for call in ("lo_create(0)", "lo_creat(-1)", "lo_from_bytea(0, 'x')"):
                with self.subTest(call), self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute("SELECT " + call)

    def test_neither_schema_nor_system(self):
        with self.as_site() as db:
            for statement in (
                "CREATE TABLE piege (a int)",
                "CREATE TABLE public.piege (a int)",
                "CREATE TEMP TABLE piege (a int)",
                "CREATE SCHEMA piege",
                "CREATE FUNCTION piege() RETURNS int LANGUAGE sql AS 'SELECT 1'",
                "DROP TABLE parties_moment",
                "ALTER TABLE parties_game ADD COLUMN piege int",
                "ALTER TABLE parties_playerstat DROP CONSTRAINT joueur_equipe",
                "TRUNCATE parties_game",
                "CREATE INDEX piege ON parties_game (length)",
                "DROP INDEX partie_par_date",
                "CREATE TRIGGER piege BEFORE INSERT ON parties_game "
                "EXECUTE FUNCTION suppress_redundant_updates_trigger()",
                "SELECT * FROM pg_authid",
                "SELECT * FROM pg_shadow",
                "SELECT pg_read_file('/etc/passwd')",
                "COPY parties_user TO PROGRAM 'cat'",
                "COPY parties_user FROM '/etc/passwd'",
                "CREATE ROLE piege",
                "ALTER ROLE jungle_app SUPERUSER",
                "SET ROLE jungle_owner",
                "SET ROLE postgres",
                "ALTER ROLE jungle_owner PASSWORD 'x'",
                "CREATE DATABASE piege",
                "CREATE EXTENSION dblink",
                "UPDATE django_migrations SET name = 'x'",
                "DELETE FROM django_content_type",
            ):
                with self.subTest(statement), self.assertRaises(psycopg.Error) as caught:
                    db.execute(statement)
                self.assertIn(caught.exception.sqlstate, ("42501", "0A000"), (statement, str(caught.exception)))
            db.execute("GRANT ALL ON parties_game TO PUBLIC")  # un simple avertissement : rien n'est donné
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM pg_class, aclexplode(relacl) WHERE grantee = 0" " AND relname LIKE 'parties%'"
                ).fetchone(),
                (0,),
            )
            self.assertEqual(
                db.execute(
                    "SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls,"
                    " rolconnlimit FROM pg_roles WHERE rolname = current_user"
                ).fetchone(),
                (False, False, False, False, False, 60),
            )
            self.assertEqual(db.execute("SHOW statement_timeout").fetchone()[0], "30s")

    def test_passwords_are_asked_and_hashed(self):
        s = connection.settings_dict
        for user, password in (
            ("jungle_app", "faux"),
            ("jungle_app", s["PASSWORD"]),
            ("postgres", "sans-usage"),
            ("jungle_owner", self.password),
        ):
            with self.assertRaises(psycopg.OperationalError):
                psycopg.connect(host=s["HOST"], dbname=s["NAME"], user=user, password=password, connect_timeout=5)

    def test_the_whole_site_works_with_it(self):
        user = User.objects.create_user("moi", password=PASSWORD)
        owner = {k: connection.settings_dict[k] for k in ("USER", "PASSWORD")}
        connection.close()
        connection.settings_dict.update(USER="jungle_app", PASSWORD=self.password)
        try:
            with connection.cursor() as cur:
                cur.execute("SELECT current_user")
                self.assertEqual(cur.fetchone(), ("jungle_app",))
            self.assertTrue(MigrationRecorder(connection).applied_migrations())
            web = Client()
            self.assertEqual(web.post("/connexion/", {"username": "moi", "password": "faux"}).status_code, 400)
            self.assertEqual(web.post("/connexion/", {"username": "moi", "password": PASSWORD}).status_code, 302)
            page = web.post("/appareils/", {"name": "Mac"}).content.decode()
            token = "jd_" + page.split("#jd_")[1].split('"')[0]
            send = lambda data: Client().post(
                "/api/v1/games",
                packed(data),  # noqa: E731
                content_type="application/json",
                headers={"Authorization": "Bearer " + token, "Content-Encoding": "gzip"},
            )
            self.assertEqual([send(releve(n)).status_code for n in (1, 1, 2)], [201, 200, 201])
            for path in ("/api/games", "/api/style", "/api/rules", "/compte/", "/", "/sante/"):
                self.assertEqual(web.get(path).status_code, 200, path)
            self.assertEqual(analyse_all(), 2)
            call_command("reanalyser", "--tout", stdout=mock.Mock())
            call_command("travailler", "--une-fois", stdout=mock.Mock())  # le vrai, avec son processus à part
            self.assertEqual(set(Releve.objects.values_list("state", flat=True)), {"done"})
            asked = Client().post("/api/v1/appairage/", {"nom": "Mac"}, content_type="application/json").json()
            ask = lambda: Client().post("/api/v1/appairage/attente/", {"demande": asked["demande"]},  # noqa: E731
                                        content_type="application/json").json()
            self.assertEqual(ask(), {"etat": "attente"})
            self.assertEqual(web.post(asked["page"], {"reponse": "oui"}).status_code, 302)
            linked = "jd_" + ask()["code_connexion"].split("#jd_")[1]
            left = Client().post("/api/v1/delier", headers={"Authorization": "Bearer " + linked})
            self.assertEqual((left.status_code, left.json()), (200, {"ok": True}))
            pk = web.get("/api/games").json()["games"][0]["id"]
            for path in (f"/api/session/{pk}", f"/api/session/{pk}/state", f"/api/brief/{pk}"):
                self.assertEqual(web.get(path).status_code, 200, path)
            chosen = web.post(f"/api/session/{pk}/me", {"champion": "Zed"}, content_type="application/json")
            self.assertEqual((chosen.status_code, analyse_all()), (200, 1))
            self.assertEqual(web.post(f"/api/games/{pk}/delete").status_code, 200)
            self.assertGreater(len(b"".join(web.post("/compte/export/").streaming_content)), 1000)
            self.assertEqual(web.post(f"/appareils/{user.devices.get(revoked=None).pk}/revoquer/").status_code, 302)
            new = {
                "mdp-old_password": PASSWORD,
                "mdp-new_password": "encore une phrase",
                "mdp-again": "encore une phrase",
            }
            self.assertEqual(web.post("/compte/mot-de-passe/", new).status_code, 302)
            self.assertEqual(
                web.post("/compte/supprimer/", {"fin-password": "encore une phrase", "fin-sure": "on"}).status_code, 200
            )
            self.assertFalse(User.objects.exists())
        finally:
            connection.close()
            connection.settings_dict.update(owner)
