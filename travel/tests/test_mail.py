"""The mails of a trip: one thread, the right people in To and CC, private addresses for nobody else, and nothing lost or sent twice."""

import threading
import time
from unittest import mock

from django.core import mail as django_mail
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from notification.models import EmailPurpose
from notification.services.routine import PURPOSE
from travel import constants as c
from travel.models import Event, Mail, Place, Setup, Trip
from travel.services import expenses, mail, settling, trips
from travel.tests.support import ONE, Case

WORK = "@shelter-associates.org"


def work(*names):
    return [name + WORK for name in names]


def private(name):
    return name + "@example.org"


@override_settings(BASE_APP_URL="https://app.test")
class MailCase(Case):
    def out(self):
        """What goes out now."""
        mail.send_waiting()
        sent, django_mail.outbox[:] = list(django_mail.outbox), []
        return sent

    def only_private(self, *names):
        for name in names:
            user = self.people[name].user
            user.email = ""
            user.save()

    def later(self, **more):
        """As if this time had passed since the last try."""
        Mail.objects.filter(sent_at__isnull=True).update(updated_on=timezone.now() - timezone.timedelta(**more))


class ThreadTests(MailCase):
    def test_a_whole_trip_is_one_thread_with_the_right_people(self):
        start = self.today - ONE * 5
        trip = self.request(start=start, days=4)
        first, = self.out()
        subject = first.subject
        self.assertRegex(subject, r"^Advance request TR-\d{4}-0001, Nagpur, \d")
        thread = first.extra_headers["Message-ID"]
        self.assertEqual(self.fresh(trip).thread_id, thread)
        self.assertNotIn("In-Reply-To", first.extra_headers)
        self.assertEqual((first.to, sorted(first.cc)), (work("deepak"), work("chitra", "gauri", "kavya", "rohit")))

        def expect(to, cc, *words):
            message, = self.out()
            self.assertEqual((message.subject, message.extra_headers["In-Reply-To"], message.extra_headers["References"]), (subject, thread, thread))
            self.assertEqual((message.to, sorted(message.cc)), (work(*to), work(*cc)), words)
            for text in words + ("https://app.test/travel/trip/{}/".format(trip.key), "Open the trip / प्रवास उघडा", "A reply to this mail changes nothing."):
                self.assertIn(text, message.body)
                self.assertIn(text, message.alternatives[0][0])
            for name in ("Deepak", "Bharat", "Chitra", "Gauri", "N-SECRET"):
                self.assertNotIn(name, message.body + message.alternatives[0][0])
            self.assertEqual(message.alternatives[0][0].count("<a href"), 1)

        team, office = ("kavya", "rohit"), ("chitra", "deepak", "gauri")
        trip = trips.ask_change(self.as_("deepak"), trip, trip.version, "dates")
        expect(team, office, "Manager asks for a change: Dates are wrong.", "मॅनेजरने बदल सांगितला: तारखा चुकीच्या आहेत.")
        Place.objects.filter(pk=self.nagpur.pk).update(name="Nagpur City")       # a corrected name and other days: the same thread
        data = trips.Ask(self.nagpur, start, start + ONE * 4, [self.people["rohit"]], 17000, origin=self.pune, work=self.work, reason="buy")
        trip = trips.ask_again(self.as_("kavya"), trip, trip.version, data)
        expect(("deepak",), ("chitra", "gauri", "kavya", "rohit"), "Team changed the request and sent it again: ₹17,000", "The manager answers now.")
        trip = trips.approve(self.as_("deepak"), trip, trip.version)
        expect(team, office, "Manager approved ₹17,000. Accounts will pay next.", "पुढे अकाउंट्स पैसे देईल.", "Accounts pays now.")
        trip = trips.pay(self.as_("gauri"), trip, trip.version, 17000, self.today, c.BANK, "N-SECRET")
        expect(team, office, "Accounts paid ₹17,000 on", "The team adds the expenses and sends them by")
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, start, start + ONE * 5, "no_ticket")
        expect(("deepak",), ("chitra", "gauri", "kavya", "rohit"), "Team needs 1 day more", "The manager answers about more days now.")
        trip = trips.answer_extra(self.as_("deepak"), trip, trip.version, extra.pk, True)
        expect(team, office, "Manager approved 1 day more")
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["meena"])
        expect(("deepak",), ("bharat", "chitra", "gauri", "kavya", "meena", "rohit"), "Team asks for one more person, Meena Example.")
        trip = trips.answer_extra(self.as_("deepak"), trip, trip.version, trip.extras.last().pk, False, "too_high")
        expect(team, office, "Manager did not approve one more person, Meena Example: Amount is too high.")
        self.spend(trip, amount=2000)
        bad = self.spend(trip, amount=150, by="rohit")
        self.assertEqual(self.out(), [], "small things are not mailed")
        trip = self.sent(trip)
        expect(("chitra", "gauri"), ("deepak", "kavya", "rohit"), "Team sent the expenses:", "Accounts checks the expenses now.")
        trip = expenses.ask_fix(self.as_("gauri"), trip, trip.version, "not_clear", "", [bad.number])
        expect(team, office, "Accounts asks for a change in the expenses: Bill is not clear. Look at B2.")
        trip = self.sent(trip)
        expect(("chitra", "gauri"), ("deepak", "kavya", "rohit"), "Team sent the expenses again:")
        trip = self.checked(trip, refuse=(bad.number,))
        expect(team, office, "Accounts checked the expenses.", "Rejected: B2.", "To give back / परत द्यायचे")
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, 8700, self.today, c.UPI, "N-SECRET")
        self.assertEqual(trip.state, c.CLOSED)
        sent = self.out()
        self.assertEqual(["Team gave back ₹8,700" in sent[0].body, "The trip is finished. The report is ready." in sent[1].body], [True, True])
        self.assertEqual({message.subject for message in sent}, {subject})
        self.assertFalse(Mail.objects.filter(sent_at__isnull=True).exists())
        self.assertEqual(self.fresh(trip).thread_id, thread)

    def test_the_last_five_steps_stand_below_and_nothing_twice(self):
        trip = self.sent()
        self.out()
        trip = expenses.ask_fix(self.as_("gauri"), trip, trip.version, "other", "<b>Look</b> & write")
        message, = self.out()
        page = message.alternatives[0][0]
        self.assertIn("Before this / याआधी", page)
        self.assertEqual([text in page for text in ("Team asks for ₹16,000", "Accounts paid ₹16,000", "Team added")], [True, True, False])
        self.assertIn("&lt;b&gt;Look&lt;/b&gt; &amp; write", page)
        self.assertIn("<b>Look</b> & write", message.body)

    def test_taken_back_and_rejected(self):
        trip = self.paid()
        self.out()
        trips.take_back(self.as_("gauri"), trip, trip.version, "cancelled")
        message, = self.out()
        self.assertIn("Accounts took back the approval: Trip is cancelled. The advance of ₹16,000 has to come back", message.body)
        self.assertEqual(message.to, work("kavya", "rohit"))


