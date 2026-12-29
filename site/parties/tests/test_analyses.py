"""L'analyse sur le site : la file, le processus à part et ses limites, les échecs, et tout ce qui se refait sans le plugin."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.db import OperationalError, connection, transaction
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone

from parties import analyses, calcul
from parties.management.commands import travailler
from parties.models import Game, Releve, User

from .tools import PASSWORD, SiteTest, analyse_all, debrief, here, packed, releve

QUIET = {"stdout": mock.Mock(), "stderr": mock.Mock()}


def failing(code: str):
    return mock.patch.object(analyses, "compute", side_effect=analyses.Failed(code, "essai"))


def compute_all(compute) -> int:
    with mock.patch.object(analyses, "compute", compute):
        return analyses.drain()


class OnePage(SiteTest):
    """Ce que voit la page d'une partie, de la réception au débrief."""

    def setUp(self):
        super().setUp()
        self.enter()

    def get(self, path):
        r = self.client.get(path)
        self.assertEqual(r.status_code, 200, path)
        return r.json()

    def post(self, path, body=None):
        return self.client.post(path, body, content_type="application/json")

    def test_waiting_then_done(self):
        pk = self.sent(analysed=False)
        page, state = self.get(f"/api/session/{pk}"), self.get(f"/api/session/{pk}/state")
        self.assertEqual(page["site"], state)
        self.assertEqual((state["state"], state["chosen"], state["late"], page["analysis"]),
                         ("waiting", "Evelynn", False, None))
        self.assertEqual((len(page["meta"]["players"]), page["meta"]["summary"]["champion"]), (10, "Evelynn"))
        listed = self.get("/api/games")
        self.assertEqual((listed["pending"], listed["games"][0]["analysis"], listed["games"][0]["kills"]), (1, "waiting", 3))
        self.assertEqual(self.get("/api/style?role=all")["skipped"][0]["reason"], "waiting")
        analyse_all()
        after = self.get(f"/api/session/{pk}/state")
        self.assertEqual(after["state"], "done")
        self.assertNotEqual(after["stamp"], state["stamp"])
        self.assertEqual(self.get(f"/api/session/{pk}")["analysis"]["me"]["champion"], "Evelynn")
        self.assertEqual(self.get("/api/games")["pending"], 0)
        self.assertEqual(self.get("/api/style?role=all")["skipped"], [])

    def test_short_summary_from_first_draft_to_complete(self):
        for n in range(1, 7):
            self.sent(releve(n))
        pk = self.sent(releve(9), analysed=False)
        first = self.get(f"/api/brief/{pk}")
        self.assertEqual((first["stage"], first["brief"]["pending"], first["brief"]["result"]), ("premier", True, "victoire"))
        bare = releve(10, live=None, players=[{k: v for k, v in p.items() if k in ("champion", "team", "position")}
                                              for p in releve()["players"]])
        nothing = self.get(f"/api/brief/{self.sent(bare, analysed=False)}")
        self.assertEqual((nothing["stage"], nothing["brief"]["made"]), ("attente", None))
        analyse_all()
        whole = self.get(f"/api/brief/{pk}")
        self.assertEqual((whole["stage"], whole["brief"]["pending"], whole["brief"]["champion"]), ("complet", False, "Evelynn"))
        self.assertEqual(len(whole["progress"]["games"]), 7)            # pas la dixième, jouée après
        self.assertFalse({"id": pk} in whole["progress"]["games"][:-1])

    def test_short_summary_of_a_failure_says_so(self):
        pk = self.sent(analysed=False)
        with failing("memory"), self.assertLogs("parties.analyses", "ERROR"):
            analyses.drain()
        told = self.get(f"/api/brief/{pk}")["brief"]
        self.assertFalse(told["pending"])
        self.assertIn("trop de mémoire", told["missing"])

    def test_choosing_another_player(self):
        pk = self.sent()
        for body in ({"champion": "Teemo"}, {"champion": "../x"}, {"champion": None}, {}, [], None):
            self.assertEqual(self.post(f"/api/session/{pk}/me", body).status_code, 400, body)
        r = self.post(f"/api/session/{pk}/me", {"champion": "LeeSin"})
        self.assertEqual((r.status_code, r.json()["state"], r.json()["chosen"]), (200, "waiting", "LeeSin"))
        self.assertEqual(self.get(f"/api/session/{pk}")["analysis"]["me"]["champion"], "Evelynn")      # en attendant
        analyse_all()
        page = self.get(f"/api/session/{pk}")
        self.assertEqual(page["analysis"]["me"], {"champion": "LeeSin", "team": "red", "source": "choice"})
        game = Game.objects.get()
        self.assertEqual((game.win, game.players.get(is_me=True).champion, game.digest["champion"]), (False, "LeeSin", "LeeSin"))
        self.assertEqual(self.post(f"/api/session/{pk}/me", {"champion": "LeeSin"}).json()["state"], "done")     # déjà lui

    def test_the_choice_made_here_survives_a_resend(self):
        pk = self.sent()
        self.post(f"/api/session/{pk}/me", {"champion": "LeeSin"})
        self.sent(releve(plugin="0.7.1"))                       # le même joueur côté Mac : rien de neuf à ce sujet
        self.assertEqual(Game.objects.get().players.get(is_me=True).champion, "LeeSin")
        self.sent(releve(champion="Zed"))                       # changé sur le Mac depuis : c'est le dernier mot
        self.assertEqual(Game.objects.get().players.get(is_me=True).champion, "Zed")

    def test_a_game_without_anyone_chosen(self):
        pk = self.sent(releve(champion=None))
        self.assertIsNone(self.get(f"/api/session/{pk}")["analysis"]["me"])
        self.assertIn("ouvre-la pour le choisir", self.get("/api/style?role=all")["skipped"][0]["text"])
        self.assertEqual(self.get(f"/api/brief/{pk}")["brief"]["case"], "qui")
        self.post(f"/api/session/{pk}/me", {"champion": "Zed"})
        analyse_all()
        self.assertEqual(self.get("/api/games")["games"][0]["champion"], "Zed")

    def test_games_from_before_stay_readable(self):
        game = self.stored()
        page = self.get(f"/api/session/{game.pk}")
        self.assertEqual((page["site"]["state"], page["site"]["chosen"]), ("alone", None))
        self.assertEqual({k: page[k] for k in ("meta", "analysis", "tracks")}, debrief())
        self.get(f"/api/brief/{game.pk}")
        self.assertEqual(self.get("/api/games")["games"][0]["analysis"], "alone")
        for action, body in (("me", {"champion": "Zed"}), ("analyse", None)):
            r = self.post(f"/api/session/{game.pk}/{action}", body)
            self.assertEqual(r.status_code, 409)
            self.assertIn("renvoie-la depuis ton Mac", r.json()["error"])
        self.assertIn("renvoie-la", self.get("/api/style?role=all")["skipped"][0]["text"])
        self.assertEqual(self.sent(), str(game.pk))             # renvoyée par l'appli à jour : la même partie, à neuf
        self.assertEqual(self.get(f"/api/session/{game.pk}")["site"]["state"], "done")

    @override_settings(JD_ACTIONS_PER_HOUR=2)
    def test_not_too_many_requests(self):
        pk = self.sent()
        self.assertEqual([self.post(f"/api/session/{pk}/analyse").status_code for _ in range(3)], [200, 200, 429])

    def test_a_long_wait_is_said(self):
        pk = self.sent(analysed=False)
        Releve.objects.update(asked=timezone.now() - timedelta(minutes=5))
        self.assertTrue(self.get(f"/api/session/{pk}/state")["late"])


