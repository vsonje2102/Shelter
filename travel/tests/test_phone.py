"""What a phone needs of the pages: no table that has to be pushed sideways, and answers that are still there after signing in again."""

import re
from html.parser import HTMLParser

from django.urls import reverse

from travel import constants as c
from travel.models import Away, Rate, Setup
from travel.services import expenses
from travel.services.money import totals
from travel.tests.support import ONE, Case

XHR = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class Tables(HTMLParser):
    """Every table of a page: (is in .rows, [words of the head], [[(attributes, text) of each cell] of each row])."""

    def __init__(self, page):
        super().__init__()
        self.tables, self.rows, self.cell = [], False, None
        self.feed(page)

    def handle_starttag(self, tag, given):
        given = dict(given)
        if tag == "div" and "wide-table" in given.get("class", ""):
            self.rows = "rows" in given["class"].split()
        elif tag == "table":
            self.tables.append((self.rows, [], []))
        elif tag == "tr":
            self.tables[-1][2].append([])
        elif tag in ("td", "th"):
            self.cell = [given, ""]
            (self.tables[-1][1] if tag == "th" else self.tables[-1][2][-1]).append(self.cell)

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.cell = None

    def handle_data(self, text):
        if self.cell:
            self.cell[1] += text


class EveryTable(Case):
    def page(self, name, *args, query=""):
        answer = self.client.get(reverse("travel:" + name, args=args) + query)
        self.assertEqual(answer.status_code, 200, name)
        return answer.content.decode()

    def check(self, page, name):
        """Each cell says the name of its column, apart from the first one, a cell with buttons and the word for a sum."""
        found = Tables(page).tables
        for rows, heads, lines in found:
            self.assertTrue(rows or len(heads) <= 2, name)
            for line in filter(None, lines) if rows else ():
                if any("colspan" in given for given, _ in line):
                    continue
                self.assertEqual(len(line), len(heads), name)
                for place, ((given, _), (_, head)) in enumerate(zip(line, heads)):
                    self.assertEqual(given.get("data-name", head if place == 0 or not head else None), head, (name, head))
        return len(found)

    def test_every_table_becomes_cards_on_a_phone(self):
        self.request(start=self.today + ONE * 20)
        self.approved(start=self.today + ONE * 10)
        self.paid(start=self.today + ONE * 30)
        sent = self.sent(amount=900)
        self.checked(start=self.today - ONE * 20, days=2)
        fixed = self.sent(start=self.today - ONE * 30, days=2)
        expenses.ask_fix(self.as_("gauri"), fixed, fixed.version, "not_clear", "", ())
        Rate.objects.create(kind=c.DA, amount=450, starts=self.today + ONE * 9)
        Away.objects.create(person=self.people["bharat"], first=self.today, last=self.today + ONE)
        self.sign_in("gauri")
        self.assertGreaterEqual(self.check(self.page("accounts"), "accounts"), 6)
        self.assertEqual(self.check(self.page("accounts", query="?q=" + sent.number), "search"), 1)
        for name in ("rates", "places", "works"):
            self.assertGreaterEqual(self.check(self.page(name), name), 1)
        for query in ("", "?place={}".format(self.nagpur.pk)):
            self.assertEqual(self.check(self.page("office_people", query=query), "people"), 1)
        added = {"act": "add", "kind": c.LOCAL, "place": self.thane.pk, "amount": "200", "starts": str(self.today)}
        self.client.post(reverse("travel:rates"), added)
        self.assertEqual(self.check(self.page("settings"), "settings"), 1)
        for kind in ("people", "trips", "expenses", "advances"):
            self.assertGreaterEqual(self.check(self.page("report_page", kind), kind), 1)