class PeopleTests(MailCase):
    def test_a_private_address_gets_its_own_copy_in_the_same_thread(self):
        self.only_private("rohit")
        self.request()
        shared, own = self.out()
        self.assertEqual((own.to, own.cc, own.bcc), ([private("rohit")], [], []))
        self.assertNotIn(private("rohit"), str(shared.message()) + shared.body + str(shared.recipients()))
        self.assertEqual(own.extra_headers["In-Reply-To"], shared.extra_headers["Message-ID"])
        self.assertEqual((own.subject, own.body), (shared.subject, shared.body))
        for message in (shared, own):
            self.assertNotIn("@example.org", message.body + message.alternatives[0][0])

    def test_the_button_leads_through_the_login_page_to_the_trip(self):
        trip = self.request()
        page = "/travel/trip/{}/".format(trip.key)
        self.assertRedirects(self.client.get(page), "/accounts/login/?next=" + page, fetch_redirect_response=False)
        answer = self.client.post("/accounts/login/?next=" + page, {"username": "rohit", "password": "pw-of-the-site"})
        self.assertRedirects(answer, page, fetch_redirect_response=False)
        # The login page is still open somewhere else, and the person is signed in by now.
        self.assertRedirects(self.client.get("/accounts/login/?next=" + page), page, fetch_redirect_response=False)

    def test_a_manager_with_a_private_address_only(self):
        self.only_private("deepak")
        self.request()
        shared, own = self.out()
        self.assertEqual(sorted(shared.to), work("chitra", "gauri", "kavya", "rohit"))
        self.assertEqual(own.to, [private("deepak")])

    def test_a_work_address_in_the_staff_entry_counts(self):
        person = self.people["rohit"]
        person.user.email = "rohit@example.com"
        person.user.save()
        person.personal_email = "Field.Rohit@Shelter-Associates.org"
        person.save()
        self.request()
        message, = self.out()
        self.assertIn("Field.Rohit@Shelter-Associates.org", message.cc)

    def test_nobody_gets_it_twice_and_who_has_left_gets_nothing(self):
        """The accounts lead travels with Kavya, and Gauri has left."""
        gauri = self.people["gauri"]
        gauri.is_active = False
        gauri.save()
        self.request(others=("chitra",))
        message, = self.out()
        self.assertEqual(sorted(message.recipients()), work("asha", "chitra", "deepak", "kavya"))

    def test_one_address_for_accounts(self):
        Setup.objects.create(accounts_email="accounts" + WORK)
        trip = self.sent()
        sent = self.out()
        self.assertEqual(sent[-1].to, work("accounts"))
        self.assertNotIn("gauri" + WORK, sent[-1].cc)
        trips.take_back(self.as_("gauri"), trip, trip.version, "cancelled")
        self.assertNotIn("gauri" + WORK, self.out()[0].recipients())

    def test_management_is_asked_where_nobody_is_above(self):
        """Asha is the top and has the management right herself; then it is somebody else with it."""
        from travel.models import Access

        Access.objects.filter(user=self.people["gauri"].user).update(level=c.MANAGEMENT)
        self.request(by="asha", others=())
        message, = self.out()
        self.assertIn("gauri" + WORK, message.to)

    def test_the_next_level_is_in_to_when_it_may_answer(self):
        trip = self.request()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 2)
        message, = self.out()
        self.assertEqual(message.to, work("deepak", "bharat"))

    def test_whoever_stood_in_stays_on_the_mail(self):
        trip = self.request()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 2)
        trip = trips.approve(self.as_("bharat"), self.fresh(trip), trip.version)
        trips.pay(self.as_("gauri"), trip, trip.version, 16000, self.today, c.BANK)
        self.assertLessEqual({"deepak" + WORK, "bharat" + WORK}, set(self.out()[-1].cc))

    def test_nobody_has_an_address(self):
        for name in self.people:
            self.only_private(name)
            self.people[name].personal_email = ""
            self.people[name].save()
        self.request()
        self.assertEqual(self.out(), [])
        row = Mail.objects.get()
        self.assertTrue(row.sent_at)
        self.assertIn("nobody has a mail address", row.error)

    def test_no_domain_makes_every_address_private(self):
        Setup.objects.create(work_domain="")
        self.request()
        sent = self.out()
        self.assertEqual({len(message.recipients()) for message in sent}, {1})
        self.assertEqual(len({message.to[0] for message in sent}), len(sent))