class Failures(SiteTest):
    """Une analyse qui échoue ne perd rien et n'arrête pas les autres."""

    def test_the_first_analysis_fails_and_the_others_go_on(self):
        for n in (1, 2, 3):
            self.sent(releve(n), analysed=False)
        bad = Game.objects.get(uid=releve(2)["uid"])
        calls = []

        def compute(data, me):
            calls.append(me)
            if data == bytes(bad.releve.data):
                raise analyses.Failed("time")
            return here(data, me)
        with self.assertLogs("parties.analyses", "ERROR"):
            self.assertEqual(compute_all(compute), 3)
        self.assertEqual(sorted(Releve.objects.values_list("state", flat=True)), ["done", "done", "failed"])
        self.enter()
        page = self.client.get(f"/api/session/{bad.pk}").json()
        self.assertEqual((page["analysis"], page["site"]["state"]), (None, "failed"))
        self.assertIn("trop de temps", page["site"]["text"])
        self.assertEqual(analyse_all(), 0)                      # elle ne tourne pas en boucle
        self.assertEqual(self.client.post(f"/api/session/{bad.pk}/analyse").json()["state"], "waiting")
        analyse_all()
        self.assertEqual(self.client.get(f"/api/session/{bad.pk}").json()["site"]["state"], "done")

    def test_a_failure_keeps_the_previous_debrief(self):
        self.sent()
        before = Game.objects.get()
        for compute in (mock.Mock(side_effect=analyses.Failed("memory")), mock.Mock(side_effect=RuntimeError("secret")),
                        mock.Mock(return_value={"meta": {}})):
            analyses.ask(Releve.objects.all())
            with self.assertLogs("parties.analyses", "ERROR") as logs:
                compute_all(compute)
            self.assertNotIn("secret", "".join(logs.output))
            after = Game.objects.get()
            self.assertEqual((after.payload_bytes(), after.computed_version, after.digest, after.moments.count()),
                             (before.payload_bytes(), before.computed_version, before.digest, before.moments.count()))
            self.assertEqual(after.releve.state, "failed")

    def test_a_poorer_analysis_does_not_replace_a_better_one(self):
        self.sent()
        before = Game.objects.get().payload_bytes()

        def poorer(data, me):
            docs = here(data, me)
            docs["analysis"].update(story=None, economy=None)
            return docs
        analyses.ask(Releve.objects.all())
        with self.assertLogs("parties.analyses", "ERROR"):
            compute_all(poorer)
        game = Game.objects.get()
        self.assertEqual((game.payload_bytes(), game.releve.error), (before, "partial"))
        self.sent(releve(2), analysed=False)                    # une première analyse incomplète vaut mieux que rien
        compute_all(poorer)
        self.assertEqual(Game.objects.get(uid=releve(2)["uid"]).releve.state, "done")

    def test_a_result_nobody_wants_any_more_is_thrown_away(self):
        """La partie est renvoyée, ou change de joueur, pendant son analyse."""
        self.sent(analysed=False)
        job = analyses.claim()
        with mock.patch.object(analyses, "compute", side_effect=lambda d, m: (analyses.ask(Releve.objects.all()), here(d, m))[1]):
            analyses.work(job)
        self.assertEqual((Releve.objects.get().state, Game.objects.get().computed_version), ("waiting", ""))
        job = analyses.claim()
        with mock.patch.object(analyses, "compute", side_effect=lambda d, m: (Game.objects.all().delete(), here(d, m))[1]):
            analyses.work(job)                                  # supprimée : rien ne revient
        self.assertFalse(Game.objects.exists() or Releve.objects.exists())

    def test_a_service_that_dies_in_the_middle(self):
        self.sent(analysed=False)
        for turn in range(1, analyses.MAX_TRIES + 1):
            self.assertEqual(analyses.claim().tries, turn)
            self.assertIsNone(analyses.claim())                 # prise : personne d'autre ne la voit
            Releve.objects.update(started=timezone.now() - timedelta(hours=1))
        self.assertFalse(analyses.work(analyses.claim()))       # trois arrêts nets : ça suffit
        self.assertEqual((Releve.objects.get().state, Releve.objects.get().error), ("failed", "memory"))
        self.assertIsNone(analyses.claim())

    def test_a_service_that_is_asked_to_stop_gives_the_game_back(self):
        self.sent(analysed=False)
        with mock.patch.object(analyses, "compute", side_effect=travailler.Stop):
            call_command("travailler", "--une-fois", **QUIET)
        self.assertEqual((Releve.objects.get().state, Releve.objects.get().tries), ("waiting", 0))


    def test_a_base_that_goes_away_is_not_the_fault_of_the_game(self):
        """La base s'arrête au moment de ranger le débrief : la partie reprend sa place, sans jamais tourner sans fin."""
        self.sent(analysed=False)
        command = travailler.Command()
        command.last_user, command.dropped, command.next_round = None, None, time.monotonic() + 3600
        down = mock.patch.object(analyses, "_keep", side_effect=OperationalError)
        with mock.patch.object(analyses, "compute", here):
            for tries in (1, 2):
                with down, self.assertRaises(OperationalError):
                    command._turn()
                self.assertEqual((Releve.objects.get().state, Releve.objects.get().tries), ("running", tries))
            self.assertTrue(command._turn())
        job = Releve.objects.get()
        self.assertEqual((job.state, job.error, job.tries), ("done", "", 3))

    def test_a_round_cut_short_is_done_again(self):
        """Après un redémarrage de la machine, la base peut arriver après le service : le tri des parties n'attend pas une heure."""
        self.sent()
        command = travailler.Command()
        command.last_user, command.dropped = None, None
        with mock.patch.object(analyses, "refresh", side_effect=OperationalError), self.assertRaises(OperationalError):
            command._round()
        self.assertLessEqual(command.next_round - time.monotonic(), travailler.AGAIN_S)
        command._round()
        self.assertGreater(command.next_round - time.monotonic(), 3000)


