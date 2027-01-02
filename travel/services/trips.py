"""Everything that happens to a trip from the request to the last day: asking, answering, paying, days and people.

Every act locks the trip's row first and looks at its state again, so two people who press at the same moment never both
win. Acts that answer something also give the version they looked at: what changed meanwhile has to be read again.
Refused says why an act is not done. Who may act is asked from travel/access.py.
"""

import datetime

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from travel import access
from travel import constants as c
from travel.models import Counter, Day, Extra, Handover, Money, Setup, Traveller, Trip
from travel.services import rates
from travel.services.history import note
from travel.services.money import paise, totals, with_left
from travel.services.refused import Refused

ONE = datetime.timedelta(days=1)


def lock(trip, version=None, states=None):
    """The trip's newest row, held until the transaction ends."""
    found = Trip.objects.select_for_update().get(pk=trip.pk)
    if version is not None and not same_version(version, found):
        raise Refused("changed")
    if states is not None and found.state not in states:
        raise Refused("state")
    return found


def lock_seen(trip, version, states):
    """For an act that answers what a page showed: a page that does not say what it saw is an older page."""
    return lock(trip, version or "", states)


def same_version(version, row):
    """Whether a page saw this row as it is now. What comes from a page may be anything."""
    return str(version) == str(row.version)


def whole(number):
    """A number that came from a page, or None."""
    return int(number) if str(number).isdecimal() and len(str(number)) < 10 else None


def moved(trip, state=None, **fields):
    """Saves the new state, and the version that makes older pages look again."""
    if state:
        trip.state = state
    for name, value in fields.items():
        setattr(trip, name, value)
    trip.version += 1
    trip.save()


def allow(role):
    if not role:
        raise Refused("not_yours")
    return role


def reason_of(codes, reason, text, needed=True):
    text = " ".join((text or "").split())[:300]
    if reason not in codes:
        if reason or needed:
            raise Refused("reason")
        return "", text
    if reason == "other" and not text:
        raise Refused("words")
    return reason, text


def days_between(start, end):
    return [start + ONE * n for n in range((end - start).days + 1)]


# ---------------------------------------------------------------- days of people

def taken(people, start, end, but=None):
    """{(person id, day): trip} of days that are already counted on another trip."""
    rows = Day.objects.filter(person__in=people, day__gte=start, day__lte=end, state__in=(c.COUNTS, c.WAITING)).select_related("traveller__trip")
    if but:
        rows = rows.exclude(traveller__trip=but)
    return {(row.person_id, row.day): row.traveller.trip for row in rows}


def give_days(trip, traveller, days, state):
    """Rows for these days. A day that is on another trip of this person is there, but taken out."""
    others = taken([traveller.person_id], min(days), max(days), trip) if days else {}
    for day in days:
        Day.objects.update_or_create(traveller=traveller, day=day, defaults={
            "person_id": traveller.person_id, "state": c.OFF if (traveller.person_id, day) in others else state})


def set_parts(trip):
    """First and last day, as the settings have them. The days as they are approved decide, also after a change."""
    edge = Setup.get().edge_day
    rows = Day.objects.filter(traveller__trip=trip)
    rows.exclude(part=100).update(part=100)
    if edge != 100:
        rows.filter(day__in=(trip.start, trip.end)).update(part=edge)


def free_days(trip):
    """Nothing came of the trip: its days may be counted elsewhere."""
    Day.objects.filter(traveller__trip=trip).exclude(state=c.OFF).update(state=c.OFF)


def one_da_a_day(work):
    """The database refuses a second DA for one day; two requests at the same moment meet here."""
    try:
        with transaction.atomic():
            return work()
    except IntegrityError as error:
        if "tr_one_da_a_day" in str(error):
            raise Refused("day_taken")
        raise


# ---------------------------------------------------------------- asking

