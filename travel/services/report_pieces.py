"""What lies under every report: many trips at once, the filters, and the pieces that the totals are made of.

Everything that was spent becomes a list of pieces (pieces_of): one for each expense, for the DA of each person, and for each
correction of a finished trip. All reports about cost only add these pieces up in another order, so their totals are the same
for the same filters. The sums of a trip itself come from money.Totals; totals_of() loads many trips with a few queries.

Accepted is what accounts has finished checking. Trips that are still being checked come in only when they are asked for, as
waiting, and are never part of an accepted total. When an approval was taken back nothing of the trip counts as spent. A
correction counts on its own day, so it changes no older period.
"""

import datetime
from collections import OrderedDict, defaultdict
from urllib.parse import urlencode

from django.db.models import Q
from django.utils import timezone

from travel import access
from travel import constants as c
from travel.models import Correction, Expense, ForWhom, Handover, Money, Place, Traveller, Work
from travel.services.money import paise, shares, totals

ONE = datetime.timedelta(days=1)
LAST_DAY, EXPENSE_DAY = "trip", "day"          # which date counts
WITHOUT = "-"                                  # a filter: trips without a project or donor
ACCEPTED, WAITING, REJECTED, GONE = "accepted", "waiting", "rejected", "gone"   # gone: the approval was taken back
EXPENSE, DA, CORRECTION = "expense", "da", "correction"
OPEN_KINDS = ("advances", "settle", "papers", "kept")   # reports of what is open today: every date, until dates are picked
AS_ON = ("advances", "kept")                   # of these, what was open on another day can be asked too


# ---------------------------------------------------------------- many trips at once

class _Rows(list):
    """Rows that are loaded already, for the few questions that money.Totals asks."""

    def select_related(self, *names):
        return self

    prefetch_related = select_related

    def filter(self, **asked):
        found = self
        for name, wanted in asked.items():
            field, _, how = name.partition("__")
            if how not in ("", "isnull"):
                raise ValueError("Not known here: {}".format(name))
            found = [row for row in found if (getattr(row, field) is None if how else getattr(row, field)) == wanted]
        return _Rows(found)


class _Ready:
    """A trip together with its rows."""

    def __init__(self, trip, loaded):
        self._trip = trip
        for name, rows in loaded.items():
            setattr(self, name, rows[trip.pk])

    def __getattr__(self, name):
        return getattr(self._trip, name)


def _by_trip(rows):
    found = defaultdict(_Rows)
    for row in rows:
        found[row.trip_id].append(row)
    return found


def totals_of(trips):
    """{id of the trip: its money.Totals}. The same sums as totals(trip), with as many queries for one trip as for a thousand."""
    trips = list(trips)
    mine = {"trip__in": [trip.pk for trip in trips]}
    loaded = {
        "travellers": _by_trip(Traveller.objects.filter(**mine).select_related("person").prefetch_related("day_rows")),
        "expenses": _by_trip(Expense.objects.filter(**mine).select_related("payer").prefetch_related("for_rows")),
        "money": _by_trip(Money.objects.filter(**mine).select_related("person", "source__trip")),
        "handovers": _by_trip(Handover.objects.filter(**mine).select_related("giver", "receiver")),
    }
    found = OrderedDict()
    for trip in trips:
        found[trip.pk] = totals(_Ready(trip, loaded))
        found[trip.pk].trip = trip
    return found


# ---------------------------------------------------------------- filters

def plain(text):
    return " ".join((text or "").split())


def year_of(day):
    """First and last day of the financial year, April to March."""
    first = day.year if day.month > 3 else day.year - 1
    return datetime.date(first, 4, 1), datetime.date(first + 1, 3, 31)


def month_of(day):
    first = day.replace(day=1)
    return first, (first + 31 * ONE).replace(day=1) - ONE


