"""Random trips against a calculation of their own: what Totals says has to be what a plain reading of the plan gives.

The second calculation below (Book) uses nothing of travel/services: it only remembers what the test did, and adds it up the long way.
"""

import random
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from travel import access
from travel import constants as c
from travel.models import Money, Rate, Setup
from travel.services import expenses, settling, trips
from travel.services.money import shares, totals
from travel.services.refused import Refused
from travel.tests.support import ONE, Case

TRIPS = 300
RATES = ("500", "550", "333.33", "412.50", "0", "99.99")
POOL = ("kavya", "rohit", "meena", "deepak")


def round_paisa(amount):
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Book:
    """Notes of one trip on paper."""

    def __init__(self, edge):
        self.edge, self.start, self.end = edge, None, None
        self.rate, self.out = {}, {}                  # person: DA a day; person: days that are not theirs
        self.bills = []                               # [payer, amount, people, "new" / "yes" / "no"]
        self.from_shelter, self.to_shelter = {}, {}   # person: money
        self.given = []                               # (giver, receiver, amount)

    def da(self, one):
        day, parts = self.start, 0
        while day <= self.end:
            if day not in self.out[one]:
                parts += self.edge if day in (self.start, self.end) else 100
            day += ONE
        return round_paisa(self.rate[one] * parts / 100)

    def paid_bills(self, one):
        return sum((amount for payer, amount, _, state in self.bills if payer == one and state != "no"), Decimal(0))

    def spent(self):
        return sum((self.da(one) + self.paid_bills(one) for one in self.rate), Decimal(0))

    def advance(self):
        return sum(self.from_shelter.values(), Decimal(0))

    def balance(self):
        """Advance and money from before, minus what was spent; what went back or was paid since is taken off."""
        return self.advance() - sum(self.to_shelter.values(), Decimal(0)) - self.spent()

    def left(self, one):
        hand = self.from_shelter.get(one, 0) - self.to_shelter.get(one, 0)
        hand += sum(amount for _, receiver, amount in self.given if receiver == one) - sum(amount for giver, _, amount in self.given if giver == one)
        return hand - self.da(one) - self.paid_bills(one)


def add(where, one, amount):
    where[one] = where.get(one, Decimal(0)) + amount


