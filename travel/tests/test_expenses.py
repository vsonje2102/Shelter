"""Expenses: what the team writes down and may still change, how they are sent, and what accounts may do with them."""

from decimal import Decimal

from django.contrib.auth.models import User
from django.db import transaction

from appraisal.models import Person
from travel import constants as c
from travel import office_parts, words_events
from travel.models import Event, Expense, Place, Rate
from travel.services import expenses, settling, trips
from travel.services.expenses import Draft
from travel.services.money import totals
from travel.tests.support import ONE, Case, photo


class Spent(Case):
    def change(self, one, amount, by=None, **more):
        """The same expense again with another amount, from a page that saw `one`."""
        draft = Draft(one.head, amount, one.day, [row.person for row in one.for_rows.all()], what=one.what, **dict({"give": one.give}, **more))
        return expenses.save(self.as_(by or self.key_of(one.payer)), one.trip, draft, expense=one, version=one.version, sure=True)


class Writing(Case):
    def setUp(self):
        super().setUp()
        self.trip = self.paid(start=self.today - ONE * 6)

    def draft(self, amount=100, people=("kavya", "rohit"), **more):
        values = dict(what="to_work", give=c.PASTE)
        values.update(more)
        return Draft(values.pop("head", c.LOCAL), amount, values.pop("day", self.trip.start), [self.people[key] for key in people], **values)

    def save(self, draft, by="kavya", **more):
        return expenses.save(self.as_(by), self.trip, draft, more.pop("photos", ()), **more)

    def test_a_number_is_never_given_twice(self):
        for turn in range(3):
            one = self.save(self.draft(100 + turn))
            self.assertEqual(one.number, turn + 1)
            expenses.remove(self.as_("kavya"), one, one.version)
        self.refused("amount", self.save, self.draft(0))
        self.assertEqual(self.save(self.draft(200), by="rohit").number, 4)

    def test_the_same_expense_sent_twice_is_saved_once(self):
        first = self.save(self.draft(), sent_id="phone-7")
        self.assertEqual(self.save(self.draft(), sent_id="phone-7").pk, first.pk)
        self.assertNotEqual(self.save(self.draft(120), by="rohit", sent_id="phone-7").pk, first.pk)
        self.assertEqual(self.trip.expenses.count(), 2)

    def test_one_that_was_taken_away_does_not_come_back_from_the_phone(self):
        one = self.save(self.draft(), sent_id="phone-7")
        expenses.remove(self.as_("kavya"), one, one.version)
        self.assertIsNotNone(self.save(self.draft(), sent_id="phone-7").removed_at)
        self.assertEqual(totals(self.trip).claimed, 0)

    def test_an_expense_that_was_saved_is_found_also_after_the_trip_was_sent(self):
        one = self.save(self.draft(), sent_id="phone-7")
        self.sent(self.trip)
        self.assertEqual(self.save(self.draft(), sent_id="phone-7").pk, one.pk)
        self.refused("state", self.save, self.draft(130), sent_id="phone-8")

    def test_the_question_about_a_twin(self):
        self.save(self.draft())
        caught = self.refused("twin", self.save, self.draft(), by="rohit")
        self.assertEqual(caught.values, {"n": 1, "name": "Kavya Example"})
        for other in (self.draft("100.01"), self.draft(head=c.PRINT, what="maps"), self.draft(day=self.trip.start + ONE)):
            self.save(other, by="rohit")
        twin = self.save(self.draft(), by="rohit", sure=True)
        self.save(self.draft(what="to_hotel"), by="rohit", expense=twin, version=twin.version, sure=True)
        alone = self.save(self.draft(500))
        self.save(self.draft(500, note="By night"), expense=alone, version=alone.version)

    def test_only_the_one_who_paid_changes_it(self):
        one = self.save(self.draft())
        for key in ("rohit", "deepak", "gauri", "asha", "meena"):
            self.refused("not_yours", self.save, self.draft(90), by=key, expense=one, version=one.version)
            self.refused("not_yours", expenses.remove, self.as_(key), one, one.version)
        self.assertEqual(Expense.objects.get(pk=one.pk).amount, 100)

    def test_only_who_is_on_the_trip_writes_down(self):
        for key in ("meena", "deepak", "gauri", "asha"):
            self.refused("not_yours", self.save, self.draft(), by=key)

    def test_an_older_page_changes_nothing(self):
        one = self.save(self.draft())
        newer = self.save(self.draft(110), expense=one, version=one.version)
        for version in (one.version, "x", "²", ""):
            self.refused("changed", self.save, self.draft(120), expense=one, version=version)
            self.refused("changed", expenses.remove, self.as_("kavya"), one, version)
        self.assertEqual((newer.number, Expense.objects.get(pk=one.pk).amount), (1, 110))
        expenses.remove(self.as_("kavya"), newer, newer.version)
        self.refused("changed", self.save, self.draft(120), expense=one, version=newer.version)

    def test_an_expense_of_another_trip_cannot_be_changed_through_this_one(self):
        one = self.save(self.draft())
        other = self.paid(start=self.today - ONE * 20, others=())
        self.refused("not_yours", expenses.save, self.as_("kavya"), other, self.draft(5, day=other.start, people=("kavya",)), expense=one, version=1)

    def test_what_is_refused(self):
        before = (Expense.objects.count(), Event.objects.count(), self.fresh(self.trip).last_expense)
        for code, draft in (("head", dict(head=c.DA, what="", what_text="DA")), ("head", dict(head="x")), ("what", dict(what="tea")), ("what", dict(what="")),
                            ("what", dict(mode="rocket")), ("amount", dict(amount=-1)), ("amount", dict(amount="0.004")), ("amount", dict(amount="10000000")),
                            ("day_outside", dict(day=self.trip.end + ONE)), ("people", dict(people=())), ("people", dict(people=("kavya", "kavya"))),
                            ("people", dict(people=("meena",))), ("give", dict(pay="card")), ("give", dict(give="x")), ("give", dict(give=c.NOTHING)),
                            ("give", dict(has_bill=False)), ("give", dict(has_bill=False, proof="x")), ("paper", dict(paper="huge"))):
            self.refused(code, self.save, self.draft(**draft))
        for amount in ("abc", None, "", "NaN", "-Infinity", "1e40"):
            self.refused("amount", self.draft, amount)
        self.assertEqual((Expense.objects.count(), Event.objects.count(), self.fresh(self.trip).last_expense), before)

    def test_nothing_is_spent_tomorrow(self):
        trip = self.paid(by="meena", others=(), start=self.today - ONE, days=5)
        draft = Draft(c.LOCAL, 5, self.today + ONE, [self.people["meena"]], what="to_work", give=c.PASTE)
        self.refused("day_ahead", expenses.save, self.as_("meena"), trip, draft)

    def test_what_does_not_fit_together_is_left_out(self):
        one = self.save(self.draft(proof=c.SHOT))
        self.assertEqual((one.proof, one.paper), ("", c.PAPER_GUESS[c.LOCAL]))
        one = self.save(self.draft(7, has_bill=False, give=c.NOTHING, proof=c.SHOT, paper=c.FULL))
        self.assertEqual((one.proof, one.paper), ("", ""))

    def test_photos_go_when_the_paper_is_pasted_and_at_most_eight_stay(self):
        one = self.save(self.draft(give=c.PHOTO), photos=[photo(), photo(color="#aa0000")])
        keep = [one.files.first().key]
        one = self.save(self.draft(give=c.PHOTO), expense=one, version=one.version, keep=keep, photos=[photo(color="#00aa00")])
        self.assertEqual(one.files.filter(removed_at__isnull=True).count(), 2)
        self.refused("files_many", self.save, self.draft(give=c.PHOTO), expense=one, version=one.version,
                     photos=[photo(20, 20, "#0000{:02x}".format(n)) for n in range(c.MOST_FILES - 1)])
        self.assertEqual(one.files.filter(removed_at__isnull=True).count(), 2)
        one = self.save(self.draft(give=c.PASTE), expense=one, version=one.version)
        self.assertFalse(one.files.filter(removed_at__isnull=True).exists())