class Ask:
    """What the form gives. people: everybody on the trip, whoever asks is added by itself."""

    def __init__(self, place, start, end, people, amount, origin=None, work=None, purpose="", reason="", reason_text=""):
        self.place, self.start, self.end, self.origin, self.work = place, start, end, origin, work
        self.people, self.amount, self.purpose = list(people), paise(amount), " ".join((purpose or "").split())[:200]
        self.reason, self.reason_text = reason, reason_text

    def check(self, maker):
        if self.end < self.start:
            raise Refused("days_order")
        if (self.end - self.start).days + 1 > c.MOST_DAYS:
            raise Refused("days_many", n=c.MOST_DAYS)
        if self.start < timezone.localdate() - ONE * Setup.get().before_days:
            raise Refused("days_old")
        if self.start > timezone.localdate() + ONE * 365:
            raise Refused("days_far")
        if not 0 <= self.amount <= c.MOST:
            raise Refused("amount")
        if not self.work and not self.purpose:
            raise Refused("purpose")
        self.people = [maker] + [one for one in self.people if one.pk != maker.pk]
        if len({one.pk for one in self.people}) != len(self.people) or any(not one.is_active for one in self.people):
            raise Refused("people")
        if len(self.people) > c.MOST_PEOPLE:
            raise Refused("people")


def older_open(person, but=None):
    """Trips of this person whose advance is not settled yet."""
    rows = Trip.objects.filter(holder=person, state__in=(c.OPEN, c.SENT, c.FIX, c.SETTLE), money__kind__in=(c.ADVANCE, c.BROUGHT), money__struck_at__isnull=True)
    return list((rows.exclude(pk=but.pk) if but else rows).distinct().order_by("start"))


def next_number(day):
    """TR-2027-0014: one series for each calendar year."""
    Counter.objects.get_or_create(year=day.year)
    row = Counter.objects.select_for_update().get(year=day.year)
    row.last += 1
    row.save()
    return "TR-{}-{:04d}".format(day.year, row.last)


def _write(trip, ask, maker):
    """The request as it is sent: people, days, rates and what the system counts."""
    ask.check(maker)
    if older_open(maker, trip if trip.pk else None) and ask.amount and not Setup.get().second_advance:
        raise Refused("old_open")
    others = taken([one.pk for one in ask.people], ask.start, ask.end, trip if trip.pk else None)
    counted = rates.estimate(ask.origin, ask.place, ask.start, ask.end, ask.people, others)
    if ask.amount != counted["total"]:
        # Without a rate there is nothing to compare with, so nobody has to explain the amount.
        trip.reason, trip.reason_text = reason_of(c.ASK_REASONS, ask.reason, ask.reason_text, needed=not counted["missing"])
    else:
        trip.reason = trip.reason_text = ""
    for name in ("place", "origin", "work", "purpose", "start", "end"):
        setattr(trip, name, getattr(ask, name))
    trip.asked, trip.counted = ask.amount, min(counted["total"], c.MOST)
    trip.lines = {"da": str(sum((line[3] for line in counted["da"]), c.ZERO)), "fare": str(counted["fare"]), "hotel": str(counted["hotel"]),
                  "local": str(counted["local"]), "missing": counted["missing"]}
    trip.state, trip.asked_at, trip.reminded_at = c.ASKED, timezone.now(), None
    trip.holder, trip.next_holder, trip.next_amount = maker, None, None
    trip.save()
    gone = trip.travellers.exclude(person__in=ask.people)
    if trip.expenses.filter(Q(payer__in=gone.values("person")) | Q(for_rows__person__in=gone.values("person")), removed_at__isnull=True).exists():
        raise Refused("has_money")
    if trip.handovers.filter(Q(giver__in=gone.values("person")) | Q(receiver__in=gone.values("person")), state__in=(c.WAITING, c.YES)).exists():
        raise Refused("has_money")
    gone.delete()
    # Always in the order of the staff list: two requests that write the days of the same people never wait for each other.
    for order, person in sorted(enumerate(ask.people, 1), key=lambda pair: pair[1].pk):
        row, _ = Traveller.objects.get_or_create(trip=trip, person=person)
        row.state, row.order, row.rate, row.rate_for = c.IN, order, None, ""
        row.save()
        rates.set_rate(row, trip)
        row.day_rows.exclude(day__gte=trip.start, day__lte=trip.end).delete()
        give_days(trip, row, days_between(trip.start, trip.end), c.COUNTS)
    set_parts(trip)


