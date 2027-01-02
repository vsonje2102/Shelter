"""The request: asking, changing, answering, closing by itself, paying in parts and taking back. And the table of what may be done when."""

import datetime
import inspect

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from appraisal.models import Person
from travel import constants as c
from travel.models import Counter, Day, Event, Expense, Handover, Mail, Money, Rate, Setup, Trip
from travel.services import expenses, settling, trips
from travel.services.money import totals
from travel.services.rates import estimate
from travel.services.refused import Refused
from travel.tests.support import ONE, Case

HOUR = datetime.timedelta(hours=1)
ALL = tuple(code for code, _ in c.STATES)
ANSWERED = (c.OPEN, c.SENT, c.FIX, c.SETTLE)
WHOLE_TRIP = ("expenses.send", "expenses.pull_back", "expenses.ask_fix", "expenses.set_rate")   # the others look at the version of one expense


def setup(**fields):
    row = Setup.get()
    for name, value in fields.items():
        setattr(row, name, value)
    row.save()


class WhatMayBeDoneWhen(Case):
    """Every act in every state. A new act has to be added here, or the first test fails."""

    def setUp(self):
        super().setUp()
        who = self.as_
        self.trip = trip = self.paid(amount=1000, start=self.today - ONE * 6)
        self.one = self.spend(trip, amount=700, give=c.BOTH)
        self.photo = self.one.files.get()
        trip, self.extra = trips.change_days(who("kavya"), self.fresh(trip), self.fresh(trip).version, trip.start, trip.end + ONE, "no_ticket")
        self.hand = trips.hand_over(who("kavya"), trip, self.people["kavya"], self.people["rohit"], 50)
        self.kept = Money.objects.create(trip=trip, kind=c.KEPT, person=self.people["rohit"], amount=10, day=self.today, noted_by="test")
        trip.travellers.filter(person=self.people["rohit"]).update(rate=None)
        self.trip = trips.pass_on(who("gauri"), trip, trip.version, self.people["rohit"], 50)

    def table(self):
        """{act: (states in which it is done, the act itself with the trip and a version)}. Acts of accounts and the manager by gauri and deepak."""
        k, r, g, d = [self.as_(key) for key in ("kavya", "rohit", "gauri", "deepak")]
        kavya, rohit, meena = [self.people[key] for key in ("kavya", "rohit", "meena")]
        one = lambda: Expense.objects.get(pk=self.one.pk)  # noqa: E731
        data = lambda: trips.Ask(self.nagpur, self.trip.start, self.trip.end, [rohit], 900, work=self.work, reason="need_less")  # noqa: E731
        draft = lambda amount: expenses.Draft(c.LOCAL, amount, self.trip.start, [kavya], what="to_work", give=c.PASTE)  # noqa: E731
        last = self.trip.end - ONE
        return {
            "trips.ask_again": (c.REQUEST, lambda t, v: trips.ask_again(k, t, v, data())),
            "trips.withdraw": (c.REQUEST, lambda t, v: trips.withdraw(k, t, v)),
            "trips.approve": ((c.ASKED,), lambda t, v: trips.approve(d, t, v)),
            "trips.ask_change": ((c.ASKED, c.APPROVED), lambda t, v: trips.ask_change(d if t.state == c.ASKED else g, t, v, "dates")),
            "trips.reject": ((c.ASKED, c.APPROVED), lambda t, v: trips.reject(d if t.state == c.ASKED else g, t, v, "dates")),
            "trips.take_back": (c.RUNNING, lambda t, v: trips.take_back(g, t, v, "cancelled")),
            "trips.pay": ((c.APPROVED, c.OPEN), lambda t, v: trips.pay(g, t, v, 5, self.today, c.BANK, "N2", "part_now")),
            "trips.strike": (ANSWERED, lambda t, v: trips.strike(g, t, v, t.money.first().pk if t.money.exists() else 1, "wrong")),
            "trips.change_days": (c.WRITING, lambda t, v: trips.change_days(k, t, v, t.start, last)),
            "trips.drop_days": (c.WRITING, lambda t, v: trips.drop_days(k, t, v)),
            "trips.add_person": (c.WRITING, lambda t, v: trips.add_person(k, t, v, meena)),
            "trips.answer_extra": (c.RUNNING, lambda t, v: trips.answer_extra(d, t, v, self.extra.pk, True)),
            "trips.set_day": (c.WRITING, lambda t, v: trips.set_day(r, t, rohit, t.start, False)),
            "trips.take_off": (c.WRITING, lambda t, v: trips.take_off(k, t, v, rohit)),
            "trips.hand_over": (ANSWERED, lambda t, v: trips.hand_over(r, t, rohit, kavya, 5)),
            "trips.answer_handover": (ANSWERED + (c.CLOSED,), lambda t, v: trips.answer_handover(r, t, self.hand.pk, True)),
            "trips.pass_on": (c.RUNNING, lambda t, v: trips.pass_on(g, t, v, rohit, 20)),
            "trips.answer_pass": (c.RUNNING, lambda t, v: trips.answer_pass(r, t, True)),
            "trips.lapse": (c.REQUEST, lambda t, v: trips.lapse(t)),
            "expenses.save": (c.WRITING, lambda t, v: expenses.save(k, t, draft(33))),
            "expenses.save, a change": (c.WRITING, lambda t, v: expenses.save(k, t, draft(44), expense=one(), version=one().version)),
            "expenses.remove": (c.WRITING, lambda t, v: expenses.remove(k, one(), one().version)),
            "expenses.set_size": (c.RUNNING + (c.SETTLE,), lambda t, v: expenses.set_size(k, self.photo, 2)),
            "expenses.set_paper": (c.RUNNING + (c.SETTLE,), lambda t, v: expenses.set_paper(g, one(), c.FULL)),
            "expenses.send": (c.WRITING, lambda t, v: expenses.send(k, t, v)),
            "expenses.send_for": (c.WRITING, lambda t, v: expenses.send_for(g, t, v)),
            "expenses.pull_back": ((c.SENT,), lambda t, v: expenses.pull_back(k, t, v)),
            "expenses.judge": ((c.SENT,), lambda t, v: expenses.judge(g, one(), one().version, True)),
            "expenses.unjudge": ((c.SENT,), lambda t, v: expenses.unjudge(g, one())),
            "expenses.accept_with_bill": ((c.SENT,), lambda t, v: expenses.accept_with_bill(g, t, {one().key: one().version})),
            "expenses.ask_fix": ((c.SENT,), lambda t, v: expenses.ask_fix(g, t, v, "not_clear", numbers=["1", "x"])),
            "expenses.set_rate": (c.RUNNING, lambda t, v: expenses.set_rate(g, t, v, rohit, 300)),
            "settling.finish": ((c.SENT,), lambda t, v: settling.finish(g, t, v)),
            "settling.settle": ((c.SETTLE,), lambda t, v: settling.settle(g, t, v, c.TO_STAFF, 1, self.today, c.UPI)),
            "settling.check_again": ((c.SETTLE,), lambda t, v: settling.check_again(g, t, v, "wrong bill")),
            "settling.settle_with_kept": ((c.SETTLE,), lambda t, v: settling.settle_with_kept(g, t, v, self.older.pk)),
            "settling.kept_back": ((c.CLOSED,), lambda t, v: settling.kept_back(g, t, v, self.kept.pk, 5, self.today, c.UPI)),
            "settling.answer_kept": ((c.SETTLE,), lambda t, v: settling.answer_kept(r, t, self.kept.pk, True)),
            "settling.correct": ((c.CLOSED,), lambda t, v: settling.correct(g, t, kavya, c.LOCAL, 9, self.today, "late bill")),
            "settling.paper_came": (ALL, lambda t, v: settling.paper_came(g, one(), self.today)),
        }

    def put(self, state, act):
        """The trip as it would be in this state, as far as the act needs it."""
        trip = self.trip
        Trip.objects.filter(pk=trip.pk).update(state=state, asked_at=timezone.now() - HOUR * 24 * 6)
        if act == "trips.approve":
            Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now())
        if state in c.REQUEST + (c.APPROVED,):
            trip.money.all().delete()
        if act in ("trips.ask_again", "trips.take_off"):
            trip.handovers.all().delete()
            trip.money.filter(person=self.people["rohit"]).delete()
        if act == "expenses.send_for":
            User.objects.filter(username="kavya").update(is_active=False)
        if act == "settling.kept_back":
            Money.objects.filter(pk=self.kept.pk).update(confirmed_at=timezone.now())
        if act == "settling.settle_with_kept":
            old = Trip.objects.create(number="TR-OLDER", maker=trip.holder, holder=trip.holder, place=self.nagpur, start=self.today, end=self.today, state=c.CLOSED)
            self.older = Money.objects.create(trip=old, kind=c.KEPT, person=trip.holder, amount=10, day=self.today, noted_by="test", confirmed_at=timezone.now())
        if act == "settling.finish":
            trip.extras.update(state=c.YES)
            trip.expenses.update(state=c.ACCEPTED)
            trip.travellers.update(rate=300)
            Trip.objects.filter(pk=trip.pk).update(next_holder=None)
        return self.fresh(trip)

    def rows(self):
        return [list(model.objects.order_by("pk").values_list()) for model in (Trip, Day, Expense, Money, Handover, Event, Mail)]

    def test_every_act_is_in_the_table(self):
        known = {name.split(",")[0] for name in self.table()} | {"trips.ask", "trips.holder_only", "trips.close_when_even", "trips.use_kept", "expenses.may_size",
                                                                "expenses.may_pull_back"}
        for module in (trips, expenses, settling):
            for name, work in inspect.getmembers(module, inspect.isfunction):
                if work.__module__ == module.__name__ and not name.startswith("_") and "viewer" in inspect.signature(work).parameters:
                    self.assertIn("{}.{}".format(module.__name__.split(".")[-1], name), known)

    def test_every_act_in_every_state(self):
        for act, (states, work) in self.table().items():
            for state in ALL:
                with self.subTest(act=act, state=state), transaction.atomic():
                    trip = self.put(state, act)
                    before = self.rows()
                    if state in states:
                        work(trip, trip.version)
                        if act != "expenses.set_size":
                            self.assertNotEqual(self.rows(), before)
                    else:
                        with self.assertRaises(Refused) as caught:
                            work(trip, trip.version)
                        self.assertEqual(caught.exception.code, "not_yours" if act in ("expenses.set_size", "expenses.set_paper") else "state")
                        self.assertEqual(self.rows(), before)
                    transaction.set_rollback(True)

    def test_an_answer_to_an_older_page_is_refused_and_changes_nothing(self):
        without = {"trips.set_day", "trips.hand_over", "trips.answer_handover", "trips.answer_pass", "trips.lapse", "settling.answer_kept",
                   "settling.correct", "settling.paper_came"}
        for act, (states, work) in self.table().items():
            if act in without or act.startswith("expenses.") and act not in WHOLE_TRIP:
                continue
            for version in (None, 0, 99, "x", "²", "", "1.0"):
                with self.subTest(act=act, version=version), transaction.atomic():
                    trip = self.put(states[0], act)
                    before = self.rows()
                    self.refused("changed", work, trip, version)
                    self.assertEqual(self.rows(), before)
                    transaction.set_rollback(True)

    def test_every_act_that_changes_a_trip_makes_older_pages_look_again(self):
        same = ("trips.hand_over", "trips.answer_handover", "settling.correct", "settling.paper_came")   # nothing that somebody answers
        for act, (states, work) in self.table().items():
            if act in same or act.startswith("expenses.") and act not in WHOLE_TRIP:
                continue
            with self.subTest(act=act), transaction.atomic():
                trip = self.put(states[0], act)
                work(trip, trip.version)
                self.assertGreater(self.fresh(trip).version, trip.version)
                transaction.set_rollback(True)