def _called(model, field, text):
    """Ids of the rows with this text, also where it was typed with other capitals or spaces: the reports add them together."""
    return [pk for pk, own in model.objects.values_list("pk", field) if plain(own).casefold() == plain(text).casefold()]


class Filters:
    """What was picked. Dates that were never picked are this financial year, and every date for what is open today."""

    def __init__(self, first=None, last=None, picked=False, by=LAST_DAY, person=None, city=None, work=None, project="", donor="",
                 waiting=False, closed=False, on=None):
        if first and last and first > last:
            first, last = last, first
        if not picked:
            first, last = year_of(timezone.localdate())
        self.first, self.last, self.picked, self.by = first, last, picked, by
        self.person, self.city, self.work, self.project, self.donor = person, city, work, project, donor
        self.waiting, self.closed = waiting, closed
        self.on = on if on and on < timezone.localdate() else None      # the position on an earlier day; None: today

    def dates(self, kind=""):
        return (None, None) if kind in OPEN_KINDS and not self.picked else (self.first, self.last)

    def query(self, **changes):
        """The address of the same filters with these changes, without what is as usual."""
        found = OrderedDict()
        if self.picked:
            found["from"], found["to"] = self.first or "", self.last or ""
        for name in ("person", "city", "work", "project", "donor"):
            found[name] = getattr(self, name)
        found["by"] = self.by if self.by != LAST_DAY else ""
        found["waiting"], found["closed"], found["on"] = self.waiting and 1, self.closed and 1, self.on
        found.update(changes)
        return urlencode([(name, value) for name, value in found.items() if value or name in ("from", "to")])

    def of_trip(self, start=""):
        """Q for the city, work, project and donor. start: "trip__" for rows that hang on a trip."""
        found = Q()
        if self.city:
            name = Place.objects.filter(pk=self.city).values_list("name", flat=True).first()
            found &= Q(**{start + "place__in": _called(Place, "name", name) if name else []})
        if self.work:
            found &= Q(**{start + "work": self.work})
        for name in ("project", "donor"):
            value = getattr(self, name)
            if value:
                works = Q(**{start + "work__in": _called(Work, name, "" if value == WITHOUT else value)})
                found &= works | Q(**{start + "work__isnull": True}) if value == WITHOUT else works
        return found


def chosen(query):
    """Filters from an address. What makes no sense counts as not picked."""
    def day(name):
        try:
            found = datetime.datetime.strptime(query.get(name, ""), "%Y-%m-%d").date()
        except ValueError:
            return None
        return found if 2000 <= found.year < 2100 else None

    def number(name):
        value = query.get(name, "")
        return int(value) if value.isdecimal() and len(value) < 10 else None

    found = {name: number(name) for name in ("person", "city", "work")}
    found.update({name: query.get(name, "").replace("\0", "").strip()[:140] for name in ("project", "donor")})
    return Filters(day("from"), day("to"), "from" in query or "to" in query, EXPENSE_DAY if query.get("by") == EXPENSE_DAY else LAST_DAY,
                   waiting=query.get("waiting") == "1", closed=query.get("closed") == "1", on=day("on"), **found)


def between(field, first, last):
    found = Q()
    if first:
        found &= Q(**{field + "__gte": first})
    if last:
        found &= Q(**{field + "__lte": last})
    return found


def inside(day, first, last):
    return (first is None or day >= first) and (last is None or day <= last)


def with_person(person):
    """Trips on which something can count for this person."""
    return (access.on_trip(person) | Q(pk__in=Correction.objects.filter(person=person).values("trip"))
            | Q(pk__in=Expense.objects.filter(payer=person, removed_at__isnull=True).values("trip"))
            | Q(pk__in=ForWhom.objects.filter(person=person, expense__removed_at__isnull=True).values("expense__trip")))


# ---------------------------------------------------------------- the pieces

