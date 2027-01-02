"""Who sees which trip, who may answer, pay and check, and that no address gives anything to somebody it is not meant for."""

import datetime
import json
import re
from itertools import product

from django.contrib.auth.models import User
from django.db import connection, transaction
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from django.urls import URLPattern, get_resolver, reverse
from django.utils import timezone

from appraisal.models import Person
from travel import access, office_parts, office_views, words_events
from travel import constants as c
from travel.models import Access, Away, Event, Expense, Money, Trip
from travel.services import expenses, reports, settling, trips
from travel.services.money import totals
from travel.services.refused import Refused
from travel.tests.support import ONE, Case

HOUR = datetime.timedelta(hours=1)


class Rights(Case):
    def person(self, key, boss=None, login=True, level=None):
        """Somebody more for one test."""
        user = User.objects.create_user(key, password="pw-of-the-site") if login else None
        self.people[key] = Person.objects.create(name=key.title() + " Example", boss=self.people.get(boss), user=user,
                                                 personal_email=key + "@example.org")
        if level:
            Access.objects.create(user=user, level=level, given_by="test")
        return self.people[key]

    def may(self, work, *args, **more):
        """True when the act is done, False when this person may not do it. Nothing of it stays."""
        try:
            with transaction.atomic():
                work(*args, **more)
                transaction.set_rollback(True)
        except Refused as refused:
            self.assertEqual(refused.code, "not_yours")
            return False
        return True

    def answerers(self, trip, **more):
        return {key for key in self.people if self.people[key].user_id and self.may(trips.approve, self.as_(key), trip, trip.version, **more)}

    def sees(self, key, trip):
        return access.trips(self.as_(key)).filter(pk=trip.pk).exists()


class WhoSees(Rights):
    def test_the_team_their_seniors_accounts_and_management_see_a_trip_and_nobody_else(self):
        trip = self.request()
        self.assertEqual({key for key in self.people if self.sees(key, trip)}, {"kavya", "rohit", "deepak", "bharat", "asha", "chitra", "gauri"})

    def test_the_manager_of_somebody_else_on_the_trip_sees_it(self):
        self.person("farid", boss="asha")
        self.person("leela", boss="farid")
        trip = self.request(others=("leela",))
        self.assertTrue(self.sees("farid", trip))
        self.assertFalse(self.sees("farid", self.request(others=(), start=self.today - ONE * 30)))

    def test_somebody_who_was_not_approved_or_taken_off_does_not_see_the_trip(self):
        trip = self.paid(others=("rohit",))
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["meena"])
        self.assertTrue(self.sees("meena", trip))
        trip = trips.answer_extra(self.as_("deepak"), trip, trip.version, trip.extras.get().pk, False, "dates")
        self.assertFalse(self.sees("meena", trip))
        trips.take_off(self.as_("kavya"), trip, trip.version, self.people["rohit"])
        self.assertFalse(self.sees("rohit", trip))

    def test_being_a_super_user_gives_nothing(self):
        trip = self.request()
        User.objects.filter(username="meena").update(is_superuser=True, is_staff=True)
        self.assertFalse(self.sees("meena", trip))
        self.assertFalse(self.as_("meena").reads_all)

    def test_a_login_without_a_person_sees_nothing_and_with_access_only_reads(self):
        trip = self.request()
        nobody = access.Viewer(None, User.objects.create_user("nobody"))
        self.assertFalse(access.trips(nobody).exists())
        Access.objects.create(user=nobody.user, level=c.ACCOUNTS, given_by="test")
        reader = access.Viewer(None, nobody.user)
        self.assertTrue(access.trips(reader).filter(pk=trip.pk).exists())
        trip = trips.approve(self.as_("deepak"), trip, trip.version)
        self.refused("not_yours", trips.pay, reader, trip, trip.version, 100, self.today, c.BANK, reason="part_now")
        self.refused("not_yours", trips.ask, reader, trips.Ask(self.nagpur, self.today, self.today, [], 0, work=self.work))

    def test_somebody_who_has_left_sees_nothing_also_with_access(self):
        trip = self.request()
        Person.objects.filter(pk=self.people["gauri"].pk).update(is_active=False)
        Person.objects.filter(pk=self.people["asha"].pk).update(is_active=False)
        for key in ("gauri", "asha"):
            self.assertFalse(self.sees(key, trip), key)
            self.assertFalse(access.uses_travel(self.people[key].user), key)
        self.assertEqual([one.username for one in access.accounts_people()], ["chitra"])
        self.assertFalse(access.management_people().exists())

    def test_expenses_and_bills_open_only_with_their_trip(self):
        trip = self.paid(others=())
        one = self.spend(trip)
        row = one.files.get()
        self.assertEqual(access.expense_for(self.as_("deepak"), one.key).pk, one.pk)
        self.assertEqual(access.file_for(self.as_("gauri"), row.key).pk, row.pk)
        for work, key in ((access.expense_for, one.key), (access.file_for, row.key), (access.trip_for, trip.key)):
            with self.assertRaises(Http404):
                work(self.as_("meena"), key)
        expenses.remove(self.as_("kavya"), one, one.version)
        for work, key in ((access.expense_for, one.key), (access.file_for, row.key)):
            with self.assertRaises(Http404):
                work(self.as_("kavya"), key)