class Asking(Case):
    def ask(self, by="kavya", sent_id="", **more):
        values = dict(place=self.nagpur, origin=self.pune, start=self.today, end=self.today, people=[], amount=500, work=self.work, reason="need_less")
        values.update(more)
        return trips.ask(self.as_(by), trips.Ask(**values), sent_id)

    def test_what_is_refused(self):
        day, left = self.today, self.people["meena"]
        left.is_active = False
        for code, more in (("days_order", {"end": day - ONE}), ("days_many", {"end": day + ONE * 60}),
                           ("days_old", {"start": day - ONE * 61, "end": day - ONE * 61}),
                           ("days_far", {"start": day + ONE * 366, "end": day + ONE * 367}), ("amount", {"amount": -1}), ("amount", {"amount": "10000000"}),
                           ("purpose", {"work": None}), ("people", {"people": [self.people["rohit"]] * 2}), ("people", {"people": [left]}),
                           ("reason", {"reason": ""}), ("reason", {"reason": "too_high"}), ("words", {"reason": "other", "reason_text": "  "})):
            with self.assertRaises(Refused) as caught:
                self.ask(**more)
            self.assertEqual(caught.exception.code, code, more)
        for amount in ("abc", "", None, "NaN", "Infinity", "1e30"):
            self.refused("amount", self.ask, amount=amount)
        self.assertEqual((Trip.objects.count(), Counter.objects.count(), Day.objects.count()), (0, 0, 0))

    def test_numbers_have_no_gap_where_a_request_was_refused(self):
        first = self.ask()
        self.refused("words", self.ask, reason="other", start=self.today + ONE * 5, end=self.today + ONE * 5)
        second = self.ask(start=self.today + ONE * 9, end=self.today + ONE * 9)
        self.assertEqual([int(one.number[-4:]) for one in (first, second)], [1, 2])

    def test_numbers_start_anew_each_year(self):
        setup(before_days=400)
        found = [self.ask(start=day, end=day).number for day in (datetime.date(self.today.year, 1, 1), datetime.date(self.today.year - 1, 12, 31))]
        self.assertEqual(found, ["TR-{}-0001".format(self.today.year), "TR-{}-0001".format(self.today.year - 1)])

    def test_the_same_form_sent_twice_makes_one_trip(self):
        first = self.ask(sent_id="phone-1")
        self.assertEqual(self.ask(sent_id="phone-1").pk, first.pk)
        self.assertEqual(first.events.count(), 1)
        other = self.ask(by="rohit", sent_id="phone-1")
        self.assertNotEqual(other.pk, first.pk)

    def test_the_amount_that_was_counted_needs_no_reason(self):
        counted = estimate(self.pune, self.nagpur, self.today, self.today, [self.people["kavya"]])
        self.assertEqual((counted["total"], counted["missing"]), (550 + 2 * 1100 + 350, []))
        trip = self.ask(amount=counted["total"], reason="")
        self.assertEqual((trip.reason, trip.asked, trip.counted), ("", counted["total"], counted["total"]))

    def test_without_any_rate_nobody_explains_the_amount(self):
        Rate.objects.all().delete()
        trip = self.ask(reason="")
        self.assertEqual((trip.asked, trip.counted, trip.travellers.get().rate), (500, 0, None))

    def test_whoever_asks_is_on_the_trip_once(self):
        trip = self.ask(people=[self.people["kavya"], self.people["rohit"]])
        self.assertEqual([row.person.name for row in trip.travellers.all()], ["Kavya Example", "Rohit Example"])

    def test_an_old_advance_warns_or_forbids(self):
        old = self.paid(others=(), start=self.today - ONE * 20)
        self.assertEqual(trips.older_open(self.people["kavya"]), [old])
        self.assertEqual(trips.older_open(self.people["rohit"]), [])
        self.ask()
        setup(second_advance=False)
        self.refused("old_open", self.ask, start=self.today + ONE * 5, end=self.today + ONE * 5)
        self.ask(start=self.today + ONE * 5, end=self.today + ONE * 5, amount=0)
        self.ask(by="rohit")
        trip = self.checked(self.sent(old))
        settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, totals(trip).open, self.today, c.CASH)
        self.assertEqual(trips.older_open(self.people["kavya"]), [])
        self.ask(start=self.today + ONE * 8, end=self.today + ONE * 8)

    def test_nothing_asked_for_opens_at_once_after_the_yes(self):
        trip = self.ask(amount=0)
        trip = trips.approve(self.as_("deepak"), trip, trip.version)
        self.assertEqual(trip.state, c.OPEN)
        self.refused("nothing_to_pay", trips.pay, self.as_("gauri"), trip, trip.version, 5, self.today, c.BANK)


