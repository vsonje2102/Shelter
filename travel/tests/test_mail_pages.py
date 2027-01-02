"""Mail ids and mails on the pages: who has none is told so, accounts sees how many they are, what did not go, and tries it again."""

from unittest import mock

from django.contrib.auth.models import User
from django.core import mail as django_mail
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from appraisal.constants import ENGLISH, MARATHI
from travel import constants as c
from travel.models import Access, Mail
from travel.services import mail
from travel.tests.support import ONE
from travel.tests.test_mail import WORK, MailCase, private
from travel.tests.test_office_pages import OfficeCase

NOTICE = {ENGLISH: ("Your mail id is not added. Please ask the data team to add it.", "You can go on. You will see every step here."),
          MARATHI: ("तुमचा मेल आयडी जोडलेला नाही. कृपया डेटा टीमला तो जोडायला सांगा.", "तुम्ही पुढे काम करू शकता.")}


class MailPagesCase(MailCase, OfficeCase):
    def failed(self, after=0, **more):
        """A trip whose first mail did not go, or not to everybody."""
        real, calls = mail.send_email, []

        def send(*args, **options):
            calls.append(1)
            if len(calls) > after:
                raise OSError("no answer")
            return real(*args, **options)
        trip = self.request(**more)
        with mock.patch.object(mail, "send_email", send):
            mail.send_waiting()
        django_mail.outbox.clear()
        return trip


class NoticeTests(MailPagesCase):
    def test_who_has_no_mail_id_reads_it_on_every_page_until_there_is_one(self):
        trip = self.request()
        pages = {"kavya": ("home", "ask", "mine", "guide"), "deepak": ("home", "manager"), "gauri": ("accounts", "settings", "office_people", "rates", "reports"),
                 "asha": ("manager", "reports")}
        for name, addresses in pages.items():
            self.sign_in(name)
            shown = [reverse("travel:" + one) for one in addresses] + [reverse("travel:trip", args=[trip.key])]
            for email, personal, there in (("", "", True), ("not one", "", True), ("", private(name), False), (name + WORK, "", False)):
                self.without(name, email=email, personal=personal)
                for language in (ENGLISH, MARATHI):
                    self.speak(name, language)
                    for address in shown:
                        answer = self.client.get(address)
                        self.assertEqual(answer.status_code, 200, address)
                        for text in NOTICE[language]:
                            self.assertEqual(answer.content.decode().count(text), int(there), (name, address, email, personal))

    def test_nothing_is_blocked(self):
        self.without("kavya", "deepak", "gauri")
        trip = self.request()
        self.assertEqual(self.act("deepak", trip, "approve").state, c.APPROVED)
        self.assertEqual(self.act("gauri", trip, "pay", amount="16000", way="bank", day=str(self.today)).state, c.OPEN)

    def test_it_costs_no_look_into_the_database(self):
        self.sign_in("kavya")
        self.client.get(reverse("travel:home"))
        with CaptureQueriesContext(connection) as with_it:
            self.client.get(reverse("travel:home"))
        with mock.patch("travel.pages.address_of", return_value="x"), CaptureQueriesContext(connection) as without_it:
            self.client.get(reverse("travel:home"))
        self.assertEqual(len(with_it), len(without_it))

    def test_a_login_without_an_entry_on_the_staff_list_is_judged_by_itself(self):
        for level, address in ((c.ACCOUNTS, "accounts"), (c.MANAGEMENT, "reports")):
            user = User.objects.create_user("office-" + level, password="x")
            Access.objects.create(user=user, level=level, given_by="test")
            self.client.force_login(user)
            self.assertIn(NOTICE[ENGLISH][0], self.open(address))
            User.objects.filter(pk=user.pk).update(email="office" + WORK)
            self.assertNotIn(NOTICE[ENGLISH][0], self.open(address))


