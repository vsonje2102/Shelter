"""The pages of managers and accounts: who sees what, and every act through its form."""

import datetime
import re
from decimal import Decimal
from html.parser import HTMLParser

from django.contrib.auth.models import User
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from appraisal.constants import ENGLISH, MARATHI
from appraisal.models import Person
from travel import access, office_parts, pages, words
from travel import constants as c
from travel.models import Access, Away, Expense, Mail, Money, Place, Rate, Setup, Trip, Work
from travel.services import expenses, settling, trips
from travel.services.money import totals
from travel.tests.support import ONE, Case, photo


class Shape(HTMLParser):
    """Tags that are not closed in order, and ids that stand twice."""

    VOID = ("meta", "link", "input", "img", "br", "option", "path", "circle", "rect", "line")

    def __init__(self, page):
        super().__init__()
        self.open, self.wrong, self.ids = [], [], []
        self.feed(page)
        self.wrong += self.open + [one for one in set(self.ids) if self.ids.count(one) > 1]

    def handle_starttag(self, tag, attrs):
        self.ids += [value for name, value in attrs if name == "id"]
        if tag not in self.VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if self.open and self.open[-1] == tag:
            self.open.pop()
        else:
            self.wrong.append("/{} at {}".format(tag, self.getpos()))


class OfficeCase(Case):
    """Short ways to a page and to an act."""

    def open(self, name, status=200, **get):
        answer = self.client.get(reverse("travel:" + name), get)
        self.assertEqual(answer.status_code, status)
        self.assertEqual(Shape(answer.content.decode()).wrong, [])
        return answer.content.decode()

    def speak(self, key, language):
        Person.objects.filter(pk=self.people[key].pk).update(language=language)

    def panel(self, key, trip, viewer=None):
        """The part of the trip page for this person, as it stands in the page."""
        trip, viewer = Trip.objects.get(pk=trip.pk), viewer or self.as_(key)
        request = RequestFactory().get("/travel/")
        request.user, request.session = viewer.user, {}
        answer = pages.page(request, viewer, "parts/office_panel.html", dict(office_parts.context(viewer, trip, totals(trip)), trip=trip))
        return answer.content.decode()

    def act(self, key, trip, act, status=302, sure="1", **more):
        """Posts one act as the form of the panel does, and gives back the trip as it is now. sure: "" where the page that asks once more
        is meant."""
        self.sign_in(key)
        data = dict({"act": act, "version": self.fresh(trip).version, "sure": sure}, **more)
        self.answer = self.client.post(reverse("travel:office_act", args=[trip.key]), data)
        self.assertEqual(self.answer.status_code, status)
        return self.fresh(trip)

    def said(self):
        """What the next page says after the act."""
        return " ".join(str(one) for one in self.client.get(reverse("travel:office_guide")).context["messages"])

    def every_state(self):
        """One trip in each state, one after the other in time."""
        def at(days):
            return self.today - ONE * days

        made = {"asked": self.request(start=at(4)), "approved": self.approved(start=at(10)), "open": self.paid(start=at(16)), "sent": self.sent(start=at(22)),
                "settle": self.checked(start=at(28)), "rejected": self.request(start=at(34))}
        trips.reject(self.as_("deepak"), made["rejected"], 1, "dates")
        fix = self.sent(start=at(40))
        made["fix"] = expenses.ask_fix(self.as_("gauri"), fix, fix.version, "not_clear", numbers=[1])
        back = self.request(start=at(10), by="meena", others=())
        made["change"] = trips.ask_change(self.as_("bharat"), back, back.version, "too_high")
        done = self.paid(start=at(40), by="meena", others=())
        self.spend(done, by="meena", amount=800)
        done = self.checked(self.sent(done))
        made["closed"] = settling.settle(self.as_("gauri"), done, done.version, c.BACK, totals(done).open, self.today, c.UPI, "U-1")
        return made


