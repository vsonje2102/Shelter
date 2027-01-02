"""What the forms offer first."""

from travel import constants as c
from travel.models import Place, Work
from travel.services import suggest, trips
from travel.tests.support import ONE, Case


class Suggestions(Case):
    def test_cities_and_work_used_last_come_first(self):
        other = Work.objects.create(name="Example survey")
        Place.objects.create(name="Closed Town", is_active=False)
        self.checked(others=(), place=self.thane, start=self.today - ONE * 20, days=2)
        self.checked(others=(), place=self.nagpur, start=self.today - ONE * 10, days=2)
        earlier = suggest.last_trips(self.people["kavya"])
        self.assertEqual([one.name for one in suggest.places(earlier)], ["Nagpur", "Thane", "Pune"])
        self.assertEqual(suggest.works(earlier), [self.work, other])
        self.assertEqual([one.name for one in suggest.places([])], ["Nagpur", "Pune", "Thane"])

    def test_same_as_before_is_the_last_trip_that_came_to_something(self):
        me = self.people["kavya"]
        self.assertIsNone(suggest.last_asked(me))
        good = self.checked(start=self.today - ONE * 20, days=2)
        late = self.request(start=self.today - ONE * 5, days=2)
        trips.reject(self.as_("deepak"), late, late.version, "dates")
        self.assertEqual(suggest.last_asked(me), good)
        self.assertIsNone(suggest.last_asked(self.people["rohit"]))
        self.assertEqual(suggest.went_along(me, suggest.last_trips(me)), [self.people["rohit"].pk])
        self.assertEqual(suggest.went_along(self.people["rohit"], suggest.last_trips(self.people["rohit"])), [me.pk])

    def test_own_accepted_expenses_first_then_middle_amounts_of_others_without_names(self):
        for amount in (100, 300, 200):
            trip = self.paid(by="meena", others=(), start=self.today - ONE * (30 + amount // 20), days=1)
            self.spend(trip, by="meena", amount=amount, head=c.OTHER, what="tea")
            self.spend(trip, by="meena", amount=55, head=c.OTHER, what="", what_text="Gift for Asha Example")
            self.checked(self.sent(trip))
        old = self.paid(others=(), start=self.today - ONE * 20, days=2)
        self.spend(old, amount=180, head=c.LOCAL, what="to_work", pay=c.CASH)
        self.spend(old, amount=77, head=c.PRINT)
        self.checked(self.sent(old), refuse=(2,))
        now = self.paid(others=("rohit",), start=self.today - ONE, days=2)
        found = suggest.paid_before(self.people["kavya"], now)
        self.assertEqual([(one["what"], one["amount"], one["own"], one["pay"]) for one in found],
                         [("to_work", 180, True, "cash"), ("tea", 200, False, "")])
        self.assertNotIn("Gift", str(found))

    def test_nothing_is_offered_from_another_city_except_own(self):
        trip = self.paid(by="meena", others=(), place=self.thane, start=self.today - ONE * 20, days=1)
        self.spend(trip, by="meena", amount=90, head=c.OTHER, what="tea")
        self.checked(self.sent(trip))
        now = self.paid(others=(), start=self.today - ONE, days=2)
        self.assertEqual(suggest.paid_before(self.people["kavya"], now), [])
