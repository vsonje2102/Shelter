"""The job travel_reminders: reminds once and at the right time, closes what nobody answered, and does nothing twice."""

import datetime
import threading
from unittest import mock

from django.core import mail as django_mail
from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from notification.models import EmailPurpose, JobDefinition, JobRun
from notification.services import execute, registry
from notification.services.routine import PURPOSE
from travel import constants as c
from travel import jobs
from travel.models import Event, Mail, PdfToEmpty, Setup, Trip
from travel.services import trips
from travel.tests.support import MEDIA, ONE, Case
from travel.tests.test_mail import MailCase, work

HOUR = datetime.timedelta(hours=1)


class Clock:
    """Sets what the site thinks the time is: days from now, at this hour."""

    def __init__(self, days=0, hour=10):
        self.now = timezone.localtime().replace(hour=hour, minute=0, second=0, microsecond=0) + ONE * days

    def __enter__(self):
        self.patch = mock.patch.object(timezone, "now", lambda: self.now)
        self.patch.start()
        return self

    def __exit__(self, *error):
        self.patch.stop()


class JobCase(MailCase):
    def run_job(self):
        """One run as cron does it. Returns the mails that went out."""
        django_mail.outbox.clear()
        run = execute.execute("travel_reminders", handle_sigterm=False)
        self.assertEqual(run.status, "success", run.error)
        return list(django_mail.outbox)

    def events(self, what):
        return Event.objects.filter(what=what).count()


class RequestTests(JobCase):
    def test_a_request_is_reminded_once_after_a_day_and_the_next_level_may_answer(self):
        trip = self.request()
        self.run_job()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - HOUR * 23.9)
        self.assertEqual(self.run_job(), [])
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - HOUR * 24.1)
        message, = self.run_job()
        self.assertIn("Reminder: this request still waits for an answer.", message.body)
        self.assertEqual((message.to, message.cc), (work("deepak", "bharat"), work("kavya", "rohit", "chitra", "gauri")))
        self.assertEqual((self.run_job(), self.events("reminder")), ([], 1))
        trips.approve(self.as_("bharat"), self.fresh(trip), trip.version)

    def test_the_hours_are_a_setting_and_a_new_request_is_reminded_again(self):
        Setup.objects.create(remind_hours=2)
        trip = self.request()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - HOUR * 3)
        self.run_job()
        data = trips.Ask(self.nagpur, trip.start, trip.end, [], 9000, origin=self.pune, work=self.work, reason="need_less")
        trip = trips.ask_again(self.as_("kavya"), self.fresh(trip), trip.version, data)
        self.assertIsNone(self.fresh(trip).reminded_at)
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - HOUR * 3)
        self.run_job()
        self.assertEqual(self.events("reminder"), 2)

    def test_more_days_and_one_more_person_are_reminded_too(self):
        trip = self.paid()
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, trip.end + ONE, "no_ticket")
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["meena"])
        self.run_job()
        trip.extras.update(asked_at=timezone.now() - HOUR * 25)
        bodies = [message.body for message in self.run_job()]
        self.assertEqual(len(bodies), 2)
        self.assertIn("the question about more days still waits", bodies[0])
        self.assertIn("the question about one more person still waits", bodies[1])
        self.assertEqual(self.run_job(), [])

    def test_a_request_closes_after_five_days_and_frees_its_days(self):
        trip = self.request()
        self.run_job()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 5 + HOUR, reminded_at=timezone.now())
        self.run_job()
        self.assertEqual(self.fresh(trip).state, c.ASKED)
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 5 - HOUR)
        message, = self.run_job()
        self.assertEqual(self.fresh(trip).state, c.LAPSED)
        self.assertIn("Nothing happened for 5 days, so the request was closed.", message.body)
        self.assertEqual(message.to, work("kavya", "rohit"))
        self.request()      # the same days again

    def test_a_change_that_never_came_closes_too_and_an_approved_trip_does_not(self):
        change, approved = self.request(), self.approved(by="meena", others=(), start=self.today + ONE * 3)
        change = trips.ask_change(self.as_("deepak"), change, change.version, "dates")
        Trip.objects.filter(pk=approved.pk).update(asked_at=timezone.now() - ONE * 9, approved_at=timezone.now() - ONE * 9)
        Trip.objects.filter(pk=change.pk).update(asked_at=timezone.now() - ONE * 9)
        self.run_job()
        self.assertEqual(self.fresh(change).state, c.CHANGE, "counted from when it was sent back")
        Trip.objects.filter(pk=change.pk).update(back_at=timezone.now() - ONE * 6)
        self.run_job()
        self.assertEqual((self.fresh(change).state, self.fresh(approved).state), (c.LAPSED, c.APPROVED))