class WhoAnswers(Rights):
    def late(self, trip, hours=25):
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - HOUR * hours)
        return self.fresh(trip)

    def test_only_the_manager_answers_and_after_the_reminder_the_next_level_too(self):
        trip = self.request()
        self.assertEqual(self.answerers(trip), {"deepak"})
        self.assertEqual(self.answerers(self.late(trip, 23)), {"deepak"})
        self.assertEqual(self.answerers(self.late(trip)), {"deepak", "bharat"})

    def test_a_manager_marked_away_is_passed_over_at_once(self):
        trip = self.request()
        Away.objects.create(person=self.people["deepak"], first=self.today, last=self.today, set_by="test")
        self.assertEqual(self.answerers(trip), {"deepak", "bharat"})
        self.assertEqual(self.answerers(self.late(trip)), {"deepak", "bharat", "asha"})

    def test_two_levels_away_go_to_the_third(self):
        trip = self.request()
        for key in ("deepak", "bharat"):
            Away.objects.create(person=self.people[key], first=self.today - ONE, last=self.today + ONE, set_by="test")
        self.assertEqual(self.answerers(trip), {"deepak", "bharat", "asha"})

    def test_an_absence_of_yesterday_or_tomorrow_counts_for_nothing(self):
        trip = self.request()
        for day in (self.today - ONE, self.today + ONE):
            Away.objects.create(person=self.people["deepak"], first=day, last=day, set_by="test")
        self.assertEqual(self.answerers(trip), {"deepak"})

    def test_a_manager_without_a_login_or_with_a_closed_one_is_passed_over(self):
        trip = self.request()
        User.objects.filter(username="deepak").update(is_active=False)
        self.assertEqual(self.answerers(trip) - {"deepak"}, {"bharat"})
        Person.objects.filter(pk=self.people["deepak"].pk).update(user=None)
        self.people.pop("deepak")
        self.assertEqual(self.answerers(trip), {"bharat"})

    def test_a_manager_who_has_left_is_passed_over_and_cannot_answer(self):
        trip = self.request()
        Person.objects.filter(pk=self.people["deepak"].pk).update(is_active=False)
        self.assertEqual(self.answerers(trip), {"bharat"})

    def test_a_manager_who_travels_along_does_not_answer(self):
        self.assertEqual(self.answerers(self.request(others=("rohit", "deepak"))), {"bharat"})
        self.assertEqual(self.answerers(self.request(by="deepak", others=("kavya",), start=self.today - ONE * 20)), {"bharat"})

    def test_a_manager_who_waits_to_join_or_was_taken_off_does_not_answer(self):
        trip = self.paid(others=())
        trip = trips.add_person(self.as_("kavya"), trip, trip.version, self.people["deepak"])
        extra = trip.extras.get()
        self.assertFalse(self.may(trips.answer_extra, self.as_("deepak"), trip, trip.version, extra.pk, True))
        trip = trips.answer_extra(self.as_("bharat"), trip, trip.version, extra.pk, True)
        trip = trips.take_off(self.as_("kavya"), trip, trip.version, self.people["deepak"])
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, trip.end + ONE, "no_ticket")
        self.assertFalse(self.may(trips.answer_extra, self.as_("deepak"), trip, trip.version, extra.pk, True))

    def test_where_nobody_is_above_management_answers_but_never_their_own(self):
        self.person("omkar")
        self.assertEqual(self.answerers(self.request(by="omkar", others=())), {"asha"})
        own = self.request(by="asha", others=(), start=self.today - ONE * 20)
        self.assertEqual(self.answerers(own), set())
        self.person("nisha", level=c.MANAGEMENT)
        self.assertEqual(self.answerers(own), {"nisha"})

    def test_management_answers_when_the_only_senior_is_away(self):
        self.person("nisha", level=c.MANAGEMENT)
        trip = self.request(by="bharat", others=())
        self.assertEqual(self.answerers(trip), {"asha"})
        self.assertEqual(self.answerers(self.late(trip)), {"asha", "nisha"})
        Away.objects.create(person=self.people["asha"], first=self.today, last=self.today, set_by="test")
        self.assertEqual(self.answerers(self.request(by="bharat", others=(), start=self.today - ONE * 20)), {"asha", "nisha"})

    def test_accounts_never_approve_as_accounts(self):
        """Gauri reports to Chitra: Chitra answers as the manager, and nobody else of accounts does."""
        trip = self.request(by="gauri", others=())
        self.assertEqual(self.answerers(trip), {"chitra"})
        self.assertEqual(access.may_answer(self.as_("chitra"), trip), c.MANAGER)

    def test_more_days_have_a_clock_of_their_own(self):
        trip = self.late(self.paid(others=()), 90)
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, trip.end + ONE, "no_ticket")
        say_yes = lambda key: self.may(trips.answer_extra, self.as_(key), trip, trip.version, extra.pk, True)  # noqa: E731
        self.assertEqual({key for key in self.people if say_yes(key)}, {"deepak"})
        trip.extras.update(asked_at=timezone.now() - HOUR * 25)
        self.assertEqual({key for key in self.people if say_yes(key)}, {"deepak", "bharat"})

    def test_the_other_manager_may_ask_for_a_change_and_not_approve(self):
        self.person("farid", boss="asha")
        self.person("leela", boss="farid")
        trip = self.request(others=("leela",))
        self.assertEqual(self.answerers(trip), {"deepak"})
        self.assertFalse(self.may(trips.reject, self.as_("farid"), trip, trip.version, "dates"))
        self.assertTrue(self.may(trips.ask_change, self.as_("farid"), trip, trip.version, "dates"))

    def test_accounts_cannot_ask_for_a_change_before_the_manager_answered(self):
        trip = self.request()
        self.assertFalse(self.may(trips.ask_change, self.as_("gauri"), trip, trip.version, "dates"))
        self.assertFalse(self.may(trips.reject, self.as_("gauri"), trip, trip.version, "dates"))

    def test_who_may_take_an_approval_back(self):
        trip = self.late(self.request())
        trip = trips.approve(self.as_("bharat"), trip, trip.version)
        may = {key for key in self.people if self.may(trips.take_back, self.as_(key), trip, trip.version, "cancelled")}
        self.assertEqual(may, {"deepak", "bharat", "chitra", "gauri"})

    def test_the_history_says_in_which_role_somebody_answered(self):
        self.person("omkar")
        trip = self.request(by="omkar", others=())
        trip = trips.approve(self.as_("asha"), trip, trip.version)
        self.assertEqual([(one.role, one.what) for one in trip.events.all()], [(c.TEAM, "asked"), (c.MANAGEMENT, "approved")])