class FailureTests(MailCase):
    def failing(self, after=0):
        """A mail server that takes so many mails and refuses the others."""
        real, self.calls = mail.send_email, 0

        def send(*args, **more):
            self.calls += 1
            if self.calls > after:
                raise OSError("secret.server rohit@example.org")
            return real(*args, **more)
        return mock.patch.object(mail, "send_email", send)

    def test_a_failure_is_counted_and_tried_again_later(self):
        trip = self.request()
        with self.failing(), self.assertLogs("travel.services.mail", "ERROR") as logs:
            self.assertEqual(mail.send_waiting(), (0, 1))
        row = Mail.objects.get()
        self.assertEqual((row.sent_at, row.tries, row.error), (None, 1, "Not sent (OSError)"))
        self.assertNotIn("example.org", " ".join(logs.output))
        trips.approve(self.as_("deepak"), trip, trip.version)
        self.assertEqual(self.out(), [], "not at once, and the next mail does not overtake the first")
        self.later(minutes=16)
        first, second = self.out()
        self.assertIn("Team asks for", first.body)
        self.assertEqual(second.extra_headers["In-Reply-To"], first.extra_headers["Message-ID"])
        self.assertEqual(Mail.objects.filter(error="", sent_at__isnull=False).count(), 2)

    def test_after_eight_tries_the_next_mail_starts_the_thread(self):
        trip = self.request()
        for _ in range(mail.MOST_TRIES):
            with self.failing(), self.assertLogs("travel.services.mail", "ERROR"):
                mail.send_waiting()
            self.later(hours=3)
        self.assertEqual(self.out(), [])
        self.assertEqual(Mail.objects.get().tries, mail.MOST_TRIES)
        trips.approve(self.as_("deepak"), trip, trip.version)
        message, = self.out()
        self.assertNotIn("In-Reply-To", message.extra_headers)
        self.assertEqual(self.fresh(trip).thread_id, message.extra_headers["Message-ID"])

    def test_what_has_left_is_not_sent_again_because_of_one_private_copy(self):
        self.only_private("rohit")
        self.request()
        with self.failing(after=1):
            self.assertEqual(mail.send_waiting(), (1, 0))
        row = Mail.objects.get()
        self.assertTrue(row.sent_at)
        self.assertEqual(row.error, "1 of 2 copies not sent (OSError)")
        django_mail.outbox.clear()
        self.assertEqual(self.out(), [])

    def test_one_trip_does_not_hold_up_another(self):
        one = self.request()
        with self.failing(), self.assertLogs("travel.services.mail", "ERROR"):
            mail.send_waiting()
        other = self.request(by="meena", others=(), start=self.today + ONE * 3)
        message, = self.out()
        self.assertIn(other.number, message.subject)
        self.assertNotIn(one.number, message.subject)

    def test_addresses_are_not_in_the_log(self):
        self.only_private("rohit")
        self.request()
        with self.assertLogs("helpers.services.send_email", "INFO") as logs:
            self.out()
        self.assertNotIn("@", "".join(line for line in logs.output if "message_id" not in line))
        self.assertNotIn(private("rohit"), "".join(logs.output))

    def test_the_switch_holds_back_what_goes_by_itself_and_nothing_else(self):
        EmailPurpose.objects.create(key=PURPOSE, display_name="All", is_active=False)
        trip = self.request()
        self.assertEqual(len(self.out()), 1)
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 6)
        trips.lapse(self.fresh(trip))
        self.assertEqual(self.out(), [])
        self.assertIn("switched off", Mail.objects.latest("pk").error)


