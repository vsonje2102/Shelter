"""The reports: every total of one report is the same in all others, for any filters. People, trips and amounts are made up."""

import datetime
import random
from decimal import Decimal
from urllib.parse import urlencode

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from travel import constants as c
from travel import words
from travel.models import Correction, Day, Expense, ForWhom, Handover, Money, Setup, Traveller, Trip, Work
from travel.services import report_pieces as pieces
from travel.services import reports, settling, trips
from travel.services.money import totals
from travel.services.report_pieces import Filters
from travel.services.reports import Reports
from travel.tests.support import ONE, Case

COST = ("people", "trips", "types", "projects", "cities")


class Trips(Case):
    """Trips of every kind, written straight into the tables, so that many are made fast."""

    def setUp(self):
        super().setUp()
        self.dice = random.Random(20270102)
        self.works = [self.work, Work.objects.create(name="Mapping", name_mr="मॅपिंग", project="Mapping  project", donor="Example Donor B"),
                      Work.objects.create(name="Mapping, second part", project="mapping project", donor="=1+1"), Work.objects.create(name="Without a project"), None]
        self.crowd = [self.people[key] for key in ("kavya", "rohit", "deepak", "meena", "bharat")]

    def amount(self, most=900000):
        return Decimal(self.dice.randint(1, most)) / 100

    def trip(self, state=None, start=None, number=0):
        dice = self.dice
        state = state or dice.choice((c.CLOSED, c.CLOSED, c.CLOSED, c.SETTLE, c.SENT, c.FIX, c.OPEN, c.REJECTED))
        start = start or datetime.date(2026, 3, 20) + ONE * dice.randint(0, 200)
        days, people = dice.randint(1, 6), dice.sample(self.crowd, dice.randint(1, 4))
        end, now = start + ONE * (days - 1), timezone.now()
        gone = now if state in c.DONE and dice.random() < .15 else None
        trip = Trip.objects.create(number="TR-{}-{:04d}".format(start.year, number or Trip.objects.count() + 5000), maker=people[0], holder=people[0], origin=self.pune, purpose="Visit",
                                   place=dice.choice((self.nagpur, self.thane)), work=dice.choice(self.works), start=start, end=end, state=state, taken_back_at=gone,
                                   checked_at=now if state in c.DONE else None, closed_at=now if state == c.CLOSED else None)
        for order, person in enumerate(people, 1):
            row = Traveller.objects.create(trip=trip, person=person, order=order, rate=self.amount(70000), state=c.LEFT if order > 1 and dice.random() < .1 else c.IN)
            Day.objects.bulk_create([Day(traveller=row, person=person, day=start + ONE * n, part=dice.choice((100, 100, 50, 33)),
                                         state=c.OFF if gone or state == c.REJECTED or row.state == c.LEFT or dice.random() < .2 or self.taken(person, start + ONE * n) else c.COUNTS) for n in range(days)])
        for n in range(1, dice.randint(1, 6)):
            one = Expense.objects.create(trip=trip, number=n, sent_id=str(n), payer=dice.choice(people), head=dice.choice(c.EXPENSE_HEADS), what_text="+ tea", amount=self.amount(),
                                         day=start + ONE * dice.randint(-3, days - 1), has_bill=dice.random() < .7, give=dice.choice((c.PHOTO, c.PASTE)),
                                         state=dice.choice((c.ACCEPTED, c.ACCEPTED, c.ACCEPTED, c.REFUSED)) if state in c.DONE else dice.choice((c.NEW, c.REFUSED, c.ACCEPTED)), reason="old_bill",
                                         removed_at=now if dice.random() < .1 else None)
            ForWhom.objects.bulk_create([ForWhom(expense=one, person=person) for person in dice.sample(people, dice.randint(1, len(people)))])
        if state in c.LIVE + (c.CLOSED,):
            Money.objects.create(trip=trip, kind=c.ADVANCE, person=people[0], amount=self.amount(), day=start, way=c.UPI, number="U{}".format(trip.pk), noted_by="gauri")
            Money.objects.create(trip=trip, kind=c.ADVANCE, person=people[0], amount=5, day=start, noted_by="gauri", struck_at=now)
            if len(people) > 1:
                Handover.objects.create(trip=trip, giver=people[0], receiver=people[1], amount=self.amount(), noted_by=people[0], state=dice.choice((c.YES, c.WAITING)))
        if state == c.CLOSED and dice.random() < .4:
            Correction.objects.create(trip=trip, person=dice.choice(people), head=dice.choice(c.HEADS)[0], amount=self.amount() * dice.choice((1, -1)), day=end + ONE * dice.randint(5, 60),
                                      reason="=cmd", noted_by="gauri")
        return trip

    @staticmethod
    def taken(person, day):
        return Day.objects.filter(person=person, day=day, state__in=(c.COUNTS, c.WAITING)).exists()

    def many(self, count=45):
        return [self.trip() for _ in range(count)]


