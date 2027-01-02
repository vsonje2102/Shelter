"""Two people who press at the same moment, each with a database connection of their own, as on the server.

held(first, second): the first act is done but not written yet when the second one starts, which is the worst moment there is.
together(...): all start at once, several times over. Whatever is refused is refused in the usual words; nothing else may come out,
above all no deadlock.
"""

import shutil
import threading
import time

from django.db import connection, connections, transaction
from django.test import TransactionTestCase, override_settings

from travel import constants as c
from travel.models import Counter, Day, Event, Expense, Extra, Money, Setup, Trip
from travel.services import expenses, settling, trips
from travel.services.expenses import Draft
from travel.services.money import totals
from travel.services.refused import Refused
from travel.tests import support
from travel.tests.support import ONE, Case

DONE = "done"


@override_settings(MEDIA_ROOT=support.MEDIA)
class SameMoment(TransactionTestCase):
    """The office of support.Case, in a database that several connections see."""

    as_, request, fresh, approved, boss_of, paid = Case.as_, Case.request, Case.fresh, Case.approved, Case.boss_of, Case.paid
    spend, sent, key_of, checked, refused = Case.spend, Case.sent, Case.key_of, Case.checked, Case.refused

    def setUp(self):
        Case.setUpTestData.__func__(type(self))
        Case.setUp(self)

    def tearDown(self):
        shutil.rmtree(support.MEDIA, ignore_errors=True)

    def start(self, work, results, place, before=None, after=None):
        def run():
            try:
                if before:
                    before()
                with transaction.atomic():
                    found = work()
                    results[place] = DONE
                    if after:
                        after()
                self.found[place] = found
            except Refused as refused:
                results[place] = refused.code
            except Exception as error:  # noqa: BLE001 - also a deadlock has to reach the test
                results[place] = "{}: {}".format(type(error).__name__, error)
            finally:
                connections.close_all()
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread

    def waits(self):
        """Whether some connection to this database waits for a lock of another one."""
        with connection.cursor() as cursor:
            cursor.execute("select count(*) from pg_stat_activity where datname = current_database() and wait_event_type = 'Lock'")
            return cursor.fetchone()[0] > 0

    def held(self, first, second):
        """What came of the two, in their order."""
        results, self.found = [None, None], [None, None]
        done, go = threading.Event(), threading.Event()

        def hold():
            done.set()
            go.wait(10)
        threads = [self.start(first, results, 0, after=hold)]
        self.assertTrue(done.wait(10), results)
        threads.append(self.start(second, results, 1))
        until = time.time() + 3
        while time.time() < until and results[1] is None and not self.waits():
            time.sleep(.01)
        go.set()
        for thread in threads:
            thread.join(20)
        self.assertNotIn(None, results, "still waiting")
        return results

    def together(self, *works):
        results, self.found = [None] * len(works), [None] * len(works)
        barrier = threading.Barrier(len(works))
        threads = [self.start(work, results, place, before=lambda: barrier.wait(10)) for place, work in enumerate(works)]
        for thread in threads:
            thread.join(30)
        self.assertNotIn(None, results, "still waiting")
        return results

    def one_wins(self, first, second, code):
        """Held against each other; the second is refused with this code."""
        self.assertEqual(self.held(first, second), [DONE, code])