def _said(trip):
    return {"amount": str(trip.asked), "start": str(trip.start), "end": str(trip.end), "people": trip.travellers.count(), "place": trip.place_id,
            "place_name": trip.place.name}


def _sent_before(maker, sent_id):
    return Trip.objects.filter(maker=maker, sent_id=sent_id[:40]).first()


@transaction.atomic
def ask(viewer, data, sent_id=""):
    """A new request. sent_id: the same form sent twice makes one trip."""
    maker = viewer.person
    if maker is None:
        raise Refused("not_yours")
    if sent_id:
        known = _sent_before(maker, sent_id)
        if known:
            return known

    def work():
        trip = Trip(number=next_number(data.start), maker=maker, holder=maker, sent_id=sent_id[:40])
        _write(trip, data, maker)
        note(trip, c.TEAM, "asked", viewer, **_said(trip))
        return trip
    try:
        return one_da_a_day(work)
    except IntegrityError as error:
        if "tr_trip_sent_once" in str(error):   # twice at the same moment
            return _sent_before(maker, sent_id)
        raise


@transaction.atomic
def ask_again(viewer, trip, version, data):
    """The request with changes: after a change was asked for, or while nobody has answered yet. The manager answers first again."""
    trip = lock_seen(trip, version, c.REQUEST)
    if viewer.person is None or viewer.person.pk != trip.maker_id:
        raise Refused("not_yours")

    def work():
        _write(trip, data, viewer.person)
        moved(trip, approved=None, approved_at=None, back_at=None)
        note(trip, c.TEAM, "asked_again", viewer, **_said(trip))
        return trip
    return one_da_a_day(work)


@transaction.atomic
def withdraw(viewer, trip, version):
    """The team does not need the trip any more, before it was approved."""
    trip = lock_seen(trip, version, c.REQUEST)
    if viewer.person is None or viewer.person.pk != trip.maker_id:
        raise Refused("not_yours")
    free_days(trip)
    moved(trip, c.WITHDRAWN)
    note(trip, c.TEAM, "withdrawn", viewer)
    return trip


# ---------------------------------------------------------------- answers

@transaction.atomic
def approve(viewer, trip, version):
    trip = lock_seen(trip, version, (c.ASKED,))
    role = allow(access.may_answer(viewer, trip))
    moved(trip, c.APPROVED if trip.asked else c.OPEN, approved=trip.asked, approved_at=timezone.now(), first_start=trip.start, first_end=trip.end)
    rates.fill(trip)
    note(trip, role, "approved", viewer, amount=str(trip.asked))
    return trip


@transaction.atomic
def ask_change(viewer, trip, version, reason, text=""):
    """Of a request: by the manager before the approval, by accounts after it and before any payment. It starts again with the
    manager. Of the expenses: see expenses.ask_fix."""
    trip = lock_seen(trip, version, (c.ASKED, c.APPROVED))
    role = allow(access.may_ask_change(viewer, trip))
    if trip.state == c.APPROVED and (role != c.ACCOUNTS or trip.money.filter(struck_at__isnull=True).exists()):
        raise Refused("state")
    reason, text = reason_of(c.NO_REASONS, reason, text)
    drop_extras(trip)
    moved(trip, c.CHANGE, back_at=timezone.now(), approved=None, approved_at=None, reminded_at=None)
    note(trip, role, "change_asked", viewer, reason=reason, text=text)
    return trip


@transaction.atomic
def reject(viewer, trip, version, reason, text=""):
    """By the manager, or by accounts after the manager approved and before any payment."""
    trip = lock_seen(trip, version, (c.ASKED, c.APPROVED))
    if trip.state == c.ASKED:
        role = allow(access.may_answer(viewer, trip))
    else:
        role = c.ACCOUNTS if access.acts_for_accounts(viewer, trip) else allow("")
        if trip.money.filter(struck_at__isnull=True).exists():
            raise Refused("state")
    reason, text = reason_of(c.NO_REASONS, reason, text)
    drop_extras(trip)
    free_days(trip)
    moved(trip, c.REJECTED, next_holder=None, next_amount=None)
    note(trip, role, "rejected", viewer, reason=reason, text=text)
    return trip


