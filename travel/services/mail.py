"""The mails of a trip: one thread for each, with a subject that never changes. Every row of models.Mail says one event.

history.note() writes the row together with the act. soon() sends it right after, beside the page, so nobody waits for the mail
server; the job travel_reminders tries again what could not go. A mail only tells: answering is done in Shelter.

It leaves from the address that all notification mails of the site leave from (helpers/services/send_email.py), never from a person's.

Whose address counts is decided in addresses.py. Colleagues see each other's work addresses (Setup.work_domain). Somebody who has
only a private one gets a copy of their own. Who has none is left out and noted. An address that is refused stops nobody else, and
only who did not get the mail is tried again. No address and no word of a mail is written to the log here. With DEBUG on, every
mail goes to the development address.
"""

import logging
import smtplib
import threading
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail as django_mail
from django.core.mail.backends.smtp import EmailBackend as SmtpBackend
from django.db import OperationalError, connection, transaction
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
from travel.models import Mail, Person, Setup, Trip
from travel.services import trips
from travel.services.addresses import address_of, usable, works_here
from travel.services.money import totals

logger = logging.getLogger(__name__)

# English for everybody and rebuilt from the first event alone: another subject would start another thread.
SUBJECT = "Advance request {number}, {place}, {days}"
TO_MANAGER = ("asked", "asked_again", "days_asked", "person_asked", "withdrawn")
TO_ACCOUNTS = ("sent", "sent_again", "sent_for")
BY_ITSELF = ("reminder", "due_reminder", "lapsed")      # held back by the switch for scheduled emails (notification/services/routine.py)
ON_TRIP = (c.IN, c.WAITING)
ACCOUNTS_ADDRESS = "accounts"
MOST_TRIES, BEFORE = 8, 5
LOCK_TAKEN = "55P03"     # PostgreSQL: lock_not_available
ALONE_FROM = 4      # from this try on everybody gets a copy of their own where the mail for all does not go
SHOWN_DAYS, MOST_SHOWN = 30, 20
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
    """Ids that may go now. The oldest open mail of each trip holds up its later ones, so that no mail overtakes an earlier one; a mail
    that only a few did not get holds up nothing."""
    held, ready, now = set(), [], timezone.now()
    rows = Mail.objects.filter(waits=True, tries__lt=F("again_from") + MOST_TRIES).order_by("pk")
    for pk, trip, sent_at, tries, tried_at in rows.values_list("pk", "trip_id", "sent_at", F("tries") - F("again_from"), "updated_on"):
        if sent_at is None:
            if trip in held:
                continue
            held.add(trip)
        if not tries or now >= tried_at + pause(tries):
            ready.append(pk)
    return ready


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


def _hold(pk):
    """The waiting mail, locked. None: it went meanwhile, or somebody else is at it. NOWAIT, because SKIP LOCKED needs PostgreSQL 9.5 and the
    server has 9.3. The inner block keeps the transaction around it usable."""
    try:
        with transaction.atomic():
            return Mail.objects.select_for_update(nowait=True).filter(pk=pk, waits=True).first()
    except OperationalError as error:
        if getattr(error.__cause__, "pgcode", "") != LOCK_TAKEN:
            raise
        return None


def _send(pk):
    """True: sent. False: not this time. None: somebody else is at it. The row stays locked until it is known."""
    with transaction.atomic():
        row = _hold(pk)
        if row is None:
            return None
        try:
            with transaction.atomic():
                thread, left, problem = deliver(row)
        except Exception as error:  # noqa: BLE001 - whatever stops one mail is counted and shown to accounts
            logger.error("Travel mail %s failed: %s", pk, type(error).__name__)
            Mail.objects.filter(pk=pk).update(tries=F("tries") + 1, error="Not sent ({})".format(type(error).__name__))
            return False
        if thread:
            Trip.objects.filter(pk=row.trip_id, thread_id="").update(thread_id=thread)
        Mail.objects.filter(pk=pk).update(waits=bool(left), left=left, sent_at=row.sent_at or timezone.now(), tries=F("tries") + 1, error=problem[:200])
        return not left or row.sent_at is None


@transaction.atomic
def try_again(pk):
    """Accounts pressed the button: it goes at once, and has all its tries again. False: it went meanwhile, or it is being sent right now."""
    row = _hold(pk)
    if row:
        Mail.objects.filter(pk=pk).update(again_from=row.tries)
        transaction.on_commit(soon)
    return bool(row)