class ListTests(OfficeCase):
    def test_every_page_opens_in_both_languages_with_no_data_at_all(self):
        for model in (Rate, Place):
            model.objects.all().delete()
        for language, word in ((ENGLISH, "Waiting for you"), (MARATHI, "तुमच्या उत्तराची वाट")):
            for key in ("asha", "deepak", "chitra"):
                self.speak(key, language)
                self.sign_in(key)
                self.assertIn(word, self.open("manager"))
            self.assertIn("पैसे द्यायचे" if language == MARATHI else "To pay", self.open("accounts"))
            self.open("office_guide")

    def test_every_page_opens_with_a_trip_in_every_state(self):
        self.every_state()
        for language in (ENGLISH, MARATHI):
            for key, names in (("asha", ("manager", "office_guide")), ("bharat", ("manager", "office_guide")), ("gauri", ("accounts", "office_guide"))):
                self.speak(key, language)
                self.sign_in(key)
                for name in names:
                    self.assertEqual("TR-" in self.open(name), name != "office_guide")

    def test_who_may_open_them(self):
        for name, allowed in (("manager", {"asha", "bharat", "chitra", "deepak"}), ("accounts", {"chitra", "gauri"}), ("office_guide", {"asha", "bharat", "chitra", "deepak", "gauri"})):
            for key in self.people:
                self.sign_in(key)
                self.open(name, 200 if key in allowed else 403)
        self.client.logout()
        self.assertIn("login", self.client.get(reverse("travel:accounts"))["Location"])

    def test_the_card_says_everything_that_is_needed(self):
        self.paid(start=self.today - ONE * 30, amount=5000)
        self.request(start=self.today + ONE * 5, amount=20000, reason="other", reason_text="Two tents to carry")
        self.sign_in("deepak")
        page = self.open("manager")
        for text in ("Kavya Example asks for ₹20,000", "Nagpur", "4 days", "Kavya Example, Rohit Example", "House numbering", "₹4,200", "₹4,400", "more than counted",
                     "Two tents to carry", "An older advance is not settled: ₹5,000, Nagpur", "Waiting since", "It closes on", "Approve ₹20,000", "Ask for change", "Reject"):
            self.assertIn(text, page)
        self.assertEqual(page.count('value="approve"'), 1)

    def test_a_card_goes_to_who_may_answer_and_says_why(self):
        trip = self.request(start=self.today + ONE)
        self.sign_in("bharat")
        page = self.open("manager")
        self.assertNotIn('value="approve"', page)
        self.assertIn(trip.number, page)
        Away.objects.create(person=self.people["deepak"], first=self.today, last=self.today, set_by="deepak")
        self.assertIn("The manager is away. So you can answer.", self.open("manager"))
        Away.objects.all().delete()
        Trip.objects.update(asked_at=timezone.now() - datetime.timedelta(hours=30))
        self.assertIn("The manager has not answered in time.", self.open("manager"))

    def test_management_answers_only_where_nobody_else_can(self):
        self.request(start=self.today + ONE)
        self.sign_in("asha")
        self.assertNotIn('value="approve"', self.open("manager"))
        trip = self.request(by="bharat", others=(), start=self.today + ONE)
        self.assertIn('value="approve"', self.open("manager"))     # the boss of Bharat
        self.assertEqual(self.act("asha", trip, "approve", back="/travel/manager/").state, c.APPROVED)

    def test_more_days_and_one_more_person_are_answered_from_the_list(self):
        trip = self.paid()
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, trip.end + ONE * 2, "no_ticket")
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["meena"])
        self.sign_in("deepak")
        page = self.open("manager")
        for text in ("Kavya Example needs 2 days more", "No ticket to come back", "+ ₹2,100", "may Meena Example join the trip?", "+ ₹2,000"):
            self.assertIn(text, page)
        trip = self.act("deepak", trip, "extra_yes", extra=extra.pk)
        self.assertEqual(trip.days, 6)
        trip = self.act("deepak", trip, "extra_no", extra=trip.extras.get(kind=c.PERSON).pk, reason="cancelled")
        self.assertEqual(trip.extras.get(kind=c.PERSON).state, c.NO)

    def test_what_accounts_finds_in_its_lists(self):
        made = self.every_state()
        self.sign_in("gauri")
        lists = self.client.get(reverse("travel:accounts")).context["lists"]
        self.assertEqual({name: {row["trip"].pk for row in rows} for name, rows in lists.items()}, {
            "pay": {made["approved"].pk}, "check": {made["sent"].pk}, "settle": {made["settle"].pk}, "team": {made["change"].pk, made["fix"].pk},
            "out": {made["open"].pk}, "asked": {made["asked"].pk}, "stuck": set(), "mails": set()})
        page = self.open("accounts")
        self.assertIn("Late", page)
        self.assertIn("The manager answers first.", page)
        self.assertIn("Deepak Example", page)

    def test_trips_that_nobody_can_answer(self):
        trip = self.request(by="bharat", others=(), start=self.today + ONE)
        Access.objects.filter(level=c.MANAGEMENT).delete()
        User.objects.filter(pk=self.people["asha"].user_id).update(is_active=False)
        self.sign_in("gauri")
        lists = self.client.get(reverse("travel:accounts")).context["lists"]
        self.assertEqual(([row["trip"].pk for row in lists["stuck"]], lists["asked"]), ([trip.pk], []))
        self.assertIn("Nobody can answer this.", self.open("accounts"))
        self.assertIn("Nobody can answer this.", self.panel("gauri", trip))

    def test_search_finds_by_name_city_and_number(self):
        made = self.every_state()
        self.sign_in("gauri")
        for text, number in (("meena", 2), ("नागपूर", 9), (made["closed"].number, 1), ("rohit", 7), ("nobody at all", 0)):
            self.assertEqual(len(self.client.get(reverse("travel:accounts"), {"q": text}).context["results"]), number, text)
        self.assertIn("No trip found", self.open("accounts", q="<script>alert(1)</script>"))
        self.sign_in("deepak")
        self.assertEqual(len(self.client.get(reverse("travel:manager"), {"q": "meena"}).context["results"]), 0, "only people below")

    def test_a_manager_marks_days_away_and_ends_them(self):
        self.sign_in("deepak")
        address = reverse("travel:away")
        self.client.post(address, {"act": "set", "first": str(self.today - ONE), "last": str(self.today + ONE * 3)})
        row = Away.objects.get()
        self.assertEqual((row.person.pk, row.set_by), (self.people["deepak"].pk, "deepak"))
        self.assertIn("Away: ", self.open("manager"))
        self.sign_in("bharat")
        self.client.post(address, {"act": "end", "pk": row.pk})
        self.assertEqual(Away.objects.get().last, self.today + ONE * 3, "only one's own")
        self.sign_in("deepak")
        self.client.post(address, {"act": "end", "pk": row.pk})
        self.assertEqual(Away.objects.get().last, self.today - ONE)
        for first, last in (("", ""), (self.today, self.today - ONE), (self.today - ONE * 9, self.today - ONE * 5), (self.today, self.today + ONE * 400)):
            self.client.post(address, {"act": "set", "first": str(first), "last": str(last)})
        self.assertEqual(Away.objects.count(), 1)
        self.sign_in("kavya")
        self.assertEqual(self.client.post(address, {"act": "set"}).status_code, 403)


