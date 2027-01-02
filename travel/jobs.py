"""Registry job travel_reminders, every 30 minutes by day (deploy/TRAVEL_REMINDERS.sh).

It closes requests that nobody answered, reminds whoever has to answer, reminds the holder about the expenses, sends the mails
that still wait, empties reports that a broken download left with the PDF service, and deletes the files of bills that were
removed long ago. Every act locks the trip and looks again, so two runs at the same time do nothing twice. A reminder goes once.
Reminders ask the site's switch for scheduled emails."""

import logging

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from appraisal.services import pdf
from notification.services import reporting, routine
from travel import access
from travel import constants as c
from travel.models import Mail, PdfToEmpty, Trip
from travel.services import bills, mail, trips
from travel.services.history import note
from travel.services.refused import Refused

logger = logging.getLogger(__name__)
DUE_FROM_HOUR = 9       # nobody is reminded about expenses at night


def each(step, rows, work):
    """work(row) for every row. Refused: somebody was faster, and there is nothing to do any more."""
    done = 0
    for row in rows:
        try:
            with transaction.atomic():
                done += bool(work(row))
        except Refused:
            continue
        except Exception as error:  # noqa: BLE001 - one trip must not stop the others
            logger.error("Travel: %s of %s failed: %s", step.name, row.pk, type(error).__name__)
            step.note_error("{} ({})".format(row.pk, type(error).__name__))
    return done


def close(trip):
    return trips.lapse(trip) if timezone.now() >= trips.closes_at(trip) else False


def remind_request(trip):
    """The manager has not answered for so many hours. From then on the next level may answer too (access.answerers)."""
    trip = trips.lock(trip, None, (c.ASKED,))
    if trip.reminded_at or not access.is_late(trip.asked_at):
        return False
    Trip.objects.filter(pk=trip.pk).update(reminded_at=timezone.now())
    return note(trip, c.SYSTEM, "reminder", about="request")


def remind_extras(trip):
    """The same for more days and one more person."""
    trip, asked = trips.lock(trip, None, c.RUNNING), 0
    for extra in trip.extras.filter(state=c.WAITING, reminded_at__isnull=True):
        if access.is_late(extra.asked_at):
            trip.extras.filter(pk=extra.pk).update(reminded_at=timezone.now())
            note(trip, c.SYSTEM, "reminder", about=extra.kind)
            asked += 1
    return asked


def remind_expenses(trip):
    """On the day of return and on the last day for sending the expenses."""
    trip, today = trips.lock(trip, None, (c.APPROVED, c.OPEN)), timezone.localdate()
    last = trips.due_day(trip)
    if today not in (trip.end, last) or trip.due_reminded_on == today or trip.extras.filter(kind=c.DAYS, state=c.WAITING, end__gt=today).exists():
        return False
    Trip.objects.filter(pk=trip.pk).update(due_reminded_on=today)
    return note(trip, c.SYSTEM, "due_reminder", day=str(last), last=today == last)


def run(recorder, params=None):
    with mail.later():
        with recorder.step("close_requests") as step:
            if not step.disabled:
                reporting.note(closed=each(step, Trip.objects.filter(state__in=c.REQUEST), close))
        with recorder.step("remind_to_answer") as step:
            if not step.disabled and routine.may_send("travel: reminders to answer"):
                extras = Trip.objects.filter(state__in=c.RUNNING, extras__state=c.WAITING, extras__reminded_at__isnull=True).distinct()
                reporting.note(requests=each(step, Trip.objects.filter(state=c.ASKED, reminded_at__isnull=True), remind_request),
                               extras=each(step, extras, remind_extras))
        with recorder.step("remind_expenses") as step:
            if not step.disabled and timezone.localtime().hour >= DUE_FROM_HOUR and routine.may_send("travel: reminders about expenses"):
                reporting.note(reminded=each(step, Trip.objects.filter(state__in=(c.APPROVED, c.OPEN), end__lte=timezone.localdate()), remind_expenses))
    with recorder.step("mails") as step:
        if not step.disabled:
            went, failed = mail.send_waiting()
            waiting = Mail.objects.filter(waits=True)
            reporting.note(sent=went, failed=failed, some_without=waiting.filter(sent_at__isnull=False).count(),
                           given_up=waiting.filter(tries__gte=F("again_from") + mail.MOST_TRIES).count())
    with recorder.step("empty_reports") as step:
        if not step.disabled:
            pdf.empty_old_ones(PdfToEmpty)
            reporting.note(left=PdfToEmpty.objects.count())
    with recorder.step("removed_files") as step:
        if not step.disabled:
            deleted, refused = bills.delete_removed()
            reporting.note(deleted=deleted, refused=refused)