class ChangingAndAnswering(Case):
    def data(self, trip, others=("rohit",), amount=900, days=None, **more):
        return trips.Ask(self.nagpur, trip.start, trip.end if days is None else trip.start + ONE * (days - 1), [self.people[key] for key in others], amount,
                         work=self.work, reason="need_less", **more)

    def test_change_asked_and_sent_again_goes_to_the_manager(self):
        trip = self.request()
        trip = trips.ask_change(self.as_("deepak"), trip, trip.version, "other", "Two people are enough")
        self.assertEqual(trip.state, c.CHANGE)
        trip = trips.ask_again(self.as_("kavya"), trip, trip.version, self.data(trip, others=("meena",), days=2))
        self.assertEqual((trip.state, trip.asked, trip.days, trip.back_at), (c.ASKED, 900, 2, None))
        self.assertEqual({row.person.name for row in trip.travellers.all()}, {"Kavya Example", "Meena Example"})
        self.assertEqual(Day.objects.filter(traveller__trip=trip).count(), 4)
        self.assertFalse(Day.objects.filter(person=self.people["rohit"]).exists())

    def test_it_may_be_changed_while_nobody_has_answered(self):
        trip = self.request()
        again = trips.ask_again(self.as_("kavya"), trip, trip.version, self.data(trip))
        self.refused("changed", trips.approve, self.as_("deepak"), trip, trip.version)
        self.assertEqual(trips.approve(self.as_("deepak"), again, again.version).approved, 900)

    def test_only_whoever_asked_changes_or_takes_back_the_request(self):
        trip = self.request()
        for key in ("rohit", "deepak", "gauri", "asha"):
            self.refused("not_yours", trips.ask_again, self.as_(key), trip, trip.version, self.data(trip))
            self.refused("not_yours", trips.withdraw, self.as_(key), trip, trip.version)

    def test_after_the_change_that_accounts_asked_for_the_manager_answers_first(self):
        trip = self.approved()
        trip = trips.ask_change(self.as_("gauri"), trip, trip.version, "too_high")
        self.assertEqual((trip.state, trip.approved), (c.CHANGE, None))
        trip = trips.ask_again(self.as_("kavya"), trip, trip.version, self.data(trip))
        self.assertEqual((trip.state, totals(trip).to_pay), (c.ASKED, 0))
        self.refused("state", trips.pay, self.as_("gauri"), trip, trip.version, 900, self.today, c.BANK)
        self.refused("not_yours", trips.reject, self.as_("gauri"), trip, trip.version, "dates")
        trip = trips.approve(self.as_("deepak"), trip, trip.version)
        self.assertEqual(trips.pay(self.as_("gauri"), trip, trip.version, 900, self.today, c.BANK).state, c.OPEN)

    def test_accounts_rejects_after_the_manager_approved_and_before_the_money_goes(self):
        trip = self.approved()
        self.refused("reason", trips.reject, self.as_("gauri"), trip, trip.version, "")
        gone = trips.reject(self.as_("gauri"), trip, trip.version, "too_high")
        self.assertEqual((gone.state, gone.events.last().role), (c.REJECTED, c.ACCOUNTS))
        self.assertFalse(Day.objects.filter(state__in=(c.COUNTS, c.WAITING)).exists())
        trip = self.paid()
        self.refused("state", trips.reject, self.as_("gauri"), trip, trip.version, "too_high")
        self.refused("state", trips.ask_change, self.as_("gauri"), trip, trip.version, "too_high")

    def test_nothing_of_a_rejected_trip_counts_also_not_what_was_written_down(self):
        trip = self.approved()
        self.spend(trip, amount=250)
        trip = self.fresh(trip)
        trip = trips.reject(self.as_("gauri"), trip, trip.version, "cancelled")
        found = totals(trip)
        self.assertEqual((found.spent, found.da, found.balance, found.open), (0, 0, 0, 0))

    def test_days_are_free_again_after_every_end_without_a_trip(self):
        for end in ("withdraw", "reject", "lapse", "take_back"):
            trip = self.request()
            if end == "withdraw":
                trips.withdraw(self.as_("kavya"), trip, trip.version)
            elif end == "reject":
                trips.reject(self.as_("deepak"), trip, trip.version, "dates")
            elif end == "lapse":
                Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 5)
                trips.lapse(trip)
            else:
                trip = trips.approve(self.as_("deepak"), trip, trip.version)
                trips.take_back(self.as_("deepak"), trip, trip.version, "cancelled")
            self.assertFalse(trips.taken([self.people["kavya"].pk], trip.start, trip.end), end)

    def test_people_who_paid_or_got_money_stay_on_a_request_that_is_changed(self):
        trip = self.paid()
        row = trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 100)
        trips.answer_handover(self.as_("rohit"), trip, row.pk, True)
        trip = self.fresh(trip)
        trip = trips.strike(self.as_("gauri"), trip, trip.version, trip.money.get().pk, "another trip")
        self.assertEqual(trip.state, c.APPROVED)
        trip = trips.ask_change(self.as_("gauri"), trip, trip.version, "dates")
        self.refused("has_money", trips.ask_again, self.as_("kavya"), trip, trip.version, self.data(trip, others=()))

    def test_a_request_with_waiting_people_that_goes_back_frees_their_days(self):
        trip = self.approved(others=())
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["meena"])
        trips.ask_change(self.as_("gauri"), trip, trip.version, "dates")
        self.assertFalse(trips.taken([self.people["meena"].pk], trip.start, trip.end))

    def test_the_rate_is_the_one_of_the_day_it_was_asked_and_stays(self):
        trip = self.request(others=())
        Rate.objects.create(kind=c.DA, person=self.people["kavya"], amount=999, starts=trip.start)
        trip = trips.approve(self.as_("deepak"), trip, trip.version)
        self.assertEqual(totals(trip).da, 4 * 550)