class ManagerActTests(OfficeCase):
    def test_approve_goes_back_to_the_list_it_came_from(self):
        trip = self.act("deepak", self.request(), "approve", back="/travel/manager/?q=kavya")
        self.assertEqual((trip.state, self.answer["Location"]), (c.APPROVED, "/travel/manager/?q=kavya"))
        home = reverse("travel:trip", args=[trip.key])
        for back in ("https://example.org/travel/", "//example.org/travel/", "/appraisal/", "/travel/../admin/", "/travel/\\example.org", "/travel//example.org", ""):
            self.act("deepak", trip, "approve", back=back)
            self.assertEqual(self.answer["Location"], home, back)

    def test_change_and_reject_need_a_reason(self):
        trip = self.act("deepak", self.request(), "change")
        self.assertEqual((trip.state, self.said()), (c.ASKED, "Pick a reason."))
        trip = self.act("deepak", trip, "change", reason="other")
        self.assertEqual((trip.state, self.said()), (c.ASKED, "Write the reason in a few words."))
        self.assertEqual(self.act("deepak", trip, "change", reason="other", text="Take the night train").state, c.CHANGE)
        trip = self.act("deepak", self.request(start=self.today + ONE), "reject", reason="dates")
        self.assertEqual((trip.state, trip.events.last().data["reason"]), (c.REJECTED, "dates"))

    def test_a_stale_page_changes_nothing(self):
        trip = self.request()
        trip = self.act("deepak", trip, "approve", version=trip.version + 1)
        self.assertEqual(trip.state, c.ASKED)
        self.assertIn("Somebody changed this while you were looking", self.said())
        for version in ("", "x", "-1", "99999999999999999999"):
            self.assertEqual(self.act("deepak", trip, "approve", version=version).state, c.ASKED)

    def test_who_may_not_answer(self):
        trip = self.request()
        for key, status in (("kavya", 403), ("rohit", 403), ("meena", 403), ("bharat", 302), ("gauri", 302), ("asha", 302)):
            self.assertEqual(self.act(key, trip, "approve", status).state, c.ASKED, key)
        other = self.request(by="bharat", others=(), start=self.today + ONE)
        self.act("deepak", other, "approve", 404)
        self.act("gauri", trip, "burn", 404)
        self.client.logout()
        self.assertEqual(self.client.post(reverse("travel:office_act", args=[trip.key]), {"act": "approve"}).status_code, 302)
        self.assertEqual(self.client.get(reverse("travel:office_act", args=[trip.key])).status_code, 302)

    def test_taking_back_says_what_it_means(self):
        trip = self.approved()
        self.assertIn("No money is paid yet. The request ends.", self.panel("deepak", trip))
        self.assertEqual(self.act("deepak", trip, "take_back", reason="cancelled").state, c.ENDED)
        trip = self.paid(start=self.today - ONE * 20)
        self.assertIn("₹16,000 is already paid. All of it has to come back", self.panel("deepak", trip))
        trip = self.act("deepak", trip, "take_back", reason="cancelled")
        self.assertEqual((trip.state, totals(trip).open), (c.SETTLE, 16000))
        self.assertIn("The approval was taken back", self.panel("gauri", trip))

    def test_expenses_go_back_while_accounts_checks_also_from_the_manager_of_another_traveller(self):
        trip = self.sent(others=("rohit", "meena"))
        self.assertIn('value="fix"', self.panel("bharat", trip))
        trip = self.act("bharat", trip, "fix", reason="not_clear", numbers=["1"])
        self.assertEqual((trip.state, trip.events.last().data["numbers"]), (c.FIX, ["B1"]))
        self.assertNotIn('value="fix"', self.panel("bharat", trip))

    def test_the_other_manager_may_only_ask_for_a_change(self):
        trip = self.request(others=("meena",))
        page = self.panel("bharat", trip)
        self.assertIn("Another manager approves it.", page)
        self.assertNotIn('value="approve"', page)
        self.assertNotIn('value="reject"', page)
        self.assertEqual(self.act("bharat", trip, "reject", reason="dates").state, c.ASKED)
        self.assertEqual(self.act("bharat", trip, "change", reason="dates").state, c.CHANGE)