@transaction.atomic
def take_back(viewer, trip, version, reason, text=""):
    """An approval taken back. Before a payment the request ends; after it the whole advance has to come back or stays for the
    next trip, and nothing that was spent counts."""
    trip = lock_seen(trip, version, c.RUNNING)
    role = allow(access.may_take_back(viewer, trip))
    reason, text = reason_of(c.NO_REASONS, reason, text)
    paid = totals(trip).paid
    drop_extras(trip)
    free_days(trip)
    now = timezone.now()
    moved(trip, c.SETTLE if paid else c.ENDED, taken_back_at=now, checked_at=now if paid else None, next_holder=None, next_amount=None)
    note(trip, role, "taken_back", viewer, reason=reason, text=text, paid=str(paid))
    return trip


# ---------------------------------------------------------------- paying the advance

def kept_for(person, but=None):
    """Money this person kept from other trips, as far as it is not used yet: each line with what is `left` of it."""
    rows = Money.objects.filter(person=person, kind=c.KEPT, confirmed_at__isnull=False, struck_at__isnull=True).select_related("trip")
    return with_left(rows.exclude(trip=but) if but else rows)


def use_kept(viewer, trip, use, most, day):
    """Uses what the holder kept before, never more than `most`; what is over stays kept. Returns the sum. The lines are locked first
    and looked at after that: another trip may have used one, or accounts struck one out, a moment ago."""
    picked, used = {whole(one) for one in use}, c.ZERO
    if not picked:
        return used
    list(Money.objects.select_for_update().filter(pk__in=picked - {None}).order_by("pk"))
    rows = [row for row in kept_for(trip.holder, trip) if row.pk in picked]
    if len(rows) != len(picked):
        raise Refused("changed")
    for row in rows:
        part = min(row.left, most - used)
        if part > 0:
            Money.objects.create(trip=trip, kind=c.BROUGHT, person=trip.holder, amount=part, day=day, source=row, noted_by=viewer.login)
            used += part
    return used


@transaction.atomic
def pay(viewer, trip, version, amount, day, way, number="", reason="", text="", use=()):
    """Accounts marks what was paid: all of the approved amount, or a part of it with the reason. use: ids of money the holder
    kept from earlier trips, which fills what `amount` leaves and counts as paid."""
    trip = lock_seen(trip, version, (c.APPROVED, c.OPEN))
    if not access.acts_for_accounts(viewer, trip):
        raise Refused("not_yours")
    if day > timezone.localdate():
        raise Refused("day_ahead")
    amount, left = paise(amount), totals(trip).to_pay
    number = " ".join((number or "").split())[:60]
    if not left:
        raise Refused("nothing_to_pay")
    if not 0 <= amount <= left or use and amount == left:
        raise Refused("amount_most", amount=left)
    used = use_kept(viewer, trip, use, left - amount, day)
    if not amount + used:
        raise Refused("amount_most", amount=left)
    if amount and way not in dict(c.MONEY_WAYS):
        raise Refused("way")
    less = amount + used < left
    reason, text = reason_of(c.PAY_REASONS, reason, text, needed=less)
    if amount:
        Money.objects.create(trip=trip, kind=c.ADVANCE, person=trip.holder, amount=amount, day=day, way=way, number=number, reason=reason, note=text,
                             noted_by=viewer.login)
    moved(trip, c.OPEN)
    note(trip, c.ACCOUNTS, "paid", viewer, amount=str(amount), brought=str(used), day=str(day), way=way if amount else "", number=number,
         left=str(left - amount - used), reason=reason, text=text)
    return trip


@transaction.atomic
def strike(viewer, trip, version, pk, why):
    """A payment that was noted wrongly is struck out and stays readable. On a closed trip only that kept money came back later."""
    trip = lock_seen(trip, version, (c.OPEN, c.SENT, c.FIX, c.SETTLE, c.CLOSED))
    if not access.acts_for_accounts(viewer, trip):
        raise Refused("not_yours")
    why = " ".join((why or "").split())[:300]
    if not why:
        raise Refused("words")
    row = trip.money.select_for_update().filter(pk=whole(pk), struck_at__isnull=True).first()
    if row is None:
        raise Refused("changed")
    if trip.state == c.CLOSED and row.kind != c.LATER:
        raise Refused("state")
    if row.kind == c.KEPT and row.used_in.filter(struck_at__isnull=True).exists():
        raise Refused("kept_used")
    row.struck_at, row.struck_by, row.struck_why = timezone.now(), viewer.login, why
    row.save()
    back = trip.state == c.OPEN and trip.asked and not trip.money.filter(struck_at__isnull=True).exists()
    moved(trip, c.APPROVED if back else None)
    note(trip, c.ACCOUNTS, "struck", viewer, amount=str(row.amount), kind=row.kind, text=why)
    return close_when_even(trip, viewer, c.ACCOUNTS)


