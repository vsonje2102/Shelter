"""The mails of a trip: one thread for each, with a subject that never changes. Every row of models.Mail says one event.

history.note() writes the row together with the act. soon() sends it right after, beside the page, so nobody waits for the mail
server; the job travel_reminders tries again what could not go. A mail only tells: answering is done in Shelter.

Colleagues see each other's work addresses (Setup.work_domain). Somebody who has only a private one gets a copy of their own.
No address and no word of a mail is written to the log here. With DEBUG on, every mail goes to the development address.
"""

import logging
import threading
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.core import mail as django_mail
from django.db import connection, transaction
from django.db.models import F
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from appraisal.constants import ENGLISH, MARATHI
from helpers.services.send_email import send_email
from notification.services import routine
from travel import access, words, words_events
from travel import constants as c
from travel.models import Mail, Setup, Trip
from travel.services import trips
from travel.services.money import totals

logger = logging.getLogger(__name__)

# English for everybody and rebuilt from the first event alone: another subject would start another thread.
SUBJECT = "Advance request {number}, {place}, {days}"
TO_MANAGER = ("asked", "asked_again", "days_asked", "person_asked", "withdrawn")
TO_ACCOUNTS = ("sent", "sent_again")
BY_ITSELF = ("reminder", "due_reminder", "lapsed")      # held back by the switch for scheduled emails (notification/services/routine.py)
ON_TRIP = (c.IN, c.WAITING)
MOST_TRIES, BEFORE = 8, 5
FIRST_PAUSE, LONGEST_PAUSE = timedelta(minutes=15), timedelta(hours=2)

_state = threading.local()


# ---------------------------------------------------------------- when

@contextmanager
def later():
    """For a command or a job: what happens inside is mailed by send_waiting() afterwards, never by a thread that ends with it."""
    before, _state.later = getattr(_state, "later", False), True
    try:
        yield
    finally:
        _state.later = before


def soon():
    """Called after every act that is mailed. Nothing that goes wrong here may reach the page."""
    if getattr(_state, "later", False):
        return
    if getattr(settings, "TRAVEL_MAIL_AT_ONCE", hasattr(django_mail, "outbox")):    # a test run has an outbox
        _work()
        return
    threading.Thread(target=_work, kwargs={"close": True}, daemon=True).start()


def _work(close=False):
    try:
        send_waiting()
    except Exception as error:  # noqa: BLE001 - the rows are still there and the job comes back to them
        logger.error("Travel mails stopped: %s", type(error).__name__)
    finally:
        if close:
            connection.close()


def pause(tries):
    """15 minutes after the first failure, then longer, so that a mail server that is down for a night loses nothing."""
    return min(FIRST_PAUSE * 2 ** (tries - 1), LONGEST_PAUSE)


def _due():
    """Ids that may go now: the oldest open mail of each trip, so that no mail overtakes an earlier one."""
    first = {}
    for pk, trip, tries, tried_at in Mail.objects.filter(sent_at__isnull=True, tries__lt=MOST_TRIES).order_by("pk").values_list(
            "pk", "trip_id", "tries", "updated_on"):
        first.setdefault(trip, (pk, not tries or timezone.now() >= tried_at + pause(tries)))
    return sorted(pk for pk, ready in first.values() if ready)


def send_waiting():
    """Sends everything that waits. Returns (how many went, how many failed)."""
    went, failed, seen = 0, 0, set()
    while True:
        todo = [pk for pk in _due() if pk not in seen]
        if not todo:
            return went, failed
        for pk in todo:
            seen.add(pk)
            done = _send(pk)
            went, failed = went + (done is True), failed + (done is False)


def _send(pk):
    """True: sent. False: not this time. None: somebody else is at it. The row stays locked until it is known."""
    with transaction.atomic():
        row = Mail.objects.select_for_update(skip_locked=True).filter(pk=pk, sent_at__isnull=True).first()
        if row is None:
            return None
        try:
            with transaction.atomic():
                thread, problem = deliver(row)
        except Exception as error:  # noqa: BLE001 - whatever stops one mail is counted and shown to accounts
            logger.error("Travel mail %s failed: %s", pk, type(error).__name__)
            Mail.objects.filter(pk=pk).update(tries=F("tries") + 1, error="Not sent ({})".format(type(error).__name__))
            return False
        if thread:
            Trip.objects.filter(pk=row.trip_id, thread_id="").update(thread_id=thread)
        Mail.objects.filter(pk=pk).update(sent_at=timezone.now(), tries=F("tries") + 1, error=problem)
        return True