class Sending(Spent):
    def send(self, trip, by="kavya"):
        return expenses.send(self.as_(by), self.fresh(trip), self.fresh(trip).version)

    def test_a_missing_photo_stops_it(self):
        trip = self.paid()
        one = self.spend(trip, amount=100, photos=[])
        self.spend(trip, "rohit", 200, give=c.BOTH, photos=[])
        self.assertEqual(self.refused("photos", self.send, trip).values, {"numbers": "B1, B2"})
        expenses.remove(self.as_("kavya"), one, one.version)
        self.assertEqual(self.refused("photos", self.send, trip).values, {"numbers": "B2"})
        two = trip.expenses.get(number=2)
        files = self.change(two, 200, give=c.PASTE).files
        self.assertFalse(files.exists())
        self.assertEqual(self.send(trip).state, c.SENT)

    def test_only_the_holder_sends_and_not_before_the_last_day(self):
        trip = self.paid(start=self.today - ONE, days=3)
        for key in ("rohit", "deepak", "gauri"):
            self.refused("not_yours", self.send, trip, key)
        self.refused("still_travelling", self.send, trip)
        trip = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, self.today)[0]
        self.assertEqual(self.send(trip).state, c.SENT)

    def test_accounts_sends_for_somebody_who_cannot_sign_in(self):
        trip, who = self.paid(), self.as_("gauri")
        self.spend(trip, amount=50, photos=[])
        self.refused("not_yours", expenses.send_for, who, trip, trip.version)
        person, user = Person.objects.filter(pk=trip.holder_id), User.objects.filter(username="kavya")
        for gone, back in ((lambda: person.update(is_active=False), lambda: person.update(is_active=True)),
                           (lambda: user.update(is_active=False), lambda: user.update(is_active=True))):
            gone()
            trip = self.fresh(trip)
            self.refused("not_yours", expenses.send_for, self.as_("deepak"), trip, trip.version)
            with transaction.atomic():
                sent = expenses.send_for(who, trip, trip.version)
                event = sent.events.last()
                self.assertEqual((sent.state, event.what, event.role), (c.SENT, "sent_for", c.ACCOUNTS))
                self.assertIn("who cannot sign in", words_events.line(event, "en"))
                one = sent.expenses.get()
                expenses.judge(who, one, one.version, False, "not_clear")
                trip_now = settling.finish(who, self.fresh(sent), self.fresh(sent).version)
                self.assertEqual(settling.settle(who, trip_now, trip_now.version, c.BACK, totals(trip_now).open, self.today, c.CASH).state, c.CLOSED)
                transaction.set_rollback(True)
            back()

    def test_not_before_the_trip_is_over(self):
        trip = self.paid(start=self.today - ONE, days=4)
        User.objects.filter(username="kavya").update(is_active=False)
        trip = self.fresh(trip)
        self.refused("still_travelling", expenses.send_for, self.as_("gauri"), trip, trip.version)

    def test_taking_it_back_only_before_the_first_check(self):
        trip = self.sent()
        for key in ("rohit", "gauri"):
            self.refused("checking", expenses.pull_back, self.as_(key), trip, trip.version)
        trip = expenses.pull_back(self.as_("kavya"), trip, trip.version)
        self.assertEqual(trip.state, c.OPEN)
        trip = self.send(trip)
        self.assertEqual(trip.events.last().what, "sent_again")
        one = trip.expenses.get()
        one = expenses.judge(self.as_("gauri"), one, one.version, False, "not_clear")
        self.refused("checking", expenses.pull_back, self.as_("kavya"), trip, trip.version)
        expenses.unjudge(self.as_("gauri"), one)
        expenses.pull_back(self.as_("kavya"), trip, trip.version)