class SignedOut(Case):
    """The sign-in ended while somebody was typing. The script keeps what was typed (steps.js); here is where they come back to."""

    def leads_to(self, address):
        self.client.logout()
        answer = self.client.post(address, {"x": "1"})
        return answer["Location"]

    def test_signing_in_again_leads_back_to_the_form(self):
        trip = self.request(start=self.today + ONE * 5)
        for name, args in (("ask", ()), ("trip_edit", (trip.key,)), ("days", (trip.key,)), ("people", (trip.key,)), ("team_money", (trip.key,))):
            address = reverse("travel:" + name, args=args)
            self.assertEqual(self.leads_to(address), "/accounts/login/?next=" + address)
        self.assertEqual(self.leads_to(reverse("travel:ask") + "?same=" + trip.key), "/accounts/login/?next=/travel/ask/%3Fsame%3D" + trip.key)

    def test_an_act_leads_to_the_first_page(self):
        trip = self.request(start=self.today + ONE * 5)
        self.assertEqual(self.leads_to(reverse("travel:trip_act", args=[trip.key])), "/accounts/login/?next=/travel/")

    def test_the_form_has_the_words_for_it(self):
        self.sign_in("kavya")
        self.assertRegex(self.client.get(reverse("travel:ask")).content.decode(), r'id="tm-still" role="status" hidden>Your answers are still here')


class Originals(Case):
    def page(self, trip):
        self.sign_in("kavya")
        return self.client.get(reverse("travel:expense_add", args=[trip.key])).content.decode()

    def test_yes_is_picked_where_accounts_needs_every_original(self):
        trip, note = self.paid(), "Accounts needs every original."
        page = self.page(trip)
        self.assertRegex(page, r'name="original" value="no" checked')
        self.assertNotIn(note, page)
        Setup.objects.create(paper_always=True)
        page = self.page(trip)
        self.assertRegex(page, r'name="original" value="yes" checked')
        self.assertNotRegex(page, r'name="original" value="no" checked')
        self.assertIn(note, page)

    def test_an_expense_that_said_no_stays_so(self):
        one = self.spend(self.paid())
        Setup.objects.create(paper_always=True)
        self.sign_in("kavya")
        page = self.client.get(reverse("travel:expense", args=[one.key])).content.decode()
        self.assertRegex(page, r'name="original" value="no" checked')


class ToThePerson(Case):
    """Pages that speak about the person who reads them say "you"."""

    def test_their_own_earlier_expense(self):
        trip = self.paid()
        self.spend(trip, amount=180, what="to_work")
        form = {"sent_id": "one", "head": c.LOCAL, "what": "to_work", "amount": "180", "day": str(trip.start), "pay": c.CASH, "has_bill": "no", "proof": "none",
                "people": [self.people["kavya"].pk, self.people["rohit"].pk]}
        for key, text in (("kavya", "B1, which you added, is"), ("rohit", "B1, added by Kavya Example, is")):
            self.sign_in(key)
            for more in (XHR, {}):
                answer = self.client.post(reverse("travel:expense_add", args=[trip.key]), dict(form, person=self.people[key].pk), **more)
                self.assertEqual(answer.status_code, 409)
                self.assertIn(text, answer.content.decode())

    def test_money_in_the_team(self):
        trip = self.paid()
        self.sign_in("rohit")
        page = self.client.get(reverse("travel:trip", args=[trip.key])).content.decode()
        self.assertRegex(page, r"You still get ₹\d")
        self.assertIn("Kavya Example has the advance and settles with accounts.", page)
        self.sign_in("kavya")
        page = self.client.get(reverse("travel:trip", args=[trip.key])).content.decode()
        self.assertIn("You have the advance and settle with accounts.", page)
        self.assertRegex(page, r"Rohit Example still gets ₹\d")


class WhatIsLeft(Case):
    def says(self, trip):
        self.sign_in("kavya")
        page = self.client.get(reverse("travel:trip", args=[trip.key])).content.decode()
        return [text for text in ("Left from the advance", "To give back", "Shelter still pays", "Nothing to give or take") if re.search(r'say[^>]*>' + text, page)]

    def test_nothing_is_called_a_debt_before_it_is_one(self):
        self.assertEqual(self.says(self.approved()), [])                                          # the advance has not come yet
        self.assertEqual(self.says(self.paid(start=self.today - ONE, days=3, others=())), ["Left from the advance"])
        over = self.paid(start=self.today - ONE * 12, days=4)
        self.assertGreater(totals(over).open, 0)
        self.assertEqual(self.says(over), ["To give back"])

    def test_after_a_change_was_asked_for_the_first_page_opens_the_trip(self):
        trip = self.sent()
        expenses.ask_fix(self.as_("gauri"), trip, trip.version, "not_clear", "", ())
        self.sign_in("kavya")
        page = self.client.get(reverse("travel:home")).content.decode()
        self.assertNotIn("Add expense", page)
        self.assertRegex(page, r'class="btn" href="/travel/trip/{}/">Open'.format(trip.key))
