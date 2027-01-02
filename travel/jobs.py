"""Registry job travel_reminders, every 30 minutes by day (deploy/TRAVEL_REMINDERS.sh).

A mail goes at once when somebody does something (services/mail.soon); this job sends again only what could not go. Nobody is
reminded of anything by mail. It also closes requests that nobody answered, empties reports that a broken download left with the
PDF service, and deletes the files of bills that were removed long ago. Every act locks the trip and looks again, so two runs at
the same time do nothing twice. The one mail that starts here says that a request was closed; it asks the site's switch for
scheduled emails."""

import logging

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from appraisal.services import pdf
from notification.services import reporting
from travel import constants as c
from travel.models import Mail, PdfToEmpty, Trip
from travel.services import bills, mail, trips
from travel.services.refused import Refused

logger = logging.getLogger(__name__)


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


def run(recorder, params=None):
    with mail.later():
        with recorder.step("close_requests") as step:
            if not step.disabled:
                reporting.note(closed=each(step, Trip.objects.filter(state__in=c.REQUEST), close))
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
