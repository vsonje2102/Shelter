"""The pages of the team: every one opens in both languages, each act does what its button says, and nobody else may press it."""

import re

from django.urls import reverse

from appraisal.constants import ENGLISH, MARATHI
from appraisal.models import Person
from travel import access, words
from travel import constants as c
from travel.models import Event, Handover, Money, Place, Rate, Setup, Trip, Work
from travel.services import expenses, settling, trips
from travel.services.money import totals
from travel.tests.support import ONE, Case, photo

TRIP_PAGES = ("trip", "days", "people", "team_money", "send", "expense_add")
XHR = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
NAMES = re.compile(r"Excel|PDF|UPI|DA|Shelter Associates|TR-[\d-]+|\bB\d+|\w+ Example|English|Shelter|Snacks|Office|Field|GIS|kavya|rohit|deepak|gauri")


class Pages(Case):
    def setUp(self):
        super().setUp()
        self.sign_in("kavya")

    def at(self, name, key=None):
        return reverse("travel:" + name, args=[key] if key else [])

    def open(self, name, key=None, status=200, **query):
        answer = self.client.get(self.at(name, key), query)
        self.assertEqual(answer.status_code, status, (name, answer.get("Location")))
        return answer

    def read(self, answer):
        """The words of a page, without what stands in tags and scripts."""
        text = re.sub(r"(?s)<(script|style|svg).*?</\1>|<head.*?</head>", " ", answer.content.decode())
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))

    def speak(self, key, language):
        Person.objects.filter(pk=self.people[key].pk).update(language=language)

    def said(self, answer):
        """The messages on the page after a redirect."""
        page = self.client.get(answer["Location"])
        return " ".join(str(one) for one in page.context["messages"])

    def press(self, trip, act, **more):
        return self.client.post(self.at("trip_act", trip.key), dict({"act": act, "version": self.fresh(trip).version}, **more))


class EveryPage(Pages):
    def full_trip(self):
        trip = self.paid(start=self.today - ONE * 3, days=4)
        self.spend(trip, amount=2200, head=c.FARE, what="going", mode="train")
        self.spend(trip, amount=180, has_bill=False, proof=c.SHOT)
        self.spend(trip, by="rohit", amount=90, head=c.OTHER, what="", what_text="Snacks", give=c.BOTH, paper=c.HALF)
        self.spend(trip, amount=70, photos=())
        trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 500)
        trip = self.fresh(trip)
        trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, trip.end + ONE, "not_finished")
        return trip

    def test_every_page_opens_in_both_languages_without_a_word_missing(self):
        trip, mine = self.full_trip(), self.checked(others=(), start=self.today - ONE * 30, days=2)
        one = trip.expenses.first()
        waiting = self.request(others=(), start=self.today + ONE * 20, days=2)
        pages = [(name, None) for name in ("home", "ask", "mine", "guide")] + [(name, trip.key) for name in TRIP_PAGES]
        pages += [("trip", mine.key), ("trip", waiting.key), ("trip_edit", waiting.key), ("expense", one.key)]
        for language in (ENGLISH, MARATHI):
            self.speak("kavya", language)
            self.speak("rohit", language)
            for name, key in pages:
                text = self.read(self.open(name, key))
                self.assertNotRegex(text, r"{\w*}|{{|{%|None|Decimal", name)
                if language == MARATHI:
                    self.assertNotRegex(NAMES.sub("", text), r"[A-Za-z]{3,}", name)

    def test_nothing_runs_from_inside_the_page(self):
        trip = self.full_trip()
        for name, key in (("home", None), ("ask", None), ("trip", trip.key), ("expense_add", trip.key), ("days", trip.key)):
            page = self.open(name, key).content.decode()
            self.assertNotRegex(page, r"<[^>]+\son\w+=", name)
            self.assertNotRegex(page, r"<script(?![^>]*(src=|application/json))", name)

    def test_the_trips_of_others_are_not_there(self):
        trip = self.full_trip()
        one = trip.expenses.first()
        self.sign_in("meena")
        for name, key in [(name, trip.key) for name in TRIP_PAGES + ("trip_edit",)] + [("expense", one.key)]:
            self.open(name, key, status=404)
            self.assertEqual(self.client.post(self.at(name, key)).status_code, 405 if name in ("trip", "send") else 404, name)
        for name, key in (("trip_act", trip.key), ("expense_act", one.key)):
            self.assertEqual(self.client.post(self.at(name, key), {"act": "withdraw"}).status_code, 404)

    def test_who_is_not_signed_in_gets_the_login_page_and_a_script_gets_json(self):
        trip = self.full_trip()
        self.client.logout()
        self.assertIn("login", self.open("trip", trip.key, status=302)["Location"])
        self.assertEqual(self.open("token", status=401).json(), {"error": "signed_out"})
        answer = self.client.post(self.at("expense_add", trip.key), {}, **XHR)
        self.assertEqual((answer.status_code, answer.json()), (401, {"error": "signed_out"}))

    def test_a_manager_sees_the_trip_and_none_of_the_buttons_of_the_team(self):
        trip = self.full_trip()
        for key in ("deepak", "gauri", "asha"):
            self.sign_in(key)
            page = self.open("trip", trip.key)
            self.assertFalse(any(page.context["may"].values()), key)
            self.assertNotContains(page, self.at("expense_add", trip.key))

    def test_a_manager_reads_how_it_was_counted_before_the_answer(self):
        trip = self.request()
        self.sign_in("deepak")
        page = self.open("trip", trip.key).content.decode()
        self.assertEqual(page.count("How it was counted"), 1)
        self.assertLess(page.index("How it was counted"), page.index('value="approve"'))

    def test_only_accounts_and_management_read_logins_in_the_history(self):
        trip = self.full_trip()
        for key, sees in (("kavya", False), ("deepak", False), ("gauri", True), ("asha", True)):
            self.sign_in(key)
            self.assertEqual(any(row["login"] for row in self.open("trip", trip.key).context["history"]), sees, key)

    def test_the_team_reads_roles_and_no_names_of_the_manager_or_accounts(self):
        trip = self.full_trip()
        text = self.read(self.open("trip", trip.key))
        self.assertIn("Rohit Example", text)
        for name in ("Deepak", "Gauri", "deepak", "gauri"):
            self.assertNotIn(name, text)