@override_settings(BASE_APP_URL="https://app.test")
class TogetherTests(TransactionTestCase):
    """Two at the same moment: the thread beside the page and the job."""

    def setUp(self):
        Case.setUpTestData.__func__(type(self))
        Case.setUp(self)

    request, as_, fresh, boss_of = Case.request, Case.as_, Case.fresh, Case.boss_of

    def test_an_act_is_mailed_right_after_and_not_while_a_job_holds_mails_back(self):
        self.request()
        self.assertEqual(len(django_mail.outbox), 1)
        with mail.later():
            self.request(by="meena", others=(), start=self.today + ONE * 3)
        self.assertEqual(len(django_mail.outbox), 1)
        self.assertEqual(mail.send_waiting(), (1, 0))

    def test_an_act_that_is_undone_mails_nothing(self):
        from django.db import transaction

        with self.assertRaises(ValueError), transaction.atomic():
            self.request()
            raise ValueError
        self.assertEqual((len(django_mail.outbox), Event.objects.count()), (0, 0))

    def test_two_senders_send_each_mail_once(self):
        with mail.later():
            trip = self.request()
            trips.approve(self.as_("deepak"), trip, trip.version)
            self.request(by="meena", others=(), start=self.today + ONE * 3)
        real = mail.send_email

        def slow(*args, **more):
            time.sleep(.2)
            return real(*args, **more)

        def sender():
            try:
                mail.send_waiting()
            finally:
                connection.close()

        with mock.patch.object(mail, "send_email", slow):
            both = [threading.Thread(target=sender) for _ in range(2)]
            for one in both:
                one.start()
            for one in both:
                one.join()
        self.assertEqual(len(django_mail.outbox), 3)
        self.assertEqual(Mail.objects.filter(sent_at__isnull=False, tries=1).count(), 3)
        of_trip = [message for message in django_mail.outbox if trip.number in message.subject]
        self.assertIn("Team asks for", of_trip[0].body)
        self.assertEqual(of_trip[1].extra_headers["In-Reply-To"], of_trip[0].extra_headers["Message-ID"])

    def test_in_real_use_it_goes_beside_the_page_and_closes_its_connection(self):
        with override_settings(TRAVEL_MAIL_AT_ONCE=False):
            before = set(threading.enumerate())
            self.request()
            for one in set(threading.enumerate()) - before:
                self.assertTrue(one.daemon)
                one.join(20)
        self.assertEqual(len(django_mail.outbox), 1)
