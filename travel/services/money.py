"""Every sum of a trip, and what is left of money that was kept, worked out in one place from what is stored. Nothing here is rounded
to rupees: amounts are in paise."""

from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db.models import Sum

from travel import constants as c
from travel.models import Money
from travel.services.refused import Refused

PAISA = Decimal("0.01")


def paise(amount):
    try:
        found = Decimal(amount).quantize(PAISA, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise Refused("amount")
    if not found.is_finite():
        raise Refused("amount")
    return found


def shares(amount, people):
    """{person id: part}. Equal parts that add up to the amount exactly; a paisa left over goes to the first ones."""
    people = list(people)
    if not people:
        return {}
    whole = int(paise(amount) * 100)
    each, over = divmod(whole, len(people))
    return {one: Decimal(each + (place < over)) / 100 for place, one in enumerate(people)}


class Line:
    """One person of the trip."""

    def __init__(self, person, traveller=None):
        self.person, self.traveller = person, traveller
        self.days, self.waiting_days = Decimal(0), 0
        self.rate = traveller.rate if traveller else None
        self.da = self.paid = self.shared = self.got = self.gave = self.from_shelter = self.to_shelter = c.ZERO
        self.by_head = OrderedDict()

    @property
    def due(self):
        """What the person should have in the end: their DA and what they paid."""
        return self.da + self.paid

    @property
    def hand(self):
        return self.from_shelter - self.to_shelter + self.got - self.gave

    @property
    def left(self):
        """Above zero: still has money of Shelter or of the team. Below: still gets some."""
        return self.hand - self.due

    @property
    def cost(self):
        """For the reports: own DA and an equal part of everything that was for them."""
        return self.da + self.shared


class Totals:
    def __init__(self, trip):
        self.trip = trip
        # Nothing came of it: no DA and no expense counts.
        void = trip.taken_back_at is not None or trip.state in c.DEAD
        self.lines = OrderedDict()
        for row in trip.travellers.select_related("person").prefetch_related("day_rows"):
            line = self.lines[row.person_id] = Line(row.person, row)
            if row.state != c.IN:
                continue
            for day in row.day_rows.all():
                if day.state == c.COUNTS:
                    line.days += Decimal(day.part) / 100
                elif day.state == c.WAITING:
                    line.waiting_days += 1
            if not void:
                line.da = paise((row.rate or 0) * line.days)
        self.expenses = list(trip.expenses.filter(removed_at__isnull=True).select_related("payer").prefetch_related("for_rows", "files"))
        self.by_head = OrderedDict((code, c.ZERO) for code, _ in c.HEADS)
        self.claimed = self.refused = self.accepted = self.expenses_sum = self.no_bill = c.ZERO
        for one in self.expenses:
            self.claimed += one.amount
            if not one.has_bill:
                self.no_bill += one.amount
            if one.state == c.REFUSED:
                self.refused += one.amount
            if one.state == c.REFUSED or void:
                continue
            if one.state == c.ACCEPTED:
                self.accepted += one.amount
            self.expenses_sum += one.amount
            self.by_head[one.head] += one.amount
            self.line(one.payer).paid += one.amount
            people = {row.person_id: row for row in one.for_rows.all()}
            for person_id, part in shares(one.amount, people or [one.payer_id]).items():
                line = self.lines.get(person_id) or self.line(one.payer)
                line.shared += part
                line.by_head[one.head] = line.by_head.get(one.head, c.ZERO) + part
        self.da = sum((line.da for line in self.lines.values()), c.ZERO)
        self.by_head[c.DA] = self.da
        self.money = list(trip.money.filter(struck_at__isnull=True).select_related("person", "source__trip"))
        self.paid = self.given_back = self.to_staff = self.pending = c.ZERO
        for row in self.money:
            if row.kind == c.LATER:
                continue        # the trip was settled when the money was kept
            line = self.line(row.person)
            if row.kind in (c.ADVANCE, c.BROUGHT):
                self.paid += row.amount
                line.from_shelter += row.amount
            elif row.kind == c.TO_STAFF:
                self.to_staff += row.amount
                line.from_shelter += row.amount
            elif row.kind == c.KEPT and row.confirmed_at is None:
                self.pending += row.amount
            else:
                self.given_back += row.amount
                # Money kept by somebody else of the team leaves the holder's hand.
                (self.lines.get(trip.holder_id) or line).to_shelter += row.amount
        self.handovers = list(trip.handovers.select_related("giver", "receiver"))
        for row in self.handovers:
            if row.state == c.YES:
                self.line(row.giver).gave += row.amount
                self.line(row.receiver).got += row.amount

    def line(self, person):
        if person.pk not in self.lines:
            self.lines[person.pk] = Line(person)
        return self.lines[person.pk]

    @property
    def spent(self):
        """Everything that was not rejected: what the trip cost."""
        return self.expenses_sum + self.da

    @property
    def balance(self):
        """Advance and money kept from before, minus what was spent. Above zero: to give back."""
        return self.paid - self.spent

    @property
    def open(self):
        """What of the balance is not settled yet."""
        return self.balance - self.given_back + self.to_staff

    @property
    def to_pay(self):
        """Approved and not paid yet."""
        if self.trip.state not in (c.APPROVED, c.OPEN) or self.trip.approved is None:
            return c.ZERO
        return max(self.trip.approved - self.paid, c.ZERO)

    @property
    def without_rate(self):
        return [line.person for line in self.lines.values() if line.traveller and line.traveller.state == c.IN and line.rate is None and line.days]

    @property
    def team(self):
        """The people who are on the trip, and whoever else money stands for, so that their lines add up to the trip."""
        return [line for line in self.lines.values() if line.traveller and line.traveller.state == c.IN or line.hand or line.paid or line.shared]


def totals(trip):
    return Totals(trip)


def with_left(rows, until=None):
    """The lines of kept money among these that still have something. Each gets `left`: what no later trip used and nobody gave back
    (until: up to this day)."""
    rows = list(rows)
    used = Money.objects.filter(source__in=rows, struck_at__isnull=True).order_by()
    used = dict((used.filter(day__lte=until) if until else used).values_list("source").annotate(Sum("amount")))
    for row in rows:
        row.left = row.amount - used.get(row.pk, c.ZERO)
    return [row for row in rows if row.left > 0]


def uses_of(row):
    """What became of a line of kept money, the oldest first."""
    return list(row.used_in.filter(struck_at__isnull=True).select_related("trip"))
