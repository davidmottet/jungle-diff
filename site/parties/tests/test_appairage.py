"""Relier un ordinateur : l'accord donné sur la page, le jeton remis une fois, et tout ce qui ne doit pas marcher."""
from __future__ import annotations

import logging
import re
import threading
from datetime import timedelta
from unittest import mock

from django.apps import apps
from django.db import connection
from django.db.models import F
from django.test import Client, TransactionTestCase, override_settings

from parties import appairage
from parties.models import Device, Pairing, SecurityEvent, User

from .tools import PASSWORD, SiteTest, analyse_all, releve

#: recopiés de l'appli (plugin/jungledebrief/appairage.py) : ce qu'elle accepte de ce site
APP_CODE = re.compile(r"^[2-9A-HJKMNP-Z]{2,5}(?:-[2-9A-HJKMNP-Z]{2,5}){1,2}\Z")
APP_SECRET = re.compile(r"^[A-Za-z0-9_.~-]{20,300}\Z")
APP_PAGE = re.compile(r"^/(?!/)[A-Za-z0-9/._~?=&%-]{0,200}\Z")
APP_TOKEN = re.compile(r"^http://testserver#(jd_[A-Za-z0-9_-]{43})$")


class Steps:
    """Les gestes des deux côtés. L'appli n'a ni session ni jeton ; la personne a son navigateur."""

    def ask(self, name="Mac du salon", address="198.51.100.7", **more):
        r = Client().post("/api/v1/appairage/", {"nom": name, "systeme": "macOS 15.1", "version": "0.7.0", **more},
                          content_type="application/json", REMOTE_ADDR=address)
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def poll(self, asked, address="198.51.100.7"):
        secret = asked["demande"] if isinstance(asked, dict) else asked
        return Client().post("/api/v1/appairage/attente/", {"demande": secret}, content_type="application/json",
                             REMOTE_ADDR=address)

    def state(self, asked) -> str:
        r = self.poll(asked)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()["etat"]

    def taken(self, asked) -> str:
        data = self.poll(asked).json()
        self.assertEqual(data["etat"], "accepte", data)
        return APP_TOKEN.match(data["code_connexion"]).group(1)

    def answer(self, asked, yes=True, client=None):
        return (client or self.client).post(asked["page"], {"reponse": "oui" if yes else "non"})

    def ping(self, token, path="/api/v1/ping", method="get"):
        return getattr(Client(), method)(path, headers={"Authorization": "Bearer " + token})

    @staticmethod
    def later(**delay):
        """Le temps passe : tout ce qui est daté vieillit d'autant."""
        gap = timedelta(**delay)
        Pairing.objects.update(created=F("created") - gap, expires=F("expires") - gap)
        Device.objects.update(created=F("created") - gap)


