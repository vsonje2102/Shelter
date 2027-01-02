"""One line for every act on a trip, and the mail that says it. Called inside the transaction of the act itself."""

from django.db import transaction

from travel import constants as c
from travel.models import Event, Mail

# What is mailed. Everything else is only in the history of the trip.
MAILED = ("asked", "asked_again", "approved", "change_asked", "rejected", "withdrawn", "lapsed", "taken_back", "paid", "struck",
          "days_asked", "days_yes", "days_no", "person_asked", "person_yes", "person_no", "passed", "sent", "sent_again",
          "fix_asked", "checked", "settled", "closed", "corrected", "reminder", "due_reminder")


def note(trip, role, what, viewer=None, **data):
    event = Event.objects.create(trip=trip, role=role, what=what, data=data, person=viewer.person if viewer else None,
                                 login=viewer.login if viewer else "")
    if what in MAILED and trip is not None:
        Mail.objects.create(event=event, trip=trip)
        from travel.services import mail

        transaction.on_commit(mail.soon)
    return event


def lines(trip):
    return list(trip.events.select_related("person"))
