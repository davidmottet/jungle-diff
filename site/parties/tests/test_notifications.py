"""Les notifications : l'abonnement d'un téléphone, la file, ce qui est dit, et l'envoi chiffré. Rien ne sort sur Internet ici."""
from __future__ import annotations

import json
import struct
from datetime import timedelta
from io import StringIO
from unittest import mock

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.core.management import call_command
from django.db import connection
from django.test import Client, SimpleTestCase, override_settings
from django.utils import timezone
from django.utils.html import escape

from parties import analyses, notifications, webpush
from parties.models import EventKind, Game, PushNote, PushTarget, Releve

from .tools import PASSWORD, SiteTest, analyse_all, releve

APPLE = "https://web.push.apple.com/QGuQyavXutnMH8Vu"
# L'exemple complet de la norme : RFC 8291, section 5.
RFC = {"text": b"When I grow up, I want to be a watermelon", "auth": "BTBZMqHH6r4Tts7J_aSIgg",
       "p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
       "own": "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw", "salt": "DGv6ra1nlYgDCS1FRnbzlw",
       "out": "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
              "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"}


class Phone:
    """Un téléphone inventé, avec sa clé : lui seul sait lire ce qui lui est envoyé."""

    def __init__(self, endpoint=APPLE):
        self.endpoint, self.key, self.auth = endpoint, ec.generate_private_key(ec.SECP256R1()), b"0123456789abcdef"

    def body(self, **changes) -> str:
        return json.dumps({"endpoint": self.endpoint, "p256dh": webpush.b64(webpush._point(self.key.public_key())),
                           "auth": webpush.b64(self.auth), "name": "iPhone", **changes})

    def read(self, sent: bytes) -> dict:
        salt, (size, length) = sent[:16], struct.unpack(">IB", sent[16:21])
        theirs, sealed = sent[21:21 + length], sent[21 + length:]
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
        mine = webpush._point(self.key.public_key())
        secret = webpush._derive(shared, self.auth, b"WebPush: info\0" + mine + theirs, 32)
        key = webpush._derive(secret, salt, b"Content-Encoding: aes128gcm\0", 16)
        text = AESGCM(key).decrypt(webpush._derive(secret, salt, b"Content-Encoding: nonce\0", 12), sealed, None)
        assert text[-1:] == b"\x02" and len(sent) < size
        return json.loads(text[:-1])


class Network:
    """À la place d'Internet : note les demandes et répond ce qu'on veut."""

    def __init__(self, *codes, retry=None):
        self.codes, self.retry, self.calls = list(codes), retry, []

    def __call__(self, host, **options):
        self.host, self.timeout = host, options["timeout"]
        return self

    def request(self, method, path, body, headers):
        self.calls.append((method, self.host, path, body, headers))
        if self.codes and self.codes[0] is None:
            self.codes.pop(0)
            raise TimeoutError
        self.status = self.codes.pop(0) if self.codes else 201

    def getresponse(self):
        return self

    def getheader(self, name):
        return self.retry

    def close(self):
        pass