class Linking(Steps, SiteTest):
    def setUp(self):
        super().setUp()
        self.mine = self.token                                              # le Mac déjà là, relié avec un code à copier
        self.enter()

    def test_what_the_app_expects(self):
        asked = self.ask()
        self.assertEqual(set(asked), {"demande", "code", "page", "expire", "intervalle"})
        self.assertRegex(asked["code"], APP_CODE)
        self.assertRegex(asked["demande"], APP_SECRET)
        self.assertRegex(asked["page"], APP_PAGE)
        self.assertEqual((asked["page"], asked["expire"], asked["intervalle"]), ("/relier/?code=" + asked["code"], 600, 3))
        self.assertFalse(set("01OIL") & set(appairage.LETTERS))

    def test_from_the_code_to_the_first_game(self):
        asked = self.ask()
        self.assertEqual(self.state(asked), "attente")
        page = self.client.get(asked["page"])
        for words in (asked["code"], "Mac du salon", "macOS 15.1", "Autoriser", "Refuser", "Compte : moi",
                      "seulement si tu viens d'ouvrir l'appli toi-même"):
            self.assertContains(page, words)
        self.assertEqual(self.state(asked), "attente")                      # regarder la page n'accorde rien
        done = self.client.post(asked["page"], {"reponse": "oui"}, follow=True)
        self.assertContains(done, "C'est autorisé")
        self.assertEqual(self.me.devices.count(), 1)                        # l'appareil naît quand l'appli vient
        token = self.taken(asked)
        who = self.ping(token).json()
        self.assertEqual((who["user"], who["device"]), ("moi", "Mac du salon"))
        self.assertEqual(self.send(token=token).status_code, 201)
        self.assertEqual(self.state(asked), "expire")                       # arrivé : il n'est plus jamais redonné
        self.assertEqual([e.kind for e in self.me.events.all()], ["paired"])

    def test_no_secret_is_kept(self):
        with self.assertLogs("parties", "INFO") as logs:
            logging.getLogger("parties").info("début")
            asked = self.ask()
            self.client.get(asked["page"])
            self.answer(asked)
            token = self.taken(asked)
        rows = [str(list(model.objects.values())) for model in apps.get_models()] + logs.output
        for secret in (asked["demande"], asked["code"], token):
            self.assertFalse([r for r in rows if secret in r])

    def test_refused(self):
        asked = self.ask()
        self.assertContains(self.client.post(asked["page"], {"reponse": "non"}, follow=True), "C'est refusé")
        self.assertEqual((self.state(asked), self.state(asked)), ("refuse", "refuse"))
        self.answer(asked)                                                  # trop tard pour changer d'avis
        self.assertEqual(self.state(asked), "refuse")
        self.assertEqual((self.me.devices.count(), [e.kind for e in self.me.events.all()]), (1, ["pair_refused"]))

    def test_only_two_answers_exist(self):
        asked = self.ask()
        for data in ({}, {"reponse": "peut-être"}):
            self.assertEqual(self.client.post(asked["page"], data).status_code, 400)
        self.assertEqual(self.state(asked), "attente")

    def test_the_title_says_what_happened(self):
        """La première chose que dit un lecteur d'écran quand la page se recharge."""
        yes, no = self.ask(), self.ask()
        title = lambda path: re.search("<title>(.*?) ·", self.client.get(path).content.decode()).group(1)      # noqa: E731
        self.assertEqual(title(yes["page"]), "Relier un ordinateur ?")
        self.answer(yes)
        self.answer(no, yes=False)
        self.assertEqual([title(p) for p in (yes["page"], no["page"], "/relier/?code=2222-22")],
                         ["C'est autorisé", "C'est refusé", "L'ordinateur n'est pas relié"])

    # ------------------------------------------------------------ expiration, double usage, autre compte
    def test_expired(self):
        asked = self.ask()
        self.later(seconds=601)
        self.assertEqual(self.state(asked), "expire")
        self.assertContains(self.client.get(asked["page"]), "plus valable", status_code=404)
        self.assertEqual(self.answer(asked).status_code, 404)
        self.assertEqual((self.state(asked), self.me.devices.count()), ("expire", 1))

    def test_granted_at_the_last_second_still_arrives(self):
        asked = self.ask()
        self.later(seconds=598)
        self.answer(asked)
        self.later(seconds=30)
        self.assertTrue(self.taken(asked))

    def test_granted_but_the_app_never_came(self):
        asked = self.ask()
        self.answer(asked)
        self.later(seconds=700)
        self.assertEqual(self.state(asked), "expire")
        self.assertContains(self.client.get(asked["page"]), "n'est pas relié")
        self.assertEqual(self.me.devices.count(), 1)

    def test_a_code_serves_once(self):
        asked = self.ask()
        self.answer(asked)
        first = self.taken(asked)
        self.assertEqual(self.answer(asked).status_code, 302)
        self.assertContains(self.client.get(asked["page"]), "C'est autorisé")
        self.assertEqual((self.me.devices.count(), self.me.events.filter(kind="paired").count()), (2, 1))
        self.assertEqual(self.taken(asked), first)

    def test_a_yes_only_counts_for_who_said_it(self):
        asked, theirs = self.ask(), Client()
        theirs.force_login(self.other)
        self.answer(asked)
        self.assertEqual(theirs.get(asked["page"]).status_code, 404)
        self.assertEqual(self.answer(asked, client=theirs).status_code, 404)
        token = self.taken(asked)
        self.assertEqual(self.ping(token).json()["user"], "moi")
        self.assertEqual((self.me.devices.count(), self.other.devices.count()), (2, 1))
        self.assertNotContains(theirs.get("/appareils/"), "<strong>Mac du salon")

    def test_wrong_expired_and_used_codes_look_the_same(self):
        used, old, theirs = self.ask(), self.ask(), Client()
        theirs.force_login(self.other)
        self.answer(used, client=theirs)
        Pairing.objects.exclude(state="granted").update(expires=F("expires") - timedelta(hours=2))
        pages = {re.sub(r'value="[^"]*"', "", self.client.get("/relier/?code=" + code).content.decode())
                 for code in (used["code"], old["code"], "2222-22", "pas un code", "<b>")}
        self.assertEqual(len(pages), 1)
        self.assertContains(self.client.get("/relier/"), "Il manque le code", status_code=400)

    def test_the_code_is_read_as_people_type_it(self):
        asked = self.ask()
        self.assertContains(self.client.get("/relier/", {"code": " " + asked["code"].lower() + " "}), asked["code"])

    def test_a_blocked_or_unready_account_gets_nothing(self):
        asked = self.ask()
        self.answer(asked)
        User.objects.filter(pk=self.me.pk).update(is_active=False)
        self.assertEqual(self.state(asked), "expire")

    def test_a_deleted_account_takes_its_requests_away(self):
        asked = self.ask()
        self.answer(asked)
        self.client.post("/compte/supprimer/", {"fin-password": PASSWORD, "fin-sure": "on"})
        self.assertEqual((self.state(asked), Pairing.objects.count()), ("expire", 0))

    # ------------------------------------------------------------ la réponse perdue en route
    def test_a_lost_answer_can_be_asked_again_for_a_minute(self):
        asked = self.ask()
        self.answer(asked)
        first = self.taken(asked)
        self.later(seconds=40)
        self.assertEqual(self.taken(asked), first)
        self.later(seconds=21)                                              # reprendre le jeton ne prolonge rien
        self.assertEqual(self.state(asked), "expire")
        self.assertEqual(self.me.devices.count(), 2)
        self.assertEqual(self.ping(first).status_code, 200)

    def test_only_the_one_who_asked_can_take_it_back(self):
        asked, spy = self.ask(), self.ask("Espion")
        self.answer(asked)
        token = self.taken(asked)
        device = Device.objects.get(name="Mac du salon")
        for guess in (asked["code"], device.token_hash, Pairing.objects.get(device=device).pk, token, asked["demande"][:-1]):
            self.assertEqual(self.state(guess), "expire")
        self.assertEqual(self.state(spy), "attente")

    def test_revoked_before_the_answer_arrives(self):
        asked = self.ask()
        self.answer(asked)
        token = self.taken(asked)
        self.client.post(f"/appareils/{Device.objects.get(name='Mac du salon').pk}/revoquer/")
        self.assertEqual((self.state(asked), self.ping(token).status_code), ("expire", 401))
        self.assertContains(self.client.get(asked["page"]), "n'est pas relié")

    def test_the_key_of_the_site_counts(self):
        """Le jeton dépend de la clé du site : sans elle, la demande secrète ne suffit pas à le refaire."""
        asked = self.ask()
        self.answer(asked)
        self.taken(asked)
        with override_settings(SECRET_KEY="une autre clé du site, tout aussi longue que la première"):
            self.assertEqual(self.state(asked), "expire")

    # ------------------------------------------------------------ hameçonnage, CSRF, connexion d'abord
    def test_a_link_alone_never_grants(self):
        asked, strict = self.ask(), Client(enforce_csrf_checks=True)
        strict.force_login(self.me)
        for path in (asked["page"], asked["page"] + "&reponse=oui"):
            self.assertEqual(strict.get(path).status_code, 200)
        self.assertEqual(strict.post(asked["page"], {"reponse": "oui"}).status_code, 403)
        self.assertEqual(self.state(asked), "attente")
        form = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', strict.get(asked["page"]).content.decode()).group(1)
        self.assertEqual(strict.post(asked["page"], {"reponse": "oui", "csrfmiddlewaretoken": form}).status_code, 302)
        self.assertEqual(self.state(asked), "accepte")

    def test_another_network_is_told(self):
        for there, here, told in (("203.0.113.9", "198.51.100.7", True), ("198.51.100.200", "198.51.100.7", False),
                                  ("2001:db8::1", "198.51.100.7", False)):
            page = self.client.get(self.ask(address=there)["page"], REMOTE_ADDR=here).content.decode()
            self.assertEqual("autre réseau" in page, told, (there, here))

    def test_names_cannot_lie_about_the_page(self):
        asked = self.ask("<b>Site</b>\n\u202eofficiel\0" + "x" * 90, systeme={"a": 1})
        page = self.client.get(asked["page"]).content.decode()
        self.assertNotIn("<b>Site", page)
        self.assertNotIn("\u202e", page)
        pairing = Pairing.objects.get()
        self.assertEqual((len(pairing.name), pairing.system), (40, ""))
        self.assertEqual(self.ask(nom=None) and Pairing.objects.latest("created").name, "Ordinateur")

    def test_login_first_then_back_to_the_question(self):
        asked, browser = self.ask(), Client()
        r = browser.get(asked["page"])
        self.assertEqual((r.status_code, r["Location"]), (302, "/connexion/?next=/relier/%3Fcode%3D" + asked["code"]))
        self.assertEqual(browser.post(asked["page"], {"reponse": "oui"})["Location"].split("?")[0], "/connexion/")
        self.assertContains(browser.get(r["Location"]), 'value="/relier/?code=%s"' % asked["code"])
        r = browser.post("/connexion/", {"username": "moi", "password": PASSWORD, "next": asked["page"]})
        self.assertEqual(r["Location"], asked["page"])
        self.assertContains(browser.get(asked["page"]), asked["code"])

    def test_the_temporary_password_does_not_lose_the_way(self):
        User.objects.filter(pk=self.me.pk).update(must_change_password=True)
        asked, new = self.ask(), "encore une autre phrase"
        r = self.client.get(asked["page"])
        self.assertEqual(r["Location"], "/compte/mot-de-passe/?next=%2Frelier%2F%3Fcode%3D" + asked["code"])
        self.assertContains(self.client.get(r["Location"]), 'name="next" value="/relier/?code=%s"' % asked["code"])
        self.assertEqual(self.answer(asked).status_code, 302)
        self.assertEqual(self.state(asked), "attente")                      # rien n'est accordé avec un mot de passe provisoire
        fields = {"mdp-old_password": PASSWORD, "mdp-new_password": new, "mdp-again": new}
        bad = self.client.post("/compte/mot-de-passe/", {**fields, "mdp-again": "x", "next": asked["page"]})
        self.assertContains(bad, 'name="next" value="/relier/?code=%s"' % asked["code"], status_code=400)
        r = self.client.post("/compte/mot-de-passe/", {**fields, "next": asked["page"]})
        self.assertEqual(r["Location"], asked["page"])
        self.assertContains(self.client.get(asked["page"]), asked["code"])

    def test_the_way_back_stays_on_this_site(self):
        User.objects.filter(pk=self.me.pk).update(must_change_password=True)
        r = self.client.post("/compte/mot-de-passe/", {"mdp-old_password": PASSWORD, "mdp-new_password": "encore une phrase",
                                                       "mdp-again": "encore une phrase", "next": "https://ailleurs.example/"})
        self.assertEqual(r["Location"], "/")

    # ------------------------------------------------------------ limites
    def test_guessing_codes_is_limited_by_account(self):
        asked = self.ask()
        codes = [self.client.get(f"/relier/?code=2222-{a}{b}").status_code for a in "23456" for b in "2345"]
        self.assertEqual(codes, [404] * 20)
        last = self.client.get("/relier/?code=3333-33")
        self.assertEqual(last.status_code, 429)
        self.assertLessEqual(int(last["Retry-After"]), 900)
        self.assertEqual(self.client.get(asked["page"], REMOTE_ADDR="203.0.113.5").status_code, 429)      # même ailleurs
        self.assertEqual(self.answer(asked).status_code, 429)
        self.assertEqual(self.state(asked), "attente")

    def test_guessing_codes_is_limited_by_address(self):
        codes = []
        for n in range(3):
            browser = Client(REMOTE_ADDR="203.0.113.5")
            browser.force_login(User.objects.create_user(f"compte{n}", password=PASSWORD))
            codes += [browser.get("/relier/?code=2222-2%d" % (2 + k % 8)).status_code for k in range(15)]
        self.assertEqual(codes, [404] * 40 + [429] * 5)

    def test_a_good_code_costs_nothing(self):
        asked = self.ask()
        self.assertEqual({self.client.get(asked["page"]).status_code for _ in range(50)}, {200})

    def test_asking_is_limited_by_address(self):
        ask = lambda address: Client().post("/api/v1/appairage/", {}, content_type="application/json",       # noqa: E731
                                            REMOTE_ADDR=address)
        self.assertEqual([ask("203.0.113.5").status_code for _ in range(11)], [201] * 10 + [429])
        self.assertGreater(int(ask("203.0.113.5")["Retry-After"]), 1)
        self.assertEqual(ask("203.0.113.6").status_code, 201)
        with mock.patch.object(appairage, "WAITING_MAX", 11):
            self.assertEqual(ask("203.0.113.7").status_code, 429)

    def test_polling_too_fast_waits_without_losing_the_answer(self):
        asked = self.ask()
        self.assertEqual({self.poll(asked).status_code for _ in range(40)}, {200})
        r = self.poll(asked)
        self.assertEqual(r.status_code, 429)
        self.assertLessEqual(int(r["Retry-After"]), 60)

    def test_unknown_requests_are_limited_too(self):
        codes = [self.poll("x" * 42 + "%d" % (n % 10)).status_code for n in range(61)]
        self.assertEqual(codes, [200] * 60 + [429])
        self.assertEqual(self.state(self.ask()), "attente")                 # une vraie demande n'en souffre pas

    @override_settings(JD_MAX_DEVICES=2)
    def test_too_many_devices(self):
        first, second = self.ask("Un"), self.ask("Deux")
        self.answer(first)                                                  # pas encore pris par l'appli, mais déjà compté
        page = self.answer(second)
        self.assertContains(page, "Tu as déjà 2 appareils", status_code=409)
        self.assertEqual(self.client.post("/appareils/", {"name": "Trois"}).status_code, 400)
        self.assertEqual(self.state(second), "attente")
        self.client.post(f"/appareils/{self.device.pk}/revoquer/")
        self.answer(second)
        self.assertEqual((bool(self.taken(first)), bool(self.taken(second))), (True, True))

    def test_strange_requests(self):
        post = lambda path, body, kind="application/json": Client().post(path, body, content_type=kind).status_code     # noqa: E731
        for path in ("/api/v1/appairage/", "/api/v1/appairage/attente/"):
            self.assertEqual([post(path, body) for body in (b" ", b"[]", b"{", b"\xff", b'"x"', b"[" * 1900, b'{"a":"' + b"x" * 3000 + b'"}')],
                             [400] * 7)
            self.assertEqual(post(path, "nom=x", "application/x-www-form-urlencoded"), 415)
            r = Client().get(path)
            self.assertEqual((r.status_code, r["Allow"]), (405, "POST"))
        for secret in (None, 5, [], "", "x\0", "é" * 43):
            self.assertEqual(self.poll(secret).json(), {"etat": "expire"})

    def test_a_code_already_taken_is_drawn_again(self):
        taken = self.ask()["code"].replace("-", "")
        with mock.patch.object(appairage.secrets, "choice", side_effect=[*taken, *"222223"]):
            self.assertEqual(self.ask()["code"], "2222-23")

    # ------------------------------------------------------------ délier, et ménage
    def test_unlink_from_the_app(self):
        asked = self.ask()
        self.answer(asked)
        token = self.taken(asked)
        self.assertEqual(Client().get("/api/v1/delier").status_code, 405)
        self.assertEqual(self.ping("jd_" + "z" * 43, "/api/v1/delier", "post").status_code, 401)
        self.assertEqual(self.ping(token, "/api/v1/delier", "post").json(), {"ok": True})
        self.assertEqual([self.ping(token, "/api/v1/delier", "post").status_code, self.ping(token).status_code,
                          self.send(token=token).status_code], [401] * 3)
        self.assertEqual(self.ping(self.mine).status_code, 200)    # les autres ordinateurs restent
        self.assertEqual(sorted(e.kind for e in self.me.events.all()), ["paired", "unlinked"])
        self.assertContains(self.client.get("/compte/"), "Ordinateur délié depuis l&#x27;appli")

    def test_unlink_with_a_temporary_password(self):
        User.objects.filter(pk=self.me.pk).update(must_change_password=True)
        self.assertEqual(self.ping(self.mine).status_code, 403)
        self.assertEqual(self.ping(self.mine, "/api/v1/delier", "post").status_code, 200)

    def test_a_computer_that_never_came_is_removed(self):
        asked = self.ask()
        self.answer(asked)
        token = self.taken(asked)
        self.later(minutes=59)
        appairage.tidy()
        self.assertIsNone(Device.objects.get(name="Mac du salon").revoked)
        self.later(minutes=2)
        appairage.tidy()
        self.assertIsNotNone(Device.objects.get(name="Mac du salon").revoked)
        self.assertIsNone(Device.objects.get(pk=self.device.pk).revoked)    # un code à copier, lui, peut attendre
        self.assertEqual(self.ping(token).status_code, 401)
        self.assertEqual(self.me.events.get(kind="unused").detail, "Mac du salon")

    def test_too_late_even_before_the_cleaning(self):
        asked = self.ask()
        self.answer(asked)
        token = self.taken(asked)
        self.later(minutes=61)
        self.assertEqual(self.ping(token).status_code, 401)
        self.assertEqual(self.me.events.filter(kind="unused").count(), 1)

    def test_a_computer_in_use_stays(self):
        asked = self.ask()
        self.answer(asked)
        token = self.taken(asked)
        self.assertEqual(self.ping(token).status_code, 200)
        self.later(days=30)
        appairage.tidy()
        self.assertEqual((self.ping(token).status_code, Pairing.objects.count()), (200, 0))

    def test_old_requests_go_away(self):
        kept, refused, _waiting = self.ask(), self.ask(), self.ask()
        self.answer(refused, yes=False)
        self.later(seconds=601)
        self.ask()                                                          # une nouvelle demande suffit à faire le ménage
        self.assertEqual(sorted(Pairing.objects.values_list("state", flat=True)), ["refused", "waiting"])
        self.later(hours=2)
        appairage.tidy()
        self.assertEqual(Pairing.objects.count(), 0)
        self.assertEqual(self.state(kept), "expire")

    def test_the_base_itself_removes_the_requests(self):
        """La version d'avant ne connaît pas cette table : après un retour en arrière, elle doit pouvoir tout supprimer."""
        asked, other = self.ask(), self.ask()
        self.answer(asked)
        self.taken(asked)
        self.answer(other, yes=False)
        with connection.cursor() as cur:
            cur.execute("DELETE FROM parties_device WHERE user_id = %s", [self.me.pk])
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            self.assertEqual(Pairing.objects.count(), 1)
            cur.execute("DELETE FROM parties_securityevent")
            cur.execute("DELETE FROM parties_user WHERE id = %s", [self.me.pk])
        self.assertEqual(Pairing.objects.count(), 0)

    # ------------------------------------------------------------ les pages autour
    def test_the_install_page(self):
        page = self.client.get("/appli/").content.decode()
        self.assertIn('href="jungle-diff://relier?site=http%3A%2F%2Ftestserver"', page)
        self.assertRegex(page, r'class="button primary" href="https://github\.com/[\w./-]+/plugin/INSTALLER\.md"')
        with override_settings(JD_APP_URL="https://exemple.org/appli.dmg"):
            self.assertContains(self.client.get("/appli/"), 'href="https://exemple.org/appli.dmg"')
        self.assertContains(self.client.get("/appareils/"), 'href="/appli/"')

    def test_the_home_page_knows_a_linked_computer_from_a_code_never_used(self):
        self.assertEqual(self.client.get("/api/games").json()["devices"], 0)
        self.ping(self.mine)
        self.assertEqual(self.client.get("/api/games").json()["devices"], 1)