class Home(Pages):
    def test_the_first_page_offers_what_comes_next(self):
        self.assertContains(self.open("home"), self.at("ask"))
        trip = self.paid(start=self.today - ONE * 4, days=3)
        page = self.open("home")
        self.assertContains(page, self.at("expense_add", trip.key))
        self.assertContains(page, "?same=" + trip.key)
        self.assertEqual(page.context["cards"][0]["waits"], "Send the expenses by {}.".format(self.day(trips.due_day(trip))))

    def day(self, value):
        return words.day_long(value)

    def test_when_a_request_closes_by_itself_is_said(self):
        trip = self.request()
        closes = access.timezone.localdate(trips.closes_at(trip))
        self.assertEqual(self.open("home").context["cards"][0]["waits"], "If nobody answers by {}, the request closes by itself.".format(self.day(closes)))

    def test_why_it_came_back_and_which_expenses_are_two_sentences(self):
        trip = self.sent()
        expenses.ask_fix(self.as_("gauri"), trip, trip.version, "not_clear", numbers=[1])
        for name in ("trip", "send"):
            self.assertIn("Accounts: Bill is not clear. Look at: B1", self.read(self.open(name, trip.key)))

    def test_what_is_left_to_settle_is_said(self):
        self.checked(amount=5000, others=(), days=2)
        self.assertEqual(self.open("home").context["cards"][0]["waits"], "To give back: ₹2,700")

    def test_each_trip_says_its_newest_step_with_the_day(self):
        trip = self.paid(others=(), days=3)
        self.spend(trip, amount=90)
        page = self.open("home")
        news = page.context["cards"][0]["news"]
        event = trip.events.get(what="paid")
        self.assertEqual((news["pk"], news["day"], news["own"]), (event.pk, words.day_short(self.today), False), "an expense is no step")
        self.assertIn("{}: Accounts paid ₹16,000".format(news["day"]), self.read(page))
        self.assertContains(page, 'data-event="{}"'.format(event.pk))
        self.sent(trip)
        self.assertNotContains(self.open("home"), "data-event", msg_prefix="what was done with this login is no news")
        self.assertContains(self.open("trip", trip.key), 'id="tm-seen" hidden data-trip="{}"'.format(trip.key))

    def test_why_it_came_back_is_said_once(self):
        trip = self.request()
        trips.ask_change(self.as_("deepak"), trip, trip.version, "dates")
        self.assertEqual(self.read(self.open("home")).count("Dates are wrong"), 1)

    def test_why_it_came_back_is_said_by_role(self):
        trip = self.request()
        trips.ask_change(self.as_("deepak"), trip, trip.version, "other", "Please share a room")
        card = self.open("home").context["cards"][0]
        self.assertEqual(card["back"]["text"], "Manager: Please share a room")
        self.assertContains(self.open("home"), self.at("trip_edit", trip.key))

    def test_an_answer_to_money_of_a_team_mate(self):
        trip = self.paid()
        row = trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 2820)
        self.assertEqual(self.open("home").context["questions"], [])
        self.sign_in("rohit")
        self.assertContains(self.open("home"), "Did Kavya Example give you ₹2,820?")
        answer = self.press(trip, "handed", pk=row.pk, answer="yes", back="home")
        self.assertRedirects(answer, self.at("home"))
        self.assertEqual(Handover.objects.get().state, c.YES)
        self.assertEqual(self.open("home").context["questions"], [])

    def test_money_back_asks_whoever_gave_it(self):
        trip = self.paid()
        row = trips.hand_over(self.as_("kavya"), trip, self.people["rohit"], self.people["kavya"], 200)
        self.sign_in("rohit")
        self.assertContains(self.open("trip", trip.key), "Did you give ₹200 to Kavya Example?")
        self.press(trip, "handed", pk=row.pk, answer="no")
        self.assertEqual(Handover.objects.get().state, c.NO)

    def test_taking_over_the_advance(self):
        trip = self.paid()
        trips.pass_on(self.as_("gauri"), trip, trip.version, self.people["rohit"], 3000)
        self.assertEqual(self.open("home").context["questions"], [])
        self.sign_in("rohit")
        self.assertContains(self.open("home"), "Do you take over the advance from Kavya Example?")
        self.press(trip, "pass", pk=trip.pk, answer="yes")
        self.assertEqual(self.fresh(trip).holder, self.people["rohit"])

    def test_money_kept_for_the_next_trip_by_somebody_else(self):
        trip = self.checked()
        left = totals(trip).open
        settling.settle(self.as_("gauri"), trip, trip.version, c.KEPT, left, self.today, person=self.people["rohit"])
        self.sign_in("rohit")
        page = self.open("home")
        self.assertEqual([one["act"] for one in page.context["questions"]], ["kept"])
        row = Money.objects.get(kind=c.KEPT)
        self.press(trip, "kept", pk=row.pk, answer="yes")
        self.assertEqual(self.fresh(trip).state, c.CLOSED)

    def test_somebody_with_a_right_and_no_entry_goes_to_their_own_page(self):
        Person.objects.filter(pk=self.people["gauri"].pk).update(user=None)
        self.client.force_login(self.people["gauri"].user)
        self.assertRedirects(self.client.get(self.at("home")), self.at("accounts"), fetch_redirect_response=False)

    def test_the_language_is_kept_for_the_person_and_leads_back(self):
        answer = self.client.post(self.at("language"), {"language": "mr", "back": self.at("guide")})
        self.assertRedirects(answer, self.at("guide"))
        self.assertEqual(Person.objects.get(pk=self.people["kavya"].pk).language, MARATHI)
        self.assertRedirects(self.client.post(self.at("language"), {"language": "en", "back": "https://example.org/"}), self.at("home"))

    def test_the_token_says_who_is_signed_in(self):
        answer = self.open("token")
        self.assertEqual(answer.json()["person"], self.people["kavya"].pk)
        self.assertTrue(answer.json()["token"])
        self.assertIn("no-store", answer["Cache-Control"])


