"""What people type into the forms of the team: Marathi digits, commas, and things that are no amount and no day."""

import datetime
from decimal import Decimal

from django.http import QueryDict

from travel import constants as c
from travel import forms
from travel.models import Place, Setup, Trip
from travel.services import trips
from travel.tests.support import ONE, Case


def sent(**values):
    data = QueryDict(mutable=True)
    for name, value in values.items():
        data.setlist(name, [str(one) for one in value] if isinstance(value, (list, tuple)) else [str(value)])
    return data


class Typed(Case):
    def test_amounts_as_people_write_them(self):
        for text, wanted in (("1200", "1200"), ("1,200", "1200"), ("1,23,456.50", "123456.50"), ("₹ 500", "500"), ("१,२००", "1200"),
                             ("९९.५०", "99.50"), ("500/-", "500"),
                             (" 75 ", "75"), ("Rs. 80", "80")):
            self.assertEqual(forms.amount(text), Decimal(wanted), text)

    def test_what_is_no_amount_is_refused_and_never_guessed(self):
        for text in ("", None, "abc", "-500", "−500", "१-२", "1.2.3", "12.345", "1e5", "NaN", "Infinity", "99999999999", "500 + 200"):
            self.refused("amount", forms.amount, text)

    def test_days(self):
        for text in ("2027-01-05", "5/1/2027", "05-01-2027", "५/१/२०२७", "२०२७-०१-०५"):
            self.assertEqual(forms.day(text), datetime.date(2027, 1, 5), text)
        for text in ("", "31/2/2027", "0001-01-01", "9999-12-31", "tomorrow", "2027-13-01"):
            self.refused("tm_day", forms.day, text)


class AskFormTests(Case):
    def values(self, **more):
        return dict({"place": self.nagpur.pk, "origin": self.pune.pk, "start": self.today + ONE, "days": "४", "people": [self.people["rohit"].pk],
                     "work": self.work.pk, "amount": "१०,८५०",
                     "sent_id": "abc"}, **more)

    def form(self, **more):
        return forms.AskForm.sent(self.as_("kavya"), sent(**self.values(**more)))

    def test_what_was_sent_becomes_a_request(self):
        data = self.form().ask()
        self.assertEqual((data.place, data.origin, data.work, data.amount), (self.nagpur, self.pune, self.work, 10850))
        self.assertEqual(data.end, self.today + ONE * 4)
        self.assertEqual([one.name for one in data.people], ["Kavya Example", "Rohit Example"])

    def test_a_typed_city_is_found_again_or_made_once(self):
        self.assertEqual(self.form(place="new", place_new="  nagpur ").ask().place, self.nagpur)
        self.assertEqual(self.form(place="new", place_new="नागपूर").ask().place, self.nagpur)
        made = self.form(place="new", place_new="Example  Town").ask().place
        self.assertEqual(made.name, "Example Town")
        self.assertEqual(self.form(place="new", place_new="example town").ask().place, made)
        self.assertEqual(Place.objects.count(), 4)

    def test_which_question_has_the_problem(self):
        for more, code, step in (({"place": ""}, "tm_place", "where"), ({"place": "99999"}, "tm_place", "where"),
                                 ({"place": "x"}, "tm_place", "where"),
                                 ({"place": "new", "place_new": "12"}, "tm_place", "where"), ({"place": "new", "place_new": "a" * 61}, "tm_place",
                                                                                              "where"),
                                 ({"start": ""}, "tm_day", "when"), ({"days": "0"}, "tm_count",
                                                                     "when"), ({"days": "-3"}, "tm_count",
                                                                               "when"), ({"days": "61"}, "days_many", "when"),
                                 ({"people": ["99999"]}, "people", "who"), ({"people": ["x"]}, "people",
                                                                            "who"), ({"amount": "-5"}, "amount", "money")):
            refused = self.refused(code, self.form(**more).ask)
            self.assertEqual(forms.AskForm.step_of(refused), step, more)

    def test_no_advance_needs_no_amount_and_no_reason(self):
        data = self.form(amount="", no_advance="1").ask()
        self.assertEqual((data.amount, data.reason), (0, "need_less"))

    def test_the_form_starts_at_home_also_when_that_city_is_not_in_the_list(self):
        self.assertEqual(forms.AskForm.blank(self.as_("kavya")).values["origin"], str(self.pune.pk))
        Setup.objects.create(home="Example Town")
        form = forms.AskForm.blank(self.as_("kavya"))
        self.assertEqual((form.values["origin"], form.values["origin_new"]), ("new", "Example Town"))
        self.assertIsNone(form.origin())

    def test_same_as_before_takes_everything_but_the_dates_and_the_amount(self):
        old = self.request(days=4)
        form = forms.AskForm.from_trip(self.as_("kavya"), old, same=True)
        self.assertEqual((form.values["start"], form.values["days"], form.values["amount"]), (str(self.today + ONE), 4, ""))
        self.assertEqual(form.values["people"], [str(self.people["kavya"].pk), str(self.people["rohit"].pk)])
        form.values["amount"] = "10850"
        self.assertEqual([one.name for one in form.ask().people], ["Kavya Example", "Rohit Example"])

    def test_somebody_who_left_is_not_copied(self):
        old = self.request()
        self.people["rohit"].is_active = False
        self.people["rohit"].save()
        self.assertEqual(forms.AskForm.from_trip(self.as_("kavya"), old, same=True).values["people"], [str(self.people["kavya"].pk)])