class WhoWereYou(SiteTest):
    def test_the_home_page_asks_and_the_analysis_follows(self):
        pk = self.sent(releve(champion=None), analysed=False)
        self.enter()
        game = self.client.get("/api/games").json()["games"][0]
        self.assertEqual((len(game["who"]), {p["team"] for p in game["who"]}, game["champion"]), (10, {"blue", "red"}, None))
        self.assertEqual(set(game["who"][0]), {"champion", "champion_name", "team", "role"})
        self.assertIsNone(self.client.get(f"/api/session/{pk}").json()["site"]["chosen"] or None)
        r = self.client.post(f"/api/session/{pk}/me", {"champion": "LeeSin"}, content_type="application/json")
        self.assertEqual(r.json()["chosen"], "LeeSin")
        self.assertIsNone(self.client.get("/api/games").json()["games"][0]["who"])       # déjà répondu, même sans analyse
        self.assertEqual(analyse_all(), 1)
        self.assertEqual(self.client.get("/api/games").json()["games"][0]["champion"], "LeeSin")
        self.assertEqual(self.client.get(f"/api/session/{pk}").json()["analysis"]["me"]["champion"], "LeeSin")

    def test_not_asked_when_nothing_can_be_redone(self):
        game = self.stored()
        game.players.update(is_me=False)
        self.enter()
        self.assertIsNone(self.client.get("/api/games").json()["games"][0]["who"])