class Numbers(Trips):
    def picks(self):
        march, year = (datetime.date(2026, 3, 1), datetime.date(2026, 3, 31)), (datetime.date(2026, 4, 1), datetime.date(2027, 3, 31))
        found = []
        for by in (pieces.LAST_DAY, pieces.EXPENSE_DAY):
            for first, last in ((None, None), march, year, (datetime.date(2026, 6, 7), datetime.date(2026, 7, 19))):
                for more in ({}, {"waiting": True}, {"person": self.people["rohit"].pk, "waiting": True}, {"city": self.nagpur.pk}, {"project": "Mapping project"}, {"project": "-"}, {"donor": "=1+1"},
                             {"work": self.work.pk}):
                    found.append(Filters(first, last, picked=True, by=by, **more))
        return found

    def test_many_trips_at_once_give_the_same_sums(self):
        made = self.many()
        found = pieces.totals_of(Trip.objects.all())
        self.assertEqual(len(found), len(made))
        names = ("da", "claimed", "refused", "accepted", "expenses_sum", "no_bill", "paid", "given_back", "to_staff", "pending", "spent", "balance", "open", "by_head")
        for trip in made:
            one, other = totals(trip), found[trip.pk]
            self.assertEqual([getattr(one, name) for name in names], [getattr(other, name) for name in names])
            parts = ("person", "days", "waiting_days", "da", "paid", "shared", "got", "gave", "hand", "left", "cost", "by_head")
            self.assertEqual([[getattr(line, name) for name in parts] for line in one.lines.values()], [[getattr(line, name) for name in parts] for line in other.lines.values()])
            self.assertEqual(other.trip.pk, trip.pk)

    def test_the_pieces_of_a_trip_are_its_totals(self):
        self.many()
        for by in (pieces.LAST_DAY, pieces.EXPENSE_DAY):
            for trip in Trip.objects.filter(state__in=c.DONE + c.RUNNING):
                found = totals(trip)
                sums = pieces.Sums(pieces.pieces_of(found, by))
                self.assertEqual(sums.accepted + sums.waiting, found.spent)
                self.assertEqual(sums.accepted if trip.state not in c.DONE else sums.waiting, 0)
                self.assertEqual(sums.rejected, found.refused)
                each = {}
                for piece in pieces.pieces_of(found, by):
                    if piece.status in (pieces.ACCEPTED, pieces.WAITING):
                        for person, part in piece.parts.items():
                            each[person] = each.get(person, 0) + part
                self.assertEqual({pk: line.cost for pk, line in found.lines.items() if line.cost}, {pk: part for pk, part in each.items() if part})

    def test_every_report_has_the_same_totals(self):
        self.many()
        some = 0
        for filters in self.picks():
            found = Reports(filters, words.ENGLISH)
            sums = found.sums
            some += bool(sums.accepted) + bool(sums.waiting)
            for kind in COST:
                for table in found.table(kind):
                    self.assertEqual(table.sum("accepted"), sums.accepted, (kind, table.code))
                    self.assertEqual(table.sum("no_bill"), sums.no_bill)
                    self.assertEqual(table.sum("rejected"), sums.rejected)
                    if filters.waiting:
                        self.assertEqual(table.sum("waiting"), sums.waiting)
                    for row in table.rows if kind == "people" else ():
                        self.assertEqual(sum(row.values["head_" + code] for code, _ in c.HEADS), row.values["accepted"])
            lists = [(table, {total.title: table.sum("amount", total) for total in table.totals}) for table in (found.expenses()[0], found.shares())]
            for _, lines in lists:
                self.assertEqual((lines["Accepted"], lines.get("Waiting", 0), lines.get("Rejected", 0)), (sums.accepted, sums.waiting, sums.rejected))
            table = found.nobill()[0]
            self.assertEqual(table.sum("amount", table.totals[0]), sums.no_bill)
            self.assertEqual(table.sum("amount", table.totals[-1]), sums.rejected)
            if filters.by == pieces.LAST_DAY and not filters.person:
                self.assertEqual(table_sum(found.tally()[0], "Journal"), sums.accepted)
                table = found.trips()[0]
                self.assertEqual(table.sum("advance") - table.sum("accepted") - (table.sum("waiting") if filters.waiting else 0)
                                 + sum(one.amount for one in found.pieces if one.kind == pieces.CORRECTION), table.sum("balance"))
        self.assertGreater(some, 60)

    def test_months_and_people_add_up_to_everything(self):
        self.many()
        for by in (pieces.LAST_DAY, pieces.EXPENSE_DAY):
            whole = Reports(Filters(picked=True, by=by), words.ENGLISH).sums.accepted
            months = [pieces.month_of(datetime.date(2026 + n // 12, n % 12 + 1, 1)) for n in range(24)]
            self.assertEqual(sum(Reports(Filters(first, last, picked=True, by=by), words.ENGLISH).sums.accepted for first, last in months), whole)
            self.assertEqual(sum(Reports(Filters(picked=True, by=by, person=person.pk), words.ENGLISH).sums.accepted for person in self.people.values()), whole)

    def test_three_people_share_to_the_paisa(self):
        trip = self.paid(others=("rohit", "meena"), by="kavya")
        self.spend(trip, amount="100.00", head=c.HOTEL)
        self.spend(trip, by="rohit", amount="0.01", people=("kavya", "rohit", "meena"))
        trip = self.checked(self.sent(trip))
        found = Reports(Filters(picked=True), words.ENGLISH)
        rows = {row.values["person"].split()[0]: row.values for row in found.people()[0].rows}
        self.assertEqual([rows[name]["head_hotel"] for name in ("Kavya", "Rohit", "Meena")], [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")])
        self.assertEqual(found.people()[0].sum("accepted"), totals(trip).spent)
        self.assertEqual(rows["Rohit"]["accepted"], 4 * 500 + Decimal("33.33"))

    def test_two_people_of_one_name_are_two(self):
        self.people["rohit"].name = "kavya  example"
        self.people["rohit"].save()
        self.checked()
        names = [row.values["person"] for row in Reports(Filters(picked=True), words.ENGLISH).people()[0].rows]
        self.assertEqual(len({name.casefold() for name in names}), 2)


def table_sum(table, title):
    return next(table.sum("amount", total) for total in table.totals if total.title == title)


class WhatCounts(Trips):
    def sums(self, **more):
        return Reports(Filters(picked=True, **more), words.ENGLISH).sums

    def test_only_checked_trips_are_accepted(self):
        trip = self.sent()
        self.assertEqual((self.sums().accepted, self.sums().waiting), (0, 0))
        spent = totals(trip).spent
        self.assertEqual((self.sums(waiting=True).accepted, self.sums(waiting=True).waiting), (0, spent))
        self.checked(trip)
        self.assertEqual((self.sums(waiting=True).accepted, self.sums(waiting=True).waiting), (spent, 0))

    def test_a_rejected_expense_and_an_approval_taken_back_cost_nothing(self):
        trip = self.checked(refuse=(1,))
        self.assertEqual((self.sums().accepted, self.sums().rejected), (totals(trip).da, 1200))
        other = self.paid(by="meena", others=(), start=self.today - ONE * 9)
        self.spend(other, by="meena", amount=700)
        other = trips.take_back(self.as_("gauri"), self.fresh(other), self.fresh(other).version, "cancelled")
        self.assertEqual(self.sums().accepted, totals(trip).da)
        found = Reports(Filters(picked=True), words.ENGLISH)
        self.assertIn("Approval taken back", [row.values["status"] for row in found.expenses()[0].rows])
        row = next(row for row in found.settle()[0].rows if row.values["trip"] == other.number)
        self.assertEqual(row.values["back"], 16000)
        self.assertNotIn(other.number, [row.values["trip"] for row in found.papers()[0].rows])

    def test_a_correction_changes_only_its_own_day(self):
        trip = self.closed()
        before = self.sums(first=trip.start, last=trip.end).accepted
        settling.correct(self.as_("gauri"), trip, self.people["rohit"], c.LOCAL, Decimal("-50.25"), self.today, "Counted twice")
        self.assertEqual(self.sums(first=trip.start, last=trip.end).accepted, before)
        self.assertEqual(self.sums().accepted, before - Decimal("50.25"))
        self.assertEqual(self.sums(first=self.today, last=self.today).accepted, Decimal("-50.25"))
        row = Reports(Filters(self.today, self.today, picked=True), words.ENGLISH).people()[0].rows[0]
        self.assertEqual((row.values["person"], row.values["trips"], row.values["accepted"]), ("Rohit Example", 0, Decimal("-50.25")))

    def closed(self, **more):
        trip = self.checked(**more)
        left = totals(trip).open
        if left:
            trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK if left > 0 else c.TO_STAFF, abs(left), self.today, c.UPI, "U9")
        self.assertEqual(trip.state, c.CLOSED)
        return trip

    def test_who_holds_an_advance_and_who_is_late(self):
        self.paid(start=self.today - ONE * 30, days=3)
        self.paid(by="meena", others=(), start=self.today - ONE, days=4, amount=9000)
        rows = [row.values for row in Reports(Filters(), words.ENGLISH).advances()[0].rows]
        self.assertEqual([(row["holder"], row["advance"], row["after"], row["late"]) for row in rows], [("Kavya Example", 16000, 28, "Late"), ("Meena Example", 9000, 0, "")])
        self.assertEqual(rows[0]["due_day"], trips.due_day(Trip.objects.get(number=rows[0]["trip"])))

    def test_what_was_open_on_an_earlier_day(self):
        """One trip, day by day: the advance, a part that is given back, the check, a part kept, and the end."""
        def at(days):
            return timezone.now() - ONE * days

        def holds(days):
            filters = Filters(on=self.today - ONE * days)
            rows = Reports(filters, words.ENGLISH).advances()[0].rows
            kept = Reports(filters, words.ENGLISH).kept()[0].sum("amount")
            return [(row.values["holds"], row.values["spent"], row.values["late"]) for row in rows], kept
        trip, who = self.paid(start=self.today - ONE * 40), self.as_("gauri")
        trip = self.checked(self.sent(trip))
        self.assertEqual((totals(trip).spent, totals(trip).open), (5400, 10600))
        trip = settling.settle(who, trip, trip.version, c.BACK, 600, self.today - ONE * 9, c.UPI)
        trip = settling.settle(who, trip, trip.version, c.KEPT, 10000, self.today - ONE * 5)
        trip = settling.kept_back(who, trip, trip.version, trip.money.get(kind=c.KEPT).pk, 4000, self.today - ONE * 2, c.UPI)
        trip.money.filter(kind=c.ADVANCE).update(day=self.today - ONE * 30)
        Trip.objects.update(sent_at=at(20), checked_at=at(10), closed_at=at(5))
        self.assertEqual(holds(31), ([], 0))
        self.assertEqual(holds(30), ([(16000, None, "Late")], 0))
        self.assertEqual(holds(20), ([(16000, None, "")], 0))
        self.assertEqual(holds(10), ([(10600, 5400, "")], 0))
        self.assertEqual(holds(9), ([(10000, 5400, "")], 0))
        self.assertEqual(holds(5), ([], 10000))
        self.assertEqual(holds(2), ([], 6000))
        self.assertEqual(holds(0), ([], 6000))

    def test_the_day_stands_in_the_address_on_the_page_and_in_the_excel(self):
        self.paid(start=self.today - ONE * 9)
        Money.objects.update(day=self.today - ONE * 9)
        day = self.today - ONE * 8
        self.sign_in("gauri")
        link = reverse("travel:report_page", kwargs={"kind": "advances"})
        answer = self.client.get(link, {"on": day.isoformat(), "person": self.people["kavya"].pk})
        page = answer.content.decode()
        for part in ("As on {}".format(words.day_words(day)), "otherwise the whole advance", 'name="on" value="{}"'.format(day), 'type="hidden" name="person"', "₹16,000"):
            self.assertIn(part, page)
        self.assertEqual(Filters(on=day).query(), "on={}".format(day))
        self.assertIsNone(pieces.chosen({"on": (self.today + ONE).isoformat()}).on)
        name = self.client.get(reverse("travel:report_excel", kwargs={"kind": "advances"}), {"on": day.isoformat()})["Content-Disposition"]
        self.assertIn("travel-advances-as-on-{}.xlsx".format(day), name)
        self.assertIn(self.today.isoformat(), self.client.get(link).content.decode())

    def test_team_money(self):
        trip = self.paid()
        row = trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 2000)
        trips.answer_handover(self.as_("rohit"), trip, row.pk, True)
        self.checked(self.sent(trip))
        table = Reports(Filters(picked=True), words.ENGLISH).team()[0]
        self.assertEqual([(row.values["da"], row.values["paid"], row.values["from_shelter"], row.values["from_team"], row.values["left"]) for row in table.rows],
                         [(2200, 1200, 16000, -2000, 10600), (2000, 0, 0, 2000, 0)])

    def test_papers_and_kept_money(self):
        trip = self.paid()
        self.spend(trip, amount=300, give=c.PASTE, paper=c.SMALL)
        self.spend(trip, amount=400)
        trip = self.checked(self.sent(trip))
        papers = lambda: [row.values["no"] for row in Reports(Filters(), words.ENGLISH).papers()[0].rows]
        self.assertEqual(papers(), ["B1"])
        Setup.objects.create(paper_always=True)
        self.assertEqual(papers(), ["B1", "B2"])
        settling.paper_came(self.as_("gauri"), trip.expenses.get(number=1), self.today)
        self.assertEqual(papers(), ["B2"])
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.KEPT, 1000, self.today)
        table = Reports(Filters(), words.ENGLISH).kept()[0]
        self.assertEqual([(row.values["person"], row.values["amount"], row.links["amount"]) for row in table.rows], [("Kavya Example", 1000, ("kept", trip.key))])
        for left, start, paid in ((400, self.today, 500), (0, self.today - ONE * 20, 1000)):
            later = self.approved(start=start, days=1, amount=paid + 1000 - left if left else 1400)
            trips.pay(self.as_("gauri"), later, later.version, paid, self.today, c.UPI, "U1", use=[trip.money.get(kind=c.KEPT).pk])
            self.assertEqual([row.values["amount"] for row in Reports(Filters(), words.ENGLISH).kept()[0].rows], [left] if left else [])

    def test_rows_for_tally_keep_their_reference(self):
        trip = self.closed()
        settling.correct(self.as_("gauri"), trip, self.people["kavya"], c.LOCAL, 40, self.today, "Bill came later")
        rows = lambda **more: {row.values["ref"]: row.values for row in Reports(Filters(picked=True, **more), words.MARATHI).tally()[0].rows}
        first = rows()
        self.assertEqual(sorted(row["voucher"] for row in first.values()), ["Journal"] * 3 + ["Payment", "Receipt"])
        self.assertEqual({row["cost_centre"] for row in first.values()}, {"Example Project"})
        self.assertEqual({(row["voucher"], row["debit"], row["credit"]) for ref, row in first.items() if "/da" in ref or "/P" in ref}, {
            ("Journal", "Daily allowance", "Travel advance"), ("Payment", "Travel advance", "Bank"), ("Receipt", "Bank", "Travel advance")})
        self.assertEqual(first[trip.number + "/da"]["amount"], totals(trip).da)
        self.assertEqual(rows(), first)
        self.assertEqual(rows(closed=True, first=self.today, last=self.today), first)
        self.assertEqual(set(rows(closed=True, last=self.today - ONE)), set())
        self.assertEqual(len(rows(first=self.today, last=self.today)), 3)    # paid, given back and corrected today

    def test_the_ledger_travel_advance_comes_to_nothing(self):
        """Every advance, expense, refund and correction stands there once, so a finished trip leaves nothing open."""
        trip = self.closed()
        settling.correct(self.as_("gauri"), trip, self.people["kavya"], c.HOTEL, -250, self.today, "The hotel gave money back", c.CASH, "")
        settling.correct(self.as_("gauri"), trip, self.people["kavya"], c.LOCAL, 40, self.today, "Bill came later", c.UPI, "U9")
        for head, amount in ((c.OTHER, -60), (c.PRINT, 60)):      # booked under another type: no money moved
            settling.correct(self.as_("gauri"), trip, self.people["kavya"], head, amount, self.today, "It was printing")
        rows, left, sides = [row.values for row in Reports(Filters(picked=True), words.ENGLISH).tally()[0].rows], 0, set()
        for row in rows:
            left += row["amount"] * ((row["debit"] == "Travel advance") - (row["credit"] == "Travel advance"))
            sides.add((row["voucher"], row["debit"], row["credit"], row["amount"]))
        self.assertEqual(left, 0)
        self.assertLessEqual({("Receipt", "Cash", "Travel advance", 250), ("Payment", "Travel advance", "Bank", 40)}, sides)
        self.assertFalse([side for side in sides if side[0] != "Journal" and side[3] == 60])

    def test_kept_money_that_comes_back_later_is_a_receipt_of_its_own_day(self):
        trip, who = self.checked(), self.as_("gauri")
        trip = settling.settle(who, trip, trip.version, c.KEPT, totals(trip).open, self.today)
        Trip.objects.filter(pk=trip.pk).update(closed_at=timezone.now() - ONE * 40)
        older = lambda: len(Reports(Filters(self.today - ONE * 45, self.today - ONE * 35, picked=True, closed=True), words.ENGLISH).tally()[0].rows)  # noqa: E731
        before = older()
        trip = settling.kept_back(who, trip, trip.version, trip.money.get(kind=c.KEPT).pk, 250, self.today, c.CASH)
        self.assertEqual((older(), before > 0), (before, True), "a month that is entered already stays as it was")
        for closed in (True, False):
            rows = [row.values for row in Reports(Filters(self.today, self.today, picked=True, closed=closed), words.ENGLISH).tally()[0].rows if row.values["voucher"] == "Receipt"]
            self.assertEqual([(row["debit"], row["credit"], row["amount"]) for row in rows], [("Cash", "Travel advance", 250)])

    def test_queries_do_not_grow_with_the_trips(self):
        def count():
            with CaptureQueriesContext(connection) as asked:
                for kind in reports.KINDS:
                    Reports(Filters(picked=True, waiting=True), words.ENGLISH).table(kind)
            return len([one for one in asked if "travel_setup" not in one["sql"]])
        self.many(12)
        few = count()
        self.many(25)
        self.assertEqual(count(), few)


class Pages(Trips):
    def page(self, kind, **query):
        return self.client.get("{}?{}".format(reverse("travel:report_page", kwargs={"kind": kind}), urlencode(query)))

    def test_who_may_look(self):
        trip = self.checked()
        pages = [reverse("travel:reports"), reverse("travel:report_page", kwargs={"kind": "people"}), reverse("travel:report_excel", kwargs={"kind": "all"})]
        for key, right in (("kavya", 403), ("deepak", 403), ("gauri", 200), ("asha", 200)):
            self.sign_in(key)
            self.assertEqual([self.client.get(page).status_code for page in pages], [right] * 3, key)
        self.assertEqual(self.client.get(reverse("travel:report_page", kwargs={"kind": "nothing"})).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(pages[1]).status_code, 302)
        self.assertTrue(trip)

    def test_every_page_in_both_languages_with_and_without_trips(self):
        for count in (0, 30):
            self.many(count)
            for key, language in (("gauri", words.ENGLISH), ("asha", words.MARATHI)):
                self.people[key].language = language
                self.people[key].save()
                self.sign_in(key)
                self.assertContains(self.client.get(reverse("travel:reports")), words.words(language)["rp_excel_all"])
                for kind in reports.KINDS:
                    for query in ({}, {"from": "", "to": "", "waiting": 1, "by": "day"}, {"from": "", "to": "", "person": self.people["kavya"].pk, "city": self.nagpur.pk, "donor": "-"}):
                        answer = self.page(kind, **query)
                        self.assertContains(answer, words.words(language)["rp_k_" + kind])
                        self.assertEqual(answer["Cache-Control"], "no-store, private")

    def test_the_page_shows_the_numbers(self):
        trip = self.checked()
        self.sign_in("gauri")
        answer = self.page("people", **{"from": "", "to": ""})
        self.assertContains(answer, words.rupees(totals(trip).spent))
        self.assertContains(answer, "person={}".format(self.people["rohit"].pk))
        self.assertNotContains(answer, trip.number)
        self.assertContains(self.page("people", person=self.people["rohit"].pk, **{"from": "", "to": ""}), trip.number)

    def test_an_address_with_nonsense_shows_this_year(self):
        self.sign_in("gauri")
        first, last = pieces.year_of(self.today)
        answer = self.page("people", person="1 or 1", city="x" * 50, by="<script>", page="-3", project="%00")
        self.assertContains(answer, words.day_words(first))
        self.assertContains(self.page("trips", **{"from": "0001-01-01", "to": "9999-12-31"}), words.words(words.ENGLISH)["rp_dates_all"])
        swapped = pieces.chosen({"from": str(last), "to": str(first)})
        self.assertEqual((swapped.first, swapped.last), (first, last))

    def test_what_people_typed_is_escaped(self):
        trip = self.checked()
        Work.objects.filter(pk=trip.work_id).update(project="<b>bold</b>")
        self.sign_in("gauri")
        self.assertNotContains(self.page("trips", **{"from": "", "to": ""}), "<b>bold")

    def test_a_long_list_comes_in_pages(self):
        trip = self.trip(state=c.CLOSED, start=datetime.date(2026, 5, 4))
        Trip.objects.filter(pk=trip.pk).update(taken_back_at=None)
        Expense.objects.bulk_create([Expense(trip=trip, number=n, sent_id="n{}".format(n), payer=trip.holder, head=c.OTHER, what_text="Line {}.".format(n), amount=1, day=trip.start, state=c.ACCEPTED)
                                     for n in range(100, 330)])
        self.sign_in("gauri")
        dates = {"from": "2026-05-01", "to": "2026-05-31"}
        whole = Reports(Filters(datetime.date(2026, 5, 1), datetime.date(2026, 5, 31), picked=True), words.ENGLISH).sums.accepted
        one, two = self.page("expenses", **dates), self.page("expenses", page=2, **dates)
        for answer in (one, two):
            self.assertContains(answer, words.rupees(whole))
        self.assertNotContains(one, "Line 250.")
        self.assertContains(two, "Line 250.")


class Years(Trips):
    def test_a_year_is_april_to_march(self):
        day = datetime.date
        self.assertEqual(pieces.year_of(day(2027, 3, 31)), (day(2026, 4, 1), day(2027, 3, 31)))
        self.assertEqual(pieces.year_of(day(2027, 4, 1)), (day(2027, 4, 1), day(2028, 3, 31)))
        self.assertEqual([pieces.month_of(day(2028, 2, 5)), pieces.month_of(day(2026, 12, 31))], [(day(2028, 2, 1), day(2028, 2, 29)), (day(2026, 12, 1), day(2026, 12, 31))])