class ClosingByItself(Case):
    def test_a_request_closes_after_five_days_and_not_before(self):
        trip = self.request()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 5 + HOUR)
        self.refused("state", trips.lapse, trip)
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 5)
        gone = trips.lapse(trip)
        self.assertEqual((gone.state, gone.events.last().role), (c.LAPSED, c.SYSTEM))

    def test_a_change_that_was_asked_for_has_five_days_of_its_own(self):
        trip = self.request()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 4)
        trip = trips.ask_change(self.as_("deepak"), self.fresh(trip), trip.version, "dates")
        self.assertGreater(trips.closes_at(trip), timezone.now() + ONE * 4)
        Trip.objects.filter(pk=trip.pk).update(back_at=timezone.now() - ONE * 5)
        self.assertEqual(trips.lapse(trip).state, c.LAPSED)

    def test_an_approved_trip_never_closes_by_itself(self):
        trip = self.approved()
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - ONE * 300)
        self.refused("state", trips.lapse, trip)
        self.assertIsNone(trips.closes_at(self.fresh(trip)))

    def test_the_last_day_for_the_expenses_skips_the_weekend(self):
        friday = self.today + ONE * ((4 - self.today.weekday()) % 7)
        trip = Trip(start=friday, end=friday)
        self.assertEqual(trips.due_day(trip), friday + ONE * 5)
        setup(saturday_works=True)
        self.assertEqual(trips.due_day(trip), friday + ONE * 4)
        setup(due_days=0)
        self.assertEqual(trips.due_day(trip), friday)