class Accounts(SameMoment):
    def test_two_press_pay(self):
        trip = self.approved()
        pay = lambda key: lambda: trips.pay(self.as_(key), trip, trip.version, 16000, self.today, c.BANK, key)  # noqa: E731
        self.one_wins(pay("gauri"), pay("chitra"), "changed")
        self.assertEqual((Money.objects.count(), totals(self.fresh(trip)).paid, Event.objects.filter(what="paid").count()), (1, 16000, 1))

    def test_many_press_pay(self):
        for turn in range(4):
            trip = self.approved(start=self.today - ONE * (10 + 5 * turn), others=())
            works = [lambda key=key: trips.pay(self.as_(key), trip, trip.version, 16000, self.today, c.BANK) for key in ("gauri", "chitra") * 3]
            self.assertEqual(sorted(self.together(*works)), ["changed"] * 5 + [DONE])
            self.assertEqual(totals(self.fresh(trip)).paid, 16000)

    def test_one_accepts_and_one_rejects(self):
        trip = self.sent()
        one = trip.expenses.get()
        self.one_wins(lambda: expenses.judge(self.as_("gauri"), one, one.version, True),
                      lambda: expenses.judge(self.as_("chitra"), one, one.version, False, "not_clear"), "changed")
        one = Expense.objects.get(pk=one.pk)
        self.assertEqual((one.state, one.reason, one.checked_by), (c.ACCEPTED, "", "gauri"))

    def test_one_accepts_while_the_holder_takes_the_expenses_back(self):
        trip = self.sent()
        one = trip.expenses.get()
        self.one_wins(lambda: expenses.judge(self.as_("gauri"), one, one.version, True),
                      lambda: expenses.pull_back(self.as_("kavya"), trip, trip.version), "checking")
        expenses.unjudge(self.as_("gauri"), one)
        one = trip.expenses.get()
        self.one_wins(lambda: expenses.pull_back(self.as_("kavya"), trip, trip.version),
                      lambda: expenses.judge(self.as_("gauri"), one, one.version, True), "state")

    def test_two_settle_the_same_balance(self):
        trip = self.checked()
        left = totals(trip).open
        settle = lambda key: lambda: settling.settle(self.as_(key), trip, trip.version, c.BACK, left, self.today, c.CASH)  # noqa: E731
        self.one_wins(settle("gauri"), settle("chitra"), "changed")
        self.assertEqual((self.fresh(trip).state, totals(trip).open), (c.CLOSED, 0))

    def test_kept_money_is_used_by_one_of_two_trips(self):
        Setup.objects.create(before_days=400)
        for turn in range(3):
            old = self.checked(start=self.today - ONE * (10 + turn * 30), others=())
            old = settling.settle(self.as_("gauri"), old, old.version, c.KEPT, totals(old).open, self.today)
            kept = old.money.get(kind=c.KEPT)
            new = [self.approved(start=self.today - ONE * (20 + turn * 30 + 5 * n), days=2, others=()) for n in range(2)]
            works = [lambda trip=trip: trips.pay(self.as_("gauri"), trip, trip.version, 0, self.today, "", reason="part_now", use=[kept.pk]) for trip in new]
            self.assertEqual(self.held(*works) if turn == 0 else sorted(self.together(*works), reverse=True), [DONE, "changed"])
            self.assertEqual(Money.objects.filter(source=kept).count(), 1)

    def test_kept_money_is_used_in_parts_at_the_same_moment_and_never_more_than_there_is(self):
        Setup.objects.create(before_days=400)
        for turn in range(3):
            old = self.checked(start=self.today - ONE * (10 + turn * 30), others=())
            old = settling.settle(self.as_("gauri"), old, old.version, c.KEPT, totals(old).open, self.today)
            kept = old.money.get(kind=c.KEPT)
            most = kept.amount - 1000
            new = [self.approved(start=self.today - ONE * (20 + turn * 30 + 5 * n), days=2, others=(), amount=most) for n in range(2)]
            works = [lambda trip=trip: trips.pay(self.as_("gauri"), trip, trip.version, 0, self.today, "", reason="part_now", use=[kept.pk]) for trip in new]
            works.append(lambda: settling.kept_back(self.as_("gauri"), old, old.version, kept.pk, 500, self.today, c.CASH))
            found = self.together(*works)
            self.assertLessEqual(set(found), {DONE, "changed", "amount_most"})
            used = sum(row.amount for row in Money.objects.filter(source=kept))
            self.assertEqual(used, kept.amount, found)

    def test_kept_money_is_struck_while_it_is_used(self):
        old = self.checked(others=())
        old = settling.settle(self.as_("gauri"), old, old.version, c.KEPT, 100, self.today)
        kept, new = old.money.get(kind=c.KEPT), self.approved(start=self.today - ONE * 20, others=())
        use = lambda: trips.pay(self.as_("gauri"), new, new.version, 0, self.today, "", reason="part_now", use=[kept.pk])  # noqa: E731
        self.one_wins(lambda: trips.strike(self.as_("chitra"), old, old.version, kept.pk, "wrong"), use, "changed")
        self.assertFalse(Money.objects.filter(source=kept).exists())

    def test_finish_while_more_days_are_asked(self):
        """The holder can ask only before sending, so the two meet over sending and taking back."""
        trip = self.sent()
        for one in trip.expenses.all():
            expenses.judge(self.as_("gauri"), one, one.version, True)
        longer = lambda: trips.change_days(self.as_("kavya"), trip, self.fresh(trip).version, trip.start, trip.end + ONE, "no_ticket")  # noqa: E731
        self.one_wins(lambda: settling.finish(self.as_("gauri"), trip, trip.version), longer, "changed")
        self.assertEqual((self.fresh(trip).state, Extra.objects.count()), (c.SETTLE, 0))

    def test_finish_while_the_manager_answers_more_days(self):
        trip = self.paid()
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, trip.end + ONE, "no_ticket")
        trip = self.sent(trip)
        for one in trip.expenses.all():
            expenses.judge(self.as_("gauri"), one, one.version, True)
        self.one_wins(lambda: trips.answer_extra(self.as_("deepak"), trip, trip.version, extra.pk, True),
                      lambda: settling.finish(self.as_("gauri"), trip, trip.version), "changed")
        self.assertEqual((self.fresh(trip).state, self.fresh(trip).days), (c.SENT, 5))

    def test_finish_while_a_bill_is_looked_at_again(self):
        trip = self.sent()
        one = trip.expenses.get()
        one = expenses.judge(self.as_("gauri"), one, one.version, True)
        self.one_wins(lambda: settling.finish(self.as_("gauri"), trip, trip.version), lambda: expenses.unjudge(self.as_("chitra"), one), "state")
        self.assertEqual(Expense.objects.get(pk=one.pk).state, c.ACCEPTED)