def not_sent():
    """The newest mails that somebody did not get, for the page of accounts. What has never been tried yet is not among them."""
    rows = Mail.objects.filter(waits=True, tries__gt=0, created_on__gte=timezone.now() - timedelta(days=SHOWN_DAYS))
    return rows.select_related("event", "trip__place", "trip__holder").prefetch_related("trip__travellers__person").order_by("-pk")[:MOST_SHOWN]


# ---------------------------------------------------------------- to whom

class Receivers:
    """Everybody of one mail, each address once: To before CC, and private addresses apart from both.

    `who` says whose address it is, in the way models.Mail.left keeps it. `missing` are the names of those without one."""

    def __init__(self):
        self.setup = Setup.get()
        self.to, self.cc, self.own, self.who, self.missing = [], [], [], {}, []

    def _add(self, place, address, who, name):
        if not address:
            if name not in self.missing:
                self.missing.append(name)
        elif address.lower() not in self.who:
            self.who[address.lower()] = who
            (place if works_here(address, self.setup.work_domain) else self.own).append(address)

    def people(self, place, people):
        for person in people:
            if person.is_active:
                self._add(place, address_of(person), "person-{}".format(person.pk), person.name)

    def logins(self, place, users):
        for user in users:
            person = getattr(user, "appraisal_person", None)
            if person:
                self.people(place, [person])
            else:
                self._add(place, address_of(None, user), "login-{}".format(user.pk), user.get_username())

    def accounts(self, place):
        """Their one address where the settings have one, otherwise everybody with access for accounts."""
        one = usable(self.setup.accounts_email)
        if one:
            self._add(place, one, ACCOUNTS_ADDRESS, "")
        else:
            self.logins(place, access.accounts_people())

    def management(self, place):
        self.logins(place, access.management_people())


def address_for(who):
    """The address as it is now of somebody in models.Mail.left, or "": it may have been put right since."""
    kind, _, pk = who.partition("-")
    if who == ACCOUNTS_ADDRESS:
        return usable(Setup.get().accounts_email)
    if kind == "person":
        person = Person.objects.filter(pk=pk).select_related("user").first()
        return address_of(person) if person else ""
    user = User.objects.filter(pk=pk).first()
    return address_of(None, user) if user else ""


def names_of(everybody, accounts):
    """{who: name} for these entries of models.Mail.left. `accounts` is the word for their one address."""
    ids = {kind: [one.partition("-")[2] for one in everybody if one.startswith(kind + "-")] for kind in ("person", "login")}
    found = {"person-{}".format(pk): name for pk, name in Person.objects.filter(pk__in=ids["person"]).values_list("pk", "name")}
    found.update({"login-{}".format(pk): name for pk, name in User.objects.filter(pk__in=ids["login"]).values_list("pk", "username")})
    return dict(found, **{ACCOUNTS_ADDRESS: accounts})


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
    """Whoever has to act is in To. Everybody on the trip, the one who asked first of all, the manager and accounts are on every mail."""
    trip, what, found, team = event.trip, event.what, Receivers(), team_of(event.trip)
    if what in TO_MANAGER or what == "reminder":
        people, management = access.answerers(trip, waits_since(event, trip))
        found.people(found.to, people)
        if management:
            found.management(found.to)
    elif what == "due_reminder":
        found.people(found.to, [trip.holder])
    elif what in TO_ACCOUNTS:
        found.accounts(found.to)
    else:
        found.people(found.to, team)
    found.people(found.cc, managers_of(trip) + team)
    found.accounts(found.cc)
    if what not in ("reminder", "due_reminder"):
        found.people(found.cc, other_managers(trip))
        # Whoever did it stays on the mail: the thread is the record. Accounts may have one address for all of them.
        if event.person and event.role != c.ACCOUNTS:
            found.people(found.cc, [event.person])
    return found


def reaches(people, management):
    """Whether a mail finds any of those who may answer now (access.answerers)."""
    found = Receivers()
    found.people(found.to, people)
    if management:
        found.management(found.to)
    return bool(found.who)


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
            ("work", " / ".join(dict.fromkeys(words.named(trip.work, language) for language in (ENGLISH, MARATHI))) if trip.work else trip.purpose),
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


# ---------------------------------------------------------------- sending

def refuses(problem):
    """Something is wrong with this mail or an address on it, other than a server that cannot be reached or wants a break."""
    if isinstance(problem, smtplib.SMTPRecipientsRefused):
        return any(answer[0] >= 500 for answer in problem.recipients.values())
    if isinstance(problem, smtplib.SMTPDataError):
        return problem.smtp_code >= 500
    return isinstance(problem, (smtplib.SMTPNotSupportedError, ValueError))      # ValueError: an address that Django cannot write