class AccountsTests(MailPagesCase):
    def test_how_many_have_none_and_where_an_address_stands(self):
        self.sign_in("gauri")
        self.assertNotIn("no mail id", self.open("accounts"))
        self.without("rohit")
        self.assertIn("1 person has no mail id.", self.open("accounts"))
        self.without("meena", email="meena@")
        self.without("kavya", personal="kavya.private@example.org")
        page = self.open("accounts")
        self.assertIn("2 people have no mail id.", page)
        self.assertIn(reverse("travel:office_people") + "?mail=none", page)
        answer = self.client.get(reverse("travel:office_people"))
        found = {row["person"].name.split()[0]: row["mail"] for row in answer.context["rows"]}
        self.assertEqual(found, dict({name: "login" for name in ("Asha", "Bharat", "Chitra", "Deepak", "Gauri")}, Kavya="staff", Rohit="missing", Meena="bad"))
        page = self.open("office_people")
        for text in ("from the login", "from the staff list", "missing", "not valid", "Mail id"):
            self.assertIn(text, page)
        for address in ("kavya.private", "@example.org", "meena@", WORK):
            self.assertNotIn(address, page)
        answer = self.client.get(reverse("travel:office_people"), {"mail": "none"})
        self.assertEqual([row["person"].name for row in answer.context["rows"]], ["Meena Example", "Rohit Example"])
        self.assertIn("2", self.open("office_people", mail="none", place=self.nagpur.pk))
        self.speak("gauri", MARATHI)
        self.assertIn("2 जणांचा मेल आयडी नाही.", self.open("accounts"))

    def test_a_manager_without_a_mail_id_is_named_where_a_request_waits(self):
        self.without("deepak")
        trip = self.request()
        sent, = self.out()
        self.assertNotIn("deepak" + WORK, sent.recipients())
        self.assertFalse(Mail.objects.filter(waits=True).exists())
        self.sign_in("gauri")
        self.assertEqual(self.open("accounts").count("The manager has no mail id"), 1)
        self.sign_in("deepak")
        self.assertIn(trip.number, self.open("manager"))
        self.without("deepak", email="deepak" + WORK)
        self.sign_in("gauri")
        self.assertNotIn("The manager has no mail id", self.open("accounts"))

    def test_what_did_not_go_stands_there_and_goes_with_try_again(self):
        self.only_private("rohit")
        with self.assertLogs("travel.services.mail", "ERROR"):
            whole = self.failed(by="meena", others=(), start=self.today + ONE * 3)
        part = self.failed(after=1, start=self.today - ONE * 30)
        rows = {row.trip_id: row for row in Mail.objects.all()}
        self.sign_in("gauri")
        page = self.open("accounts")
        for text in ("Mails that did not go", "Nobody has got it yet.", "It did not reach Rohit Example.", "Team asks for", "The system tries again by itself.", whole.number, part.number):
            self.assertIn(text, page)
        self.assertNotIn("@", page.split('id="mails"')[1])
        self.speak("gauri", MARATHI)
        self.assertIn("हा मेल यांना मिळाला नाही: Rohit Example.", self.open("accounts"))
        self.speak("gauri", ENGLISH)
        for trip, to in ((part, [private("rohit")]), (whole, ["bharat" + WORK])):
            answer = self.client.post(reverse("travel:mail_again", args=[rows[trip.pk].pk]))
            self.assertEqual(answer["Location"], reverse("travel:accounts") + "#mails")
            self.assertIn("It is being sent again.", self.said())
            message, = self.out()
            self.assertEqual(message.to, to)
        self.assertNotIn("Mails that did not go", self.open("accounts"))
        self.client.post(reverse("travel:mail_again", args=[rows[part.pk].pk]))
        self.assertIn("This mail has gone", self.said())
        self.assertEqual(self.out(), [])

    def test_what_the_site_gave_up_gets_all_its_tries_again(self):
        with self.assertLogs("travel.services.mail", "ERROR"):
            self.failed()
        Mail.objects.update(tries=mail.MOST_TRIES)
        self.sign_in("gauri")
        self.assertIn("The system does not try any more.", self.open("accounts"))
        self.assertEqual(self.out(), [])
        self.client.post(reverse("travel:mail_again", args=[Mail.objects.get().pk]))
        row = Mail.objects.get()
        self.assertEqual((row.again_from, row.tries), (mail.MOST_TRIES, mail.MOST_TRIES))
        self.assertEqual(len(self.out()), 1)

    def test_only_accounts_tries_again(self):
        with self.assertLogs("travel.services.mail", "ERROR"):
            self.failed()
        address = reverse("travel:mail_again", args=[Mail.objects.get().pk])
        for name in ("kavya", "deepak", "asha"):
            self.sign_in(name)
            self.assertEqual(self.client.post(address).status_code, 403)
        self.client.logout()
        self.assertIn("/accounts/login/", self.client.post(address)["Location"])
        office = User.objects.create_user("office", email="office" + WORK)
        Access.objects.create(user=office, level=c.ACCOUNTS, given_by="test")
        self.client.force_login(office)
        self.assertNotIn("Try again", self.open("accounts"))
        self.client.post(address)
        self.assertIn("You can only read here.", self.said())
        self.assertEqual(Mail.objects.get().again_from, 0)
        self.sign_in("gauri")
        self.assertEqual(self.client.get(address).status_code, 405)
        self.assertEqual(self.client.post(reverse("travel:mail_again", args=[999999])).status_code, 302)