# ---------------------------------------------------------------- to whom

def _works_here(address, domain):
    return bool(domain) and address.lower().endswith("@" + domain.lower().lstrip("@"))


def address_of(person, domain):
    """(their mail address or "", True when it is a private one). A work address first."""
    user = person.user
    if not person.is_active or user and not user.is_active:
        return "", False
    found = [one.strip() for one in (user.email if user else "", person.personal_email) if one and one.strip()]
    for one in found:
        if _works_here(one, domain):
            return one, False
    return (found[-1], True) if found else ("", False)


class Receivers:
    """Everybody of one mail, each address once: To before CC, and private addresses apart from both."""

    def __init__(self):
        self.setup = Setup.get()
        self.to, self.cc, self.own, self._known = [], [], [], set()

    def _add(self, place, address, private):
        if address and address.lower() not in self._known:
            self._known.add(address.lower())
            (self.own if private else place).append(address)

    def people(self, place, people):
        for person in people:
            self._add(place, *address_of(person, self.setup.work_domain))

    def accounts(self, place):
        if self.setup.accounts_email:
            self._add(place, self.setup.accounts_email, not _works_here(self.setup.accounts_email, self.setup.work_domain))
            return
        for address, private in map(self._of_login, access.accounts_people()):
            if not private:
                self._add(place, address, False)

    def management(self, place):
        for address, private in map(self._of_login, access.management_people()):
            self._add(place, address, private)

    def _of_login(self, user):
        person = getattr(user, "appraisal_person", None)
        return address_of(person, self.setup.work_domain) if person else (user.email, not _works_here(user.email, self.setup.work_domain))

    @property
    def copies(self):
        """[(to, cc)]: the one that everybody sees first, then one for each private address."""
        shared = [(self.to, self.cc) if self.to else (self.cc, [])] if self.to or self.cc else []
        return shared + [([one], []) for one in self.own]


def team_of(trip):
    """The holder of the advance first."""
    rows = trip.travellers.filter(state__in=ON_TRIP).select_related("person__user")
    return [trip.holder, trip.maker] + [row.person for row in rows]


def managers_of(trip):
    """The nearest senior, and whoever stood in for them when the trip was approved."""
    gave = trip.events.filter(what="approved", person__isnull=False).select_related("person__user").last()
    return access.chain(trip)[:1] + ([gave.person] if gave else [])


def other_managers(trip):
    """The managers of the others on the trip."""
    return [row.person.boss for row in trip.travellers.filter(state__in=ON_TRIP, person__boss__isnull=False).select_related("person__boss__user")]


def waits_since(event, trip):
    """When the question was asked that this event is about: that decides whether the next level may answer too."""
    kind = {"days_asked": c.DAYS, "person_asked": c.PERSON}.get(event.what) or event.data.get("about")
    extra = trip.extras.filter(kind=kind, state=c.WAITING).last() if kind in (c.DAYS, c.PERSON) else None
    return extra.asked_at if extra else trip.asked_at


def receivers(event):
    trip, what, found = event.trip, event.what, Receivers()
    if what in TO_MANAGER or what == "reminder":
        people, management = access.answerers(trip, waits_since(event, trip))
        found.people(found.to, people)
        if management:
            found.management(found.to)
        if what != "reminder":
            found.accounts(found.cc)
        found.people(found.cc, team_of(trip))
    elif what == "due_reminder":
        found.people(found.to, [trip.holder])
        found.people(found.cc, managers_of(trip))
    elif what in TO_ACCOUNTS:
        found.accounts(found.to)
        found.people(found.cc, managers_of(trip) + team_of(trip))
    else:
        found.people(found.to, team_of(trip))
        found.people(found.cc, managers_of(trip))
        found.accounts(found.cc)
    if what not in ("reminder", "due_reminder"):
        found.people(found.cc, other_managers(trip))
        # Whoever did it stays on the mail: the thread is the record. Accounts may have one address for all of them.
        if event.person and event.role != c.ACCOUNTS:
            found.people(found.cc, [event.person])
    return found


# ---------------------------------------------------------------- what it says

def subject_of(trip):
    """From the first request: later days and a corrected name of the city change nothing."""
    first = trip.events.filter(what="asked").first()
    data = first.data if first else {}
    start, end = (parse_date(str(data.get(name) or "")) for name in ("start", "end"))
    return " ".join(SUBJECT.format(number=trip.number, place=data.get("place_name") or trip.place.name,
                                   days=words.span(start or trip.start, end or trip.end)).split())


