"""The made-up trip of the plan, from the request to the closed trip: every sum has to be the one in the sample report."""

from decimal import Decimal

from travel import constants as c
from travel.services import expenses, settling, trips
from travel.services.money import shares, totals
from travel.tests.support import ONE, Case


class Example(Case):
    def test_the_trip_of_the_plan(self):
        start = self.today - ONE * 6
        trip = self.paid(start=start, days=4)
        self.assertEqual((trip.state, trip.number[:3], trip.holder.pk), (c.OPEN, "TR-", self.people["kavya"].pk))
        both, k, r = ("kavya", "rohit"), ("kavya",), "rohit"
        nobill = {"has_bill": False}
        self.spend(trip, amount=2200, head=c.FARE, what="going", rate=2200)
        self.spend(trip, amount=180, day=start, proof=c.SHOT, **nobill)
        self.spend(trip, amount=5400, head=c.HOTEL, give=c.BOTH, paper=c.FULL)
        self.spend(trip, by=r, amount=700, day=start + ONE, give=c.PASTE, paper=c.HALF, proof=c.VOUCHER, pay=c.CASH, **nobill)
        self.spend(trip, amount=640, head=c.PRINT, day=start + ONE * 2)
        # One more day for Kavya only: the manager says yes.
        trip = self.fresh(trip)
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, start, start + ONE * 4, "not_finished")
        self.assertEqual(totals(trip).da, 4 * 550 + 4 * 500)
        trip = trips.answer_extra(self.as_("deepak"), trip, trip.version, extra.pk, True)
        self.assertEqual(totals(trip).da, 5 * 550 + 5 * 500)
        trip = trips.set_day(self.as_("rohit"), trip, self.people["rohit"], start + ONE * 4, False)
        self.assertEqual(totals(trip).da, 4750)
        self.spend(trip, amount=650, day=start + ONE * 3, give=c.BOTH, paper=c.BIGGER)
        self.spend(trip, amount=400, head=c.OTHER, what="tea", day=start + ONE * 3)
        self.spend(trip, by=r, amount=120, head=c.OTHER, what="paint", day=start + ONE * 3, proof=c.VOUCHER, pay=c.CASH, **nobill)
        self.spend(trip, amount=200, people=k, day=start + ONE * 4, give=c.NOTHING, pay=c.CASH, **nobill)
        self.spend(trip, amount=150, head=c.OTHER, what="", what_text="Snacks on the train", people=k, day=start + ONE * 4, pay=c.CASH)
        row = trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 2820)
        trips.answer_handover(self.as_("rohit"), trip, row.pk, True)
        trip = self.fresh(trip)
        trip = expenses.send(self.as_("kavya"), trip, trip.version)
        trip = self.checked(trip, refuse=(10,))
        found = totals(trip)
        self.assertEqual((found.paid, found.da, found.claimed + found.da, found.spent, found.balance), (16000, 4750, 15390, 15240, 760))
        lines = {line.person.name.split()[0]: line for line in found.lines.values()}
        self.assertEqual([(lines[n].da, lines[n].paid, lines[n].due, lines[n].hand, lines[n].left, lines[n].cost) for n in ("Kavya", "Rohit")],
                         [(2750, 9670, 12420, 13180, 760, 8095), (2000, 820, 2820, 2820, 0, 7145)])
        self.assertEqual(trip.state, c.SETTLE)
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, 760, self.today, c.UPI, "U7")
        self.assertEqual((trip.state, totals(trip).open), (c.CLOSED, 0))
        self.assertEqual(sum(totals(trip).by_head.values()), 15240)
        self.assertEqual(len(both), 2)

    def test_parts_add_up_to_the_paisa(self):
        for amount in ("100", "0.01", "99.99", "1000.01", "33.35"):
            for people in range(1, 8):
                parts = shares(Decimal(amount), range(people))
                self.assertEqual(sum(parts.values()), Decimal(amount))
                self.assertLessEqual(max(parts.values()) - min(parts.values()), Decimal("0.01"))