class Crypto(SimpleTestCase):
    def test_the_example_of_the_standard(self):
        own = ec.derive_private_key(int.from_bytes(webpush.unb64(RFC["own"]), "big"), ec.SECP256R1())
        out = webpush.encrypt(RFC["text"], webpush.unb64(RFC["p256dh"]), webpush.unb64(RFC["auth"]), webpush.unb64(RFC["salt"]), own)
        self.assertEqual(webpush.b64(out), RFC["out"])

    def test_the_site_signs_for_that_service_only(self):
        scheme, _, rest = webpush.signature(APPLE, now=1000).partition(" ")
        token, key = (part.split("=", 1)[1] for part in rest.split(", "))
        head, claims, seal = token.split(".")
        self.assertEqual((scheme, key), ("vapid", webpush.public_key()))
        self.assertEqual(json.loads(webpush.unb64(head)), {"typ": "JWT", "alg": "ES256"})
        self.assertEqual(json.loads(webpush.unb64(claims)),
                         {"aud": "https://web.push.apple.com", "exp": 1000 + 12 * 3600, "sub": "mailto:contact@example.com"})
        raw, public = webpush.unb64(seal), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.unb64(key))
        dss = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        public.verify(dss, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
        with self.assertRaises(InvalidSignature):
            public.verify(dss, f"{head}.{claims}x".encode(), ec.ECDSA(hashes.SHA256()))

    def test_the_key_follows_the_secret_of_the_site(self):
        first = webpush.public_key()
        self.assertEqual((len(webpush.unb64(first)), webpush.public_key()), (65, first))
        with override_settings(SECRET_KEY="une autre clé, bien plus longue que la première, pour voir"):
            self.assertNotEqual(webpush.public_key(), first)

    def test_only_the_four_known_services(self):
        for good in (APPLE, "https://fcm.googleapis.com/fcm/send/abc:def", "https://updates.push.services.mozilla.com/wpush/v2/x",
                     "https://db5p.notify.windows.com/w/?token=a%2b"):
            self.assertTrue(webpush.allowed(good), good)
        for bad in ("http://web.push.apple.com/x", "https://exemple.org/x", "https://web.push.apple.com.exemple.org/x",
                    "https://web.push.apple.com@exemple.org/x", "https://exemple.org/web.push.apple.com", "https://127.0.0.1/x",
                    "https://web.push.apple.com:8000/x", "https://notify.windows.com/x", "https://xnotify.windows.com/x", "",
                    "https://web.push.apple.com/a b", "https://web.push.apple.com/a\r\nHost: x", "https://web.push.apple.com",
                    "https://exemple.org#.push.apple.com/x", "https://web.push.apple.com/" + "x" * 1000):
            self.assertFalse(webpush.allowed(bad), bad)


class PushTest(SiteTest):
    def subscribe(self, phone=None, client=None, **changes):
        self.phone = phone or Phone()
        return (client or self.client).post("/api/notifications", self.phone.body(**changes), content_type="application/json")

    def on(self, *phones) -> PushTarget:
        """Le compte « moi » a un téléphone prévenu, et l'essai du départ est déjà parti."""
        self.enter()
        for phone in phones or (Phone(),):
            self.assertEqual(self.subscribe(phone).status_code, 200)
        PushNote.objects.all().delete()
        return PushTarget.objects.get(endpoint=self.phone.endpoint)

    def go(self, *codes, retry=None) -> Network:
        net = Network(*codes, retry=retry)
        with mock.patch("parties.webpush.http.client.HTTPSConnection", net):
            call_command("prevenir", "--une-fois", stdout=StringIO())
        return net

    def told(self, *codes) -> list[dict]:
        return [self.phone.read(call[3])["notification"] for call in self.go(*codes).calls]


class Subscribe(PushTest):
    def test_a_phone_says_yes_and_gets_a_first_message(self):
        self.enter()
        self.assertEqual(self.subscribe().json(), {"ok": True})
        target = self.me.push_targets.get()
        self.assertEqual((target.name, target.site), ("iPhone", "http://testserver"))
        self.assertEqual(self.me.events.latest("pk").kind, EventKind.PUSH_ON)
        net = self.go()
        method, host, path, body, headers = net.calls[0]
        self.assertEqual((method, host, path), ("POST", "web.push.apple.com", "/QGuQyavXutnMH8Vu"))
        self.assertEqual((headers["Content-Encoding"], headers["TTL"], len(headers["Topic"])), ("aes128gcm", "86400", 32))
        said = self.phone.read(body)
        self.assertEqual((said["web_push"], said["notification"]["title"]), (8030, "C'est bon"))
        self.assertEqual(PushNote.objects.count(), 0)
        self.assertContains(self.client.get("/compte/"), "dernier envoi le")

    def test_twice_the_same_phone_is_one(self):
        self.enter()
        phone = Phone()
        self.subscribe(phone)
        self.subscribe(phone, name="Mon iPhone")
        self.assertEqual([t.name for t in self.me.push_targets.all()], ["Mon iPhone"])
        self.assertEqual(self.me.events.filter(kind=EventKind.PUSH_ON).count(), 1)

    def test_another_account_on_the_same_phone_takes_it_over(self):
        phone = Phone()
        self.on(phone)
        self.enter(self.other)
        self.subscribe(phone)
        self.assertEqual((self.me.push_targets.count(), self.other.push_targets.count()), (0, 1))

    def test_nonsense_is_refused(self):
        self.enter()
        for changes in ({"endpoint": "https://exemple.org/x"}, {"endpoint": None}, {"p256dh": "abc"}, {"p256dh": 3}, {"auth": "AAAA"},
                        {"auth": "é"}, {"p256dh": webpush.b64(b"\4" + b"\1" * 64)}):
            self.assertEqual(self.subscribe(**changes).status_code, 400, changes)
        for raw in ("", "[]", "{", "null"):
            self.assertEqual(self.client.post("/api/notifications", raw, content_type="application/json").status_code, 400)
        self.assertEqual(PushTarget.objects.count(), 0)
        self.assertEqual(self.subscribe(name="<b>x</b>\n" + "y" * 90).status_code, 200)
        self.assertEqual(self.me.push_targets.get().name, "bxb" + "y" * 37)

    def test_not_too_many(self):
        self.on(*(Phone(f"{APPLE}{i}") for i in range(notifications.MAX_TARGETS)))
        self.assertEqual(self.subscribe(Phone(APPLE + "de-trop")).status_code, 409)
        for _ in range(30):
            r = self.subscribe(Phone(APPLE + "0"))
        self.assertEqual(r.status_code, 429)

    def test_you_must_be_signed_in_and_send_the_token(self):
        self.assertEqual(self.subscribe(client=Client()).status_code, 401)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.me)
        self.assertEqual(self.subscribe(client=strict).status_code, 403)

    def test_is_this_phone_known(self):
        self.on()
        ask = lambda client, url: client.post("/api/notifications/connu", json.dumps({"endpoint": url}),             # noqa: E731
                                              content_type="application/json").json()["known"]
        self.assertTrue(ask(self.client, APPLE))
        self.assertFalse(ask(self.client, APPLE + "x"))
        self.assertFalse(ask(self.client, None))
        other = Client()
        other.force_login(self.other)
        self.assertFalse(ask(other, APPLE))

    def test_test_and_remove_only_your_own(self):
        target = self.on()
        other = Client()
        other.force_login(self.other)
        for what in ("essai", "retirer"):
            self.assertEqual(other.post(f"/compte/notifications/{target.pk}/{what}/").status_code, 404)
            self.assertEqual(self.client.get(f"/compte/notifications/{target.pk}/{what}/").status_code, 405)
        self.assertRedirects(self.client.post(f"/compte/notifications/{target.pk}/essai/"), "/compte/#notifications",
                             fetch_redirect_response=False)
        self.assertEqual([t["title"] for t in self.told()], ["C'est bon"])
        self.client.post(f"/compte/notifications/{target.pk}/retirer/")
        self.assertEqual(PushTarget.objects.count(), 0)
        self.assertEqual(self.me.events.latest("pk").kind, EventKind.PUSH_OFF)

    def test_signing_out_stops_this_phone_only(self):
        self.on(Phone(APPLE + "tele"))
        phone = Client()
        phone.force_login(self.me)
        self.subscribe(client=phone)
        phone.post("/deconnexion/")
        self.assertEqual([t.endpoint for t in self.me.push_targets.all()], [APPLE + "tele"])

    def test_a_new_password_stops_the_others(self):
        self.on(Phone(APPLE + "vole"))
        here = Client()
        here.login(username="moi", password=PASSWORD)
        self.subscribe(client=here)
        new = "encore une phrase assez longue"
        self.assertRedirects(here.post("/compte/mot-de-passe/", {"mdp-old_password": PASSWORD, "mdp-new_password": new,
                                                                 "mdp-again": new}), "/compte/")
        self.assertEqual([t.endpoint for t in self.me.push_targets.all()], [APPLE])


