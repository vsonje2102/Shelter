"""The settings of accounts: each page in both languages, with and without data, and what each form changes."""

import datetime
import re

from django.contrib.auth.models import User
from django.urls import reverse

from appraisal.constants import ENGLISH, MARATHI
from travel import constants as c
from travel.models import Access, Away, Event, Person, Place, Rate, Setup, Work
from travel.services import rates
from travel.tests.support import ONE
from travel.tests.test_office_pages import OfficeCase
from travel.tests.test_rates_excel import sheet

PAGES = ("settings", "rates", "rates_excel", "places", "works", "works_excel", "office_people", "office_guide")


class SettingsCase(OfficeCase):
    def setUp(self):
        super().setUp()
        self.sign_in("gauri")

    def send(self, address, status=302, **data):
        self.answer = self.client.post(reverse("travel:" + address), data)
        self.assertEqual(self.answer.status_code, status)
        return self.answer


class PageTests(SettingsCase):
    def test_every_page_in_both_languages_with_and_without_data(self):
        for empty in (False, True):
            if empty:
                for model in (Rate, Work, Place):
                    model.objects.all().delete()
            for language in (ENGLISH, MARATHI):
                self.speak("gauri", language)
                for name in PAGES:
                    page = self.open(name)
                    self.assertEqual(re.findall(r"\bof_[a-z_]+", page), [], name)
                    self.assertIn('<html lang="{}">'.format(language), page)

    def test_only_accounts(self):
        for key in self.people:
            self.sign_in(key)
            for name in PAGES[:-1] + ("rates_template", "works_template"):
                self.open(name, 200 if key in ("chitra", "gauri") else 403) if not name.endswith("template") else \
                    self.assertEqual(self.client.get(reverse("travel:" + name)).status_code, 200 if key in ("chitra", "gauri") else 403)

    def test_a_login_without_a_person_reads_and_changes_nothing(self):
        user = User.objects.create_user("office", password="pw-of-the-site")
        Access.objects.create(user=user, level=c.ACCOUNTS, given_by="test")
        self.client.force_login(user)
        for name in PAGES[:-1]:
            self.assertIn("You can only read here.", self.open(name))
        self.send("places", name="Sangli")
        self.send("rates", act="add", kind="da", amount="5", starts=self.today)
        self.send("settings")
        self.assertEqual((Place.objects.filter(name="Sangli").count(), Rate.objects.count(), Setup.objects.count()), (0, 5, 0))

    def test_the_guide_speaks_of_everything(self):
        page = self.open("office_guide")
        for text in ("The way of a trip", "For managers", "When the manager is away", "For accounts: paying", "When something goes wrong", "strike it out"):
            self.assertIn(text, page)


class RuleTests(SettingsCase):
    DATA = {"next_level_hours": "48", "close_days": "7", "due_days": "5", "edge_day": "50", "before_days": "90", "saturday_works": "1", "second_advance": "", "paper_always": "1",
            "home": "Pune", "accounts_email": "accounts@example.org", "work_domain": "@Shelter-Associates.org"}

    def test_the_rules_are_saved_and_written_down(self):
        self.send("settings", **self.DATA)
        setup = Setup.get()
        self.assertEqual([getattr(setup, name) for name in self.DATA], [48, 7, 5, 50, 90, True, False, True, "Pune", "accounts@example.org", "shelter-associates.org"])
        self.assertIn("close_days: 5 &gt; 7", self.open("settings"))
        self.send("settings", **self.DATA)
        self.assertEqual((Setup.objects.count(), Event.objects.filter(what="set_rules").count()), (1, 1))

    def test_wrong_numbers_change_nothing(self):
        for wrong in ({"next_level_hours": "0"}, {"close_days": ""}, {"edge_day": "101"}, {"due_days": "-1"}, {"before_days": "many"}, {"next_level_hours": "200", "close_days": "3"},
                      {"accounts_email": "nobody"}, {"home": "x" * 61}):
            self.send("settings", **dict(self.DATA, **wrong))
            self.assertEqual(Setup.objects.count(), 0, wrong)
        self.assertIn("Write a number from 1 to 240.", self.said())