class Approver(Rights):
    """Chitra is the manager of Gauri and works for accounts herself."""

    def setUp(self):
        super().setUp()
        self.person("nisha", boss="asha", level=c.ACCOUNTS)
        trip = self.request(by="gauri", others=())
        self.trip = trips.approve(self.as_("chitra"), trip, trip.version)

    def test_who_approved_does_not_pay_check_or_settle(self):
        chitra, trip = self.as_("chitra"), self.trip
        self.refused("not_yours", trips.pay, chitra, trip, trip.version, trip.approved, self.today, c.BANK)
        self.assertEqual(office_parts.context(chitra, trip, totals(trip))["office"]["note"], "approved")
        trip = trips.pay(self.as_("nisha"), trip, trip.version, trip.approved, self.today, c.BANK)
        self.assertNotIn("alone", trip.events.last().data)
        self.spend(trip, by="gauri")
        trip = self.sent(trip)
        self.refused("not_yours", expenses.judge, chitra, trip.expenses.get(), 1, True)
        self.assertEqual(access.may_take_back(chitra, trip), c.MANAGER)
        Person.objects.filter(pk=self.people["nisha"].pk).update(is_active=False)
        self.assertTrue(access.acts_for_accounts(chitra, trip), "nobody else of accounts is left")

    def test_where_nobody_else_can_it_is_allowed_and_the_history_says_so(self):
        for more in (dict(is_active=False), dict(user=None)):
            with transaction.atomic():
                Person.objects.filter(pk=self.people["nisha"].pk).update(**more)
                trip = trips.pay(self.as_("chitra"), self.trip, self.trip.version, self.trip.approved, self.today, c.BANK)
                event = trip.events.last()
                self.assertIn("The same person had approved this trip", words_events.line(event, "en"))
                self.assertIn("याच व्यक्तीने", words_events.line(event, "mr"))
                self.assertEqual(office_parts.context(self.as_("chitra"), trip, totals(trip))["office"]["note"], "")
                transaction.set_rollback(True)

    def test_only_the_approval_that_stands_counts(self):
        chitra, trip = self.as_("chitra"), self.trip
        trip = trips.ask_change(self.as_("nisha"), trip, trip.version, "dates")
        data = trips.Ask(trip.place, trip.start, trip.end, [], 9000, origin=self.pune, work=self.work, reason="more_travel")
        trip = trips.ask_again(self.as_("gauri"), trip, trip.version, data)
        self.assertFalse(access.gave_approval(chitra, trip))
        Trip.objects.filter(pk=trip.pk).update(asked_at=timezone.now() - HOUR * 25)
        trip = trips.approve(self.as_("asha"), self.fresh(trip), trip.version)
        self.assertTrue(access.acts_for_accounts(chitra, trip))

    def test_it_costs_one_question_for_everybody_else(self):
        nisha, trip = self.as_("nisha"), self.fresh(self.trip)
        nisha.accounts
        with CaptureQueriesContext(connection) as asked:
            access.is_own(nisha, trip)
        with self.assertNumQueries(len(asked) + 1):
            access.acts_for_accounts(nisha, trip)