class Announce(PushTest):
    def test_a_game_that_arrives_is_told_once(self):
        self.on()
        pk = self.sent()
        game = Game.objects.get(pk=pk)
        told, = self.told()
        hour = timezone.localtime(game.received)
        self.assertEqual(told["title"], "Victoire avec Evelynn (3/1/7)")
        self.assertIn(f"Ta partie envoyée à {hour.hour} h {hour.minute:02d} est analysée.", told["body"])
        self.assertEqual(told["navigate"], f"http://testserver/#/d/{pk}")
        self.assertEqual(self.told(), [])
        self.sent()                                        # la même, renvoyée telle quelle : rien de neuf
        self.assertEqual(self.told(), [])

    def test_the_work_of_the_summary_is_the_work_of_the_message(self):
        self.on()
        pk = self.sent()
        main = {"title": "Dépense avant de te battre", "state": "rate"}
        for state, wanted in (("rate", "À travailler : dépense avant de te battre."), ("egal", "Dépense avant de te battre.")):
            with mock.patch("parties.notifications.brief.payload", return_value={"brief": {"axes": {"main": {**main, "state": state}}}}):
                self.assertTrue(notifications.tell(pk)["body"].endswith(wanted))
        with mock.patch("parties.notifications.brief.payload", side_effect=KeyError), self.assertLogs("parties.notifications", "ERROR"):
            self.assertTrue(notifications.tell(pk)["body"].endswith("est analysée."))

    def test_nobody_is_told_of_an_analysis_done_again(self):
        self.on()
        pk = self.sent()
        self.told()
        self.client.post(f"/api/session/{pk}/analyse")
        analyse_all()
        analyses.ask(Releve.objects.all(), background=True)
        analyse_all()
        self.assertEqual(PushNote.objects.count(), 0)

    def test_nothing_is_kept_without_a_phone(self):
        self.sent()
        self.assertEqual((PushNote.objects.count(), Releve.objects.get().announce), (0, False))
        self.on()                                          # l'activer après coup ne raconte pas le passé
        self.assertEqual(self.told(), [])

    def test_a_failure_is_told_too(self):
        self.on()
        self.sent(analysed=False)
        with mock.patch.object(analyses, "compute", side_effect=analyses.Failed("time")), self.assertLogs("parties.analyses", "ERROR"):
            analyses.drain()
        told, = self.told()
        self.assertEqual(told["title"], "Analyse ratée")
        self.assertIn("Ouvre-la pour réessayer.", told["body"])

    def test_a_service_that_dies_each_time_is_told_too(self):
        self.on()
        self.sent(analysed=False)
        Releve.objects.update(tries=analyses.MAX_TRIES)
        analyses.drain()
        self.assertEqual([t["title"] for t in self.told()], ["Analyse ratée"])

    def test_a_game_without_anyone_asks_who_you_were(self):
        self.on()
        self.sent(releve(champion=None))
        self.assertEqual([t["title"] for t in self.told()], ["Qui étais-tu ?"])

    def test_several_games_make_one_message(self):
        self.on()
        self.sent(releve(1))
        self.sent(releve(2), analysed=False)
        self.assertEqual(self.told(), [])                  # la deuxième est en route : on l'attend
        analyse_all()
        told, = self.told()
        self.assertEqual((told["title"], told["navigate"]), ("2 parties analysées", "http://testserver/#/"))

    def test_but_it_does_not_wait_for_ever(self):
        self.on()
        self.sent(releve(1))
        self.sent(releve(2), analysed=False)
        PushNote.objects.update(created=timezone.now() - timedelta(seconds=notifications.TOGETHER_S + 1))
        self.assertEqual([t["title"] for t in self.told()], ["Victoire avec Evelynn (3/1/7)"])

    def test_each_account_hears_of_its_own_games(self):
        self.on()
        self.sent(token=self.other_token)
        self.assertEqual(self.told(), [])

    def test_the_hour_says_the_day_when_it_is_not_today(self):
        now = timezone.now()
        self.assertTrue(notifications._hour(now).startswith("à "))
        self.assertTrue(notifications._hour(now - timedelta(days=1)).startswith("hier à "))
        self.assertRegex(notifications._hour(now - timedelta(days=3)), r"^le \d\d/\d\d à \d+ h \d\d$")

    def test_the_game_number_is_not_readable_on_the_way(self):
        self.on()
        pk = self.sent()
        _method, _host, _path, body, headers = self.go().calls[0]
        self.assertNotIn(pk.replace("-", ""), headers["Topic"])
        self.assertNotIn(pk.encode(), body)