def close_when_even(trip, viewer, role):
    """Accounts has finished checking and nothing is left to give back or to pay: the trip closes by itself."""
    if trip.state == c.SETTLE and totals(trip).open == 0 and not trip.money.filter(kind=c.KEPT, confirmed_at__isnull=True, struck_at__isnull=True).exists():
        moved(trip, c.CLOSED, closed_at=timezone.now())
        note(trip, role, "closed", viewer)
    return trip


# ---------------------------------------------------------------- more or fewer days, one more person

def holder_only(viewer, trip):
    if not access.is_holder(viewer, trip):
        raise Refused("not_yours")


def drop_extras(trip):
    trip.extras.filter(state=c.WAITING).update(state=c.DROPPED, answered_at=timezone.now())
    trip.travellers.filter(state=c.WAITING).update(state=c.NOT_APPROVED)
    Day.objects.filter(traveller__trip=trip, state=c.WAITING).update(state=c.OFF)


def reach(trip):
    """The first and last day on which money may have been spent: also days that wait for an answer or were not approved, and
    those of the trip as it was first approved."""
    first = [trip.start] + [one for one in (trip.first_start,) if one]
    last = [trip.end] + [one for one in (trip.first_end,) if one]
    for row in trip.extras.filter(kind=c.DAYS).exclude(state=c.DROPPED):
        first.append(row.start)
        last.append(row.end)
    return min(first), max(last)


@transaction.atomic
def change_days(viewer, trip, version, start, end, reason="", text=""):
    """Fewer days are saved at once. More days wait for the manager; nobody needs a new advance. Returns (trip, extra or None)."""
    trip = lock_seen(trip, version, c.WRITING)
    holder_only(viewer, trip)
    if end < start:
        raise Refused("days_order")
    if (end - start).days + 1 > c.MOST_DAYS:
        raise Refused("days_many", n=c.MOST_DAYS)
    if (start, end) == (trip.start, trip.end):
        raise Refused("same_days")
    if start > trip.end or end < trip.start:
        raise Refused("other_days")
    longer = start < trip.start or end > trip.end
    if longer:
        reason, text = reason_of(c.LONGER_REASONS, reason, text)

    def work():
        waiting = trip.extras.filter(kind=c.DAYS, state=c.WAITING).first()
        if waiting:
            _close_days(trip, waiting, c.DROPPED)
        keep_start, keep_end = max(start, trip.start), min(end, trip.end)
        shorter = (keep_start, keep_end) != (trip.start, trip.end)
        if shorter:
            Day.objects.filter(traveller__trip=trip).exclude(day__gte=keep_start, day__lte=keep_end).delete()
            trip.start, trip.end = keep_start, keep_end
        extra = None
        if longer:
            extra = Extra.objects.create(trip=trip, kind=c.DAYS, start=start, end=end, reason=reason, reason_text=text)
            new = [day for day in days_between(start, end) if not trip.start <= day <= trip.end]
            for row in trip.travellers.filter(state=c.IN).order_by("person"):
                give_days(trip, row, new, c.WAITING)
        moved(trip)
        set_parts(trip)
        if shorter:
            note(trip, c.TEAM, "shorter", viewer, start=str(trip.start), end=str(trip.end))
        if longer:
            note(trip, c.TEAM, "days_asked", viewer, start=str(start), end=str(end), n=(end - start).days + 1 - trip.days, reason=reason, text=text)
        return trip, extra
    return one_da_a_day(work)