class Managers(SameMoment):
    def test_the_manager_approves_while_the_team_changes_the_request(self):
        trip = self.request()
        data = trips.Ask(self.nagpur, trip.start, trip.end, [], 20000, work=self.work, reason="buy")
        works = (lambda: trips.ask_again(self.as_("kavya"), trip, trip.version, data), lambda: trips.approve(self.as_("deepak"), trip, trip.version))
        self.one_wins(works[0], works[1], "changed")
        self.assertEqual((self.fresh(trip).state, self.fresh(trip).approved), (c.ASKED, None))
        trip = self.fresh(trip)
        self.one_wins(works[1], works[0], "changed")
        self.assertEqual((self.fresh(trip).state, self.fresh(trip).approved), (c.APPROVED, 20000))

    def test_two_levels_give_different_answers(self):
        for turn in range(4):
            trip = self.request(start=self.today - ONE * (10 + 5 * turn), others=())
            Trip.objects.filter(pk=trip.pk).update(asked_at=trip.asked_at - ONE * 2)
            found = self.together(lambda: trips.approve(self.as_("deepak"), trip, trip.version),
                                  lambda: trips.reject(self.as_("bharat"), trip, trip.version, "dates"))
            self.assertEqual(sorted(found), ["changed", DONE])
            self.assertEqual(trip.events.exclude(what="asked").count(), 1)

    def test_an_answer_while_the_request_closes_by_itself(self):
        trip = self.request()
        Trip.objects.filter(pk=trip.pk).update(asked_at=trip.asked_at - ONE * 6)
        self.one_wins(lambda: trips.approve(self.as_("deepak"), trip, trip.version), lambda: trips.lapse(trip), "state")
        self.assertEqual(self.fresh(trip).state, c.APPROVED)

    def test_the_approval_is_taken_back_while_accounts_pays(self):
        trip = self.approved()
        works = (lambda: trips.take_back(self.as_("deepak"), trip, trip.version, "cancelled"),
                 lambda: trips.pay(self.as_("gauri"), trip, trip.version, 16000, self.today, c.BANK))
        self.one_wins(works[0], works[1], "changed")
        self.assertEqual((self.fresh(trip).state, Money.objects.count()), (c.ENDED, 0))