def address_of_trip(trip):
    return "{}{}".format((settings.BASE_APP_URL or "").rstrip("/"), reverse("travel:trip", args=[trip.key]))


def what_next(trip, language):
    """Who has to do something now."""
    values = {}
    if trip.state in c.REQUEST:
        values["day"] = words.day_short(timezone.localtime(trips.closes_at(trip)).date(), language)
    elif trip.state == c.OPEN:
        values["day"] = words.day_short(trips.due_day(trip), language)
    found = [words.say(language, "ev_next_" + trip.state, **values)]
    waiting = set(trip.extras.filter(state=c.WAITING).values_list("kind", flat=True))
    return " ".join([words.say(language, "ev_next_" + kind) for kind in (c.DAYS, c.PERSON) if kind in waiting] + found)


def both(name, **values):
    """One text in both languages, with a stroke between where they differ."""
    return " / ".join(dict.fromkeys(words.say(language, name, **values) for language in (ENGLISH, MARATHI)))


def facts(trip):
    """[(label, value)]: trip, days, people and money, as they are now."""
    found = totals(trip)
    rows = [("trip", trip.number),
            ("place", " / ".join(dict.fromkeys(words.named(trip.place, language) for language in (ENGLISH, MARATHI)))),
            ("days", " / ".join(words.span(trip.start, trip.end, language) for language in (ENGLISH, MARATHI))),
            ("people", ", ".join(line.person.name for line in found.lines.values() if line.traveller and line.traveller.state in ON_TRIP)),
            ("work", (trip.work.name if trip.work else trip.purpose)),
            ("asked", words.rupees(trip.asked))]
    if trip.approved is not None:
        rows.append(("approved", words.rupees(trip.approved)))
    if found.paid:
        rows.append(("paid", words.rupees(found.paid)))
    if trip.sent_at and not trip.taken_back_at:
        rows.append(("spent", words.rupees(found.spent)))
    if trip.state == c.SETTLE and found.open:
        rows.append(("back" if found.open > 0 else "get", words.rupees(abs(found.open))))
    return [(both("ev_row_" + name), value) for name, value in rows if value]


def earlier(event):
    """[(day, sentence in English, sentence in Marathi)] of the last mailed events before this one, oldest first."""
    from travel.services.history import MAILED

    rows = list(event.trip.events.filter(pk__lt=event.pk, what__in=MAILED).order_by("-pk")[:BEFORE])
    return [(words.day_short(timezone.localtime(row.at).date()), words_events.line(row, ENGLISH), words_events.line(row, MARATHI)) for row in reversed(rows)]


def content(event):
    trip = event.trip
    return {"subject": subject_of(trip), "address": address_of_trip(trip), "button": both("ev_open"), "facts": facts(trip), "earlier": earlier(event),
            "before": both("ev_before"),
            "parts": [{"language": language, "line": words_events.line(event, language), "next": what_next(trip, language),
                       "small": [words.say(language, name) for name in ("ev_sign_in", "ev_no_reply")]} for language in (ENGLISH, MARATHI)]}


def deliver(row):
    """Sends one event to everybody. Returns (message id that starts the thread, what accounts should know).

    Once one copy has left, the mail counts as sent, so that nobody gets it twice; copies that failed then are only noted."""
    event, trip = row.event, row.trip
    if event.what in BY_ITSELF and not routine.may_send("travel mail {}".format(row.pk)):
        return "", "Not sent: scheduled emails are switched off"
    copies = receivers(event).copies
    if not copies:
        return "", "Not sent: nobody has a mail address"
    context, last = content(event), row.tries + 1 >= MOST_TRIES
    text, thread, went, error = render_to_string("travel/email/message.txt", context), trip.thread_id, 0, None
    for to, cc in copies:
        try:
            message_id = send_email(to, context["subject"], "travel/email/message.html", context, text, thread or None, cc, hide_addresses=True)
        except Exception as problem:  # noqa: BLE001 - see below
            if not went and not last:
                raise       # nothing has left yet: the whole mail is tried again
            error = problem
            continue
        went, thread = went + 1, thread or message_id
    if not went:
        raise error
    return thread, "{} of {} copies not sent ({})".format(len(copies) - went, len(copies), type(error).__name__) if error else ""