class Checking(Spent):
    def setUp(self):
        super().setUp()
        trip = self.paid()
        self.one, self.two, self.three = [self.spend(trip, amount=amount, **more) for amount, more in
                                          ((100, {}), (200, {}), (300, dict(has_bill=False, give=c.NOTHING)))]
        self.trip = self.sent(trip)
        self.who = self.as_("gauri")

    def now(self, one):
        return Expense.objects.get(pk=one.pk)

    def test_an_answer_to_an_older_version_is_refused(self):
        expenses.pull_back(self.as_("kavya"), self.trip, self.trip.version)
        self.change(self.one, 150)
        self.send()
        self.refused("changed", expenses.judge, self.who, self.one, self.one.version, True)
        self.assertEqual(self.now(self.one).state, c.NEW)

    def send(self):
        trip = self.fresh(self.trip)
        return expenses.send(self.as_("kavya"), trip, trip.version)

    def test_a_colleague_who_looked_at_the_same_page_does_not_overrule(self):
        expenses.judge(self.who, self.one, self.one.version, False, "not_clear")
        self.refused("changed", expenses.judge, self.as_("chitra"), self.one, self.one.version, True)
        again = expenses.judge(self.as_("chitra"), self.one, self.now(self.one).version, True)
        self.assertEqual((again.state, again.reason, again.checked_by), (c.ACCEPTED, "", "chitra"))

    def test_all_with_a_bill_that_were_seen_as_they_are(self):
        seen = {one.key: one.version for one in (self.one, self.two, self.three)}
        expenses.judge(self.who, self.two, self.two.version, False, "not_clear")
        self.assertEqual(expenses.accept_with_bill(self.who, self.trip, seen), 1)
        self.assertEqual([self.now(one).state for one in (self.one, self.two, self.three)], [c.ACCEPTED, c.REFUSED, c.NEW])
        self.assertEqual(expenses.accept_with_bill(self.who, self.trip, {"x": "y"}), 0)

    def test_rejecting_needs_a_reason(self):
        self.refused("reason", expenses.judge, self.who, self.one, self.one.version, False)
        self.refused("words", expenses.judge, self.who, self.one, self.one.version, False, "other")

    def test_what_is_accepted_cannot_be_changed_any_more_and_the_rest_can(self):
        one = expenses.judge(self.who, self.one, self.one.version, True)
        two = expenses.judge(self.who, self.two, self.two.version, False, "no_match")
        trip = expenses.ask_fix(self.who, self.trip, self.trip.version, "no_match", numbers=[2])
        self.assertEqual((trip.state, trip.events.last().data["numbers"]), (c.FIX, ["B2"]))
        self.refused("accepted_already", self.change, one, 90)
        self.refused("accepted_already", expenses.remove, self.as_("kavya"), one, one.version)
        two = self.change(two, 190)
        self.assertEqual((two.state, two.reason, two.number, two.checked_by), (c.NEW, "", 2, ""))
        trip = self.send()
        self.refused("checking", expenses.pull_back, self.as_("kavya"), trip, trip.version)
        self.refused("unchecked", settling.finish, self.who, trip, trip.version)

    def test_accounts_never_changes_an_amount(self):
        """Also not by the ways of the team: there is no act that lets somebody else than the payer do it."""
        for key in ("gauri", "chitra", "asha", "deepak"):
            self.refused("not_yours", self.change, self.one, 1, key)
            expenses.ask_fix(self.who, self.fresh(self.trip), self.fresh(self.trip).version, "not_clear")
            self.refused("not_yours", self.change, self.one, 1, key)
            self.send()
        expenses.set_paper(self.who, self.spend_pasted(), c.FULL)
        self.assertEqual([one.amount for one in self.trip.expenses.all()][:3], [100, 200, 300])

    def spend_pasted(self):
        expenses.pull_back(self.as_("kavya"), self.fresh(self.trip), self.fresh(self.trip).version)
        one = self.spend(self.trip, amount=400, give=c.PASTE)
        self.send()
        return one

    def test_everybody_who_may_sends_the_expenses_back(self):
        for key in ("deepak", "gauri"):
            trip = expenses.ask_fix(self.as_(key), self.fresh(self.trip), self.fresh(self.trip).version, "not_clear")
            self.assertEqual(trip.events.last().role, c.MANAGER if key == "deepak" else c.ACCOUNTS)
            self.send()
        for key in ("kavya", "rohit", "meena"):
            self.refused("not_yours", expenses.ask_fix, self.as_(key), self.fresh(self.trip), self.fresh(self.trip).version, "not_clear")

    def test_sizes_by_the_team_and_accounts_until_the_trip_is_closed(self):
        row = self.one.files.get()
        for key in ("kavya", "rohit", "gauri"):
            self.assertEqual(expenses.set_size(self.as_(key), row, "3").size, 3)
        for key in ("deepak", "asha", "meena"):
            self.refused("not_yours", expenses.set_size, self.as_(key), row, 3)
        for size in (-1, len(c.PHOTO_SIZES), "x", "1.5"):
            self.refused("size", expenses.set_size, self.who, row, size)
        self.assertIsNone(expenses.set_size(self.who, row, None).size)
        self.refused("not_yours", expenses.set_paper, self.who, self.one, c.FULL)
        pasted = self.spend_pasted()
        self.refused("paper", expenses.set_paper, self.who, pasted, "huge")
        self.assertEqual(expenses.set_paper(self.as_("rohit"), pasted, c.BIGGER).paper, c.BIGGER)