class Paying(Case):
    def test_in_parts_up_to_what_was_approved(self):
        trip, who = self.approved(amount=1000), self.as_("gauri")
        pay = lambda trip, amount, **more: trips.pay(who, trip, trip.version, amount, self.today, c.BANK, **more)  # noqa: E731
        self.refused("reason", pay, trip, 400)
        for amount, code in ((0, "amount_most"), (-5, "amount_most"), ("1000.01", "amount_most"), ("x", "amount")):
            self.refused(code, pay, trip, amount)
        trip = pay(trip, 400, reason="part_now")
        self.assertEqual((trip.state, totals(trip).to_pay), (c.OPEN, 600))
        self.refused("amount_most", pay, trip, 601)
        trip = pay(trip, "599.99", reason="less_needed")
        trip = pay(trip, "0.01")
        self.assertEqual((totals(trip).paid, totals(trip).to_pay), (1000, 0))
        self.refused("nothing_to_pay", pay, trip, 1)

    def test_not_for_tomorrow_and_not_without_the_way(self):
        trip = self.approved()
        self.refused("day_ahead", trips.pay, self.as_("gauri"), trip, trip.version, 16000, self.today + ONE, c.BANK)
        self.refused("way", trips.pay, self.as_("gauri"), trip, trip.version, 16000, self.today, "card")

    def test_a_struck_payment_counts_no_more_and_stays_readable(self):
        trip, who = self.paid(amount=6000), self.as_("gauri")
        self.refused("words", trips.strike, who, trip, trip.version, trip.money.get().pk, " ")
        self.refused("changed", trips.strike, who, trip, trip.version, 0, "wrong")
        self.refused("changed", trips.strike, who, trip, trip.version, "x", "wrong")
        first = trip.money.get()
        trip = trips.strike(who, trip, trip.version, first.pk, "Wrong trip")
        self.assertEqual((trip.state, totals(trip).paid, totals(trip).to_pay), (c.APPROVED, 0, 16000))
        self.refused("state", trips.strike, who, trip, trip.version, first.pk, "again")
        trip = trips.pay(who, trip, trip.version, 16000, self.today, c.BANK)
        self.refused("changed", trips.strike, who, trip, trip.version, first.pk, "again")
        self.assertEqual(Money.objects.get(pk=first.pk).struck_why, "Wrong trip")


