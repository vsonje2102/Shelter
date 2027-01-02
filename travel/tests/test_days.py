"""The days of everybody on a trip: longer, shorter, asked twice, one DA a day, people who join later or leave, and the edges of months."""

import datetime
from decimal import Decimal
from unittest import mock

from django.utils import timezone

from travel import constants as c
from travel.models import Day, Rate, Setup, Trip
from travel.services import expenses, settling, trips
from travel.services.money import totals
from travel.services.rates import da_for, estimate
from travel.tests.support import ONE, Case


class Days(Case):
    def days(self, trip, key="kavya", state=c.COUNTS):
        """Numbers of the days of this person in this state, counted from the first day of the trip as it was paid (1, 2, 3)."""
        rows = Day.objects.filter(traveller__trip=trip, person=self.people[key], state=state)
        return [(row.day - self.first).days + 1 for row in rows]

    def trip_of(self, days=4, ago=8, **more):
        self.first = self.today - ONE * ago
        return self.paid(start=self.first, days=days, **more)

    def change(self, trip, first, last, why="no_ticket", by="kavya"):
        trip = self.fresh(trip)
        return trips.change_days(self.as_(by), trip, trip.version, self.first + ONE * (first - 1), self.first + ONE * (last - 1), why)

    def answer(self, trip, yes=True, extra=None, by="deepak"):
        trip = self.fresh(trip)
        extra = extra or trip.extras.get(state=c.WAITING)
        return trips.answer_extra(self.as_(by), trip, trip.version, extra.pk, yes, "" if yes else "dates")