class Deliver(PushTest):
    def test_a_phone_that_left_is_removed(self):
        for code in (404, 410):
            self.on()
            self.sent(releve(code))
            self.assertEqual(len(self.go(code).calls), 1)
            self.assertEqual((PushTarget.objects.count(), PushNote.objects.count()), (0, 0))

    def test_a_refusal_is_said_on_the_page_and_not_repeated(self):
        self.on()
        self.sent()
        with self.assertLogs("parties.notifications", "ERROR"):
            self.go(403)
        self.assertEqual(PushNote.objects.count(), 0)
        self.assertContains(self.client.get("/compte/"), "Le dernier envoi a été refusé")

    def test_a_service_that_is_away_is_tried_again(self):
        for code in (None, 500, 429):
            self.on()
            self.sent(releve(code or 1))
            with self.assertLogs("parties.notifications", "WARNING"):
                self.assertEqual(len(self.go(code).calls), 1)
            note = PushNote.objects.get()
            self.assertGreater(note.after, timezone.now() + timedelta(seconds=20))
            self.assertEqual(self.go().calls, [])          # pas avant l'heure
            PushNote.objects.update(after=timezone.now())
            self.assertEqual(len(self.go(201).calls), 1)
            self.assertEqual((PushNote.objects.count(), PushTarget.objects.get().error), (0, ""))

    def test_it_waits_as_long_as_asked(self):
        self.on()
        self.sent()
        with self.assertLogs("parties.notifications", "WARNING"):
            self.go(503, retry="7200")
        self.assertGreater(PushNote.objects.get().after, timezone.now() + timedelta(seconds=7000))

    def test_old_news_is_dropped(self):
        self.on()
        self.sent()
        PushNote.objects.update(created=timezone.now() - timedelta(seconds=notifications.OLD_S + 1))
        self.assertEqual((self.go().calls, PushNote.objects.count()), ([], 0))

    def test_one_phone_down_does_not_stop_the_other(self):
        self.on(Phone(APPLE + "1"), Phone(APPLE + "2"))
        self.sent()
        self.assertEqual(len(self.go(410, 201).calls), 2)
        self.assertEqual(PushTarget.objects.count(), 1)

    def test_a_deleted_game_is_not_told(self):
        self.on()
        pk = self.sent()
        self.client.post(f"/api/games/{pk}/delete")
        self.assertEqual((self.go().calls, PushNote.objects.count()), ([], 0))

    def test_a_closed_account_is_left_alone(self):
        self.on()
        self.sent()
        for closed in ({"is_active": False}, {"is_active": True, "must_change_password": True}):
            type(self.me).objects.update(**closed)
            self.assertEqual(self.go().calls, [])

    def test_the_base_cleans_up_by_itself(self):
        """L'ancienne version du site ne connaît pas ces tables : effacer une partie ou un compte doit quand même marcher."""
        self.on()
        self.sent()
        with connection.cursor() as cur:
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            Releve.objects.all()._raw_delete("default")
            for table in ("playerstat", "moment", "portrait", "game"):
                cur.execute(f"DELETE FROM parties_{table}")
            self.assertEqual((PushNote.objects.count(), PushTarget.objects.count()), (0, 1))
            for table in ("picture", "securityevent", "device", "user"):
                cur.execute(f"DELETE FROM parties_{table}")
        self.assertEqual(PushTarget.objects.count(), 0)

    def test_the_message_stays_short_enough(self):
        self.assertLessEqual(webpush.MAX_TEXT + 16 + 21 + 65 + 1, 4096)
        with self.assertRaises(ValueError):
            webpush.send(APPLE, b"", b"", {"x": "y" * webpush.MAX_TEXT}, "x")