def _close_days(trip, extra, state):
    """What happens to the days that waited: counted, not approved, or gone with the question."""
    rows = Day.objects.filter(traveller__trip=trip, state=c.WAITING).exclude(day__gte=trip.start, day__lte=trip.end)
    if state == c.YES:
        rows.update(state=c.COUNTS)
        trip.start, trip.end = min(trip.start, extra.start), max(trip.end, extra.end)
        # Somebody who joined while the question waited has no rows for these days yet.
        for row in trip.travellers.filter(state=c.IN).order_by("person"):
            have = set(row.day_rows.values_list("day", flat=True))
            give_days(trip, row, [day for day in days_between(trip.start, trip.end) if day not in have], c.COUNTS)
    elif state == c.NO:
        rows.update(state=c.NOT_APPROVED)
    else:
        rows.delete()
    extra.state, extra.answered_at = state, timezone.now()
    extra.save()


@transaction.atomic
def drop_days(viewer, trip, version):
    """The team does not need the extra days after all."""
    trip = lock_seen(trip, version, c.WRITING)
    holder_only(viewer, trip)
    extra = trip.extras.filter(kind=c.DAYS, state=c.WAITING).first()
    if extra is None:
        raise Refused("changed")
    _close_days(trip, extra, c.DROPPED)
    moved(trip)
    note(trip, c.TEAM, "days_dropped", viewer)
    return trip


@transaction.atomic
def add_person(viewer, trip, version, person):
    """One more person joins; the manager answers."""
    trip = lock_seen(trip, version, c.WRITING)
    holder_only(viewer, trip)
    if not person.is_active:
        raise Refused("people")
    row = trip.travellers.filter(person=person).first()
    if row and row.state in (c.IN, c.WAITING):
        raise Refused("on_trip")
    if trip.travellers.filter(state__in=(c.IN, c.WAITING)).count() >= c.MOST_PEOPLE:
        raise Refused("people")

    def work():
        traveller = row or Traveller(trip=trip, person=person, order=trip.travellers.count() + 1)
        traveller.state = c.WAITING
        traveller.save()
        rates.set_rate(traveller, trip)
        give_days(trip, traveller, days_between(trip.start, trip.end), c.WAITING)
        Extra.objects.create(trip=trip, kind=c.PERSON, person=person)
        moved(trip)
        set_parts(trip)
        note(trip, c.TEAM, "person_asked", viewer, name=person.name)
        return trip
    return one_da_a_day(work)


@transaction.atomic
def answer_extra(viewer, trip, version, pk, yes, reason="", text=""):
    """More days or one more person: the manager of whoever asked for the trip, until accounts has finished."""
    trip = lock_seen(trip, version, c.RUNNING)
    extra = trip.extras.select_related("person").filter(pk=whole(pk), state=c.WAITING).first()
    if extra is None:
        raise Refused("changed")
    role = allow(access.may_answer(viewer, trip, extra.asked_at))
    if not yes:
        extra.answer_reason, extra.answer_text = reason_of(c.NO_REASONS, reason, text)
    return one_da_a_day(lambda: _answered(viewer, trip, extra, yes, role))


def _answered(viewer, trip, extra, yes, role):
    data = {"reason": extra.answer_reason, "text": extra.answer_text}
    if extra.kind == c.DAYS:
        data.update(n=(extra.end - extra.start).days + 1 - trip.days, start=str(extra.start), end=str(extra.end))
        _close_days(trip, extra, c.YES if yes else c.NO)
    else:
        row = trip.travellers.get(person=extra.person)
        row.state = c.IN if yes else c.NOT_APPROVED
        row.save()
        row.day_rows.filter(state=c.WAITING).update(state=c.COUNTS if yes else c.OFF)
        if yes:
            # Days that were approved for the others meanwhile.
            have = set(row.day_rows.values_list("day", flat=True))
            give_days(trip, row, [day for day in days_between(trip.start, trip.end) if day not in have], c.COUNTS)
            row.day_rows.exclude(day__gte=trip.start, day__lte=trip.end).delete()
        extra.state, extra.answered_at = (c.YES if yes else c.NO), timezone.now()
        extra.save()
        data["name"] = extra.person.name
    moved(trip)
    set_parts(trip)
    note(trip, role, ("days_" if extra.kind == c.DAYS else "person_") + ("yes" if yes else "no"), viewer, **data)
    return trip