class LongerAndShorter(Days):
    def test_longer_waits_for_the_manager_and_then_counts(self):
        trip = self.trip_of()
        trip, extra = self.change(trip, 1, 6)
        self.assertEqual((self.days(trip), self.days(trip, state=c.WAITING), trip.days), ([1, 2, 3, 4], [5, 6], 4))
        self.assertEqual((totals(trip).da, totals(trip).lines[trip.holder_id].waiting_days), (4 * 550 + 4 * 500, 2))
        trip = self.answer(trip)
        self.assertEqual((self.days(trip), trip.days, totals(trip).da), ([1, 2, 3, 4, 5, 6], 6, 6 * 1050))
        self.assertEqual(trip.events.last().data["n"], 2)

    def test_longer_needs_a_reason_and_shorter_does_not(self):
        trip = self.trip_of()
        self.refused("reason", self.change, trip, 1, 5, "")
        self.refused("reason", self.change, trip, 1, 5, "too_high")
        trip, extra = self.change(trip, 2, 3, "")
        self.assertEqual((extra, trip.days, self.days(trip), self.days(trip, "rohit")), (None, 2, [2, 3], [2, 3]))
        self.assertEqual(totals(trip).da, 2 * 1050)

    def test_longer_at_both_ends(self):
        trip, _ = self.change(self.trip_of(), 0, 5)
        self.assertEqual(self.days(trip, state=c.WAITING), [0, 5])
        trip = self.answer(trip)
        self.assertEqual((trip.days, self.days(trip)), (6, [0, 1, 2, 3, 4, 5]))

    def test_longer_at_one_end_and_shorter_at_the_other(self):
        trip, extra = self.change(self.trip_of(), 3, 6)
        self.assertEqual((self.days(trip), self.days(trip, state=c.WAITING), trip.days), ([3, 4], [5, 6], 2))
        trip = self.answer(trip, False)
        self.assertEqual((self.days(trip), trip.days, self.days(trip, state=c.NOT_APPROVED)), ([3, 4], 2, [5, 6]))

    def test_what_is_no_change_or_another_trip(self):
        trip = self.trip_of()
        self.refused("same_days", self.change, trip, 1, 4)
        self.refused("other_days", self.change, trip, 5, 6)
        self.refused("other_days", self.change, trip, -2, 0)
        self.refused("days_order", self.change, trip, 3, 2)
        self.refused("days_many", self.change, trip, 1, 61)

    def test_only_the_holder_changes_the_days(self):
        trip = self.trip_of()
        for key in ("rohit", "deepak", "gauri", "asha"):
            self.refused("not_yours", self.change, trip, 1, 5, "no_ticket", key)

    def test_asked_twice_only_the_newest_question_waits(self):
        trip, first = self.change(self.trip_of(), 1, 7)
        trip, second = self.change(trip, 1, 5)
        self.assertEqual(self.days(trip, state=c.WAITING), [5])
        self.refused("changed", self.answer, trip, True, first)
        trip = self.answer(trip, True, second)
        self.assertEqual((trip.days, self.days(trip)), (5, [1, 2, 3, 4, 5]))

    def test_shorter_while_more_days_wait_drops_the_question(self):
        trip, _ = self.change(self.trip_of(), 1, 7)
        trip, extra = self.change(trip, 1, 3)
        self.assertEqual((extra, self.days(trip), self.days(trip, state=c.WAITING), trip.extras.get().state), (None, [1, 2, 3], [], c.DROPPED))

    def test_the_question_taken_back(self):
        trip, _ = self.change(self.trip_of(), 1, 7)
        trip = trips.drop_days(self.as_("kavya"), trip, trip.version)
        self.assertEqual((self.days(trip), Day.objects.filter(traveller__trip=trip).count()), ([1, 2, 3, 4], 8))
        self.refused("changed", trips.drop_days, self.as_("kavya"), trip, trip.version)

    def test_rejected_days_give_no_da_and_their_expenses_are_checked_by_accounts(self):
        trip, _ = self.change(self.trip_of(), 1, 5)
        late = self.spend(trip, amount=90, day=self.first + ONE * 4)
        trip = self.answer(trip, False)
        self.assertEqual(totals(trip).da, 4 * 1050)
        self.spend(trip, amount=91, day=self.first + ONE * 4)
        trip = self.sent(trip)
        for one in trip.expenses.all():
            expenses.judge(self.as_("gauri"), one, one.version, one.pk == late.pk, "" if one.pk == late.pk else "not_this_trip")
        trip = settling.finish(self.as_("gauri"), trip, trip.version)
        self.assertEqual(totals(trip).spent, 4 * 1050 + 90)

    def test_rejected_days_may_be_asked_for_again(self):
        trip, _ = self.change(self.trip_of(), 1, 5)
        trip = self.answer(trip, False)
        trip, _ = self.change(trip, 1, 6, "asked_to_stay")
        self.assertEqual(self.days(trip, state=c.WAITING), [5, 6])
        self.assertEqual(self.days(self.answer(trip)), [1, 2, 3, 4, 5, 6])

    def test_accounts_cannot_finish_while_a_question_waits(self):
        trip, _ = self.change(self.trip_of(), 1, 5)
        trip = self.sent(trip)
        one = trip.expenses.get()
        expenses.judge(self.as_("gauri"), one, one.version, True)
        self.refused("extra_waits", settling.finish, self.as_("gauri"), trip, trip.version)
        trip = self.answer(trip)
        self.assertEqual(totals(settling.finish(self.as_("gauri"), trip, trip.version)).da, 5 * 1050)

    def test_an_expense_on_a_day_that_was_cut_off_stays_possible(self):
        trip, _ = self.change(self.trip_of(), 1, 2)
        self.assertEqual(self.spend(trip, amount=60, day=self.first + ONE * 3).day, self.first + ONE * 3)
        self.refused("day_outside", self.spend, trip, amount=61, day=self.first + ONE * 4)

    def test_money_spent_before_the_trip_up_to_the_days_in_the_settings(self):
        trip = self.trip_of()
        self.spend(trip, amount=60, day=self.first - ONE * 60)
        self.refused("day_outside", self.spend, trip, amount=61, day=self.first - ONE * 61)