class ExpenseFormTests(Case):
    def draft(self, trip, **more):
        both = [self.people[key].pk for key in ("kavya", "rohit")]
        values = dict({"head": "other", "what": "tea", "amount": "१२०", "day": trip.start, "people": both, "pay": "cash", "has_bill": "yes",
                       "given": "now", "original": "no"}, **more)
        return forms.ExpenseForm.sent(self.as_("kavya"), trip, sent(**values)).draft()

    def test_an_expense_as_it_is_sent(self):
        trip = self.paid()
        draft = self.draft(trip)
        self.assertEqual((draft.head, draft.what, draft.amount, draft.day, len(draft.people), draft.has_bill, draft.give),
                         ("other", "tea", 120, trip.start, 2, True, "photo"))
        own = self.draft(trip, what="own", what_text="Snacks  on the train")
        self.assertEqual((own.what, own.what_text), ("", "Snacks on the train"))

    def test_the_fixed_rate_is_worked_out_here_and_not_taken_from_the_page(self):
        trip = self.paid()
        fare = self.draft(trip, head="fare", what="going", mode="train", fixed="yes", amount="5")
        self.assertEqual((fare.amount, fare.rate), (2200, 2200))
        one = self.draft(trip, head="fare", what="going", mode="train", fixed="yes", amount="5", people=[self.people["kavya"].pk])
        self.assertEqual(one.amount, 1100)
        self.assertEqual(self.draft(trip, head="local", what="to_work", fixed="yes", amount="").amount, 350)
        self.refused("amount", self.draft, trip, head="hotel", what="room", fixed="yes", amount="")

    def test_no_bill_and_what_is_shown_instead(self):
        trip = self.paid()
        for proof, more, wanted in (("shot", {"given": "paper"}, ("shot", c.PHOTO)), ("shot", {"original": "yes"}, ("shot", c.PHOTO)),
                                    ("voucher", {"original": "yes"}, ("voucher", c.BOTH)), ("voucher", {"given": "paper"}, ("voucher", c.PASTE)),
                                    ("none", {}, ("", c.NOTHING))):
            draft = self.draft(trip, has_bill="no", proof=proof, **more)
            self.assertEqual((draft.has_bill, draft.proof, draft.give), (False,) + wanted)

    def test_a_photo_is_the_normal_way_and_the_original_comes_only_where_somebody_says_so(self):
        trip = self.paid()
        for more, wanted in (({}, c.PHOTO), ({"given": "", "original": ""}, c.PHOTO), ({"original": "yes"}, c.BOTH), ({"given": "later"}, c.PHOTO),
                             ({"given": "later", "original": "yes"}, c.BOTH), ({"given": "paper"}, c.PASTE),
                             ({"given": "paper", "original": "no", "paper": "full"}, c.PASTE),
                             ({"original": "yes", "pdf_only": "yes"}, c.PHOTO), ({"given": "²", "original": "²"}, c.PHOTO)):
            self.assertEqual(self.draft(trip, **more).give, wanted, more)

    def test_how_a_bill_was_given_comes_back_into_the_form(self):
        trip, viewer = self.paid(), self.as_("kavya")
        for more, wanted in (({"give": c.PHOTO}, ("now", "no")), ({"give": c.PHOTO, "photos": ()}, ("later", "no")), ({"give": c.BOTH}, ("now", "yes")),
                             ({"give": c.PASTE}, ("paper", "yes")), ({"give": c.NOTHING, "has_bill": False}, ("now", "no"))):
            form = forms.ExpenseForm.from_expense(viewer, self.spend(trip, **more))
            self.assertEqual((form.values["given"], form.values["original"]), wanted, more)
            self.assertEqual(form.draft().give, more["give"])

    def test_money_spent_before_the_trip(self):
        trip = self.paid()
        self.assertEqual(self.draft(trip, day="before", day_before=trip.start - ONE * 9).day, trip.start - ONE * 9)

    def test_which_question_has_the_problem(self):
        trip = self.paid()
        for more, code, step in (({"head": ""}, "head", "head"), ({"head": "da"}, "head", "head"),
                                 ({"head": "fare", "what": "going"}, "tm_mode", "mode"), ({"amount": "-4"}, "amount", "amount"),
                                 ({"day": ""}, "tm_day", "day"), ({"day": "before"}, "tm_day",
                                                                  "day"), ({"pay": ""}, "tm_pay", "pay"), ({"has_bill": ""}, "tm_bill", "bill"),
                                 ({"has_bill": "no"}, "tm_proof", "proof"), ({"people": ["1000000"]}, "people", "people")):
            refused = self.refused(code, self.draft, trip, **more)
            self.assertEqual(forms.ExpenseForm.step_of(refused), step, more)

    def test_a_trip_of_one_person_does_not_ask_for_whom(self):
        trip = self.paid(others=())
        self.assertEqual([one.pk for one in self.draft(trip, people=[]).people], [self.people["kavya"].pk])

    def test_today_is_picked_only_on_the_trip(self):
        viewer = self.as_("kavya")
        self.assertEqual(forms.ExpenseForm.blank(viewer, self.paid()).values["day"], "")
        trip = Trip.objects.get()
        trips.take_back(self.as_("gauri"), trip, trip.version, "cancelled")
        now = self.paid(start=self.today - ONE, days=3)
        self.assertEqual(forms.ExpenseForm.blank(viewer, now).values["day"], str(self.today))

    def test_an_expense_comes_back_into_the_form_as_it_was(self):
        trip = self.paid()
        one = self.spend(trip, head=c.OTHER, what="", what_text="Snacks", amount="99.50", day=trip.start - ONE * 3, give=c.BOTH, paper=c.HALF,
                         pay=c.CASH)
        form = forms.ExpenseForm.from_expense(self.as_("kavya"), one)
        draft = form.draft()
        for name in ("head", "amount", "day", "what", "what_text", "pay", "has_bill", "give", "paper"):
            self.assertEqual(getattr(draft, name), getattr(one, name), name)
        self.assertEqual(len(form.values["keep"]), 1)