class Again(SiteTest):
    """Une règle change : tout se refait, et le plugin n'y est pour rien."""

    def changed(self):
        return mock.patch.object(analyses, "version", return_value="0.8.0+12345678")

    def test_the_service_redoes_everything_by_itself(self):
        for n in (1, 2):
            self.sent(releve(n))
        old = self.stored(3)
        with mock.patch.object(analyses, "compute", here):
            call_command("travailler", "--une-fois", **QUIET)
            self.assertEqual(analyses.refresh(), (0, 0))        # rien n'a changé
            with self.changed():
                call_command("travailler", "--une-fois", **QUIET)
        self.assertEqual(set(Game.objects.values_list("computed_version", flat=True)), {"0.8.0+12345678"})
        self.assertEqual(set(Releve.objects.values_list("version", "state")), {("0.8.0+12345678", "done")})
        old.refresh_from_db()
        self.assertEqual(old.documents(), debrief(3))           # celle d'avant n'a pas de relevé : son débrief reste

    def test_a_failure_waits_for_the_next_version(self):
        self.sent(analysed=False)
        with failing("failed"), self.assertLogs("parties.analyses", "ERROR"):
            analyses.drain()
        self.assertEqual(analyses.refresh()[0], 0)
        with self.changed():
            self.assertEqual(analyses.refresh()[0], 1)

    def test_after_a_step_back_to_the_old_site(self):
        """L'ancien site a remplacé un débrief sans toucher au relevé : il se refait au retour de cette version."""
        self.sent()
        Game.objects.update(computed_version="0.6.0")
        self.assertEqual(analyses.refresh()[0], 1)

    def test_each_account_in_turn_and_people_before_the_rest(self):
        """Un compte qui envoie sans arrêt ne bloque ni les envois des autres, ni leurs analyses de fond."""
        for n in (1, 2):
            self.sent(releve(n))
        self.sent(releve(3), self.other_token)
        analyses.ask(Releve.objects.all(), background=True)
        self.sent(releve(4), analysed=False)
        self.sent(releve(5), analysed=False)
        self.sent(releve(6), self.other_token, analysed=False)
        order, last = [], None
        while job := analyses.claim(last):
            last = job.game.user_id
            order.append((job.background, job.game.uid))
        uid = lambda n: releve(n)["uid"]                                                        # noqa: E731
        self.assertEqual(order[:4], [(False, uid(4)), (False, uid(6)), (False, uid(5)), (True, uid(3))])
        self.assertEqual({u for _b, u in order[4:]}, {uid(1), uid(2)})

    def test_command(self):
        self.sent(releve(1))
        self.sent(releve(2), self.other_token)
        self.stored(3)
        states = lambda: sorted(Releve.objects.values_list("game__user__username", "state"))    # noqa: E731
        call_command("reanalyser", **QUIET)
        self.assertEqual(states(), [("autrui", "done"), ("moi", "done")])
        self.assertEqual(Game.objects.get(releve=None).computed_version, analyses.version())
        call_command("reanalyser", "--tout", "--compte", "moi", **QUIET)
        self.assertEqual(states(), [("autrui", "done"), ("moi", "waiting")])
        analyse_all()
        Releve.objects.filter(game__user=self.other).update(state="failed", error="time")
        call_command("reanalyser", **QUIET)
        self.assertEqual(states(), [("autrui", "waiting"), ("moi", "done")])
        with self.assertRaises(CommandError):
            call_command("reanalyser", "--compte", "personne", **QUIET)

    def test_the_mark_of_a_version_follows_the_code(self):
        self.assertRegex(analyses.version(), r"^\d+\.\d+\.\d+\+[0-9a-f]{8}$")
        read, first = Path.read_bytes, analyses.version()
        changed = lambda path: read(path) + (b"#" if path.name == "story.py" else b"")          # noqa: E731
        with mock.patch.object(Path, "read_bytes", changed):
            self.assertNotEqual(analyses.version.__wrapped__(), first)