class Team(SameMoment):
    def draft(self, trip, amount=100, day=None):
        return Draft(c.LOCAL, amount, day or trip.start, [self.people["kavya"]], what="to_work", give=c.PASTE)

    def test_two_phones_send_the_same_expense(self):
        trip = self.paid()
        save = lambda: expenses.save(self.as_("kavya"), trip, self.draft(trip), sent_id="phone-1")  # noqa: E731
        self.assertEqual(self.held(save, save), [DONE, DONE])
        self.assertEqual((Expense.objects.count(), self.found[0].pk == self.found[1].pk, self.fresh(trip).last_expense), (1, True, 1))

    def test_many_expenses_at_once_have_numbers_of_their_own(self):
        trip = self.paid()
        works = [lambda key=key, n=n: expenses.save(self.as_(key), trip, self.draft(trip, 10 + n)) for n, key in enumerate(("kavya", "rohit") * 4)]
        self.assertEqual(self.together(*works), [DONE] * 8)
        self.assertEqual(sorted(Expense.objects.values_list("number", flat=True)), list(range(1, 9)))

    def test_an_expense_is_written_while_the_trip_is_sent(self):
        trip = self.paid()
        self.spend(trip, amount=50)
        trip = self.fresh(trip)
        self.one_wins(lambda: expenses.send(self.as_("kavya"), trip, trip.version), lambda: expenses.save(self.as_("rohit"), trip, self.draft(trip)), "state")
        self.assertEqual(Expense.objects.count(), 1)

    def test_the_same_request_sent_twice(self):
        data = lambda: trips.Ask(self.nagpur, self.today, self.today, [], 500, work=self.work, reason="buy")  # noqa: E731
        work = lambda: trips.ask(self.as_("kavya"), data(), "phone-1")  # noqa: E731
        self.assertEqual(self.held(work, work), [DONE, DONE])
        self.assertEqual((Trip.objects.count(), self.found[0].pk == self.found[1].pk, Counter.objects.get().last), (1, True, 1))

    def test_numbers_of_trips_asked_at_once_have_no_gaps(self):
        keys = ("kavya", "rohit", "meena", "deepak", "gauri", "chitra")
        works = [lambda key=key: trips.ask(self.as_(key), trips.Ask(self.nagpur, self.today, self.today, [], 500, work=self.work, reason="buy")) for key in keys]
        self.assertEqual(self.together(*works), [DONE] * 6)
        self.assertEqual(sorted(int(number[-4:]) for number in Trip.objects.values_list("number", flat=True)), [1, 2, 3, 4, 5, 6])

    def ask(self, by, other, start, days=3):
        return lambda: trips.ask(self.as_(by), trips.Ask(self.nagpur, start, start + ONE * (days - 1), [self.people[other]], 500, work=self.work, reason="buy"))

    def counted_once(self):
        days = list(Day.objects.filter(state__in=(c.COUNTS, c.WAITING)).values_list("person", "day"))
        self.assertEqual(len(days), len(set(days)))
        return len(days)

    def test_two_trips_take_the_same_days(self):
        """Each asks for the same two people in another order, which is how two requests would wait for each other for ever."""
        for turn in range(4):
            start = self.today + ONE * 10 * turn
            works = self.ask("kavya", "rohit", start), self.ask("rohit", "kavya", start)
            self.assertEqual(self.held(*works) if turn == 0 else self.together(*works), [DONE, DONE])
            self.assertEqual(self.counted_once(), 6 * (turn + 1))

    def test_two_trips_over_the_new_year_take_the_same_days(self):
        """Their numbers come from two counters, so nothing but the days themselves stands between them."""
        Setup.objects.create(before_days=400)
        new_year = self.today.replace(month=1, day=1)
        for turn in range(5):
            found = self.together(self.ask("kavya", "rohit", new_year - ONE, 4), self.ask("rohit", "kavya", new_year, 4))
            self.assertIn(sorted(found), ([DONE, DONE], ["day_taken", DONE]))
            self.counted_once()
            for trip in Trip.objects.filter(state=c.ASKED):
                trips.withdraw(self.as_(self.key_of(trip.maker)), trip, trip.version)

    def test_two_longer_trips_take_the_same_days(self):
        for turn in range(3):
            end = self.today + ONE * 20 * turn
            one = self.approved(start=end - ONE, days=2, others=("rohit",))
            two = self.approved(by="rohit", start=end + ONE * 5, days=2, others=("kavya",))
            found = self.together(lambda: trips.change_days(self.as_("kavya"), one, one.version, one.start, one.end + ONE * 4, "no_ticket"),
                                  lambda: trips.change_days(self.as_("rohit"), two, two.version, two.start - ONE * 4, two.end, "no_ticket"))
            self.assertIn(sorted(found), ([DONE, DONE], ["day_taken", DONE]))
            self.counted_once()

    def test_two_people_move_days_the_other_way_round(self):
        """Both trips change in both acts."""
        start = self.today - ONE * 6
        one = self.paid(start=start, others=())
        two = self.paid(by="rohit", others=("kavya",), start=start)
        one = trips.set_day(self.as_("kavya"), one, self.people["kavya"], start, False)
        two = trips.set_day(self.as_("kavya"), two, self.people["kavya"], start, True)
        for turn in range(6):
            here, there = (one, two) if turn % 2 == 0 else (two, one)
            works = (lambda: trips.set_day(self.as_("kavya"), here, self.people["kavya"], start, True),
                     lambda: trips.set_day(self.as_("kavya"), there, self.people["kavya"], start + ONE, True))
            self.assertEqual(self.held(*works) if turn < 2 else self.together(*works), [DONE, DONE])
            self.counted_once()

    def test_a_day_is_not_moved_away_from_a_trip_that_is_just_sent(self):
        start = self.today - ONE * 6
        one, two = self.paid(start=start, others=()), self.paid(by="rohit", others=("kavya",), start=start)
        self.one_wins(lambda: expenses.send(self.as_("kavya"), one, one.version),
                      lambda: trips.set_day(self.as_("kavya"), two, self.people["kavya"], start, True), "day_taken")
        self.assertEqual(totals(one).da, 4 * 550)

    def test_both_answer_the_same_handover(self):
        trip = self.paid()
        row = trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 300)
        self.one_wins(lambda: trips.answer_handover(self.as_("rohit"), trip, row.pk, True),
                      lambda: trips.answer_handover(self.as_("kavya"), trip, row.pk, False), "changed")
        self.assertEqual(totals(trip).lines[self.people["rohit"].pk].got, 300)