class Piece:
    """One line of what a trip cost. counts: the day it counts on. parts: {person id: their part}. whole: all of it; amount: all
    of it, or the part of the person who was picked."""

    def __init__(self, trip, kind, label, day, counts, head, payer, whole, status, parts, expense=None, days=0, note=""):
        self.trip, self.kind, self.label, self.head, self.payer = trip, kind, label, head, payer
        self.day, self.counts = day, counts
        self.whole = self.amount = whole
        self.status, self.parts, self.expense, self.days, self.note = status, parts, expense, days, note

    @property
    def without_bill(self):
        return self.expense is not None and not self.expense.has_bill


def counted_days(line):
    """[(day, percent)] of the DA of one person."""
    if line.traveller is None or line.traveller.state != c.IN:
        return []
    return [(row.day, row.part) for row in line.traveller.day_rows.all() if row.state == c.COUNTS]


def _da_pieces(trip, line, by, first, last, status):
    """The DA of one person: one piece on the last day of the trip, or one for each month when the day itself counts. Parts of a
    paisa go to the next day, so the days always add up to the DA of the trip."""
    days = counted_days(line)
    if not line.da:
        return []
    if by == LAST_DAY:
        return [Piece(trip, DA, "DA", trip.start, trip.end, c.DA, line.person, line.da, status, {line.person.pk: line.da},
                      days=len(days))]
    found, gone, before = OrderedDict(), c.ZERO, c.ZERO
    for day, part in days:
        gone += part
        now = paise(line.rate * gone / 100)
        if inside(day, first, last):
            month = found.setdefault((day.year, day.month), [day, c.ZERO, 0])
            month[1] += now - before
            month[2] += 1
        before = now
    return [Piece(trip, DA, "DA", day, day, c.DA, line.person, amount, status, {line.person.pk: amount}, days=count)
            for day, amount, count in found.values() if amount]


def _parts(expense, found):
    """Who the expense was for, as money.Totals divides it: somebody who is not on the trip any more leaves their part to the payer."""
    parts = OrderedDict()
    for person, part in shares(expense.amount, [row.person_id for row in expense.for_rows.all()] or [expense.payer_id]).items():
        person = person if person in found.lines else expense.payer_id
        parts[person] = parts.get(person, c.ZERO) + part
    return parts


def pieces_of(found, by=LAST_DAY, first=None, last=None):
    """Everything that one trip cost, and what was rejected. found: its money.Totals. Without its corrections."""
    trip = found.trip
    status = ACCEPTED if trip.state in c.DONE else WAITING
    pieces = []
    for one in found.expenses:
        own = REJECTED if one.state == c.REFUSED else GONE if trip.taken_back_at or trip.state in c.DEAD else status
        counts = trip.end if by == LAST_DAY else one.day
        pieces.append(Piece(trip, EXPENSE, one.label, one.day, counts, one.head, one.payer, one.amount, own, _parts(one, found), one))
    for line in found.lines.values():
        pieces += _da_pieces(trip, line, by, first, last, status)
    return [one for one in pieces if inside(one.counts, first, last)]


def correction_piece(row):
    return Piece(row.trip, CORRECTION, "K{}".format(row.pk), row.day, row.day, row.head, row.person, row.amount, ACCEPTED,
                 {row.person_id: row.amount}, note=row.reason)


class Sums:
    """What some pieces add up to."""

    def __init__(self, pieces=()):
        self.accepted = self.waiting = self.rejected = self.no_bill = c.ZERO
        self.by_head, self.trips, self.count = defaultdict(lambda: c.ZERO), set(), 0
        for one in pieces:
            self.add(one, one.amount)

    def add(self, piece, amount):
        if piece.status == ACCEPTED:
            self.accepted += amount
            self.by_head[piece.head] += amount
            self.no_bill += amount if piece.without_bill else c.ZERO
            self.count += 1
            if piece.kind != CORRECTION:
                self.trips.add(piece.trip.pk)
        elif piece.status == WAITING:
            self.waiting += amount
        elif piece.status == REJECTED:
            self.rejected += amount