class DueTests(JobCase):
    def reminded(self, days, hour=10):
        with Clock(days, hour):
            return [message for message in self.run_job() if "Reminder" in message.body]

    def test_on_the_day_of_return_and_on_the_last_day_and_never_between_or_after(self):
        trip = self.paid(start=self.today - ONE, days=2)     # ends today
        with Clock(0, 8):
            self.assertEqual(len(self.run_job()), 3, "what people did, and no reminder at night")
        last = (trips.due_day(trip) - self.today).days
        message, = self.reminded(0)
        self.assertEqual((message.to, message.cc), (work("kavya"), work("deepak", "rohit", "chitra", "gauri")))
        self.assertIn("Reminder: send the expenses by", message.body)
        self.assertEqual(self.reminded(0, 12), [])
        for day in range(1, last):
            self.assertEqual(self.reminded(day), [])
        message, = self.reminded(last)
        self.assertIn("today is the last day", message.body)
        self.assertEqual(self.reminded(last, 15) + self.reminded(last + 1) + self.reminded(last + 9), [])

    def test_not_after_the_expenses_were_sent_nor_while_more_days_are_asked_for(self):
        sent = self.sent(start=self.today - ONE, days=2)
        longer = self.paid(by="meena", others=(), start=self.today - ONE, days=2)
        trips.change_days(self.as_("meena"), longer, longer.version, longer.start, longer.end + ONE, "no_ticket")
        self.assertEqual(self.reminded(0), [])
        self.assertEqual(sent.state, c.SENT)


class RunTests(JobCase):
    def test_the_switch_for_scheduled_mails_stops_reminders_and_not_what_people_did(self):
        EmailPurpose.objects.create(key=PURPOSE, display_name="All", is_active=False)
        trip = self.request()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - HOUR * 25)
        message, = self.run_job()
        self.assertIn("Team asks for", message.body)
        self.assertEqual(self.events("reminder"), 0)
        EmailPurpose.objects.update(is_active=True)
        self.assertEqual(len(self.run_job()), 1)
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 6)
        EmailPurpose.objects.update(is_active=False)
        self.assertEqual(self.run_job(), [])
        self.assertEqual(self.fresh(trip).state, c.LAPSED, "a request closes also while no mail goes")

    def test_one_trip_that_fails_does_not_stop_the_others(self):
        one, other = self.request(), self.request(by="meena", others=(), start=self.today + ONE * 3)
        Trip.objects.update(asked_at=timezone.now() - ONE * 6)
        real = trips.lapse

        def lapse(trip):
            if trip.pk == one.pk:
                raise RuntimeError("broken")
            return real(trip)

        with mock.patch.object(trips, "lapse", lapse), self.assertLogs("travel.jobs", "ERROR"):
            run = execute.execute("travel_reminders", handle_sigterm=False)
        self.assertEqual(run.status, "failed")
        self.assertEqual((self.fresh(one).state, self.fresh(other).state), (c.ASKED, c.LAPSED))

    def test_a_report_that_was_left_behind_is_emptied(self):
        PdfToEmpty.objects.create(report_id="old", made_at=timezone.now() - HOUR)
        PdfToEmpty.objects.create(report_id="being-made")
        with mock.patch("appraisal.services.pdf.put", return_value=True) as put:
            self.run_job()
        self.assertEqual([call[0][1] for call in put.call_args_list], ["old"])
        self.assertEqual(PdfToEmpty.objects.get().report_id, "being-made")

    def test_it_is_registered_and_seeded(self):
        self.assertIs(registry.resolve("travel_reminders"), jobs.run)
        call_command("seed_notification_config", stdout=open("/dev/null", "w"))
        row = JobDefinition.objects.get(key="travel_reminders")
        self.assertFalse(row.include_in_digest)
        self.run_job()
        steps = JobRun.objects.latest("pk").steps.order_by("order").values_list("name", flat=True)
        self.assertEqual(list(steps), list(row.step_configs.order_by("order").values_list("step_name", flat=True)))


@override_settings(BASE_APP_URL="https://app.test", MEDIA_ROOT=MEDIA)
class TwiceTests(TransactionTestCase):
    def setUp(self):
        Case.setUpTestData.__func__(type(self))
        Case.setUp(self)

    request, as_, fresh = Case.request, Case.as_, Case.fresh

    def test_two_runs_at_the_same_moment_remind_and_close_once(self):
        one, other = self.request(), self.request(by="meena", others=(), start=self.today + ONE * 3)
        Trip.objects.filter(pk=one.pk).update(asked_at=timezone.now() - HOUR * 30)
        Trip.objects.filter(pk=other.pk).update(asked_at=timezone.now() - ONE * 6)
        execute.definition_for("travel_reminders")
        django_mail.outbox.clear()
        start = threading.Barrier(2)

        def work_():
            try:
                start.wait(10)
                execute.execute("travel_reminders", handle_sigterm=False)
            finally:
                connection.close()

        both = [threading.Thread(target=work_) for _ in range(2)]
        for thread in both:
            thread.start()
        for thread in both:
            thread.join()
        self.assertEqual(sorted(Event.objects.filter(role=c.SYSTEM).values_list("what", flat=True)), ["lapsed", "reminder"])
        self.assertEqual(len(django_mail.outbox), 2)
        self.assertFalse(Mail.objects.filter(sent_at__isnull=True).exists())