class AccountsActTests(OfficeCase):
    def test_paying(self):
        trip = self.approved()
        page = self.panel("gauri", trip)
        self.assertIn('data-pay="16000"', page)
        self.assertIn('name="amount" inputmode="decimal" value="16000"', page)
        self.assertEqual(self.act("gauri", trip, "pay", amount="10,000", day=self.today, way="bank", number="N 1").state, c.APPROVED, "less needs a reason")
        trip = self.act("gauri", trip, "pay", amount="₹10,000", day=self.today, way="bank", number="N 1", reason="part_now")
        self.assertEqual((trip.state, totals(trip).paid, totals(trip).to_pay), (c.OPEN, 10000, 6000))
        self.assertIn("₹10,000 of ₹16,000 is paid.", self.panel("gauri", trip))
        for wrong in ({"amount": "abc"}, {"amount": "-5"}, {"amount": "1e3"}, {"amount": "6000", "way": "cheque"}, {"amount": "6000", "day": "tomorrow"}, {"amount": "7000"}, {}):
            self.assertEqual(totals(self.act("gauri", trip, "pay", **dict({"day": self.today, "way": "upi"}, **wrong))).paid, 10000, wrong)

    def test_the_same_payment_number_is_asked_about_first(self):
        first, trip = self.paid(start=self.today - ONE * 20), self.approved()
        data = dict(amount="16000", day=self.today, way="bank", number=" n1 ")
        trip = self.act("gauri", trip, "pay", 200, sure="", **data)
        page = self.answer.content.decode()
        self.assertEqual(trip.state, c.APPROVED)
        self.assertIn(first.number, page)
        fields = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', page))
        self.assertEqual((fields["sure"], fields["number"], fields["amount"]), ("1", " n1 ", "16000"))
        fields.pop("csrfmiddlewaretoken", None)
        self.client.post(reverse("travel:office_act", args=[trip.key]), fields)
        self.assertEqual(self.fresh(trip).state, c.OPEN)
        self.assertIn("The same payment number is also noted on {}.".format(first.number), self.panel("gauri", trip))

    def test_money_from_an_earlier_trip_lowers_the_payment(self):
        old = self.checked(start=self.today - ONE * 20, amount=10000, reason="need_less")
        old = self.act("gauri", old, "settle", kind="kept", amount=totals(old).open, day=self.today)
        self.assertEqual(old.state, c.CLOSED)
        kept, trip = Money.objects.get(kind=c.KEPT), self.approved()
        self.assertIn('name="use" value="{}"'.format(kept.pk), self.panel("gauri", trip))
        trip = self.act("gauri", trip, "pay", amount=16000 - kept.amount, day=self.today, way="upi", use=[kept.pk])
        self.assertEqual((totals(trip).paid, totals(trip).to_pay), (16000, 0))

    def fields(self):
        return dict(re.findall(r'<input type="hidden" name="([\w-]+)" value="([^"]*)">', self.answer.content.decode()))

    def test_the_line_that_closes_a_trip_is_shown_once_more(self):
        trip = self.checked()
        left, count = totals(trip).open, (Money.objects.count(), Mail.objects.count())
        data = dict(kind="back", day=self.today, way="upi", number="U77")
        trip = self.act("gauri", trip, "settle", sure="", amount="100", **data)
        self.assertEqual(totals(trip).open, left - 100, "nothing is asked for a part")
        self.assertIn("at most", self.act("gauri", trip, "settle", sure="", amount=left, **dict(data, number="")) and self.said())
        count = (Money.objects.count(), Mail.objects.count())
        trip = self.act("gauri", trip, "settle", 200, sure="", amount=left - 100, **dict(data, number="U78"))
        page = self.answer.content.decode()
        for part in ("Look once more", "This closes the trip", "Kavya Example", words.rupees(left - 100), "U78", "Yes, close the trip", ">Change<", words.day_long(self.today)):
            self.assertIn(part, page)
        self.assertEqual(Shape(page).wrong, [])
        self.assertEqual((trip.state, count), (c.SETTLE, (Money.objects.count(), Mail.objects.count())))
        self.client.post(reverse("travel:office_act", args=[trip.key]), self.fields())
        self.assertEqual(self.fresh(trip).state, c.CLOSED)

    def test_one_page_asks_about_the_number_and_the_last_line(self):
        trip = self.checked()
        data = dict(kind="back", amount=totals(trip).open, day=self.today, way="upi", number="n1")
        trip = self.act("gauri", trip, "settle", 200, sure="", **data)
        page = self.answer.content.decode()
        self.assertIn("This closes the trip", page)
        self.assertIn("This payment number is already noted", page)
        self.client.post(reverse("travel:office_act", args=[trip.key]), self.fields())
        self.assertEqual(self.fresh(trip).state, c.CLOSED)

    def test_the_last_line_that_somebody_else_has_to_confirm(self):
        trip = self.checked()
        self.act("gauri", trip, "settle", 200, sure="", kind="kept", amount=totals(trip).open, day=self.today, person=self.people["rohit"].pk)
        self.assertIn("as soon as this person says yes: Rohit Example", self.answer.content.decode())

    def test_kept_money_is_used_when_shelter_has_to_pay(self):
        old = self.checked(start=self.today - ONE * 20, amount=10000, reason="need_less")
        old = self.act("gauri", old, "settle", kind="kept", amount=totals(old).open, day=self.today)
        kept, trip = Money.objects.get(kind=c.KEPT), self.owing()
        owed = -totals(trip).open
        page = self.panel("gauri", trip)
        self.assertIn("Kavya Example still keeps {} from the trip {}.".format(words.rupees(kept.amount), old.number), page)
        self.assertIn("Use {} of it".format(words.rupees(min(owed, kept.amount))), page)
        trip = self.act("gauri", trip, "settle_with_kept", 200, sure="", row=kept.pk)
        self.assertIn(old.number, self.answer.content.decode())
        self.assertEqual(totals(trip).open, -owed)
        self.client.post(reverse("travel:office_act", args=[trip.key]), self.fields())
        self.assertEqual((self.fresh(trip).state, trips.kept_for(kept.person)[0].left), (c.CLOSED, kept.amount - owed))

    def test_kept_money_that_comes_back_is_noted_on_the_closed_trip(self):
        trip = self.checked()
        trip = self.act("gauri", trip, "settle", kind="kept", amount=totals(trip).open, day=self.today)
        kept = trip.money.get(kind=c.KEPT)
        self.assertIn('value="kept_back"', self.panel("gauri", trip))
        self.assertNotIn('value="kept_back"', self.panel("asha", trip))
        trip = self.act("gauri", trip, "kept_back", row=kept.pk, amount="500.50", day=self.today, way="cash")
        page = self.panel("gauri", trip)
        self.assertIn("Kept money given back later", page)
        self.assertIn(words.rupees(kept.amount - Decimal("500.50")), page)
        self.assertEqual(page.count('value="strike"'), 1, "only this line can still be struck out")

    def test_the_check_is_opened_again(self):
        trip = self.checked()
        self.assertIn("Open the check again", self.panel("gauri", trip))
        trip = self.act("gauri", trip, "check_again", text="")
        self.assertEqual(trip.state, c.SETTLE)
        trip = self.act("gauri", trip, "check_again", text="B1 is wrong")
        self.assertEqual(trip.state, c.SENT)
        trip = self.act("gauri", self.checked(trip), "settle", kind="back", amount="1", day=self.today, way="cash")
        self.assertNotIn("Open the check again", self.panel("gauri", trip))

    def test_the_holder_has_left(self):
        trip = self.paid(start=self.today - ONE * 9)
        self.assertNotIn("Send for them", self.panel("gauri", trip))
        Person.objects.filter(pk=trip.holder_id).update(is_active=False)
        self.sign_in("gauri")
        self.assertIn("cannot sign in", self.open("accounts"))
        self.assertIn("Send for them", self.panel("gauri", trip))
        self.assertNotIn("Send for them", self.panel("asha", trip))
        self.assertEqual(self.act("gauri", trip, "send_for").state, c.SENT)

    def test_the_first_day(self):
        self.sign_in("gauri")
        self.assertNotIn(reverse("travel:rates") + '">Add a rate', self.open("accounts"))
        Rate.objects.all().delete()
        Work.objects.all().delete()
        page = self.open("accounts")
        for name in ("rates", "works"):
            self.assertIn('href="{}"'.format(reverse("travel:" + name)), page)
        guide = self.open("office_guide")
        for part in ("Advances that are open in the old sheet", "every month for Tally"):
            self.assertIn(part, guide)

    def test_striking_out_a_wrong_line(self):
        trip = self.paid()
        line = trip.money.get()
        self.assertIsNone(self.act("gauri", trip, "strike", row=line.pk).money.get().struck_at)
        trip = self.act("gauri", trip, "strike", row=line.pk, text="Typed on the wrong trip")
        self.assertEqual((trip.state, trip.money.get().struck_why), (c.APPROVED, "Typed on the wrong trip"))
        page = self.panel("gauri", trip)
        self.assertIn("Struck out", page)
        self.assertNotIn('value="strike"', page)

    def test_before_the_payment_accounts_may_ask_for_a_change_or_reject(self):
        trip = self.approved()
        self.assertNotIn('value="take_back"', self.panel("gauri", trip))
        self.assertEqual(self.act("gauri", trip, "change", reason="too_high").state, c.CHANGE)
        trip = self.approved(start=self.today + ONE)
        self.assertEqual(self.act("gauri", trip, "reject", reason="old_open").state, c.REJECTED)
        self.assertEqual(self.act("gauri", self.paid(start=self.today - ONE * 30), "reject", reason="dates").state, c.OPEN)

    def test_checking_one_by_one(self):
        trip = self.paid()
        one, two, bare = self.spend(trip, amount=300), self.spend(trip, amount=500, head=c.HOTEL), self.spend(trip, amount=90, has_bill=False, give=c.NOTHING)
        trip = self.sent(trip)
        page = self.panel("gauri", trip)
        for row in (one, two):
            self.assertIn("/travel/bill/{}/".format(row.files.get().key), page)
        self.assertIn("3 left to check.", page)
        self.act("gauri", trip, "accept", expense=one.key, version=one.version)
        self.assertTrue(self.answer["Location"].endswith("#b2"))
        self.act("gauri", trip, "accept", expense=two.key, version=two.version + 5)
        self.assertEqual([row.state for row in trip.expenses.all()], [c.ACCEPTED, c.NEW, c.NEW])
        self.act("gauri", trip, "refuse", expense=bare.key, version=bare.version)
        self.act("gauri", trip, "refuse", expense=bare.key, version=bare.version, reason="old_bill")
        self.assertEqual([row.state for row in trip.expenses.all()], [c.ACCEPTED, c.NEW, c.REFUSED])
        self.act("gauri", trip, "undo", expense=bare.key, version=bare.version)
        page = self.panel("gauri", trip)
        seen = re.findall(r'name="seen" value="([^"]+)"', page)
        self.assertEqual(len(seen), 1)
        self.act("gauri", trip, "accept_all", seen=seen + ["broken", "a:b"])
        self.assertEqual([row.state for row in trip.expenses.all()], [c.ACCEPTED, c.ACCEPTED, c.NEW])
        trip = self.act("gauri", trip, "finish")
        self.assertEqual((trip.state, self.said()), (c.SENT, "Accept or reject first: B3."))
        bare.refresh_from_db()
        self.act("gauri", trip, "accept", expense=bare.key, version=bare.version)
        self.assertTrue(self.answer["Location"].endswith("#finish"))
        self.assertEqual(self.act("gauri", trip, "finish").state, c.SETTLE)

    def test_all_at_once_leaves_what_has_to_be_looked_at(self):
        """A bill that has not come on paper yet, the same photo twice, and money spent before the trip are accepted one by one."""
        trip, other = self.paid(), self.paid(start=self.today - ONE * 20)
        same = lambda: [photo(500, 700, color="#cc8844")]
        self.spend(other, amount=777, photos=same())
        good, paper, twice = self.spend(trip, amount=300), self.spend(trip, amount=310, give=c.PASTE, paper=c.SMALL), self.spend(trip, amount=320, photos=same())
        self.spend(trip, amount=330, day=trip.start - ONE * 3)
        trip = self.sent(trip)
        seen = lambda: [one.split(":")[0] for one in re.findall(r'name="seen" value="([^"]+)"', self.panel("gauri", trip))]
        self.assertEqual(seen(), [good.key])
        self.act("gauri", trip, "paper", expense=paper.key, came="1")
        self.assertEqual(seen(), [good.key, paper.key])
        self.act("gauri", trip, "accept", 200, expense=good.key, version=good.version, quick="1")
        self.assertEqual(re.findall(r'name="seen" value="([^":]+)', self.answer.json()["parts"]["of-all"]), [paper.key])
        self.assertTrue(twice)

    def test_the_quick_answer_brings_only_what_changed(self):
        trip = self.sent()
        one = trip.expenses.get()
        self.act("gauri", trip, "accept", 200, expense=one.key, version=one.version, quick="1")
        found = self.answer.json()
        self.assertEqual((set(found["parts"]), found["next"]), ({"b1-answer", "of-sums", "of-all", "finish"}, "finish"))
        self.assertIn("Undo", found["parts"]["b1-answer"])
        self.assertIn("Every expense is checked.", found["parts"]["finish"])
        page = self.panel("gauri", trip)
        for name in found["parts"]:
            self.assertEqual(page.count('id="{}"'.format(name)), 1)
        self.act("gauri", trip, "refuse", 409, expense=one.key, version=one.version, quick="1", reason="not_clear")
        self.assertIn("Somebody changed this", self.answer.json()["text"])
        self.act("deepak", trip, "undo", 409, expense=one.key, quick="1")

    def test_warnings(self):
        old = self.paid(start=self.today - ONE * 20)
        self.spend(old, amount=700, photos=[photo(color="#abcdef")])
        trip = self.paid()
        day = trip.start
        self.spend(trip, amount=700, photos=[photo(color="#abcdef")], day=day)
        self.spend(trip, amount=210, photos=[photo(90, 120)], day=day - ONE * 3)
        self.spend(trip, by="rohit", amount=210, photos=[photo(color="#118844")], day=day - ONE * 3)
        trip, extra = trips.change_days(self.as_("kavya"), self.fresh(trip), self.fresh(trip).version, trip.start, trip.end + ONE, "not_finished")
        late = self.spend(trip, amount=55, day=trip.end + ONE)
        trip = trips.answer_extra(self.as_("deepak"), self.fresh(trip), self.fresh(trip).version, extra.pk, False, "dates")
        trip = self.sent(trip)
        texts = {row["one"].number: " ".join(row["warnings"]) for row in office_parts.context(self.as_("gauri"), trip, totals(trip))["office"]["check"]["rows"]}
        self.assertIn("The same file is also at {}, B1.".format(old.number), texts[1])
        self.assertIn("The photo is small", texts[2])
        self.assertIn("Paid before the trip.", texts[2])
        self.assertIn("The same type, day and amount is also at B3.", texts[2])
        self.assertIn("The manager did not approve this day.", texts[late.number])
        self.assertIn("The photo is small", self.panel("gauri", trip))

    def test_which_rate_it_was_is_said_in_marathi_too(self):
        self.speak("gauri", MARATHI)
        page = self.panel("gauri", self.sent(others=("rohit",)))
        self.assertIn("(GIS, नागपूर)", page)
        self.assertIn("(सर्वजण, नागपूर)", page)
        self.assertIn("नाकारा", page)

    def test_a_missing_rate_is_typed(self):
        Rate.objects.filter(kind=c.DA).delete()
        trip = self.sent()
        self.assertEqual(self.panel("gauri", trip).count('value="rate"'), 2)
        for key in ("kavya", "rohit"):
            trip = self.act("gauri", trip, "rate", person=self.people[key].pk, amount="450.50")
        self.assertEqual(totals(trip).da, Decimal("3604.00"))
        self.assertEqual(self.panel("gauri", trip).count('value="450.50"'), 2)       # a wrong one can still be typed again
        trip = self.act("gauri", trip, "rate", person=self.people["rohit"].pk, amount="400")
        self.assertEqual(totals(trip).da, Decimal("3402.00"))

    def test_settling_in_two_parts(self):
        trip = self.checked()
        self.assertIn("Money was given back", self.panel("gauri", trip))
        left = totals(trip).open
        trip = self.act("gauri", trip, "settle", kind="back", amount="1000", day=self.today, way="upi", number="U9")
        self.assertEqual(totals(trip).open, left - 1000)
        trip = self.act("gauri", trip, "settle", kind="kept", amount=left - 1000, day=self.today, person=self.people["rohit"].pk)
        self.assertEqual(trip.state, c.SETTLE)
        page = self.panel("gauri", trip)
        self.assertIn("Waiting for Rohit Example to say yes", page)
        self.assertNotIn("Money was given back", page)
        trip = settling.answer_kept(self.as_("rohit"), trip, trip.money.get(kind=c.KEPT).pk, True)
        self.assertEqual(trip.state, c.CLOSED)

    def owing(self):
        """Less was advanced than spent: Shelter pays, to both of them."""
        trip = self.paid(amount=1000, reason="need_less")
        self.spend(trip, amount=900, people=["kavya"])
        self.spend(trip, by="rohit", amount=300, people=["rohit"])
        return self.checked(self.sent(trip))

    def test_shelter_pays_one_person_or_each(self):
        trip = self.owing()
        found = totals(trip)
        self.assertEqual(found.open, 1000 - 900 - 300 - 2200 - 2000)
        parts = {person.pk: amount for person, amount in office_parts.parts_to_pay(found)}
        kavya, rohit = self.people["kavya"].pk, self.people["rohit"].pk
        self.assertEqual(parts, {kavya: 2100, rohit: 2300})
        self.assertIn("Pay each person their own part", self.panel("gauri", trip))
        data = {"each": [kavya, rohit], "amount-{}".format(kavya): "2100", "amount-{}".format(rohit): "2400", "day": self.today, "way": "bank", "number-{}".format(rohit): "N8"}
        trip = self.act("gauri", trip, "settle_each", **data)
        self.assertEqual(trip.money.filter(kind=c.TO_STAFF).count(), 0, "all or none")
        trip = self.act("gauri", trip, "settle_each", **dict(data, **{"amount-{}".format(rohit): "2300"}))
        self.assertEqual((trip.state, sorted(trip.money.filter(kind=c.TO_STAFF).values_list("amount", "number"))), (c.CLOSED, [(2100, ""), (2300, "N8")]))

    def test_shelter_pays_all_to_the_holder(self):
        trip = self.act("gauri", self.owing(), "settle", kind="to_staff", amount="4400", day=self.today, way="bank", number="N7")
        self.assertEqual((trip.state, totals(trip).open), (c.CLOSED, 0))

    def test_parts_never_add_up_to_more_than_is_open(self):
        trip = self.owing()
        trips.answer_handover(self.as_("rohit"), trip, trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 5000).pk, True)
        found = totals(trip)
        parts = office_parts.parts_to_pay(found)
        self.assertEqual(sum(amount for _, amount in parts), -found.open)

    def test_passing_the_advance_on(self):
        trip = self.paid()
        self.assertIn('name="amount" inputmode="decimal" value="13800"', self.panel("gauri", trip).split("Pass the advance")[1])
        trip = self.act("gauri", trip, "pass_on", person=self.people["rohit"].pk, amount="13,800")
        self.assertEqual((trip.next_holder, trip.next_amount), (self.people["rohit"], 13800))
        self.assertIn("Waiting for Rohit Example to say yes.", self.panel("gauri", trip))
        trip = self.act("gauri", trip, "pass_on", person=self.people["kavya"].pk)
        self.assertIsNone(trip.next_holder)
        self.assertIsNone(self.act("gauri", trip, "pass_on", person=self.people["meena"].pk, amount="5").next_holder)

    def test_papers_come_and_a_finished_trip_gets_a_correction(self):
        trip = self.paid()
        one, two = [self.spend(trip, amount=amount, give=c.PASTE, paper=c.SMALL) for amount in (100, 200)]
        trip = self.sent(trip)
        self.assertEqual(self.panel("gauri", trip).count('value="paper"'), 2)
        self.act("gauri", trip, "paper", expense=one.key, came="1")
        self.assertEqual(Expense.objects.get(pk=one.pk).paper_at, self.today)
        self.act("gauri", trip, "paper", expense=one.key)
        self.assertIsNone(Expense.objects.get(pk=one.pk).paper_at)
        trip = self.checked(trip)
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, totals(trip).open, self.today, c.UPI, "")
        self.act("gauri", trip, "papers")
        self.assertEqual(trip.expenses.filter(paper_at=self.today).count(), 2)
        data = dict(person=self.people["kavya"].pk, head="local", sign="less", amount="40", day=self.today, way="upi", number="", seen="0")
        self.act("gauri", trip, "correct", **data)
        self.assertEqual(trip.corrections.count(), 0, "needs its reason")
        for _ in range(2):                                                              # a double press notes it once
            self.act("gauri", trip, "correct", text="Typed 200, the bill says 160", **data)
        self.assertEqual(trip.corrections.get().amount, -40)
        self.assertIn("Typed 200, the bill says 160", self.panel("gauri", trip))
        self.assertIn("Typed 200, the bill says 160", self.panel("asha", trip))

    def test_every_original_where_the_rule_wants_it(self):
        trip = self.sent()
        self.assertNotIn('id="papers"', self.panel("gauri", trip))
        Setup.objects.create(paper_always=True)
        self.assertIn('id="papers"', self.panel("gauri", trip))
        trip.expenses.get().files.update(is_pdf=True)
        self.assertNotIn('id="papers"', self.panel("gauri", trip), "an e-ticket has no paper")