@contextmanager
def telling():
    """(a connection to the mail server, {address: why} that it refused). Django keeps to itself which addresses of a mail were
    refused while the others were taken; without this nobody would learn of it."""
    connection, refused = django_mail.get_connection(), {}
    try:
        if isinstance(connection, SmtpBackend):
            connection.open()
            real = connection.connection.sendmail

            def sendmail(*args, **more):
                refused.update(real(*args, **more) or {})
                return refused
            connection.connection.sendmail = sendmail
        yield connection, refused
    finally:
        try:
            connection.close()
        except OSError:
            pass    # the server has taken the mail by now; counted as a failure it would go to everybody twice


def named(recipients, addresses):
    """Which of these addresses the server named, in small letters, with its answer."""
    ours = {address.lower() for address in addresses}
    return {address.lower(): answer for address, answer in recipients.items() if address.lower() in ours}


class Post:
    """Sends the copies of one mail, and keeps who did not get it."""

    def __init__(self, event, thread):
        self.context, self.thread = content(event), thread
        self.text = render_to_string("travel/email/message.txt", self.context)
        self.went, self.left, self.error, self._silent = 0, {}, None, 0

    def _send(self, to, cc=()):
        """Returns {address in small letters: why} of those that the server refused while it took the others."""
        with telling() as (connection, refused):
            message_id = send_email(list(to), self.context["subject"], "travel/email/message.html", self.context, self.text, self.thread or None, list(cc),
                                    hide_addresses=True, connection=connection)
        refused = named(refused, list(to) + list(cc))
        self.went, self.thread = self.went + len(to) + len(cc) - len(refused), self.thread or message_id
        return refused

    def _not(self, who, problem):
        self.left[who], self.error = "refused" if refuses(problem) else "failed", problem

    def together(self, to, cc, who, alone):
        """One mail for all of them. An address that the server names is left out. Where it refuses the whole mail without saying
        why, or this has failed a few times (alone), everybody gets a copy of their own, and only the bad address goes without."""
        while to or cc:
            try:
                bad, done = self._send(to or cc, cc if to else ()), True
            except Exception as problem:  # noqa: BLE001 - a server that cannot be reached is raised again below
                bad, done = named(getattr(problem, "recipients", {}), to + cc), False
                if not bad:
                    if not refuses(problem) and not alone:
                        raise
                    for address in to + cc:
                        self.own(address, who[address.lower()])
                    return
            for address, answer in bad.items():
                self._not(who[address], smtplib.SMTPRecipientsRefused({address: answer}))
            if done:
                return
            to, cc = [[address for address in place if address.lower() not in bad] for place in (to, cc)]

    def own(self, address, who):
        """A copy for one person. After three without an answer the server is down, and is not waited for again and again."""
        if self._silent == 3:
            return self._not(who, self.error)
        try:
            self._send([address])
            self._silent = 0
        except Exception as problem:  # noqa: BLE001 - the others still get theirs
            self._silent = 0 if refuses(problem) else self._silent + 1
            self._not(who, problem)


def deliver(row):
    """Sends one event to everybody who has not got it. Returns (message id that starts the thread, {who did not get it: why}, what to note).

    Raises where nobody got it: then the whole mail is tried again. Once one copy has left, only the others are."""
    event, trip = row.event, row.trip
    if event.what in BY_ITSELF and not routine.may_send("travel mail {}".format(row.pk)):
        return "", {}, "Not sent: scheduled emails are switched off"
    if row.sent_at:
        found = [(address_for(who), who) for who in row.left]
        post, missing = Post(event, trip.thread_id), sum(not address for address, _ in found)
        for address, who in found:
            if address:
                post.own(address, who)
        notes = ["Left out, no mail address any more: {}".format(missing)] if missing else []
    else:
        everybody = receivers(event)
        if not everybody.who:
            return "", {}, "Not sent: nobody has a mail address"
        post = Post(event, trip.thread_id)
        post.together(everybody.to, everybody.cc, everybody.who, row.tries - row.again_from + 1 >= ALONE_FROM)
        for address in everybody.own:
            post.own(address, everybody.who[address.lower()])
        if not post.went:
            raise post.error
        notes = ["Left out, no mail address: {}".format(", ".join(everybody.missing))] if everybody.missing else []
    if post.left:
        notes.insert(0, "{} of {} did not get it ({})".format(len(post.left), len(post.left) + post.went, type(post.error).__name__))
    return post.thread, post.left, ". ".join(notes)
