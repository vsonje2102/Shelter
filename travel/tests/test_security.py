"""Ways around the rules that a review tried: a payment number as a question, a login tied to another entry, money for oneself."""

from django.urls import reverse

from appraisal.models import Person
from travel import access
from travel import constants as c
from travel.models import Access, Event, Money
from travel.services import expenses, settling, trips
from travel.tests.support import Case


class WaysAroundTests(Case):
    def post(self, key, trip, **data):
        self.client.force_login(self.people[key].user)
        return self.client.post(reverse("travel:office_act", args=[trip.key]), dict(data, version=trip.version), secure=True)

    def test_only_accounts_learn_where_a_payment_number_stands(self):
        paid = self.paid(by="meena", others=())
        Money.objects.filter(trip=paid).update(number="EXAMPLE77")
        trip = self.approved(by="kavya", others=())
        for key in ("deepak", "asha"):
            answer = self.post(key, trip, act="pay", number="EXAMPLE77", amount="10", way="bank")
            self.assertEqual(answer.status_code, 302, key)
        self.assertContains(self.post("gauri", trip, act="pay", number="EXAMPLE77", amount="10", way="bank"), paid.number)

    def test_a_trip_stays_ones_own_when_the_login_gets_another_entry(self):
        trip = self.approved(by="gauri", others=())
        self.assertTrue(access.is_own(self.as_("gauri"), trip))
        user = self.people["gauri"].user
        Person.objects.filter(pk=self.people["gauri"].pk).update(user=None)
        other = access.Viewer(Person.objects.create(name="Gauri Second Example", user=user), user)
        self.assertTrue(access.is_own(other, trip))
        self.refused("not_yours", trips.pay, other, trip, trip.version, trip.approved, self.today, c.BANK)

    def test_nobody_notes_money_for_themselves_on_a_trip_they_were_not_approved_for(self):
        trip = self.paid(others=(), amount=100)
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["gauri"])
        trip = trips.answer_extra(self.as_("deepak"), trip, trip.version, trip.extras.get().pk, False, "dates")
        one = self.spend(trip, amount=900)
        trip = self.fresh(trip)
        trip = expenses.send(self.as_("kavya"), trip, trip.version)
        expenses.judge(self.as_("gauri"), one, one.version, True)
        trip = self.fresh(trip)
        trip = settling.finish(self.as_("gauri"), trip, trip.version)
        self.refused("not_yours", settling.settle, self.as_("gauri"), trip, trip.version, c.TO_STAFF, 100, self.today, c.BANK, "", self.people["gauri"])
        settling.settle(self.as_("chitra"), trip, trip.version, c.TO_STAFF, 100, self.today, c.BANK)

    def test_other_accounts_people_see_who_was_given_access(self):
        self.people["chitra"].user.is_staff = True
        self.people["chitra"].user.save()
        self.client.force_login(self.people["chitra"].user)
        self.client.post(reverse("admin:travel_access_add"), {"user": self.people["rohit"].user.pk, "level": c.MANAGEMENT}, secure=True)
        self.assertTrue(Event.objects.filter(what="access_given").exists())
        self.client.force_login(self.people["gauri"].user)
        self.assertContains(self.client.get(reverse("travel:settings"), secure=True), "Access given<br>", html=False)

    def test_a_sign_that_no_form_sends_is_refused_and_breaks_nothing(self):
        self.client.force_login(self.people["kavya"].user)
        for address in (reverse("travel:ask") + "?same=%00", reverse("travel:ask_count") + "?place=%00"):
            self.assertEqual(self.client.get(address, secure=True).status_code, 400, address)
        self.assertEqual(self.client.post(reverse("travel:ask"), {"purpose": "a\0b"}, secure=True).status_code, 400)