class PanelTests(OfficeCase):
    def test_the_panel_in_every_state_and_language(self):
        made = self.every_state()
        for language in (ENGLISH, MARATHI):
            for key in ("gauri", "asha", "deepak"):
                self.speak(key, language)
            for name, trip in made.items():
                for key in ("gauri", "asha", "deepak"):
                    self.assertNotIn("of_", self.panel(key, trip).replace("of_f", "").replace("of_d", ""), name)
            self.assertNotIn("<form", self.panel("kavya", made["sent"]), "nothing for the team")
            for trip in made.values():
                self.assertEqual(Shape(self.panel("gauri", trip)).wrong, [])
            self.assertEqual(self.panel("rohit", made["sent"]).strip(), "")

    def test_it_stands_on_the_page_of_the_trip(self):
        trip = self.sent()
        one = trip.expenses.get()
        for key, act in (("gauri", "accept"), ("deepak", "take_back")):
            self.sign_in(key)
            page = self.client.get(reverse("travel:trip", args=[trip.key])).content.decode()
            self.assertEqual((page.count('id="office"'), page.count('value="{}"'.format(act))), (1, 1))
        self.act("gauri", trip, "accept", expense=one.key, version=one.version)
        self.assertEqual(self.answer["Location"], reverse("travel:trip", args=[trip.key]) + "#finish")

    def test_nobody_acts_on_their_own_trip(self):
        trip = self.approved(by="gauri", others=())
        trip = trips.pay(self.as_("chitra"), trip, trip.version, 16000, self.today, c.BANK)
        self.spend(trip, by="gauri", amount=800)
        trip = self.sent(trip)
        page = self.panel("gauri", trip)
        self.assertIn("This is your own trip.", page)
        self.assertNotIn("<form", page)
        one = trip.expenses.get()
        self.act("gauri", trip, "accept", expense=one.key, version=one.version)
        one.refresh_from_db()
        self.assertEqual((one.state, self.said()), (c.NEW, "You cannot do this on this trip."))
        self.assertIn('value="accept"', self.panel("chitra", trip))
        joined = self.request(by="chitra", others=("gauri",), start=self.today + ONE)
        self.assertNotIn("<form", self.panel("gauri", joined))

    def test_an_accounts_login_without_a_person_only_reads(self):
        made = self.every_state()
        user = User.objects.create_user("office", password="pw-of-the-site")
        Access.objects.create(user=user, level=c.ACCOUNTS, given_by="test")
        for trip in made.values():
            page = self.panel("", trip, access.Viewer(None, user))
            self.assertIn("You can only read here.", page)
            self.assertNotIn("<form", page)
        self.client.force_login(user)
        self.assertIn("You can only read here.", self.client.get(reverse("travel:accounts")).content.decode())
        trip = made["approved"]
        self.client.post(reverse("travel:office_act", args=[trip.key]), {"act": "pay", "version": trip.version, "amount": "16000", "way": "bank"})
        self.assertEqual(self.fresh(trip).state, c.APPROVED)

    def test_accounts_reads_that_the_manager_answers_first(self):
        page = self.panel("gauri", self.request())
        self.assertIn("The manager answers first.", page)
        self.assertIn("Deepak Example", page)
        self.assertNotIn("<form", page)

    def test_what_people_typed_is_never_markup(self):
        nasty = "<script>alert(1)</script>"
        trip = self.paid(others=())
        self.spend(trip, amount=10, what="", what_text=nasty, note=nasty)
        trip = self.sent(trip)
        for page in (self.panel("gauri", trip), self.panel("deepak", self.request(start=self.today + ONE, reason="other", reason_text=nasty))):
            self.assertNotIn(nasty, page)