class Pages(PushTest):
    def test_what_a_phone_needs_to_install_the_site(self):
        for client in (self.client, Client()):
            r = client.get("/app.webmanifest")
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/manifest+json"))
            told = r.json()
            self.assertEqual((told["display"], told["start_url"], told["scope"]), ("standalone", "/", "/"))
            r = client.get("/sw.js")
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "text/javascript; charset=utf-8"))
            self.assertIn("no-store", r["Cache-Control"])
        page = Client().get("/connexion/").content.decode()
        self.assertIn('rel="manifest" href="/app.webmanifest"', page)
        self.assertIn('rel="apple-touch-icon"', page)

    def test_the_policy_allows_the_worker_and_nothing_more(self):
        csp = self.client.get("/connexion/")["Content-Security-Policy"]
        for wanted in ("worker-src 'self'", "manifest-src 'self'", "script-src 'self'", "trusted-types notifications"):
            self.assertIn(wanted, csp)

    def test_the_account_page_gives_the_key_and_the_export_the_list(self):
        self.on()
        page = self.client.get("/compte/").content.decode()
        self.assertIn(f'data-key="{webpush.public_key()}"', page)
        self.assertIn("Appareils prévenus", page)
        self.assertNotIn(APPLE, page)

    def test_states_are_all_said(self):
        self.on()
        for error, text in notifications.ERRORS.items():
            PushTarget.objects.update(error=error)
            self.assertContains(self.client.get("/compte/"), escape(text))