class RandomTrips(Case):
    def setUp(self):
        super().setUp()
        self.setup = Setup.objects.create()

    def compare(self, trip, book, why):
        """Every sum of the trip against the paper."""
        found = totals(self.fresh(trip))
        lines = {self.key_of(line.person): line for line in found.lines.values()}
        self.assertEqual(found.spent, book.spent(), why)
        self.assertEqual(found.open, book.balance(), why)
        for one in book.rate:
            self.assertEqual((lines[one].da, lines[one].paid, lines[one].left), (book.da(one), book.paid_bills(one), book.left(one)), (why, one))
        self.assertEqual(sum(line.da + line.paid for line in lines.values()), found.spent, why)
        self.assertEqual(sum(line.cost for line in lines.values()), found.spent, why)
        self.assertEqual(sum(line.left for line in lines.values()), found.open, why)
        self.assertEqual(sum(found.by_head.values()), found.spent, why)
        for line in lines.values():
            self.assertEqual(sum(line.by_head.values(), Decimal(0)), line.shared, why)
        self.assertEqual({line.person.pk for line in found.team} >= {line.person.pk for line in lines.values() if line.left or line.cost}, True, why)
        return found

    def amount(self, dice, most):
        return Decimal(dice.randint(1, most * 100)) / 100 if dice.random() < .5 else Decimal(dice.randint(1, most))

    def one_trip(self, seed):
        dice = random.Random(seed)
        why = "seed {}".format(seed)
        self.setup.edge_day = dice.choice((100, 100, 50, 75, 33))
        self.setup.save()
        for one in POOL:
            Rate.objects.create(kind=c.DA, person=self.people[one], amount=Decimal(dice.choice(RATES)), starts=self.today - ONE * 50)
        team = dice.sample(POOL, dice.randint(1, 4))
        maker, others = team[0], team[1:]
        days = dice.randint(1, 7)
        end = self.today - ONE * dice.randint(2, 5)
        book = Book(self.setup.edge_day)
        book.start, book.end = end - ONE * (days - 1), end
        asked = self.amount(dice, 20000) if dice.random() < .9 else Decimal(0)
        trip = trips.ask(self.as_(maker), trips.Ask(self.nagpur, book.start, end, [self.people[one] for one in others], asked, work=self.work,
                                                    reason="more_travel"))
        answers = self.as_(self.key_of(access.chain(trip)[0]))
        trip = trips.approve(answers, trip, trip.version)
        for row in trip.travellers.select_related("person"):
            one = self.key_of(row.person)
            book.rate[one], book.out[one] = row.rate, set()
            self.assertEqual(row.rate, Rate.objects.get(person=row.person).amount)
        self.pay_in_parts(dice, trip, book, maker, asked)
        for _ in range(dice.randint(0, 7)):
            self.something(dice, self.fresh(trip), book, team, maker, answers)
            self.compare(trip, book, why)
        trip = self.fresh(trip)
        trip = expenses.send(self.as_(maker), trip, trip.version)
        for one, bill in zip(trip.expenses.filter(removed_at__isnull=True), book.bills):
            yes = dice.random() < .8
            bill[3] = "yes" if yes else "no"
            expenses.judge(self.as_("gauri"), one, one.version, yes, "" if yes else "no_match")
        trip = self.fresh(trip)
        trip = settling.finish(self.as_("gauri"), trip, trip.version)
        self.compare(trip, book, why)
        return self.settle_all(dice, trip, book, team, maker, why), book

    def pay_in_parts(self, dice, trip, book, maker, asked):
        left = asked
        while left and dice.random() < .8:
            part = left if dice.random() < .5 else min(left, self.amount(dice, 5000))
            trip = self.fresh(trip)
            trips.pay(self.as_("gauri"), trip, trip.version, part, self.today, c.BANK, reason="" if part == left else "part_now")
            add(book.from_shelter, maker, part)
            left -= part
        rows = list(trip.money.filter(struck_at__isnull=True))
        if rows and dice.random() < .2:
            row = dice.choice(rows)
            trip = self.fresh(trip)
            trips.strike(self.as_("gauri"), trip, trip.version, row.pk, "Typed wrongly")
            add(book.from_shelter, maker, -row.amount)

    def something(self, dice, trip, book, team, maker, answers):
        """One thing that happens on the way."""
        what = dice.choice(("bill", "bill", "bill", "day", "longer", "shorter", "give", "remove"))
        if what == "bill":
            payer, people = dice.choice(team), dice.sample(team, dice.randint(1, len(team)))
            amount, head = self.amount(dice, 3000), dice.choice(c.EXPENSE_HEADS)
            draft = expenses.Draft(head, amount, trip.start, [self.people[one] for one in people], what=c.WHATS[head][0], give=c.PASTE)
            expenses.save(self.as_(payer), trip, draft, sure=True)
            book.bills.append([payer, amount, people, "new"])
        elif what == "day":
            one, day = dice.choice(team), trip.start + ONE * dice.randint(0, trip.days - 1)
            on = day in book.out[one]
            trips.set_day(self.as_(dice.choice((one, maker))), trip, self.people[one], day, on)
            (book.out[one].discard if on else book.out[one].add)(day)
        elif what == "longer":
            start, end = trip.start - ONE * dice.randint(0, 2), min(trip.end + ONE * dice.randint(0, 2), self.today)
            if (start, end) == (trip.start, trip.end):
                return
            trip, extra = trips.change_days(self.as_(maker), trip, trip.version, start, end, "no_ticket")
            yes = dice.random() < .7
            trips.answer_extra(answers, trip, trip.version, extra.pk, yes, "" if yes else "dates")
            if yes:
                book.start, book.end = start, end
        elif what == "shorter" and trip.days > 1:
            book.start, book.end = trip.start + ONE * dice.randint(0, 1), trip.end
            if book.start == trip.start:
                book.end -= ONE
            trips.change_days(self.as_(maker), trip, trip.version, book.start, book.end)
            for days in book.out.values():
                days.intersection_update(day for day in set(days) if book.start <= day <= book.end)
        elif what == "give" and len(team) > 1 and trip.state == c.OPEN:
            other, amount = dice.choice(team[1:]), self.amount(dice, 2000)
            giver, receiver = (maker, other) if dice.random() < .8 else (other, maker)
            row = trips.hand_over(self.as_(giver), trip, self.people[giver], self.people[receiver], amount)
            yes = dice.random() < .8
            trips.answer_handover(self.as_(receiver), trip, row.pk, yes)
            if yes:
                book.given.append((giver, receiver, amount))
        elif what == "remove" and book.bills:
            place = dice.randrange(len(book.bills))
            one = list(trip.expenses.filter(removed_at__isnull=True))[place]
            expenses.remove(self.as_(book.bills[place][0]), one, one.version)
            del book.bills[place]

    def settle_all(self, dice, trip, book, team, maker, why):
        who = self.as_("gauri")
        while book.balance():
            left = book.balance()
            part = abs(left) if dice.random() < .5 else min(abs(left), self.amount(dice, 4000))
            with self.assertRaises(Refused, msg=why), transaction.atomic():
                settling.settle(who, trip, trip.version, c.BACK if left > 0 else c.TO_STAFF, abs(left) + Decimal("0.01"), self.today, c.UPI)
            self.assertEqual(trip.state, c.SETTLE, why)
            if left < 0:
                one = dice.choice(team)
                trip = settling.settle(who, trip, trip.version, c.TO_STAFF, part, self.today, c.UPI, person=self.people[one])
                add(book.from_shelter, one, part)
            elif dice.random() < .5:
                trip = settling.settle(who, trip, trip.version, c.BACK, part, self.today, c.UPI)
                add(book.to_shelter, maker, part)
            else:
                one = dice.choice(team)
                trip = settling.settle(who, trip, trip.version, c.KEPT, part, self.today, person=self.people[one])
                if one != maker:
                    self.assertEqual(totals(trip).open, left, why)
                    trip = settling.answer_kept(self.as_(one), trip, trip.money.last().pk, True)
                add(book.to_shelter, maker, part)
            self.compare(trip, book, why)
        self.assertEqual((trip.state, totals(trip).open), (c.CLOSED, 0), why)
        return trip

    def test_the_sums_of_random_trips(self):
        for seed in range(TRIPS):
            with transaction.atomic():
                trip, book = self.one_trip(seed)
                if seed % 3 == 0:
                    self.next_trip(trip, seed)
                transaction.set_rollback(True)

    def next_trip(self, trip, seed):
        """What somebody kept is used on their next trip, once, and not counted twice."""
        kept = trip.money.filter(kind=c.KEPT, struck_at__isnull=True).first()
        if kept is None:
            return
        who, one = self.as_("gauri"), self.key_of(kept.person)
        before, paid_out = totals(trip).paid, self.paid_out()
        part = kept.amount if seed % 2 else (kept.amount / 3).quantize(Decimal("0.01")) or kept.amount
        new = self.approved(by=one, others=(), start=self.today - ONE * 40, days=2, amount=part + 100)
        new = trips.pay(who, new, new.version, 100, self.today, c.UPI, use=[kept.pk])
        found = totals(new)
        self.assertEqual((found.paid, found.to_pay, totals(trip).paid, totals(trip).open), (part + 100, 0, before, 0), seed)
        self.assertEqual(self.paid_out(), paid_out + 100, seed)
        left = kept.amount - part
        self.assertEqual([row.left for row in trips.kept_for(kept.person) if row == kept], [left] if left else [])
        if left:
            sums = totals(trip).balance, totals(trip).open
            settling.kept_back(who, trip, self.fresh(trip).version, kept.pk, left, self.today, c.CASH)
            self.assertEqual((self.paid_out(), totals(trip).balance, totals(trip).open), (paid_out + 100 - left,) + sums, seed)
            self.assertNotIn(kept, trips.kept_for(kept.person))

    def paid_out(self):
        """What really left Shelter's account, minus what came back."""
        sums = {kind: Decimal(0) for kind, _ in c.MONEY_KINDS}
        for row in Money.objects.filter(struck_at__isnull=True):
            sums[row.kind] += row.amount
        return sums[c.ADVANCE] + sums[c.TO_STAFF] - sums[c.BACK] - sums[c.LATER]


class Parts(Case):
    def test_equal_parts_add_up_to_the_paisa(self):
        dice = random.Random(7)
        for _ in range(2000):
            amount, people = Decimal(dice.randint(1, 10 ** 9)) / 100, range(dice.randint(1, 30))
            parts = list(shares(amount, people).values())
            self.assertEqual((sum(parts), len(parts), max(parts) - min(parts) <= Decimal("0.01")), (amount, len(people), True))
        self.assertEqual(shares(5, ()), {})

    def test_a_cost_for_others_is_theirs_and_the_money_is_the_payers(self):
        trip = self.paid()
        self.spend(trip, amount="100.01", people=("rohit",))
        self.spend(trip, amount="0.01")
        kavya, rohit = totals(trip).lines.values()
        self.assertEqual((kavya.paid, kavya.shared, rohit.paid, rohit.shared), (Decimal("100.02"), Decimal("0.01"), 0, Decimal("100.01")))