class EachPerson(Days):
    def test_each_one_has_their_own_rate_and_days(self):
        trip = self.trip_of()
        trip = trips.set_day(self.as_("rohit"), trip, self.people["rohit"], self.first, False)
        trip = trips.set_day(self.as_("kavya"), trip, self.people["rohit"], self.first + ONE * 3, False)
        self.assertEqual([line.da for line in totals(trip).lines.values()], [4 * 550, 2 * 500])
        trip = trips.set_day(self.as_("rohit"), trip, self.people["rohit"], self.first, True)
        self.assertEqual(self.days(trip, "rohit"), [1, 2, 3])

    def test_nobody_else_takes_out_a_day(self):
        trip = self.trip_of()
        for key, of in (("rohit", "kavya"), ("gauri", "kavya"), ("deepak", "rohit")):
            self.refused("not_yours", trips.set_day, self.as_(key), trip, self.people[of], self.first, False)

    def test_a_day_that_is_not_there_waits_or_was_not_approved_cannot_be_put_in(self):
        trip, _ = self.change(self.trip_of(), 1, 5)
        for number in (0, 5, 6):
            self.refused("changed", trips.set_day, self.as_("kavya"), trip, self.people["kavya"], self.first + ONE * (number - 1), True)
        trip = self.answer(trip, False)
        self.refused("changed", trips.set_day, self.as_("kavya"), trip, self.people["kavya"], self.first + ONE * 4, True)

    def test_a_day_out_stays_out_when_the_trip_gets_longer(self):
        trip = self.trip_of()
        trip = trips.set_day(self.as_("rohit"), trip, self.people["rohit"], self.first + ONE * 3, False)
        trip, _ = self.change(trip, 1, 5)
        self.assertEqual(self.days(self.answer(trip), "rohit"), [1, 2, 3, 5])

    def test_the_first_and_the_last_day_give_a_part(self):
        Setup.objects.create(edge_day=50)
        trip = self.trip_of(others=())
        self.assertEqual(totals(trip).da, 3 * 550)
        trip, _ = self.change(trip, 1, 6)
        self.assertEqual(totals(trip).da, 3 * 550)
        trip = self.answer(trip)
        self.assertEqual(totals(trip).da, 5 * 550)
        trip, _ = self.change(trip, 2, 3)
        self.assertEqual(totals(trip).da, 550)
        trip, _ = self.change(trip, 2, 2)
        self.assertEqual(totals(trip).da, 275)

    def test_the_estimate_is_the_da_that_is_counted_in_the_end(self):
        Setup.objects.create(edge_day=75)
        Rate.objects.create(kind=c.DA, person=self.people["kavya"], place=self.nagpur, amount=Decimal("333.33"), starts=self.today - ONE * 100)
        for days in (1, 2, 5):
            first = self.today - ONE * (8 * days)
            line = estimate(None, self.nagpur, first, first + ONE * (days - 1), [self.people["kavya"]])["da"][0]
            trip = self.approved(others=(), start=first, days=days)
            self.assertEqual(totals(trip).da, line[3])

    def test_the_most_exact_rate_wins(self):
        kavya, day = self.people["kavya"], self.today
        self.assertEqual(da_for(kavya, self.nagpur, day).amount, 550)
        self.assertEqual(da_for(kavya, self.thane, day).amount, 400)
        Rate.objects.create(kind=c.DA, team=kavya.team, amount=10, starts=day)
        self.assertEqual((da_for(kavya, self.thane, day).amount, da_for(kavya, self.thane, day - ONE).amount), (10, 400))
        Rate.objects.create(kind=c.DA, person=kavya, amount=20, starts=day)
        self.assertEqual(da_for(kavya, self.nagpur, day).amount, 20)
        Rate.objects.create(kind=c.DA, person=kavya, place=self.nagpur, amount=30, starts=day)
        Rate.objects.create(kind=c.DA, person=kavya, place=self.nagpur, amount=40, starts=day + ONE)
        self.assertEqual(da_for(kavya, self.nagpur, day).amount, 30)