class TakingBack(Case):
    def test_before_the_payment_the_request_ends(self):
        trip = self.approved()
        trip = trips.take_back(self.as_("deepak"), trip, trip.version, "cancelled")
        self.assertEqual((trip.state, totals(trip).open), (c.ENDED, 0))

    def test_after_the_payment_the_whole_advance_comes_back(self):
        trip = self.paid()
        self.spend(trip, amount=700)
        trip = self.fresh(trip)
        trip = trips.take_back(self.as_("gauri"), trip, trip.version, "cancelled")
        self.assertEqual((trip.state, totals(trip).spent, totals(trip).open), (c.SETTLE, 0, 16000))
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, 16000, self.today, c.BANK)
        self.assertEqual(trip.state, c.CLOSED)

    def test_with_money_already_handed_to_a_team_mate(self):
        trip, k, r = self.paid(), self.people["kavya"], self.people["rohit"]
        row = trips.hand_over(self.as_("kavya"), trip, k, r, 2820)
        trips.answer_handover(self.as_("rohit"), trip, row.pk, True)
        trip = self.fresh(trip)
        trip = trips.take_back(self.as_("gauri"), trip, trip.version, "cancelled")
        self.assertEqual([line.left for line in totals(trip).lines.values()], [16000 - 2820, 2820])
        row = trips.hand_over(self.as_("rohit"), trip, r, k, 2820)
        trips.answer_handover(self.as_("kavya"), trip, row.pk, True)
        self.assertEqual([line.left for line in totals(trip).lines.values()], [16000, 0])
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.KEPT, 16000, self.today)
        self.assertEqual((trip.state, [line.left for line in totals(trip).lines.values()]), (c.CLOSED, [0, 0]))

    def test_what_waited_for_an_answer_is_gone(self):
        trip = self.paid(others=())
        trip, _ = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start - ONE, trip.end, "no_ticket")
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        trip = trips.take_back(self.as_("gauri"), trip, trip.version, "cancelled")
        self.assertEqual({one.state for one in trip.extras.all()}, {c.DROPPED})
        self.assertFalse(Day.objects.filter(state__in=(c.COUNTS, c.WAITING)).exists())

    def test_nobody_is_asked_to_take_over_an_advance_that_is_gone(self):
        trip = self.paid()
        trip = trips.pass_on(self.as_("gauri"), trip, trip.version, self.people["rohit"], 100)
        trip = trips.take_back(self.as_("gauri"), trip, trip.version, "cancelled")
        self.assertEqual((trip.next_holder_id, trip.next_amount), (None, None))

    def test_a_payment_that_never_was_closes_the_trip_when_it_is_struck(self):
        trip = self.paid()
        trip = trips.take_back(self.as_("gauri"), trip, trip.version, "cancelled")
        trip = trips.strike(self.as_("gauri"), trip, trip.version, trip.money.get().pk, "The bank sent it back")
        self.assertEqual((trip.state, totals(trip).open), (c.CLOSED, 0))