class Together(Steps, TransactionTestCase):
    """De vraies connexions en parallèle : ce que les verrous doivent garantir."""

    def setUp(self):
        self.users = [User.objects.create_user(name, password=PASSWORD) for name in ("moi", "autrui")]

    def at_once(self, *jobs):
        out, gate = [None] * len(jobs), threading.Barrier(len(jobs))

        def run(n, job):
            try:
                gate.wait(5)
                out[n] = job()
            except Exception as e:                                          # montré par le test
                out[n] = e
            finally:
                connection.close()
        threads = [threading.Thread(target=run, args=pair) for pair in enumerate(jobs)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        return out

    def test_two_yes_at_the_same_time(self):
        for _ in range(4):
            asked, browsers = self.ask(), []
            for user in self.users:
                for _tab in range(2):
                    browsers.append(Client())
                    browsers[-1].force_login(user)
            said = self.at_once(*[lambda b=b: self.answer(asked, client=b).status_code for b in browsers])
            self.assertTrue(set(said) <= {302, 404}, said)
            pairing = Pairing.objects.latest("created")
            self.assertEqual(SecurityEvent.objects.filter(kind="paired").count(), 1)      # un seul accord, un seul compte
            self.assertEqual(SecurityEvent.objects.get(kind="paired").user, pairing.user)
            token = self.taken(asked)
            self.assertEqual(self.ping(token).json()["user"], pairing.user.username)
            self.assertEqual(Device.objects.count(), 1)
            Device.objects.all().delete()
            SecurityEvent.objects.all().delete()

    def test_two_questions_at_the_same_time_make_one_device(self):
        for _ in range(4):
            asked, browser = self.ask(), Client()
            browser.force_login(self.users[0])
            self.answer(asked, client=browser)
            got = self.at_once(*[lambda: self.poll(asked).json()] * 3, lambda: self.answer(asked, client=browser).status_code)
            self.assertEqual(len({g["code_connexion"] for g in got[:3]}), 1, got)
            self.assertEqual((got[3], Device.objects.count()), (302, 1))
            Device.objects.all().delete()

    @override_settings(JD_MAX_DEVICES=1)
    def test_the_limit_holds_against_two_answers(self):
        one, two, browser = self.ask("Un"), self.ask("Deux"), Client()
        browser.force_login(self.users[0])
        said = self.at_once(lambda: self.answer(one, client=browser).status_code, lambda: self.answer(two, client=browser).status_code)
        self.assertEqual(sorted(said), [302, 409])