class WithoutRates(Case):
    def test_a_trip_works_and_accounts_types_the_da_rate(self):
        trip = self.paid(place=Place.objects.create(name="Example City"), others=())
        trip.travellers.update(rate=None, rate_for="")
        Rate.objects.all().delete()
        trip = self.checked_but_open(trip)
        self.assertEqual(self.refused("without_rate", settling.finish, self.as_("gauri"), trip, trip.version).values, {"name": "Kavya Example"})
        self.refused("amount", expenses.set_rate, self.as_("gauri"), trip, trip.version, self.people["kavya"], 100001)
        trip = expenses.set_rate(self.as_("gauri"), trip, trip.version, self.people["kavya"], "412.50")
        self.assertIn(Decimal("412.50"), [rate for _, rate in office_parts.context(self.as_("gauri"), trip, totals(trip))["office"]["rates"]])
        trip = expenses.set_rate(self.as_("gauri"), trip, trip.version, self.people["kavya"], "4125")      # a wrong one is typed again
        trip = expenses.set_rate(self.as_("gauri"), trip, trip.version, self.people["kavya"], "412.50")
        trip.travellers.update(rate_for="Everybody, every city")
        self.refused("changed", expenses.set_rate, self.as_("gauri"), trip, trip.version, self.people["kavya"], 5)
        self.assertEqual(totals(settling.finish(self.as_("gauri"), trip, trip.version)).da, 4 * 412.5)

    def checked_but_open(self, trip):
        trip = self.sent(trip)
        for one in trip.expenses.all():
            expenses.judge(self.as_("gauri"), one, one.version, True)
        return trip

    def test_somebody_without_any_day_needs_no_rate(self):
        trip = self.paid(start=self.today - ONE * 2, days=1)
        trip = trips.set_day(self.as_("rohit"), trip, self.people["rohit"], trip.start, False)
        trip.travellers.filter(person=self.people["rohit"]).update(rate=None)
        self.assertEqual(totals(trip).without_rate, [])