class OwnTrip(Rights):
    """Nobody answers, pays, checks, settles, types a rate, corrects or passes on for a trip that is their own."""

    def office_acts(self, trip, one, extra):
        """(states, name, act) of everything that only others may do."""
        v, rohit = trip.version, self.people["rohit"]
        return [
            ((c.ASKED,), "approve", lambda who: trips.approve(who, trip, v)),
            ((c.ASKED, c.APPROVED), "ask for a change", lambda who: trips.ask_change(who, trip, v, "dates")),
            ((c.ASKED, c.APPROVED), "reject", lambda who: trips.reject(who, trip, v, "dates")),
            ((c.APPROVED, c.OPEN, c.SENT), "take back", lambda who: trips.take_back(who, trip, v, "dates")),
            ((c.APPROVED,), "pay", lambda who: trips.pay(who, trip, v, trip.approved, self.today, c.BANK)),
            ((c.OPEN, c.SENT, c.SETTLE), "strike", lambda who: trips.strike(who, trip, v, trip.money.first().pk, "wrong")),
            ((c.OPEN,), "answer more days", lambda who: trips.answer_extra(who, trip, v, extra.pk, True)),
            ((c.OPEN,), "pass on", lambda who: trips.pass_on(who, trip, v, rohit, 100)),
            ((c.OPEN, c.SENT), "type a rate", lambda who: expenses.set_rate(who, trip, v, rohit, 100)),
            ((c.SENT,), "accept", lambda who: expenses.judge(who, one, one.version, True)),
            ((c.SENT,), "look again", lambda who: expenses.unjudge(who, one)),
            ((c.SENT,), "accept all", lambda who: expenses.accept_with_bill(who, trip, {one.key: one.version})),
            ((c.SENT,), "ask for a fix", lambda who: expenses.ask_fix(who, trip, v, "not_clear")),
            ((c.SENT,), "finish", lambda who: settling.finish(who, trip, v)),
            ((c.SETTLE,), "open the check again", lambda who: settling.check_again(who, trip, v, "wrong")),
            ((c.SETTLE,), "settle", lambda who: settling.settle(who, trip, v, c.BACK, 1, self.today, c.CASH)),
            ((c.CLOSED,), "correct", lambda who: settling.correct(who, trip, rohit, c.LOCAL, 5, self.today, "late bill")),
            ((c.SENT, c.CLOSED), "paper", lambda who: settling.paper_came(who, one, self.today)),
        ]

    def check_trip(self, by, others, boss, own, payer=""):
        """Walks one trip through every state; none of `own` may do any office act in any of them."""
        def look(trip, one=None, extra=None):
            trip = self.fresh(trip)
            for states, name, work in self.office_acts(trip, one, extra):
                if trip.state not in states or (name in ("accept", "look again", "accept all", "paper") and one is None):
                    continue
                for key in own:
                    with self.subTest(state=trip.state, act=name, who=key, by=by):
                        with self.assertRaises(Refused) as caught, transaction.atomic():
                            work(self.as_(key))
                        self.assertEqual(caught.exception.code, "not_yours")
            return trip

        trip = look(self.request(by=by, others=others, amount=3000))
        trip = look(trips.approve(self.as_(boss), trip, trip.version))
        payer = payer or next(key for key in ("chitra", "gauri") if key not in own)
        trip = trips.pay(self.as_(payer), trip, trip.version, 3000, self.today, c.BANK)
        trip, extra = trips.change_days(self.as_(by), trip, trip.version, trip.start - ONE, trip.end, "no_ticket")
        trip.travellers.filter(person=self.people["rohit"]).update(rate=None)
        trip = look(trip, None, extra)
        trip = trips.answer_extra(self.as_(boss), trip, trip.version, extra.pk, False, "dates")
        one = self.spend(trip, by=by, amount=100)
        trip = self.fresh(trip)
        trip = look(expenses.send(self.as_(by), trip, trip.version), one)
        trip.travellers.filter(rate=None).update(rate=400)
        one = expenses.judge(self.as_(payer), one, one.version, True)
        trip = look(settling.finish(self.as_(payer), trip, trip.version), one)
        left = totals(trip).open
        trip = settling.settle(self.as_(payer), trip, trip.version, c.BACK if left > 0 else c.TO_STAFF, abs(left), self.today, c.CASH)
        self.assertEqual(trip.state, c.CLOSED)
        look(trip, one)

    def test_accounts_travelling(self):
        self.check_trip("gauri", ("rohit",), "chitra", ("gauri", "rohit"))

    def test_accounts_travelling_along(self):
        self.check_trip("kavya", ("rohit", "gauri"), "deepak", ("gauri", "kavya", "rohit"))

    def test_the_manager_travelling_along(self):
        self.check_trip("kavya", ("rohit", "deepak"), "bharat", ("deepak", "kavya"))

    def test_management_travelling_along(self):
        self.check_trip("kavya", ("rohit", "asha"), "deepak", ("asha", "kavya"))

    def test_a_manager_who_works_for_accounts_travelling_with_their_own_person(self):
        self.person("zoya", boss="asha", level=c.ACCOUNTS)
        self.check_trip("gauri", ("rohit", "chitra"), "asha", ("gauri", "chitra"), payer="zoya")

    def test_every_combination_of_role_and_trip(self):
        """However the trip is made up, nobody who is on it has any right over it."""
        pool, day = ("kavya", "deepak", "bharat", "gauri", "chitra", "asha"), self.today - ONE * 2
        for number, (maker, other) in enumerate(product(pool, pool)):
            if maker == other:
                continue
            trip = self.request(by=maker, others=(other,), start=day, days=1)
            for key in (maker, other):
                who = self.as_(key)
                for state in (c.ASKED, c.APPROVED, c.OPEN, c.SENT, c.SETTLE, c.CLOSED):
                    trip.state = state
                    found = (access.may_answer(who, trip), access.may_ask_change(who, trip), access.may_take_back(who, trip),
                             access.acts_for_accounts(who, trip), access.other_manager(who, trip))
                    self.assertFalse(any(found), (maker, other, key, state, found))
            trips.withdraw(self.as_(maker), trip, trip.version)