class Apart(SimpleTestCase):
    """Le vrai processus à part, avec ses limites."""

    def data(self) -> bytes:
        return packed(releve(portraits={}, map=None))

    def test_same_result_as_here(self):
        self.assertEqual(analyses.compute(self.data(), ""), here(self.data(), ""))
        self.assertEqual(analyses.compute(self.data(), "Zed")["analysis"]["me"]["champion"], "Zed")

    def failure(self, data: bytes | None = None) -> analyses.Failed:
        with self.assertRaises(analyses.Failed) as caught:
            analyses.compute(self.data() if data is None else data, "")
        return caught.exception

    def child(self, code: str):
        """Remplace le début du calcul par ce code, dans le processus à part."""
        script = Path("/tmp/calcul.py")
        script.write_text(Path(calcul.__file__).read_text().replace("    game = releve.read(data)\n", "    " + code + "\n"))
        return mock.patch.object(Path, "with_name", return_value=script)

    def test_an_error_never_quotes_the_game(self):
        e = self.failure(b"n'importe quoi")
        self.assertEqual(e.code, "failed")
        self.assertRegex(e.detail, r"^Refused, releve\.py ligne \d+$")
        with self.child("raise ValueError('secret')"):
            self.assertRegex(self.failure().detail, r"^ValueError, calcul\.py ligne \d+$")

    def test_time(self):
        with self.child("while True: pass"), override_settings(JD_ANALYSE_SECONDS=1):
            start = time.monotonic()
            self.assertEqual(self.failure().code, "time")
            self.assertLess(time.monotonic() - start, 12)

    def test_memory(self):
        with self.child("x = [b'x' * 10_000_000 for _ in range(1000)]"):
            self.assertEqual(self.failure().code, "memory")

    def test_nothing_secret_and_nothing_written(self):
        for code in ("import os; assert not [k for k in os.environ if k.startswith(('JD_', 'PG'))]; raise KeyError",
                     "import sys; assert not [p for p in sys.path if 'site-packages' in p]; raise KeyError"):
            with self.child(code):
                self.assertTrue(self.failure().detail.startswith("KeyError"), code)
        with self.child("open('/tmp/ecrit', 'wb', 0).write(b'x')"):
            self.assertTrue(self.failure().detail.startswith("OSError"))

    def test_the_script_runs_alone(self):
        done = subprocess.run([sys.executable, "-I", "-S", calcul.__file__, str(analyses.SOURCE.parent), "256", "30"],
                              input=self.data(), capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, b""))


class TwoServices(TransactionTestCase):
    """SELECT … FOR UPDATE SKIP LOCKED : deux services ne prennent jamais la même partie, et aucun n'attend l'autre."""

    def test_each_takes_its_own(self):
        user = User.objects.create_user("moi", password=PASSWORD)
        now = timezone.now()
        for n in (1, 2):
            docs = analyses.pack(debrief(n))
            game = Game.objects.create(user=user, uid=releve(n)["uid"], received=now, created=now, app_version="0.7.0",
                                       length=900, payload=docs, size=len(docs))
            Releve.objects.create(game=game, plugin="0.7.0", data=b"x", size=1, asked=now + timedelta(seconds=n))
        taken = []

        def other():
            try:
                taken.append(analyses.claim())
                taken.append(analyses.claim())
            finally:
                connection.close()
        with transaction.atomic():
            mine = analyses.claim()
            thread = threading.Thread(target=other)
            thread.start()
            thread.join(10)
            self.assertFalse(thread.is_alive())
        self.assertEqual((mine.game.uid, taken[0].game.uid, taken[1]), (releve(1)["uid"], releve(2)["uid"], None))