class RateTests(SettingsCase):
    def test_a_rate_is_added_changed_and_removed(self):
        self.send("rates", act="add", kind="da", place=self.thane.pk, team=self.people["kavya"].team_id, amount="450", starts=self.today)
        made = Rate.objects.get(amount=450)
        self.assertEqual((made.place, made.team, made.person, made.added_by), (self.thane, self.people["kavya"].team, None, "gauri"))
        self.assertIn("New amount for this rate", self.open("rates", change=made.pk))
        self.send("rates", act="newer", rate=made.pk, amount="470", starts=self.today + ONE * 10)
        self.assertEqual(Rate.objects.get(amount=470).team, made.team)
        self.assertEqual(rates.da_for(self.people["kavya"], self.thane, self.today).amount, 450)
        page = self.open("rates")
        self.assertIn("later", page)
        self.send("rates", act="remove", rate=made.pk)
        self.assertFalse(Rate.objects.filter(amount=450).exists())
        self.assertEqual(list(Event.objects.filter(trip=None).values_list("what", flat=True)), ["set_rate", "set_rate", "set_rate_off"])
        self.open("settings")

    def test_what_does_not_belong_to_the_kind_is_left_out(self):
        self.send("rates", act="add", kind="fare", origin=self.pune.pk, place=self.thane.pk, mode="bus", person=self.people["rohit"].pk, amount="300", starts=self.today)
        self.send("rates", act="add", kind="local", origin=self.pune.pk, place="", mode="bus", amount="200", starts=self.today)
        fare, local = Rate.objects.get(amount=300), Rate.objects.get(amount=200)
        self.assertEqual((fare.person, fare.mode, local.origin, local.mode, local.place), (None, "bus", None, "", None))

    def test_refusals(self):
        nagpur = Rate.objects.get(amount=500)
        for data, words in (({"act": "add", "kind": "da", "amount": "", "starts": self.today}, "Type the amount."),
                            ({"act": "add", "kind": "da", "amount": "5", "starts": ""}, "Write the day"),
                            ({"act": "add", "kind": "fare", "amount": "5", "starts": self.today}, "Pick two different cities."),
                            ({"act": "add", "kind": "da", "amount": "5", "starts": self.today, "person": self.people["gauri"].pk}, "Somebody else in accounts"),
                            ({"act": "add", "kind": "da", "amount": "5", "starts": "2020-01-01", "place": self.nagpur.pk}, "There is already a rate of ₹500"),
                            ({"act": "newer", "rate": nagpur.pk, "amount": "5", "starts": "2019-01-01"}, "has to start later")):
            self.send("rates", **data)
            self.assertIn(words, self.said())
        self.request()
        self.send("rates", act="remove", rate=nagpur.pk)
        self.assertIn("A trip uses this rate", self.said())
        self.assertEqual(Rate.objects.count(), 5)
        self.send("rates", 404, act="burn", amount="5", starts=self.today)
        self.send("rates", 404, act="newer", rate="0", amount="5", starts=self.today)

    def test_nobody_in_accounts_sets_or_removes_a_rate_of_their_own(self):
        mine = Rate.objects.create(kind=c.DA, person=self.people["gauri"], amount=900, starts=self.today)
        for data in ({"act": "remove"}, {"act": "newer", "amount": "950", "starts": self.today + ONE}):
            self.send("rates", rate=mine.pk, **data)
            self.assertIn("Somebody else in accounts", self.said())
        self.assertEqual(Rate.objects.filter(person=self.people["gauri"]).count(), 1)

    def test_trying_out_finds_what_a_trip_would_take(self):
        page = self.open("rates", person=self.people["kavya"].pk, place=self.nagpur.pk, day=self.today)
        for text in ("<b>₹550</b>", "team GIS", "<b>₹350</b>", "<b>₹1,100</b>", "of-picked"):
            self.assertIn(text, page)
        page = self.open("rates", person=self.people["kavya"].pk, place=self.thane.pk, day="2019-01-01")
        self.assertIn("no rate yet", page)
        self.open("rates", person="x", place="-1", day="never")

    def test_older_rates_are_kept_apart(self):
        Rate.objects.create(kind=c.DA, place=self.nagpur, amount=520, starts=datetime.date(2025, 1, 1))
        Rate.objects.create(kind=c.FARE, origin=self.nagpur, place=self.pune, mode="train", amount=1200, starts=datetime.date(2025, 1, 1))
        groups = {code: ([row["rate"].amount for row in now], [row["rate"].amount for row in old]) for code, now, old in self.client.get(reverse("travel:rates")).context["groups"]}
        self.assertEqual(groups[c.DA], ([400, 520, 550], [500]))
        self.assertEqual(groups[c.FARE], ([1200], [1100]))