@transaction.atomic
def set_day(viewer, trip, person, day, on):
    """Takes a day out of somebody's DA, or puts it back: the person themselves or the holder. A day that counts on another trip
    of this person moves here only while that trip is still open to changes, and only the person themselves may move it."""
    counted = Day.objects.filter(person=person, day=day, state__in=(c.COUNTS, c.WAITING)).values("traveller__trip_id")
    # Both trips change, so both are locked, the older one first: two people who move days the other way round never block each other.
    held = {one.pk: one for one in Trip.objects.select_for_update().filter(Q(pk=trip.pk) | Q(pk__in=counted)).order_by("pk")}
    trip = lock(trip, None, c.WRITING)
    if viewer.person is None or viewer.person.pk not in (person.pk, trip.holder_id):
        raise Refused("not_yours")
    row = Day.objects.filter(traveller__trip=trip, traveller__state=c.IN, person=person, day=day).first()
    if row is None or row.state not in (c.COUNTS, c.OFF) or not trip.start <= day <= trip.end:
        raise Refused("changed")

    def work():
        if on:
            other = Day.objects.select_related("traveller__trip").filter(person=person, day=day, state__in=(c.COUNTS, c.WAITING)).exclude(pk=row.pk).first()
            if other:
                there = held.get(other.traveller.trip_id)
                if other.state != c.COUNTS or there is None or there.state not in c.WRITING + c.REQUEST:
                    raise Refused("day_taken")
                if viewer.person.pk != person.pk:
                    raise Refused("not_yours")
                Day.objects.filter(pk=other.pk).update(state=c.OFF)
                moved(there)
                note(there, c.TEAM, "day_moved", viewer, name=person.name, day=str(day), number=trip.number)
        row.state = c.COUNTS if on else c.OFF
        row.save()
        moved(trip)
        note(trip, c.TEAM, "day_on" if on else "day_off", viewer, name=person.name, day=str(day))
        return trip
    return one_da_a_day(work)


@transaction.atomic
def take_off(viewer, trip, version, person):
    """Somebody did not come after all. Not possible once they paid or got money."""
    trip = lock_seen(trip, version, c.WRITING)
    holder_only(viewer, trip)
    row = trip.travellers.filter(person=person, state=c.IN).first()
    if row is None or person.pk == trip.holder_id:
        raise Refused("changed")
    if trip.expenses.filter(payer=person, removed_at__isnull=True).exists() or trip.handovers.filter(
            Q(giver=person) | Q(receiver=person), state__in=(c.WAITING, c.YES)).exists():
        raise Refused("has_money")
    if trip.money.filter(person=person, struck_at__isnull=True).exists():      # had the advance before it was passed on
        raise Refused("has_money")
    for one in trip.expenses.filter(removed_at__isnull=True, for_rows__person=person).distinct():
        if one.for_rows.count() == 1:
            raise Refused("has_money")
        if one.state == c.ACCEPTED:
            raise Refused("has_money")
        one.for_rows.filter(person=person).delete()
        one.version += 1
        one.save()
    row.state = c.LEFT
    row.save()
    row.day_rows.update(state=c.OFF)
    if trip.next_holder_id == person.pk:
        trip.next_holder = trip.next_amount = None
    moved(trip)
    note(trip, c.TEAM, "person_off", viewer, name=person.name)
    return trip


# ---------------------------------------------------------------- money inside the team, and another holder

@transaction.atomic
def hand_over(viewer, trip, giver, receiver, amount):
    """"I gave ₹2,820 to Rohit", or "Rohit gave me ₹200 back". The other one of the two says yes."""
    trip = lock(trip, None, (c.OPEN, c.SENT, c.FIX, c.SETTLE))
    amount = paise(amount)
    own = set(trip.travellers.filter(state=c.IN).values_list("person_id", flat=True))
    if viewer.person is None or viewer.person.pk not in (giver.pk, receiver.pk) or giver.pk == receiver.pk or not {giver.pk, receiver.pk} <= own:
        raise Refused("not_yours")
    if trip.holder_id not in (giver.pk, receiver.pk):
        raise Refused("not_yours")
    if not 0 < amount <= c.MOST:
        raise Refused("amount")
    if trip.handovers.filter(giver=giver, receiver=receiver, state=c.WAITING).exists():
        raise Refused("already_waits")
    row = Handover.objects.create(trip=trip, giver=giver, receiver=receiver, amount=amount, noted_by=viewer.person)
    note(trip, c.TEAM, "handed", viewer, amount=str(amount), giver=giver.name, receiver=receiver.name)
    return row