class JoiningAndLeaving(Days):
    def test_one_more_person_counts_once_the_manager_said_yes(self):
        trip = self.trip_of(others=())
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        self.assertEqual((totals(trip).da, self.days(trip, "rohit", c.WAITING)), (4 * 550, [1, 2, 3, 4]))
        self.refused("not_yours", self.spend, trip, "rohit", 50)
        trip = self.answer(trip)
        self.assertEqual(totals(trip).da, 4 * 1050)
        self.spend(trip, "rohit", 50)

    def test_one_who_was_not_approved_gives_their_days_back(self):
        trip = self.trip_of(others=())
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        trip = self.answer(trip, False)
        self.assertEqual((totals(trip).da, trips.taken([self.people["rohit"].pk], trip.start, trip.end)), (4 * 550, {}))
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        self.assertEqual(self.days(self.answer(trip), "rohit"), [1, 2, 3, 4])

    def test_already_there(self):
        trip = self.trip_of()
        self.refused("on_trip", trips.add_person, self.as_("kavya"), trip, trip.version, self.people["rohit"])
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["meena"])
        self.refused("on_trip", trips.add_person, self.as_("kavya"), trip, trip.version, self.people["meena"])

    def test_one_who_joins_while_more_days_wait_gets_these_days_too(self):
        """Whichever of the two questions is answered first."""
        for first_kind in (c.PERSON, c.DAYS):
            trip, _ = self.change(self.trip_of(others=(), ago=10 if first_kind == c.DAYS else 20), 1, 6)
            trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["rohit"])
            for extra in sorted(trip.extras.all(), key=lambda one: one.kind != first_kind):
                trip = self.answer(trip, True, extra)
            self.assertEqual((self.days(trip), self.days(trip, "rohit")), ([1, 2, 3, 4, 5, 6],) * 2, first_kind)

    def test_one_who_joins_when_the_trip_was_cut_meanwhile_gets_only_what_is_left(self):
        trip = trips.add_person(self.as_("kavya"), *self._with_version(self.trip_of(others=())), self.people["rohit"])
        trip, _ = self.change(trip, 2, 3)
        self.assertEqual(self.days(self.answer(trip), "rohit"), [2, 3])

    def _with_version(self, trip):
        return trip, trip.version

    def test_taken_off_again(self):
        trip = self.trip_of()
        one = self.spend(trip, amount=100)
        trip = self.fresh(trip)
        for who, person in (("rohit", "rohit"), ("deepak", "rohit")):
            self.refused("not_yours", trips.take_off, self.as_(who), trip, trip.version, self.people[person])
        self.refused("changed", trips.take_off, self.as_("kavya"), trip, trip.version, self.people["kavya"])
        trip = trips.take_off(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        found = totals(trip)
        self.assertEqual((found.da, [line.cost for line in found.team], [row.person for row in one.for_rows.all()]),
                         (4 * 550, [4 * 550 + 100], [self.people["kavya"]]))
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        self.assertEqual(self.days(self.answer(trip), "rohit"), [1, 2, 3, 4])

    def test_who_paid_or_got_money_cannot_be_taken_off(self):
        k, r = self.people["kavya"], self.people["rohit"]
        trip = self.trip_of()
        one = self.spend(trip, "rohit", 50)
        off = lambda: trips.take_off(self.as_("kavya"), self.fresh(trip), self.fresh(trip).version, r)  # noqa: E731
        self.refused("has_money", off)
        expenses.remove(self.as_("rohit"), one, one.version)
        one = self.spend(trip, amount=50, people=("rohit",))
        self.refused("has_money", off)
        expenses.remove(self.as_("kavya"), one, one.version)
        row = trips.hand_over(self.as_("kavya"), trip, k, r, 10)
        self.refused("has_money", off)
        trips.answer_handover(self.as_("rohit"), trip, row.pk, False)
        self.assertEqual(off().travellers.get(person=r).state, c.LEFT)

    def test_a_cost_for_somebody_who_was_not_approved_still_adds_up(self):
        trip = self.trip_of(others=())
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        self.spend(trip, amount=101, people=("kavya", "rohit"))
        trip = self.answer(trip, False)
        found = totals(trip)
        self.assertEqual(sum(line.cost for line in found.team), found.spent)


class OneDayOnTwoTrips(Days):
    def test_it_counts_on_the_first_and_is_left_out_on_the_second(self):
        first = self.trip_of()
        second = self.request(by="rohit", others=("kavya",), start=self.first + ONE * 2, days=4)
        self.assertEqual((self.days(first), self.days(second), self.days(second, state=c.OFF)), ([1, 2, 3, 4], [5, 6], [3, 4]))
        rate = {row.person_id: row.rate for row in second.travellers.all()}
        self.assertEqual(totals(second).da, 2 * sum(rate.values()))

    def test_the_person_moves_the_day_while_both_trips_are_open(self):
        first = self.trip_of(others=())
        second = self.paid(by="rohit", others=("kavya",), start=self.first + ONE * 2, days=4)
        before = first.version
        second = trips.set_day(self.as_("kavya"), second, self.people["kavya"], self.first + ONE * 2, True)
        self.assertEqual((self.days(first), self.days(second)), ([1, 2, 4], [3, 5, 6]))
        self.assertEqual((self.fresh(first).events.last().what, self.fresh(first).version), ("day_moved", before + 1))

    def test_nobody_else_moves_it(self):
        self.trip_of(others=())
        second = self.paid(by="rohit", others=("kavya",), start=self.first, days=4)
        self.refused("not_yours", trips.set_day, self.as_("rohit"), second, self.people["kavya"], self.first, True)
        self.assertEqual(self.days(second), [])

    def test_it_stays_where_accounts_is_checking_already_or_the_manager_has_to_answer(self):
        first = self.trip_of(others=())
        second = self.paid(by="rohit", others=("kavya",), start=self.first, days=4)
        for state in (c.SENT, c.SETTLE, c.CLOSED):
            Trip.objects.filter(pk=first.pk).update(state=state)
            self.refused("day_taken", trips.set_day, self.as_("kavya"), second, self.people["kavya"], self.first, True)
        Trip.objects.filter(pk=first.pk).update(state=c.OPEN)
        Day.objects.filter(traveller__trip=first, day=self.first).update(state=c.WAITING)
        self.refused("day_taken", trips.set_day, self.as_("kavya"), second, self.people["kavya"], self.first, True)

    def test_more_days_that_are_on_another_trip_are_left_out(self):
        trip = self.trip_of(others=())
        other = self.request(by="rohit", others=("kavya",), start=self.first + ONE * 5, days=2)
        trip, _ = self.change(trip, 1, 7)
        trip = self.answer(trip)
        self.assertEqual((self.days(trip), self.days(trip, state=c.OFF), self.days(other)), ([1, 2, 3, 4, 5], [6, 7], [6, 7]))

    def test_when_the_first_trip_is_gone_the_day_can_be_put_in(self):
        first = self.request(others=(), start=self.today - ONE * 8)
        self.first = first.start
        second = self.paid(by="rohit", others=("kavya",), start=self.first, days=4)
        trips.withdraw(self.as_("kavya"), first, first.version)
        second = trips.set_day(self.as_("kavya"), second, self.people["kavya"], self.first, True)
        self.assertEqual(self.days(second), [1])


class EdgesOfMonths(Days):
    def on(self, day):
        """Travel's own clock on another day, so that no test depends on the calendar of the real day."""
        now = timezone.make_aware(datetime.datetime.combine(day, datetime.time(12)))
        return mock.patch("django.utils.timezone.now", return_value=now)

    def over(self, first, days):
        with self.on(first + ONE * (days + 2)):
            self.first, self.today = first, timezone.localdate()
            trip = self.paid(start=first, days=days, others=())
            trip, _ = self.change(trip, 1, days + 2)
            trip = self.answer(trip)
            self.spend(trip, amount=200, day=first + ONE * (days + 1))
            trip = self.checked(self.sent(trip))
        return trip

    def test_over_the_end_of_a_month_a_year_and_a_leap_day(self):
        for first, days, last in ((datetime.date(2026, 1, 30), 3, datetime.date(2026, 2, 3)), (datetime.date(2026, 12, 30), 3, datetime.date(2027, 1, 3)),
                                  (datetime.date(2028, 2, 27), 2, datetime.date(2028, 3, 1)), (datetime.date(2027, 2, 27), 2, datetime.date(2027, 3, 2))):
            trip = self.over(first, days)
            self.assertEqual((trip.end, trip.days, totals(trip).da, trip.number[3:7]), (last, days + 2, (days + 2) * 550, str(first.year)))

    def test_the_leap_day_counts_once(self):
        trip = self.over(datetime.date(2028, 2, 28), 2)
        self.assertEqual(Day.objects.filter(traveller__trip=trip, day=datetime.date(2028, 2, 29), state=c.COUNTS).count(), 1)
