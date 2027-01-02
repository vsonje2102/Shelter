"""The job travel_reminders: sends again only what failed, reminds nobody, closes what nobody answered, and does nothing twice."""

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
    def test_nobody_is_reminded_and_after_a_day_the_next_level_may_answer(self):
        trip = self.request()
        running = self.paid(by="meena", others=(), start=self.today - ONE, days=2)     # its last day is today
        running, _ = trips.change_days(self.as_("meena"), running, running.version, running.start, running.end + ONE, "no_ticket")
        self.run_job()
        Trip.objects.update(asked_at=timezone.now() - HOUR * 25)
        running.extras.update(asked_at=timezone.now() - HOUR * 25)
        before = Event.objects.count()
        for day in range(9):
            with Clock(day):
                sent = self.run_job()
            self.assertEqual([message.subject for message in sent if "closed" not in message.body], [], day)
        self.assertEqual(set(Event.objects.filter(role=c.SYSTEM).values_list("what", flat=True)), {"lapsed"})
        self.assertEqual(Event.objects.count(), before + 1)

    def test_the_hours_for_the_next_level_are_a_setting(self):
        Setup.objects.create(next_level_hours=2)
        trip = self.request()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - HOUR * 3)
        trips.approve(self.as_("bharat"), self.fresh(trip), trip.version)

    def test_a_request_closes_after_five_days_and_frees_its_days(self):
        trip = self.request()
        self.run_job()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 5 + HOUR)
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


class RunTests(JobCase):
    def test_the_job_sends_again_what_failed_also_with_the_switch_off_and_nothing_else(self):
        EmailPurpose.objects.create(key=PURPOSE, display_name="All", is_active=False)
        trip = self.request()
        with mock.patch("travel.services.mail.deliver", side_effect=OSError("down")), self.assertLogs("travel.services.mail", "ERROR"):
            self.run_job()
        self.assertEqual(list(Mail.objects.values_list("waits", "tries")), [(True, 1)])
        self.assertEqual(self.run_job(), [], "not before 15 minutes")
        Mail.objects.update(updated_on=timezone.now() - HOUR / 2)
        message, = self.run_job()
        self.assertIn("Team asks for", message.body)
        self.assertEqual(self.run_job(), [], "it went")
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 6)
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

    def test_two_runs_at_the_same_moment_close_once(self):
        self.request()
        other = self.request(by="meena", others=(), start=self.today + ONE * 3)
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
        self.assertEqual(sorted(Event.objects.filter(role=c.SYSTEM).values_list("what", flat=True)), ["lapsed"])
        self.assertEqual(len(django_mail.outbox), 1)
        self.assertFalse(Mail.objects.filter(sent_at__isnull=True).exists())