@transaction.atomic
def answer_handover(viewer, trip, pk, yes):
    trip = lock(trip, None, (c.OPEN, c.SENT, c.FIX, c.SETTLE, c.CLOSED))
    row = trip.handovers.select_related("giver", "receiver").filter(pk=whole(pk), state=c.WAITING).first()
    if row is None:
        raise Refused("changed")
    me = viewer.person.pk if viewer.person else None
    if me == row.noted_by_id and not yes:
        row.state = c.DROPPED            # whoever noted it takes it back
    elif me in (row.giver_id, row.receiver_id) and me != row.noted_by_id:
        row.state = c.YES if yes else c.NO
    else:
        raise Refused("not_yours")
    row.answered_at = timezone.now()
    row.save()
    note(trip, c.TEAM, "handed_" + row.state, viewer, amount=str(row.amount), giver=row.giver.name, receiver=row.receiver.name)
    return row


@transaction.atomic
def pass_on(viewer, trip, version, person, amount):
    """The holder cannot finish: accounts names another person of the trip, who says yes and takes over the money named here.
    Naming the holder again takes the question back, for somebody who never answers."""
    trip = lock_seen(trip, version, c.RUNNING)
    if not access.acts_for_accounts(viewer, trip):
        raise Refused("not_yours")
    if person.pk == trip.holder_id and trip.next_holder_id:
        asked = trip.next_holder.name
        moved(trip, next_holder=None, next_amount=None)
        note(trip, c.ACCOUNTS, "pass_no", viewer, name=asked)
        return trip
    amount = paise(amount)
    if person.pk == trip.holder_id or not trip.travellers.filter(person=person, state=c.IN).exists():
        raise Refused("people")
    if not 0 <= amount <= c.MOST:
        raise Refused("amount")
    moved(trip, next_holder=person, next_amount=amount)
    note(trip, c.ACCOUNTS, "pass_asked", viewer, name=person.name, amount=str(amount))
    return trip


@transaction.atomic
def answer_pass(viewer, trip, yes):
    """Also while accounts is checking: it cannot finish before this is answered."""
    trip = lock(trip, None, c.RUNNING)
    if viewer.person is None or viewer.person.pk != trip.next_holder_id:
        raise Refused("not_yours")
    old, amount = trip.holder, trip.next_amount or c.ZERO
    if yes:
        if amount:
            Handover.objects.create(trip=trip, giver=old, receiver=viewer.person, amount=amount, state=c.YES, noted_by=old, answered_at=timezone.now())
        moved(trip, holder=viewer.person, next_holder=None, next_amount=None)
        note(trip, c.TEAM, "passed", viewer, name=viewer.person.name, amount=str(amount))
    else:
        moved(trip, next_holder=None, next_amount=None)
        note(trip, c.TEAM, "pass_no", viewer, name=viewer.person.name)
    return trip


# ---------------------------------------------------------------- by itself

def closes_at(trip):
    """When a request without an answer, or without the change that was asked for, closes by itself."""
    if trip.state not in c.REQUEST:
        return None
    return (trip.back_at if trip.state == c.CHANGE and trip.back_at else trip.asked_at) + ONE * Setup.get().close_days


@transaction.atomic
def lapse(trip):
    trip = lock(trip, None, c.REQUEST)
    if timezone.now() < closes_at(trip):
        raise Refused("state")
    free_days(trip)
    moved(trip, c.LAPSED)
    note(trip, c.SYSTEM, "lapsed", days=Setup.get().close_days)
    return trip


def due_day(trip):
    """The last day for sending the expenses: so many working days after the trip."""
    setup, day = Setup.get(), trip.end
    left = setup.due_days
    while left:
        day += ONE
        if day.weekday() < (6 if setup.saturday_works else 5):
            left -= 1
    return day