class AnotherHolder(Case):
    def test_another_holder_in_the_middle(self):
        trip = self.paid()
        self.spend(trip, amount=1000)
        trip = self.fresh(trip)
        self.refused("people", trips.pass_on, self.as_("gauri"), trip, trip.version, self.people["meena"], 5)
        trip = trips.pass_on(self.as_("gauri"), trip, trip.version, self.people["rohit"], 15000)
        for key in ("kavya", "gauri", "deepak"):
            self.refused("not_yours", trips.answer_pass, self.as_(key), trip, True)
        trip = trips.answer_pass(self.as_("rohit"), trip, True)
        self.assertEqual([line.hand for line in totals(trip).lines.values()], [1000, 15000])
        self.refused("not_yours", expenses.send, self.as_("kavya"), trip, trip.version)
        trip = expenses.send(self.as_("rohit"), trip, trip.version)
        self.refused("not_yours", trips.take_back, self.as_("kavya"), trip, trip.version, "dates")
        trip = self.checked(trip)
        left = totals(trip).open
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, left, self.today, c.CASH)
        self.assertEqual((trip.state, sum(line.left for line in totals(trip).lines.values())), (c.CLOSED, 0))

    def test_the_answer_may_come_while_accounts_is_checking(self):
        trip = self.paid()
        trip = trips.pass_on(self.as_("gauri"), trip, trip.version, self.people["rohit"], 0)
        trip = self.sent(trip)
        self.spent_all(trip)
        self.refused("pass_waits", settling.finish, self.as_("gauri"), trip, trip.version)
        trip = trips.answer_pass(self.as_("rohit"), trip, False)
        self.assertEqual(settling.finish(self.as_("gauri"), trip, trip.version).state, c.SETTLE)

    def spent_all(self, trip):
        for one in trip.expenses.all():
            expenses.judge(self.as_("gauri"), one, one.version, True)

    def test_accounts_takes_the_question_back_where_nobody_answers(self):
        trip = self.paid()
        trip = trips.pass_on(self.as_("gauri"), trip, trip.version, self.people["rohit"], 100)
        trip = trips.pass_on(self.as_("gauri"), trip, trip.version, self.people["kavya"], 0)
        self.assertEqual((trip.holder, trip.next_holder, trip.next_amount), (self.people["kavya"], None, None))
        self.refused("people", trips.pass_on, self.as_("gauri"), trip, trip.version, self.people["kavya"], 0)

    def test_somebody_taken_off_cannot_take_the_advance_over(self):
        trip = self.paid()
        trip = trips.pass_on(self.as_("gauri"), trip, trip.version, self.people["rohit"], 100)
        trip = trips.take_off(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        self.refused("not_yours", trips.answer_pass, self.as_("rohit"), trip, True)
        self.assertIsNone(self.fresh(trip).next_holder_id)

    def test_who_had_the_advance_stays_on_the_trip(self):
        trip = self.paid()
        trip = trips.pass_on(self.as_("gauri"), trip, trip.version, self.people["rohit"], 0)
        trip = trips.answer_pass(self.as_("rohit"), trip, True)
        self.refused("has_money", trips.take_off, self.as_("rohit"), trip, trip.version, self.people["kavya"])

    def test_a_count_that_is_far_too_high_stops_nobody(self):
        Rate.objects.filter(kind=c.DA).update(amount="9999999")      # a mistake in the list of rates
        trip = self.request()
        self.assertEqual((trip.asked, trip.counted), (16000, c.MOST))

    def test_money_inside_the_team(self):
        trip, k, r = self.paid(), self.people["kavya"], self.people["rohit"]
        for viewer, giver, receiver, amount, code in (("meena", k, r, 5, "not_yours"), ("gauri", k, r, 5, "not_yours"), ("kavya", k, k, 5, "not_yours"),
                                                      ("kavya", k, self.people["meena"], 5, "not_yours"), ("kavya", k, r, 0, "amount"),
                                                      ("kavya", k, r, -5, "amount")):
            self.refused(code, trips.hand_over, self.as_(viewer), trip, giver, receiver, amount)
        row = trips.hand_over(self.as_("kavya"), trip, k, r, 300)
        self.refused("already_waits", trips.hand_over, self.as_("rohit"), trip, k, r, 300)
        self.refused("not_yours", trips.answer_handover, self.as_("kavya"), trip, row.pk, True)
        self.assertEqual(totals(trip).lines[r.pk].got, 0)
        self.assertEqual(trips.answer_handover(self.as_("rohit"), trip, row.pk, False).state, c.NO)
        row = trips.hand_over(self.as_("rohit"), trip, k, r, 300)
        self.assertEqual(trips.answer_handover(self.as_("rohit"), trip, row.pk, False).state, c.DROPPED)
        row = trips.hand_over(self.as_("rohit"), trip, k, r, 300)
        trips.answer_handover(self.as_("kavya"), trip, row.pk, True)
        self.refused("changed", trips.answer_handover, self.as_("kavya"), trip, row.pk, True)
        self.assertEqual((totals(trip).lines[r.pk].got, totals(trip).lines[k.pk].gave), (300, 300))

    def test_people_who_left_shelter_are_not_offered(self):
        trip = self.paid()
        Person.objects.filter(pk=self.people["meena"].pk).update(is_active=False)
        self.refused("people", trips.add_person, self.as_("kavya"), trip, trip.version, Person.objects.get(pk=self.people["meena"].pk))
