"""The end of a trip: the balance, money kept for the next trip, wrong lines, and entries after the trip is closed."""

from decimal import Decimal

from django.db import IntegrityError, transaction

from travel import constants as c
from travel.models import Correction, Money
from travel.services import expenses, settling, trip_report, trips
from travel.services.money import totals
from travel.tests.support import ONE, Case
from verification.models import AppendOnlyError


class Settling(Case):
    def due(self, amount=16000, spent=1200, **more):
        """Checked: 4 days of DA for both (4200), and one expense."""
        trip = self.paid(amount=amount, **more) if amount else self.approved(amount=0, **more)
        self.spend(trip, amount=spent)
        trip = self.checked(self.sent(trip))
        self.assertEqual(trip.state, c.SETTLE)
        return trip

    def settle(self, trip, kind, amount, person="kavya", way=c.BANK, day=None, by="gauri"):
        return settling.settle(self.as_(by), trip, self.fresh(trip).version, kind, amount, day or self.today, way, "N9", self.people[person])

    def next_trip(self, by="kavya", ago=30, **more):
        return self.approved(by=by, others=(), start=self.today - ONE * ago, days=2, **more)

    def test_given_back_in_parts(self):
        trip = self.due()
        self.assertEqual(totals(trip).open, 10600)
        self.refused("amount_most", self.settle, trip, c.BACK, 10601)
        self.refused("amount_most", self.settle, trip, c.BACK, 0)
        self.refused("amount_most", self.settle, trip, c.TO_STAFF, 1)
        trip = self.settle(trip, c.BACK, "10000.50")
        self.assertEqual((trip.state, totals(trip).open), (c.SETTLE, Decimal("599.50")))
        trip = self.settle(trip, c.BACK, "599.50")
        self.assertEqual((trip.state, totals(trip).open), (c.CLOSED, 0))
        self.refused("state", self.settle, trip, c.BACK, 1)

    def test_what_is_refused(self):
        trip = self.due()
        self.refused("day_ahead", self.settle, trip, c.BACK, 5, day=self.today + ONE)
        self.refused("way", self.settle, trip, c.BACK, 5, way="")
        self.refused("way", self.settle, trip, c.ADVANCE, 5)
        self.refused("people", self.settle, trip, c.BACK, 5, person="rohit")
        self.refused("people", self.settle, trip, c.KEPT, 5, person="meena")

    def test_each_person_is_paid_separately(self):
        trip = self.due(amount=1000)
        self.assertEqual(totals(trip).open, -4400)
        self.refused("amount_most", self.settle, trip, c.TO_STAFF, 4401)
        trip = self.settle(trip, c.TO_STAFF, 2000, "rohit")
        self.assertEqual([line.left for line in totals(trip).lines.values()], [-2400, 0])
        self.refused("amount_most", self.settle, trip, c.BACK, 1)
        trip = self.settle(trip, c.TO_STAFF, 2400)
        self.assertEqual((trip.state, [line.left for line in totals(trip).lines.values()]), (c.CLOSED, [0, 0]))

    def test_no_advance_at_all_is_paid_in_the_end(self):
        trip = self.due(amount=0)
        self.assertEqual((totals(trip).paid, totals(trip).open), (0, -5400))
        self.assertEqual(self.settle(trip, c.TO_STAFF, 5400).state, c.CLOSED)

    def test_nothing_left_closes_at_once(self):
        trip = self.paid(amount=5400)
        self.spend(trip, amount=1200)
        self.assertEqual(self.checked(self.sent(trip)).state, c.CLOSED)

    def test_kept_money_is_used_once_on_the_next_trip_and_counted_once(self):
        first = self.settle(self.due(), c.KEPT, 10600)
        kept = first.money.get(kind=c.KEPT)
        self.assertEqual((first.state, trips.kept_for(self.people["kavya"]), trips.kept_for(self.people["rohit"])), (c.CLOSED, [kept], []))
        next_one, other = self.next_trip(amount=12000), self.next_trip(ago=40, amount=12000)
        who = self.as_("gauri")
        next_one = trips.pay(who, next_one, next_one.version, 1400, self.today, c.BANK, use=[str(kept.pk)])
        self.assertEqual((totals(next_one).paid, totals(next_one).to_pay, totals(first).open, trips.kept_for(self.people["kavya"])), (12000, 0, 0, []))
        for pk in (kept.pk, 0, "x"):
            self.refused("changed", trips.pay, who, other, other.version, 100, self.today, c.BANK, reason="part_now", use=[pk])
        self.assertEqual(Money.objects.filter(kind=c.BROUGHT).count(), 1)
        # Given to the person once: what came from Shelter on both trips is what was really paid out, 16000 and 1400.
        out = sum(row.amount for row in Money.objects.filter(kind=c.ADVANCE))
        self.assertEqual(out, 17400)
        self.assertEqual(totals(first).paid - totals(first).given_back + totals(next_one).paid, out)

    def test_only_the_holder_uses_what_they_kept_themselves(self):
        kept = self.settle(self.due(), c.KEPT, 10600).money.get(kind=c.KEPT)
        other = self.next_trip("rohit", amount=12000)
        self.refused("changed", trips.pay, self.as_("gauri"), other, other.version, 100, self.today, c.BANK, reason="part_now", use=[kept.pk])

    def left(self, key="kavya"):
        return [row.left for row in trips.kept_for(self.people[key])]

    def test_more_kept_than_the_next_advance_is_used_in_parts(self):
        first, who = self.settle(self.due(), c.KEPT, 10600), self.as_("gauri")
        kept, small = first.money.get(kind=c.KEPT), self.next_trip(amount=10000)
        self.refused("amount_most", trips.pay, who, small, small.version, 10000, self.today, c.BANK, use=[kept.pk])
        small = trips.pay(who, small, small.version, 0, self.today, "", use=[kept.pk])
        self.assertEqual((totals(small).paid, totals(small).to_pay, self.left()), (10000, 0, [600]))
        other = self.next_trip(ago=40, amount=5000)
        other = trips.pay(who, other, other.version, 4500, self.today, c.BANK, use=[kept.pk])
        self.assertEqual((totals(other).paid, self.left(), totals(first).open), (5000, [100], 0))
        line = other.money.get(kind=c.BROUGHT)
        self.refused("state", trips.strike, who, first, first.version, kept.pk, "wrong")
        other = trips.strike(who, other, other.version, line.pk, "Not this one")
        self.assertEqual(self.left(), [600])
        said, = [row["what"] for row in trip_report.data(first)["money"] if row["kind"] == c.KEPT]
        self.assertEqual(said, "Kept by Kavya Example for the next trip, ₹10,000 used on {}".format(small.number))

    def test_a_line_that_uses_kept_money_always_says_which(self):
        trip = self.paid()
        for more in (dict(kind=c.BROUGHT), dict(kind=c.ADVANCE, source=trip.money.get())):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Money.objects.create(trip=trip, person=trip.holder, amount=5, day=self.today, noted_by="x", **more)

    def test_shelter_has_to_pay_and_the_holder_still_keeps_money(self):
        first, who = self.settle(self.due(), c.KEPT, 10600), self.as_("gauri")
        kept = first.money.get(kind=c.KEPT)
        trip = self.next_trip(amount=0)
        self.spend(trip, amount=300)
        trip = self.checked(self.sent(trip))
        owed = -totals(trip).open
        self.assertEqual(owed, 1400)
        gives = self.due(start=self.today - ONE * 50)
        self.refused("nothing_to_pay", settling.settle_with_kept, who, gives, gives.version, kept.pk)
        self.refused("changed", settling.settle_with_kept, who, trip, trip.version, 0)
        trip = settling.settle_with_kept(who, trip, trip.version, kept.pk)
        self.assertEqual((trip.state, totals(trip).open, totals(trip).paid, self.left(), totals(first).open), (c.CLOSED, 0, owed, [10600 - owed], 0))
        self.assertIn("₹1,400 that Kavya Example had kept from an earlier trip was used.", trip_report.data(trip)["closing"])

    def test_kept_money_comes_back_after_the_trip_is_closed(self):
        trip, who = self.settle(self.due(), c.KEPT, 10600), self.as_("gauri")
        kept, before = trip.money.get(kind=c.KEPT), vars(totals(trip))
        names = ("paid", "spent", "balance", "open", "given_back", "to_staff", "pending")
        sums = [getattr(totals(trip), name) for name in names]
        back = lambda amount, day=self.today, way=c.UPI, by="gauri": settling.kept_back(  # noqa: E731
            self.as_(by), trip, self.fresh(trip).version, kept.pk, amount, day, way, "U7")
        self.refused("not_yours", back, 600, by="kavya")
        self.refused("amount_most", back, 10601)
        self.refused("amount_most", back, 0)
        self.refused("day_ahead", back, 600, day=self.today + ONE)
        self.refused("way", back, 600, way="")
        trip = back(600)
        self.assertEqual((trip.state, self.left(), trip.events.last().what), (c.CLOSED, [10000], "kept_back"))
        self.assertEqual([getattr(totals(trip), name) for name in names], sums)
        self.assertEqual(list(totals(trip).lines), list(before["lines"]))
        self.assertIn("₹600 given back on", next(row["what"] for row in trip_report.data(trip)["money"] if row["kind"] == c.KEPT))
        trip = trips.strike(who, trip, trip.version, trip.money.get(kind=c.LATER).pk, "Another person")
        self.assertEqual((trip.state, self.left()), (c.CLOSED, [10600]))
        back(10600)
        self.assertEqual(self.left(), [])
        self.refused("changed", back, 1)

    def test_the_check_is_opened_again(self):
        trip, who = self.due(), self.as_("gauri")
        marks = [one.state for one in trip.expenses.all()]
        self.refused("words", settling.check_again, who, trip, trip.version, " ")
        self.refused("not_yours", settling.check_again, self.as_("deepak"), trip, trip.version, "Wrong bill")
        trip = settling.check_again(who, trip, trip.version, "B1 is not for this trip")
        self.assertEqual((trip.state, trip.checked_at, [one.state for one in trip.expenses.all()]), (c.SENT, None, marks))
        self.assertEqual((trip.events.last().what, trip.events.last().mail.trip), ("check_again", trip))
        self.refused("checking", expenses.pull_back, self.as_("kavya"), trip, trip.version)
        one = trip.expenses.get()
        expenses.unjudge(who, one)
        one.refresh_from_db()
        expenses.judge(who, one, one.version, False, "not_clear")
        trip = settling.finish(who, self.fresh(trip), self.fresh(trip).version)
        self.assertEqual((trip.state, totals(trip).open), (c.SETTLE, 11800))

    def test_not_opened_again_once_money_is_noted_or_the_approval_is_gone(self):
        trip, who = self.settle(self.due(), c.BACK, 600), self.as_("gauri")
        self.refused("settled_partly", settling.check_again, who, trip, trip.version, "Look again")
        trip = trips.strike(who, trip, trip.version, trip.money.get(kind=c.BACK).pk, "Not yet")
        self.assertEqual(settling.check_again(who, trip, trip.version, "Look again").state, c.SENT)
        gone = self.paid(start=self.today - ONE * 50)
        gone = trips.take_back(who, gone, gone.version, "cancelled")
        self.refused("state", settling.check_again, who, gone, gone.version, "Look again")

    def test_a_struck_use_gives_the_kept_money_free_again(self):
        first = self.settle(self.due(), c.KEPT, 10600)
        self.assertEqual(first.state, c.CLOSED)
        kept, who = first.money.get(kind=c.KEPT), self.as_("gauri")
        trip = self.next_trip(amount=10600)
        trip = trips.pay(who, trip, trip.version, 0, self.today, "", use=[kept.pk])
        trip = trips.strike(who, trip, trip.version, trip.money.get().pk, "Not this trip")
        self.assertEqual((trip.state, trips.kept_for(self.people["kavya"])), (c.APPROVED, [kept]))
        trip = trips.pay(who, trip, trip.version, 0, self.today, "", use=[kept.pk])
        self.assertEqual(totals(trip).paid, 10600)

    def test_kept_money_that_is_used_cannot_be_struck(self):
        trip = self.settle(self.due(), c.KEPT, 600)
        kept, who = trip.money.get(kind=c.KEPT), self.as_("gauri")
        new = self.next_trip(amount=600)
        trips.pay(who, new, new.version, 0, self.today, "", use=[kept.pk])
        self.refused("kept_used", trips.strike, who, trip, trip.version, kept.pk, "wrong")

    def test_money_kept_by_somebody_else_counts_once_they_say_yes(self):
        trip = self.settle(self.due(), c.KEPT, 10600, "rohit")
        row = trip.money.get(kind=c.KEPT)
        self.assertEqual((trip.state, totals(trip).open, totals(trip).pending, trips.kept_for(self.people["rohit"])), (c.SETTLE, 10600, 10600, []))
        self.refused("amount_most", self.settle, trip, c.BACK, 1)
        for key in ("kavya", "gauri", "deepak"):
            self.refused("not_yours", settling.answer_kept, self.as_(key), trip, row.pk, True)
        trip = settling.answer_kept(self.as_("rohit"), trip, row.pk, True)
        self.assertEqual((trip.state, trip.events.last().role, trips.kept_for(self.people["rohit"])), (c.CLOSED, c.TEAM, [row]))
        self.assertEqual(totals(trip).open, 0)

    def test_money_kept_by_somebody_else_who_says_no(self):
        trip = self.settle(self.due(), c.KEPT, 10600, "rohit")
        trip = settling.answer_kept(self.as_("rohit"), trip, trip.money.get(kind=c.KEPT).pk, False)
        self.assertEqual((trip.state, totals(trip).open, totals(trip).pending), (c.SETTLE, 10600, 0))
        self.refused("changed", settling.answer_kept, self.as_("rohit"), trip, trip.money.get(kind=c.KEPT).pk, True)
        self.assertEqual(self.settle(trip, c.BACK, 10600).state, c.CLOSED)

    def test_striking_a_wrong_line_opens_the_balance_again(self):
        trip = self.settle(self.due(), c.BACK, 600)
        trip = trips.strike(self.as_("gauri"), trip, trip.version, trip.money.get(kind=c.BACK).pk, "Typed twice")
        self.assertEqual(totals(trip).open, 10600)

    def test_a_trip_that_is_even_after_a_strike_closes(self):
        """Otherwise nothing could be settled any more and the trip would stay open for ever."""
        trip, who = self.approved(amount=16000), self.as_("gauri")
        for amount in (5400, 100):
            trip = trips.pay(who, trip, trip.version, amount, self.today, c.BANK, reason="part_now")
        self.spend(trip, amount=1200)
        trip = self.checked(self.sent(trip))
        self.assertEqual(totals(trip).open, 100)
        trip = trips.strike(who, trip, trip.version, trip.money.last().pk, "Never paid")
        self.assertEqual((trip.state, totals(trip).open), (c.CLOSED, 0))

    def test_corrections_only_after_the_end_and_nothing_else_changes(self):
        trip = self.settle(self.due(), c.BACK, 10600)
        who, kavya = self.as_("gauri"), self.people["kavya"]
        before = (self.fresh(trip).version, totals(trip).spent, trip.money.count())
        correct = lambda amount=50, day=self.today, reason="Late bill", person=kavya, head=c.LOCAL, way="": settling.correct(  # noqa: E731
            who, trip, person, head, amount, day, reason, way)
        for code, more in (("words", dict(reason=" ")), ("amount", dict(amount=0)), ("amount", dict(amount="x")), ("amount", dict(amount="-10000000")),
                           ("way", dict(head="x")), ("way", dict(way="x")), ("people", dict(person=self.people["meena"])),
                           ("day_ahead", dict(day=self.today + ONE))):
            self.refused(code, correct, **more)
        self.refused("changed", settling.correct, who, trip, kavya, c.LOCAL, 50, self.today, "Late bill", seen="1")
        row = correct(-50)
        self.refused("changed", settling.correct, who, trip, kavya, c.LOCAL, -50, self.today, "Late bill", seen="0")      # the same form, sent twice
        self.assertEqual((before, Correction.objects.get().amount), ((self.fresh(trip).version, totals(trip).spent, trip.money.count()), -50))
        with self.assertRaises(AppendOnlyError):
            row.delete()
        row.amount = 5
        with self.assertRaises(AppendOnlyError):
            row.save()