class Asking(Pages):
    def form(self, **more):
        return dict({"sent_id": "phone-1", "place": self.nagpur.pk, "origin": self.pune.pk, "start": self.today + ONE, "days": "4",
                     "people": [self.people["rohit"].pk],
                     "work": self.work.pk, "amount": "10,000"}, **more)

    def test_a_request_is_sent_once_however_often_the_button_is_pressed(self):
        for _ in range(2):
            answer = self.client.post(self.at("ask"), self.form())
        trip = Trip.objects.get()
        self.assertRedirects(answer, self.at("trip", trip.key))
        self.assertEqual((trip.state, trip.asked, trip.counted, trip.travellers.count(), trip.days), (c.ASKED, 10000, 10000, 2, 4))

    def test_the_count_is_shown_while_the_form_is_filled(self):
        values = self.form()
        answer = self.client.get(self.at("ask_count"), dict(values, amount="")).json()
        self.assertEqual((answer["total"], answer["total_text"], answer["missing"], answer["taken"]), ("10000", "₹10,000", True, []))
        self.assertEqual(answer["lines"][0], {"name": "Daily money (DA), You", "more": "4 days × ₹550", "amount": "₹2,200"})
        self.assertEqual(self.client.get(self.at("ask_count"), {"place": "x"}).json(), {"lines": None})
        self.assertEqual(self.client.get(self.at("ask_count"), dict(values, place="new", place_new="Example Town")).json()["total"], "3200")
        self.assertFalse(Place.objects.filter(name="Example Town").exists())

    def test_days_on_another_trip_are_said_for_each_person(self):
        old = self.request(by="rohit", others=(), start=self.today + ONE, days=2)
        found = self.client.get(self.at("ask_count"), self.form()).json()
        self.assertEqual(len(found["taken"]), 1)
        self.assertTrue(found["taken"][0].startswith("Rohit Example: "))
        self.assertIn(old.number, found["taken"][0])
        self.assertEqual(found["lines"][1]["more"], "2 days × ₹500")
        found = self.client.get(self.at("ask_count"), self.form(days="2")).json()
        self.assertEqual([line["more"] for line in found["lines"][:2]], ["2 days × ₹550", "These days already count on another trip"])

    def test_another_amount_needs_a_reason_where_everything_was_counted(self):
        self.checked(others=(), start=self.today - ONE * 20, days=2)       # no hotel bill yet, so the count has a gap
        page = self.client.post(self.at("ask"), self.form(amount="5000", days="1"))
        self.assertEqual(page.status_code, 409)
        self.assertEqual(page.context["open_step"], "money")
        self.assertContains(page, "Pick a reason.", status_code=409)
        self.assertContains(page, 'value="5000"', status_code=409)
        self.assertEqual(self.client.post(self.at("ask"), self.form(amount="5000", days="1", reason="buy")).status_code, 302)

    def test_no_advance(self):
        self.client.post(self.at("ask"), self.form(amount="", no_advance="1"))
        self.assertEqual(Trip.objects.get().asked, 0)

    def test_without_rates_any_amount_can_be_asked_for(self):
        Rate.objects.all().delete()
        self.assertContains(self.open("ask"), "We could not count everything")
        page = self.client.post(self.at("ask"), self.form(amount=""))
        self.assertEqual((page.status_code, page.context["open_step"]), (409, "money"))
        self.client.post(self.at("ask"), self.form(amount="४,०००"))
        self.assertEqual(Trip.objects.get().asked, 4000)
        self.assertContains(self.open("trip", Trip.objects.get().key), "no rate yet")

    def test_an_empty_amount_is_counted_first_and_then_sent(self):
        page = self.client.post(self.at("ask"), self.form(amount="", days="1"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'value="5800"')
        self.assertFalse(Trip.objects.exists())

    def test_a_new_city_is_not_kept_when_the_request_is_refused(self):
        page = self.client.post(self.at("ask"), self.form(place="new", place_new="Example Town", work="own", purpose=""))
        self.assertEqual((page.status_code, page.context["open_step"]), (409, "work"))
        self.assertFalse(Place.objects.filter(name="Example Town").exists())
        self.client.post(self.at("ask"), self.form(place="new", place_new="Example Town", work="own", purpose="Meeting"))
        self.assertEqual((Trip.objects.get().place.name, Trip.objects.get().purpose), ("Example Town", "Meeting"))

    def test_no_work_in_the_list(self):
        Work.objects.all().delete()
        self.assertContains(self.open("ask"), "What is the trip for?")
        self.client.post(self.at("ask"), self.form(work="own", purpose="Survey in two areas"))
        self.assertEqual(Trip.objects.get().purpose, "Survey in two areas")

    def test_same_as_before(self):
        old = self.paid(days=4)
        page = self.open("ask", same=old.key)
        self.assertEqual((page.context["v"]["start"], page.context["v"]["days"], page.context["start_step"]), (str(self.today + ONE), 4, "when"))
        self.sign_in("meena")
        self.open("ask", status=404, same=old.key)

    def test_an_open_advance_is_warned_about(self):
        old = self.paid()
        self.assertContains(self.open("ask"), "Your advance for {}".format(old.number))
        Setup.objects.create(second_advance=False)
        page = self.client.post(self.at("ask"), self.form())
        self.assertContains(page, "Settle your old advance first.", status_code=409)

    def test_changing_the_request(self):
        trip = self.request(start=self.today + ONE * 3, others=("rohit",))
        trips.ask_change(self.as_("deepak"), trip, trip.version, "too_high")
        page = self.open("trip_edit", trip.key)
        self.assertEqual((page.context["v"]["amount"], page.context["v"]["reason"]), ("16000", "more_travel"))
        self.assertContains(page, "Rohit Example")
        trip = self.fresh(trip)
        answer = self.client.post(self.at("trip_edit", trip.key), self.form(version=trip.version, people=[], days="2", amount="5000"))
        self.assertRedirects(answer, self.at("trip", trip.key))
        trip = self.fresh(trip)
        self.assertEqual((trip.state, trip.asked, trip.days, trip.travellers.count()), (c.ASKED, 5000, 2, 1))
        page = self.client.post(self.at("trip_edit", trip.key), self.form(version=trip.version - 1))
        self.assertContains(page, "Somebody changed this", status_code=409)

    def test_only_whoever_asked_changes_the_request(self):
        trip = self.request()
        self.sign_in("rohit")
        answer = self.client.post(self.at("trip_edit", trip.key), self.form(version=trip.version, amount="1"))
        self.assertIn("cannot do this", self.said(answer))
        self.assertEqual(self.fresh(trip).asked, 16000)

    def test_taking_a_request_back(self):
        trip = self.request()
        self.assertRedirects(self.press(trip, "withdraw"), self.at("trip", trip.key))
        self.assertEqual(self.fresh(trip).state, c.WITHDRAWN)
        self.assertIn("again=" + trip.key, self.press(trip, "again")["Location"])

    def test_a_request_that_closed_by_itself_is_sent_again_with_one_tap(self):
        trip = self.request(start=self.today + ONE * 6)
        Trip.objects.filter(pk=trip.pk).update(asked_at=trip.asked_at - ONE * 6)
        trips.lapse(trip)
        self.assertContains(self.open("trip", trip.key), "Ask again")
        for _ in range(2):
            answer = self.press(trip, "again")
        new = Trip.objects.exclude(pk=trip.pk).get()
        self.assertRedirects(answer, self.at("trip", new.key))
        self.assertEqual((new.state, new.asked, new.start, new.reason), (c.ASKED, 16000, trip.start, "more_travel"))


class OnTheTrip(Pages):
    def test_more_days_wait_for_the_manager_and_can_be_taken_back(self):
        trip = self.paid()
        answer = self.client.post(self.at("days", trip.key), {"act": "dates", "version": trip.version, "start": trip.start, "end": trip.end + ONE,
                                                              "reason": "no_ticket"})
        self.assertIn("Sent to the manager", self.said(answer))
        self.assertContains(self.open("trip", trip.key), "You asked for the days")
        self.press(trip, "drop_days")
        self.assertEqual(trip.extras.get().state, c.DROPPED)

    def test_more_days_need_a_reason_and_fewer_do_not(self):
        trip = self.paid()
        answer = self.client.post(self.at("days", trip.key), {"act": "dates", "version": trip.version, "start": trip.start, "end": trip.end + ONE})
        self.assertRedirects(answer, self.at("days", trip.key), fetch_redirect_response=False)
        self.assertIn("Pick a reason", self.said(answer))
        self.client.post(self.at("days", trip.key), {"act": "dates", "version": trip.version, "start": trip.start, "end": trip.end - ONE})
        self.assertEqual(self.fresh(trip).days, 3)

    def test_days_of_da_are_taken_out_and_put_back(self):
        trip = self.paid()
        mine = ["{}|{}".format(self.people["rohit"].pk, trip.start + ONE * n) for n in range(4)]
        self.sign_in("rohit")
        page = self.open("days", trip.key)
        self.assertEqual([row["person"].name for row in page.context["people"]], ["Rohit Example"])
        self.assertFalse(page.context["holder"])
        self.client.post(self.at("days", trip.key), {"act": "da", "shown": mine, "day": mine[:3]})
        self.assertEqual(totals(trip).da, 4 * 550 + 3 * 500)
        self.client.post(self.at("days", trip.key), {"act": "da", "shown": mine, "day": mine})
        self.assertEqual(totals(trip).da, 4 * 550 + 4 * 500)
        others = [one.replace(str(self.people["rohit"].pk) + "|", str(self.people["kavya"].pk) + "|") for one in mine]
        self.assertIn("cannot do this", self.said(self.client.post(self.at("days", trip.key), {"act": "da", "shown": others})))
        self.assertEqual(totals(trip).da, 4 * 550 + 4 * 500)
        answer = self.client.post(self.at("days", trip.key), {"act": "dates", "version": self.fresh(trip).version, "start": trip.start,
                                                              "end": trip.start})
        self.assertIn("cannot do this", self.said(answer))

    def test_a_day_moves_here_from_another_open_trip(self):
        first = self.paid(others=(), start=self.today - ONE * 4, days=2)
        trip = self.paid(others=(), start=self.today - ONE * 3, days=3)
        row = self.open("days", trip.key).context["people"][0]
        self.assertEqual([(one["on"], one["other"], one["fixed"]) for one in row["days"]],
                         [(False, first, False), (True, None, False), (True, None, False)])
        days = ["{}|{}".format(self.people["kavya"].pk, trip.start + ONE * n) for n in range(3)]
        self.client.post(self.at("days", trip.key), {"act": "da", "shown": days, "day": days})
        self.assertEqual((totals(first).da, totals(trip).da), (550, 3 * 550))

    def test_one_more_person_and_one_who_did_not_come(self):
        trip = self.paid()
        self.client.post(self.at("people", trip.key), {"act": "add", "version": trip.version, "person": self.people["meena"].pk})
        self.assertEqual(trip.travellers.get(person=self.people["meena"]).state, c.WAITING)
        self.assertContains(self.open("trip", trip.key), "Meena Example should join")
        self.client.post(self.at("people", trip.key), {"act": "off", "version": self.fresh(trip).version, "person": self.people["rohit"].pk})
        self.assertEqual(trip.travellers.get(person=self.people["rohit"]).state, c.LEFT)
        for bad in ("", "x", "99999"):
            self.assertIn("Look at the people", self.said(self.client.post(self.at("people", trip.key),
                                                                           {"act": "add", "version": self.fresh(trip).version, "person": bad})))

    def test_money_in_the_team(self):
        trip = self.paid()
        self.spend(trip, by="rohit", amount=820)
        page = self.open("team_money", trip.key)
        self.assertEqual([(row["person"].name, row["amount"], row["give"]) for row in page.context["rows"]], [("Rohit Example", "2820", True)])
        self.assertContains(self.open("trip", trip.key), "Rohit Example still gets ₹2,820")
        answer = self.client.post(self.at("team_money", trip.key), {"person": self.people["rohit"].pk, "amount": "२,८२०", "way": "gave"})
        self.assertRedirects(answer, self.at("trip", trip.key))
        row = Handover.objects.get()
        self.assertEqual((row.giver, row.receiver, row.amount, row.state), (self.people["kavya"], self.people["rohit"], 2820, c.WAITING))
        self.assertIn("still waits", self.said(self.client.post(self.at("team_money", trip.key),
                                                                {"person": self.people["rohit"].pk, "amount": "5", "way": "gave"})))
        self.press(trip, "handed", pk=row.pk, answer="no")
        self.assertEqual(Handover.objects.get().state, c.DROPPED)
        self.sign_in("rohit")
        page = self.open("team_money", trip.key)
        self.assertEqual([(row["person"].name, row["amount"], row["give"]) for row in page.context["rows"]], [("Kavya Example", "2820", False)])
        self.client.post(self.at("team_money", trip.key), {"person": self.people["kavya"].pk, "amount": "2820", "way": "got"})
        self.assertEqual(Handover.objects.last().giver, self.people["kavya"])
        for amount in ("", "-5", "abc"):
            self.assertIn("Type the amount", self.said(self.client.post(self.at("team_money", trip.key),
                                                                        {"person": self.people["kavya"].pk, "amount": amount, "way": "got"})))

    def test_checking_and_sending(self):
        trip = self.paid()
        one = self.spend(trip, amount=500, photos=())
        page = self.open("send", trip.key)
        self.assertContains(page, self.at("expense", one.key) + "?step=photos")
        self.assertContains(page, "Rohit Example still gets")
        self.assertNotContains(page, 'value="send"')
        self.assertIn("Photos are missing", self.said(self.press(trip, "send")))
        expenses.save(self.as_("kavya"), trip, expenses.Draft(c.LOCAL, 500, trip.start, [self.people["kavya"]], what="to_work"), [photo()],
                      expense=one)
        self.assertContains(self.open("send", trip.key), 'value="send"')
        self.assertRedirects(self.press(trip, "send"), self.at("trip", trip.key))
        self.assertEqual(self.fresh(trip).state, c.SENT)
        self.assertContains(self.open("trip", trip.key), "Take it back to correct")
        self.press(trip, "pull")
        self.assertEqual(self.fresh(trip).state, c.OPEN)

    def test_sending_before_the_last_day(self):
        trip = self.paid(start=self.today - ONE, days=4)
        self.assertContains(self.open("send", trip.key), "We came back earlier")
        self.assertIn("not over yet", self.said(self.press(trip, "send")))

    def test_only_the_holder_sends(self):
        trip = self.paid()
        self.sign_in("rohit")
        self.open("send", trip.key, status=302)
        self.assertIn("cannot do this", self.said(self.press(trip, "send")))
        self.assertEqual(self.fresh(trip).state, c.OPEN)

    def test_acts_with_an_old_page_or_rubbish_change_nothing(self):
        trip = self.request()
        for version in ("", "x", trip.version + 1):
            self.assertIn("Somebody changed this", self.said(self.client.post(self.at("trip_act", trip.key),
                                                                              {"act": "withdraw", "version": version})))
        for values in ({}, {"act": "nothing"}, {"act": "handed", "pk": "x"}, {"act": "kept", "pk": "-1"}):
            self.assertEqual(self.client.post(self.at("trip_act", trip.key), values).status_code, 302)
        self.assertEqual(self.fresh(trip).version, trip.version)

    def test_what_my_trips_cost(self):
        trip = self.paid()
        self.spend(trip, amount=1000, head=c.HOTEL)
        self.spend(trip, by="rohit", amount=300, head=c.OTHER, people=("rohit",), what="tea")
        trip = self.checked(self.sent(trip))
        page = self.open("mine")
        self.assertEqual((page.context["whole"], dict(page.context["by_head"])), (4 * 550 + 500, {c.DA: 2200, c.HOTEL: 500}))
        self.sign_in("rohit")
        self.assertEqual(self.open("mine").context["whole"], 4 * 500 + 500 + 300)
        self.assertEqual(self.open("mine", year="2001").context["whole"], 0)


class Writing(Pages):
    def setUp(self):
        super().setUp()
        self.trip = self.paid()
        self.address = self.at("expense_add", self.trip.key)

    def form(self, **more):
        both = [self.people[key].pk for key in ("kavya", "rohit")]
        return dict({"person": self.people["kavya"].pk, "sent_id": "phone-1", "head": "local", "what": "to_work", "amount": "१८०",
                     "day": str(self.trip.start), "people": both, "pay": "upi",
                     "has_bill": "yes", "given": "now", "original": "no", "photos": [photo()]}, **more)

    def one(self):
        return self.trip.expenses.get(removed_at__isnull=True)

    def test_plain_form(self):
        answer = self.client.post(self.address, self.form())
        self.assertRedirects(answer, self.at("trip", self.trip.key))
        one = self.one()
        self.assertEqual((one.amount, one.label, one.payer, one.files.count(), one.for_rows.count(), one.sent_id),
                         (180, "B1", self.people["kavya"], 1, 2, "phone-1"))

    def test_by_script_and_twice(self):
        first = self.client.post(self.address, self.form(), **XHR)
        second = self.client.post(self.address, self.form(), **XHR)
        self.assertEqual(first.json(), {"ok": True, "key": self.one().key, "next": self.at("trip", self.trip.key)})
        self.assertEqual(second.json(), first.json())
        self.assertEqual(self.one().files.count(), 1)

    def test_a_paper_gets_its_number_to_write_on(self):
        answer = self.client.post(self.address, self.form(given="paper", paper="full"))
        self.assertIn("Write B1 on the paper", self.said(answer))
        one = self.one()
        self.assertEqual((one.paper, one.files.count()), (c.FULL, 0))

    def test_the_size_of_the_paper_is_guessed_where_nobody_picked_one(self):
        self.client.post(self.address, self.form(given="paper"))
        self.assertEqual(self.one().paper, c.PAPER_GUESS[c.LOCAL])

    def test_the_original_after_printing_comes_on_top_of_the_photo(self):
        answer = self.client.post(self.address, self.form(original="yes", paper="half"))
        self.assertIn("Write B1 on the paper", self.said(answer))
        one = self.one()
        self.assertEqual((one.give, one.paper, one.files.count()), (c.BOTH, c.HALF, 1))
        page = self.read(self.open("trip", self.trip.key))
        self.assertIn("Attach the original after printing", page)
        self.assertIn("Sign it and attach the original papers behind it", page)
        self.sent(self.trip)
        settling.paper_came(self.as_("gauri"), one, self.today)
        self.assertNotIn("Attach the original after printing", self.read(self.open("trip", self.trip.key)))

    def test_the_photo_may_come_later_and_sending_the_trip_asks_for_it(self):
        answer = self.client.post(self.address, self.form(given="later", photos=[]))
        self.assertIn("Saved as B1. The photo is missing.", self.said(answer))
        one = self.one()
        self.assertEqual((one.give, one.paper, [row.label for row in expenses.missing(self.trip)]), (c.PHOTO, "", ["B1"]))
        self.assertContains(self.open("trip", self.trip.key), "Photo is missing")
        self.assertContains(self.open("send", self.trip.key), "I will only give the original paper")
        page = self.open("expense", one.key, step="photos").content.decode()
        self.assertRegex(page, r'name="given" value="later" checked')
        self.assertRegex(page, r'id="tm-way-out" open')
        self.client.post(self.at("expense", one.key), self.form(version=one.version, sent_id=one.sent_id))
        self.assertEqual(expenses.missing(self.trip), [])

    def test_the_plain_form_has_all_fields_below_each_other(self):
        page = self.open("expense_add", self.trip.key).content.decode()
        places = [page.index(text) for text in ('name="has_bill"', 'name="proof"', 'name="photos"', 'name="given" value="now" checked',
                                                'name="given" value="later"', 'name="given" value="paper"',
                                                'name="original" value="no" checked', 'name="paper"')]
        self.assertEqual(places, sorted(places))
        self.assertNotIn('name="give"', page)

    def test_the_same_one_twice_is_asked_about(self):
        self.spend(self.trip, by="rohit", amount=180, what="to_work")
        answer = self.client.post(self.address, self.form(), **XHR)
        self.assertEqual((answer.status_code, answer.json()["error"]), (409, "twin"))
        self.assertIn("B1, added by Rohit Example", answer.json()["text"])
        self.assertIn("Hotel to work place", answer.json()["other"])
        page = self.client.post(self.address, self.form())
        self.assertContains(page, "No, add this too", status_code=409)
        self.assertEqual(self.trip.expenses.count(), 1)
        self.assertEqual(self.client.post(self.address, self.form(sure="1"), **XHR).status_code, 200)
        self.assertEqual(self.trip.expenses.count(), 2)

    def test_wrong_answers_open_the_question_that_has_the_problem(self):
        for more, step in (({"amount": "-180"}, "amount"), ({"amount": ""}, "amount"), ({"day": str(self.trip.end + ONE * 5)}, "day"),
                           ({"day": "x"}, "day"), ({"head": ""}, "head"),
                           ({"day": "before", "day_before": str(self.trip.start - ONE * 61)},
                            "day"), ({"what": "room"}, "what"), ({"people": []}, "people"),
                           ({"people": [self.people["meena"].pk]}, "people"), ({"photos": [photo(name="x.jpg"), self.rubbish()]}, "photos")):
            answer = self.client.post(self.address, self.form(**more), **XHR)
            self.assertEqual((answer.status_code, answer.json().get("step")), (409, step), more)
            page = self.client.post(self.address, self.form(**dict({"photos": []}, **more)))
            if step != "photos":
                self.assertEqual((page.status_code, page.context["open_step"]), (409, step), more)
        self.client.post(self.address, self.form(sent_id="other"))
        self.assertEqual([one.sent_id for one in self.trip.expenses.all()], ["other"])

    def rubbish(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleUploadedFile("bill.jpg", b"<html>no photo</html>", content_type="image/jpeg")

    def test_what_was_typed_stays_in_the_form(self):
        page = self.client.post(self.address, self.form(amount="12x", head="other", what="own", what_text="Snacks", pay="cash"))
        self.assertContains(page, 'value="12x"', status_code=409)
        self.assertContains(page, 'value="Snacks"', status_code=409)
        self.assertRegex(page.content.decode(), r'name="pay" value="cash" required checked')

    def test_nothing_is_saved_for_another_person_who_signed_in_on_the_phone(self):
        self.sign_in("rohit")
        answer = self.client.post(self.address, self.form(), **XHR)
        self.assertEqual((answer.status_code, answer.json()["error"]), (409, "tm_person"))
        self.assertFalse(self.trip.expenses.exists())

    def test_changing_an_expense_keeps_its_photos(self):
        self.client.post(self.address, self.form())
        one = self.one()
        photos = list(one.files.values_list("key", flat=True))
        page = self.open("expense", one.key)
        self.assertEqual(page.context["v"]["keep"], photos)
        address, more = self.at("expense", one.key), dict(version=one.version, photos=[], keep=photos, sent_id=one.sent_id)
        self.assertEqual(self.client.post(address, self.form(amount="200", **more), **XHR).status_code, 200)
        one.refresh_from_db()
        self.assertEqual((one.amount, one.version, one.files.filter(removed_at__isnull=True).count()), (200, 2, 1))
        again = self.client.post(address, self.form(amount="200", **more), **XHR)
        self.assertEqual(again.status_code, 200, "the answer got lost, and the phone sends it once more")
        other = self.client.post(address, self.form(amount="300", **more), **XHR)
        self.assertEqual((other.status_code, other.json()["error"]), (409, "changed"))
        self.client.post(address, self.form(amount="200", version=2, photos=[], sent_id=one.sent_id))
        self.assertEqual(one.files.filter(removed_at__isnull=True).count(), 0)

    def test_nobody_changes_or_removes_what_somebody_else_paid(self):
        one = self.spend(self.trip, by="rohit", amount=90)
        answer = self.client.post(self.at("expense", one.key), self.form(version=one.version, amount="1"), **XHR)
        self.assertEqual((answer.status_code, answer.json()["error"]), (409, "not_yours"))
        self.open("expense", one.key, status=302)
        answer = self.client.post(self.at("expense_act", one.key), {"act": "remove", "version": one.version})
        self.assertIn("cannot do this", self.said(answer))
        self.assertEqual(self.one().amount, 90)

    def test_removing_an_expense(self):
        one = self.spend(self.trip, amount=90)
        self.client.post(self.at("expense_act", one.key), {"act": "remove", "version": ""})
        self.assertTrue(self.one())
        self.client.post(self.at("expense_act", one.key), {"act": "remove", "version": one.version})
        self.assertFalse(self.trip.expenses.filter(removed_at__isnull=True).exists())
        answer = self.client.post(self.at("expense", one.key), self.form(version=1), **XHR)
        self.assertEqual((answer.status_code, answer.json()["error"]), (404, "not_yours"))

    def test_after_sending_nothing_is_added_and_what_waited_on_the_phone_says_why(self):
        self.sent(self.trip)
        self.open("expense_add", self.trip.key, status=302)
        answer = self.client.post(self.address, self.form(), **XHR)
        self.assertEqual((answer.status_code, answer.json()["error"]), (409, "state"))

    def test_without_rates_the_amount_is_typed(self):
        Rate.objects.all().delete()
        self.assertNotContains(self.open("expense_add", self.trip.key), 'name="fixed"')
        self.assertEqual(self.client.post(self.address, self.form(), **XHR).status_code, 200)

    def test_paid_before_fills_the_form(self):
        self.spend(self.trip, amount=75, head=c.OTHER, what="tea", pay=c.CASH)
        self.checked(self.sent(self.trip))
        trip = self.paid(others=(), start=self.today, days=1)
        page = self.open("expense_add", trip.key)
        self.assertEqual([(one["name"], one["amount_plain"]) for one in page.context["before"]], [("Tea for meeting", "75")])
        page = self.open("expense_add", trip.key, head="other", what="tea", amount="75", pay="cash")
        self.assertEqual((page.context["v"]["head"], page.context["v"]["amount"], page.context["v"]["day"], page.context["start_step"]),
                         ("other", "75", str(self.today), "day"))

    def test_expenses_before_the_trip_started(self):
        trip = self.paid(others=(), start=self.today + ONE * 5, days=2)
        self.assertEqual(self.open("expense_add", trip.key).context["days"], [])
        self.client.post(self.at("expense_add", trip.key), self.form(people=[], day="before", day_before=str(self.today - ONE)))
        self.assertEqual(trip.expenses.get().day, self.today - ONE)

    def test_every_act_of_the_team_is_in_the_history(self):
        self.client.post(self.address, self.form())
        self.assertEqual(Event.objects.filter(trip=self.trip, what="expense_added", login="kavya").count(), 1)