class ExcelTests(SettingsCase):
    def test_a_good_file_is_shown_first_and_then_saved(self):
        rows = [["DA", "Sangli", None, None, None, None, 600, "2027-04-01"]]
        page = self.send("rates_excel", 200, act="check", file=sheet("rates", rows)).content.decode()
        self.assertIn("new city: Sangli", page)
        self.assertEqual(Rate.objects.filter(amount=600).count(), 0)
        self.send("rates_excel", act="save")
        self.assertEqual(Rate.objects.get(amount=600).place.name, "Sangli")
        self.assertIn("Saved: 1 new, 0 changed.", self.said())
        self.send("rates_excel", 200, act="save")
        self.assertEqual(Rate.objects.filter(amount=600).count(), 1, "saved once")

    def test_a_bad_file_says_why_in_both_languages_and_is_not_kept(self):
        rows = [["DA", "Nagpur", None, None, None, None, 600, "2027-04-01"], ["DA", "Nagpur", None, None, "Kitchen", None, 600, "2027-04-01"]]
        for language, text in ((ENGLISH, "There is no team Kitchen."), (MARATHI, "Kitchen नावाची टीम नाही.")):
            self.speak("gauri", language)
            page = self.send("rates_excel", 200, act="check", file=sheet("rates", rows)).content.decode()
            self.assertIn(text, page)
            self.assertNotIn('value="save"', page)
            self.send("rates_excel", 200, act="save")
            self.assertEqual(Rate.objects.filter(amount=600).count(), 0)
        page = self.send("rates_excel", 200, act="check").content.decode()
        self.assertIn("ही फाईल वापरता येत नाही", page)

    def test_what_changed_since_the_check_is_looked_at_again(self):
        rows = [["DA", "Nagpur", None, None, None, None, 600, "2027-04-01"]]
        self.send("rates_excel", 200, act="check", file=sheet("rates", rows))
        Rate.objects.create(kind=c.DA, place=self.nagpur, amount=610, starts=datetime.date(2027, 4, 1))
        page = self.send("rates_excel", 200, act="save").content.decode()
        self.assertIn("Something changed since the check.", page)
        self.assertIn("There is already a rate of ₹610", page)
        self.assertEqual(Rate.objects.filter(amount=600).count(), 0)

    def test_works(self):
        self.send("works_excel", 200, act="check", file=sheet("works", [["Survey", "सर्वे", "P", "D", "yes"]]))
        self.send("works_excel", act="save")
        self.assertEqual(Work.objects.get(name="Survey").donor, "D")

    def test_the_templates(self):
        for name in ("rates_template", "works_template"):
            answer = self.client.get(reverse("travel:" + name))
            self.assertIn(".xlsx", answer["Content-Disposition"])
            self.assertEqual(answer.content[:2], b"PK")