# ---------------------------------------------------------------- every address

POSTS = ("language", "trip_act", "expense_act", "file_size", "paper_size", "office_act")
SECRET, SECRET_NOTE = "A purpose nobody else may read", "A note nobody else may read"
TRY = tuple(reports.KINDS) + ("all", "nothing", "2026", "1", "en", "a")   # for what is not a key
OPEN_GUIDE = "office_guide"   # also for managers


def addresses(patterns=None, before=""):
    """[(name, regex)] of every address of travel."""
    if patterns is None:
        patterns = [one for one in get_resolver().url_patterns if getattr(one, "app_name", "") == "travel"][0].url_patterns
    for one in patterns:
        if isinstance(one, URLPattern):
            yield one.name, one.pattern.regex
        else:
            yield from addresses(one.url_patterns)


class EveryAddress(Rights):
    """Also the addresses that are added later: whoever adds one is in this test without doing anything."""

    def setUp(self):
        super().setUp()
        self.trip = self.paid(others=("rohit",), purpose=SECRET, amount=7351)
        self.expense = self.spend(self.trip, amount=7219, note=SECRET_NOTE)
        self.file = self.expense.files.get()
        self.keys = (self.trip.key, self.expense.key, self.file.key)
        self.nobody = User.objects.create_user("nobody", password="pw-of-the-site")

    def links(self):
        """(name, address) of everything, each key tried as trip, expense and bill."""
        found = []
        for name, regex in addresses():
            self.assertTrue(name, regex.pattern)
            groups = list(regex.groupindex)
            self.assertEqual(regex.groups, len(groups) + self._inner(regex), "{}: groups of an address have names".format(name))
            choices = []
            for group in groups:
                part = re.search(r"\(\?P<{}>((?:[^()]|\([^()]*\))*)\)".format(group), regex.pattern).group(1)
                pool = self.keys if group == "key" else tuple(part.split("|")) + TRY
                fits = [text for text in pool if re.match("^(?:{})$".format(part), text)]
                self.assertTrue(fits, "no value for {} of {}: add one to TRY".format(group, name))
                choices.append(fits)
            for values in product(*choices):
                found.append((name, reverse("travel:" + name, kwargs=dict(zip(groups, values)))))
        self.assertTrue(found)
        return found

    def _inner(self, regex):
        return regex.groups - len(regex.groupindex)

    def body(self, answer):
        return (b"".join(answer.streaming_content) if answer.streaming else answer.content).decode("utf-8", "replace")

    def tells(self, answer):
        """What of the trip stands in this answer."""
        text = self.body(answer)
        words = (SECRET, SECRET_NOTE, self.trip.number, "7,219", "7219", "7,351", "7351") + self.keys
        return [word for word in words if word in text]

    def state(self):
        return (list(Trip.objects.values_list("pk", "state", "version", "holder")), Event.objects.count(), Money.objects.count(),
                list(Expense.objects.values_list("pk", "version", "state", "amount", "paper", "removed_at")),
                list(self.expense.files.values_list("pk", "size", "removed_at")))

    def walk(self, allowed, methods=("get", "post"), data=None):
        """Every address with every method; the status has to be in allowed (a function of name, address), and nothing of the trip is told."""
        before = self.state()
        for name, link in self.links():
            for method in methods:
                with self.subTest(name=name, link=link, method=method):
                    answer = getattr(self.client, method)(link, data or {})
                    self.assertLess(answer.status_code, 500)
                    self.assertIn(answer.status_code, allowed)
                    if answer.status_code in (302, 401):
                        self.assertNotIn(SECRET, self.body(answer))
                    else:
                        self.assertEqual([one for one in self.tells(answer) if one not in link], [])
        self.assertEqual(self.state(), before)

    def test_without_a_login_every_address_leads_to_the_login_page(self):
        self.walk((302, 401, 405))
        for name, link in self.links():
            answer = self.client.get(link)
            if answer.status_code == 302:
                self.assertIn(reverse("login"), answer["Location"], name)

    def test_a_login_without_a_person_gets_nothing(self):
        self.client.force_login(self.nobody)
        self.walk((403, 404, 405))

    def test_somebody_who_has_left_gets_nothing(self):
        Person.objects.filter(pk=self.people["gauri"].pk).update(is_active=False)
        self.sign_in("gauri")
        self.walk((403, 404, 405))

    def test_a_super_user_without_a_person_gets_nothing(self):
        User.objects.filter(pk=self.nobody.pk).update(is_superuser=True, is_staff=True)
        self.client.force_login(User.objects.get(pk=self.nobody.pk))
        self.walk((403, 404, 405))

    def test_a_stranger_from_the_staff_list_reads_nothing_of_the_trip(self):
        self.sign_in("meena")
        self.walk((200, 302, 400, 403, 404, 405, 409))
        for name, link in self.links():
            if any(key in link for key in self.keys):
                for method in ("get", "post"):
                    self.assertIn(getattr(self.client, method)(link).status_code, (403, 404, 405), (name, link, method))

    def test_only_accounts_open_reports_and_settings(self):
        for key in ("kavya", "deepak"):
            self.sign_in(key)
            for name, link in self.links():
                if name != OPEN_GUIDE and ("/reports/" in link or "/settings/" in link or link.endswith("/accounts/")):
                    for method in ("get", "post"):
                        self.assertIn(getattr(self.client, method)(link).status_code, (403, 404, 405), (key, name, link))

    def test_accounts_opens_every_report_and_setting(self):
        self.sign_in("gauri")
        for name, link in self.links():
            if "/settings/" in link or any("/reports/{}".format(kind) in link for kind in reports.KINDS):
                answer = self.client.get(link)
                self.assertIn(answer.status_code, (200, 302) if not name.endswith("_excel") else (200, 302, 405), (name, link))

    def test_looking_at_a_page_never_changes_anything_and_never_breaks(self):
        before = self.state()
        for key in ("kavya", "rohit", "deepak", "gauri", "asha"):
            self.sign_in(key)
            for name, link in self.links():
                with self.subTest(name=name, link=link, who=key):
                    answer = self.client.get(link)
                    self.assertLess(answer.status_code, 500)
                    self.body(answer)
        self.assertEqual(self.state(), before)

    def test_addresses_that_act_take_only_post(self):
        for key in ("kavya", "gauri"):
            self.sign_in(key)
            for name, link in self.links():
                if name in POSTS:
                    self.assertIn(self.client.get(link).status_code, (403, 404, 405), (key, name, link))

    def test_an_empty_or_senseless_post_is_answered_simply_and_changes_nothing(self):
        before = self.state()
        senseless = {name: "²x" for name in ("act", "version", "amount", "day", "start", "end", "person", "people", "place", "work", "pk", "id", "size", "paper",
                                            "kind", "head", "language", "back", "key", "file", "giver", "receiver", "use", "numbers", "reason", "starts")}
        acts = {"office_act": office_views.ACTS, "expense_act": ("remove",),
                "trip_act": ("withdraw", "drop_days", "send", "pull", "handed", "pass", "kept", "again")}
        for key in ("kavya", "deepak", "gauri"):
            self.sign_in(key)
            for name, link in self.links():
                for data in [{}, senseless] + [dict(senseless, act=act) for act in acts.get(name, ())]:
                    with self.subTest(name=name, link=link, who=key, act=data.get("act")):
                        self.assertLess(self.client.post(link, data).status_code, 500)
        self.assertEqual(self.state(), before)

    def test_private_pages_are_never_kept_by_the_browser_or_shown_to_robots(self):
        self.sign_in("kavya")
        for name, link in self.links():
            answer = self.client.get(link)
            if answer.status_code == 200:
                self.assertIn("no-store", answer.get("Cache-Control", ""), name)

    def test_json_says_who_is_signed_out_without_a_page(self):
        for name, link in self.links():
            if link.endswith(".json"):
                answer = self.client.get(link)
                self.assertEqual((answer.status_code, json.loads(answer.content.decode())["error"]), (401, "signed_out"), name)