class NameTests(SettingsCase):
    def test_cities(self):
        self.send("places", name="  Sangli ", name_mr="सांगली")
        place = Place.objects.get(name="Sangli")
        self.send("places", pk=place.pk, name="Sangli", name_mr="सांगली शहर", is_active="")
        place.refresh_from_db()
        self.assertEqual((place.name_mr, place.is_active), ("सांगली शहर", False))
        for name, words in (("", "Write a name."), ("PUNE", "PUNE is already there."), ("x" * 61, "At most 60 letters.")):
            self.send("places", name=name)
            self.assertIn(words, self.said())
        self.assertEqual(Place.objects.count(), 4)
        self.assertIn("सांगली शहर", self.open("places", change=place.pk))

    def test_joining_a_city_that_was_typed_twice(self):
        twice = Place.objects.create(name="Nagpoor")
        trip = self.request(place=twice)
        Rate.objects.create(kind=c.LOCAL, place=twice, amount=1, starts=self.today)
        clash = Rate.objects.create(kind=c.DA, place=twice, amount=1, starts=datetime.date(2020, 1, 1))
        between = Rate.objects.create(kind=c.FARE, place=twice, origin=self.nagpur, amount=1, starts=self.today)
        self.send("places", act="join", pk=twice.pk, into=twice.pk)
        for stone, words in ((between, "There is a fare between these two cities."), (clash, "Both cities have a rate from the same day.")):
            self.send("places", act="join", pk=twice.pk, into=self.nagpur.pk)
            self.assertIn(words, self.said())
            self.assertTrue(Place.objects.filter(pk=twice.pk).exists())
            stone.delete()
        self.send("places", act="join", pk=twice.pk, into=self.nagpur.pk)
        self.assertEqual((self.fresh(trip).place, Rate.objects.get(amount=1).place), (self.nagpur, self.nagpur))
        self.assertFalse(Place.objects.filter(pk=twice.pk).exists())
        self.sign_in("kavya")
        self.assertEqual(self.client.get(reverse("travel:trip", args=[trip.key])).status_code, 200)

    def test_works(self):
        self.send("works", name="Survey", project="Example Project", donor="Example Donor B")
        work = Work.objects.get(name="Survey")
        self.send("works", pk=work.pk, name="Survey 2027", name_mr="सर्वे", project="", donor="", is_active="1")
        work.refresh_from_db()
        self.assertEqual((work.name, work.name_mr, work.project, work.is_active), ("Survey 2027", "सर्वे", "", True))
        self.assertIn("missing", self.open("works"))
        self.send("works", 404, pk="99999", name="x")


class PeopleTests(SettingsCase):
    def test_who_has_a_login_a_manager_and_a_rate(self):
        User.objects.filter(pk=self.people["meena"].user_id).update(is_active=False)
        page = self.open("office_people", place=self.nagpur.pk)
        rows = {row["person"].name.split()[0].lower(): row for row in self.client.get(reverse("travel:office_people"), {"place": self.nagpur.pk}).context["rows"]}
        self.assertEqual((rows["meena"]["login"], rows["kavya"]["rate"].amount, rows["rohit"]["rate"].amount), (False, 550, 500))
        self.assertEqual([name for name, row in rows.items() if row["stuck"]], ["asha"])
        self.assertIn("/appraisal/office/people/", page)
        self.assertIn("Without a login: 1.", page)
        Rate.objects.create(kind=c.DA, person=self.people["rohit"], amount=620, starts=datetime.date(2020, 1, 1))
        self.assertIn("₹620", self.open("office_people", place=self.nagpur.pk))

    def test_nobody_can_answer(self):
        Access.objects.filter(level=c.MANAGEMENT).delete()
        User.objects.filter(pk=self.people["asha"].user_id).update(is_active=False)
        stuck = self.client.get(reverse("travel:office_people")).context["stuck"]
        self.assertEqual(stuck, ["Asha Example", "Bharat Example", "Chitra Example"])
        self.assertIn("Nobody can answer requests of these people.", self.open("office_people"))

    def test_accounts_marks_a_manager_as_away(self):
        self.send("office_people", act="set", person=self.people["deepak"].pk, first=self.today, last=self.today + ONE)
        row = Away.objects.get()
        self.assertEqual((row.person, row.set_by), (self.people["deepak"], "gauri"))
        self.assertIn("Back again", self.open("office_people"))
        self.send("office_people", act="end", pk=row.pk)
        self.assertFalse(Away.objects.exists())
        self.assertEqual(Person.objects.filter(is_active=True).count(), 8)
