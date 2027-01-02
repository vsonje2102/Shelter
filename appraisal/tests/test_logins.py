"""The way in: only a Shelter login, what a login made for the appraisal opens, and how the office makes, ties and renews one."""

import json
from base64 import b64encode

from django.contrib.auth.models import Group, User
from django.core import mail as outbox
from django.core.exceptions import ValidationError
from django.urls import reverse

from appraisal import constants as c
from appraisal.models import Access, Event, Person
from appraisal.services import logins, mail, people, rounds
from appraisal.tests.support import WORD, Case
from appraisal.words import WORDS
from navigation.menu import menu_for

HOME = reverse("appraisal:home")


class WayInTests(Case):
    def setUp(self):
        super().setUp()
        self.start()

    def test_the_address_in_a_mail_leads_over_the_login_page_to_the_own_form(self):
        address = logins.address()
        self.assertTrue(address.endswith("/accounts/login/?next=/appraisal/"))
        self.assertEqual(self.client.get(address).status_code, 200)
        self.give_login("esha", WORD)
        response = self.log_in("esha")
        self.assertRedirects(response, HOME)
        self.assertContains(self.get("home"), reverse("appraisal:form", args=[self.review("esha").key]))
        self.assertRedirects(self.client.get(address), HOME, msg_prefix="pressed again while signed in")

    def test_somebody_with_a_login_of_before_keeps_it_and_gets_in(self):
        for name, staff in (("deepak", True), ("farhan", False)):
            user = self.user(name + "-login", person=name)
            User.objects.filter(pk=user.pk).update(is_staff=staff)
            self.assertRedirects(self.log_in(name, "pw-of-the-site"), HOME)
            self.assertRedirects(self.client.get(logins.address()), HOME)
            self.assertFalse(logins.is_limited(user))

    def test_without_a_login_nothing_opens(self):
        form = reverse("appraisal:form", args=[self.review("esha").key])
        for address in (HOME, form, reverse("appraisal:my_result", args=[self.form("esha").key])):
            self.assertRedirects(self.client.get(address), "{}?next={}".format(reverse("login"), address))
        self.assertEqual(self.post_json("save", self.review("esha").key, code="1", value="1").status_code, 401)
        self.assertEqual(self.review("esha").answers.count(), 0)

    def test_a_login_on_nobodys_entry_or_of_somebody_who_left_opens_nothing(self):
        self.sign_in("stranger")
        self.assertEqual(self.get("home").status_code, 403)
        self.enter("esha")
        Person.objects.filter(pk=self.people["esha"].pk).update(is_active=False)
        page = self.get("home")
        self.assertContains(page, "Sign out", status_code=403)
        self.assertNotContains(page, "Back to the site", status_code=403)

    def test_links_and_passwords_of_earlier_mails_say_how_to_come_in(self):
        for address in ("/appraisal/open/", "/appraisal/password/"):
            page = self.client.get(address)
            self.assertContains(page, WORDS["en"]["old_link_text"])
            self.assertContains(page, WORDS["mr"]["old_link_text"])
            self.assertContains(page, logins.address())
            self.assertEqual(self.client.post(address, {"password": "khr4-mw7p"}).status_code, 200)
            self.assertNotIn("_auth_user_id", self.client.session)
        self.enter("esha")
        self.assertRedirects(self.client.get("/appraisal/open/"), HOME)

    def test_answers_of_a_running_evaluation_stay(self):
        """The change comes in the middle of a round: what was saved belongs to the person, not to the way in."""
        self.fill("esha", send=False)
        before = list(self.review("esha").answers.values_list("code", "value"))
        self.log_in("esha", WORD) if self.give_login("esha", WORD) else None
        self.assertEqual(list(self.review("esha").answers.values_list("code", "value")), before)
        self.assertEqual(self.post_json("send", self.review("esha").key).status_code, 200)
        self.assertEqual(self.review("esha").state, c.SENT)

    def test_coming_in_is_counted_once_per_sign_in(self):
        self.enter("esha")
        self.get("home")
        first = self.mail_row("esha").opened_at
        self.get("home")
        self.assertIsNotNone(first)
        self.assertEqual(self.mail_row("esha").opened_at, first)
        self.assertEqual(Event.objects.filter(what="opened the appraisal").count(), 1)
        self.enter("esha")
        self.get("home")
        self.assertEqual(Event.objects.filter(what="opened the appraisal").count(), 2)

    def test_five_wrong_tries_stop_and_a_new_password_starts_afresh(self):
        self.give_login("esha", WORD)
        for number in range(5):
            self.log_in("esha", "wrong-word")
        self.assertEqual(self.log_in("esha").status_code, 200, "the right one is refused too while stopped")
        logins.set_password("office", self.person("esha"), "another-word-7", logins.MAILED)
        self.assertEqual(self.log_in("esha", "another-word-7").status_code, 302)

    def test_a_new_password_ends_open_visits(self):
        self.enter("esha")
        self.assertEqual(self.get("home").status_code, 200)
        logins.set_password("office", self.person("esha"), "a-new-word-33", logins.MAILED)
        self.assertEqual(self.get("home").status_code, 302)


class OnlyAppraisalTests(Case):
    """A login made for the appraisal opens nothing else, whatever asks only for a login."""

    def setUp(self):
        super().setUp()
        self.start()
        self.login = self.give_login("esha", WORD)

    def test_every_other_page_leads_back(self):
        self.client.force_login(self.login)
        for address in ("/", "/home/", "/admin/", "/accounts/", "/mastersheet/show/mastersheet/", "/component/", "/sponsor/", "/graphs/type/toilet_construction/",
                        "/admin/rest-auth/user/", "/accounts/auth/user/", "/no-such-page/"):
            self.assertRedirects(self.client.get(address), HOME, msg_prefix=address)
            self.assertEqual(self.client.post(address, {}).status_code, 403, address)
        self.assertRedirects(self.log_in("esha"), HOME)
        self.assertRedirects(self.client.get(reverse("logout")), reverse("login"))

    def test_no_token_and_no_basic_sign_in(self):
        for address in (reverse("rest_login") if self.has_view("rest_login") else "/admin/rest-auth/login/", "/api-token-auth/"):
            response = self.client.post(address, {"username": self.login.username, "password": WORD})
            self.assertNotIn(response.status_code, (200, 201), address)
            self.assertNotIn(b"token", response.content.lower().replace(b"csrfmiddlewaretoken", b""), address)
        basic = "Basic " + b64encode("{}:{}".format(self.login.username, WORD).encode()).decode()
        self.assertIn(self.client.get("/admin/rest-auth/user/", HTTP_AUTHORIZATION=basic).status_code, (401, 403))

    def has_view(self, name):
        from django.urls import NoReverseMatch
        try:
            return bool(reverse(name))
        except NoReverseMatch:
            return False

    def test_the_menu_has_only_the_appraisal(self):
        menu = menu_for(self.login)
        self.assertEqual([one["key"] for _, items in menu["sections"] for one in items] + menu["archived"], ["appraisal", "travel"])
        self.assertGreater(sum(len(items) for _, items in menu_for(self.user("plain"))["sections"]), 0)

    def test_an_administrator_widens_it_by_taking_it_out_of_the_group(self):
        self.login.groups.clear()
        self.client.force_login(self.login)
        self.assertNotEqual(getattr(self.client.get("/home/"), "url", ""), HOME)
        self.assertFalse(logins.may_reset(self.login), "then its password is no longer the appraisal office's")

    def test_only_a_login_that_opens_nothing_else_gets_a_password_from_the_office(self):
        self.assertTrue(logins.may_reset(self.login))
        other = Group.objects.create(name="Something else")
        for wider in (lambda: self.login.groups.add(other), lambda: User.objects.filter(pk=self.login.pk).update(is_staff=True),
                      lambda: User.objects.filter(pk=self.login.pk).update(is_superuser=True), lambda: Access.objects.create(user=self.login, level=c.READS, given_by="test")):
            wider()
            person = self.person("esha")
            self.assertFalse(logins.may_reset(person.user))
            with self.assertRaises(ValidationError):
                logins.set_password("office", person, "a-new-word-33", logins.MAILED)
            self.login.groups.remove(other)
            User.objects.filter(pk=self.login.pk).update(is_staff=False, is_superuser=False)
        self.assertTrue(self.person("esha").user.check_password(WORD))


class OfficeLoginTests(Case):
    def setUp(self):
        super().setUp()
        self.start()
        self.sign_in("office", c.FULL)

    def act(self, name, **body):
        return self.client.post(reverse("appraisal:person_act", args=[self.people[name].pk]), body, follow=True)

    def test_the_office_sees_who_has_no_login(self):
        self.assertContains(self.get("people"), "7 have no login yet")
        page = self.get("round", self.round.pk)
        self.assertContains(page, "No login yet, so no mail and no way in")
        self.assertEqual(len(page.context["no_login"]), 7)
        self.give_login("esha")
        self.assertContains(self.get("people"), "6 have no login yet")
        rows = self.get("logins").context["rows"]
        self.assertEqual(len(rows), 6)
        self.assertNotIn(self.people["esha"], [row["person"] for row in rows])

    def test_all_logins_from_one_page(self):
        taken, body = self.user("deepak.lead"), {}
        User.objects.filter(pk=taken.pk).update(first_name="Deepak", last_name="Example")
        page = self.get("logins")
        rows = {row["person"].name.split()[0].lower(): row for row in page.context["rows"]}
        self.assertEqual(rows["deepak"]["alike"], [taken])
        self.assertContains(page, '<option value="tie:deepak.lead">Use deepak.lead (Deepak Example)</option>', html=True)
        for name, row in rows.items():
            body["do-{}".format(row["person"].pk)] = "make"
            body["name-{}".format(row["person"].pk)] = row["suggested"]
        body["do-{}".format(self.people["deepak"].pk)] = "tie:deepak.lead"
        body["do-{}".format(self.people["farhan"].pk)] = ""
        before = taken.password
        self.assertContains(self.client.post(reverse("appraisal:logins"), body, follow=True), "6 people have a login now")
        self.assertEqual((self.person("deepak").user, self.person("farhan").user), (taken, None))
        self.assertEqual(self.person("deepak").user.password, before)
        self.assertFalse(logins.is_limited(taken))
        esha = self.person("esha").user
        self.assertEqual(esha.username, "esha.example")
        self.assertTrue(logins.may_reset(esha))
        self.assertFalse(esha.has_usable_password())
        self.assertEqual(esha.email, "", "the personal email stays on the staff entry")
        self.assertEqual(outbox.outbox, [])

    def test_usernames(self):
        self.user("Esha.Example")
        names = logins.Usernames()
        self.assertEqual(names.suggest(self.people["esha"]), "esha.example2")
        self.assertEqual(names.suggest(self.people["esha"]), "esha.example3", "the same page never offers one twice")
        self.people["gauri"].name = "Smt. Gaurī  Anil Pätil"
        self.assertEqual(names.suggest(self.people["gauri"]), "smt.patil")
        self.people["gauri"].name = "गौरी पाटील"
        self.assertEqual(names.suggest(self.people["gauri"]), "staff.{}".format(self.people["gauri"].pk))
        self.assertEqual(names.like(self.people["gauri"]), [])
        for bad in ("", "two words", "ESHA.example", "x" * 151):
            self.assertIsNone(self.person("farhan").user)
            self.act("farhan", act="make", username=bad)
        self.assertIsNone(self.person("farhan").user)

    def test_likely_logins_are_only_a_hint(self):
        found = {name: self.user(name) for name in ("esha", "esha_example", "exampleesha", "ganesha", "eshae", "office2")}
        self.assertEqual({user.username for user in logins.Usernames().like(self.people["esha"])}, {"esha", "esha_example", "exampleesha", "eshae"})
        self.assertIsNone(self.person("esha").user)
        self.act("esha", act="tie", username="esha_example")
        self.assertEqual(self.person("esha").user, found["esha_example"])
        self.act("farhan", act="tie", username="esha_example")
        self.assertIsNone(self.person("farhan").user, "a login belongs to one person")
        self.act("esha", act="tie", username="esha")
        self.act("esha", act="make", username="esha.more")
        self.assertEqual(self.person("esha").user, found["esha_example"], "nobody gets a second one")

    def test_a_password_is_shown_once_only_where_there_is_no_email(self):
        self.give_login("esha", WORD)
        self.act("esha", act="show_password")
        self.assertTrue(self.person("esha").user.check_password(WORD), "with an email it is mailed")
        Person.objects.filter(pk=self.people["esha"].pk).update(personal_email="")
        page = self.act("esha", act="show_password")
        word = page.context["password"]
        self.assertContains(page, word)
        self.assertIn("no-store", page["Cache-Control"])
        self.assertTrue(self.person("esha").user.check_password(word))
        self.assertNotContains(self.get("person", self.people["esha"].pk), word)
        self.assertNotIn(word, json.dumps(list(Event.objects.values_list("what", "detail"))) + str(dict(self.client.session)))

    def test_the_office_cannot_touch_the_password_of_a_wider_login(self):
        user = self.user("deepak-login", person="deepak")
        Person.objects.filter(pk=self.people["farhan"].pk).update(user=self.user("farhan-login"), personal_email="")
        for name, acts in (("deepak", ("mail_password", "show_password")), ("farhan", ("show_password",))):
            for act in acts:
                before = self.person(name).user.password
                self.act(name, act=act)
                self.assertEqual(self.person(name).user.password, before, (name, act))
        self.act("deepak", act="mail", round=self.round.pk)
        self.assertEqual(self.person("deepak").user.password, user.password)
        self.assertNotIn("deepak-login", outbox.outbox[-1].body)
        self.assertNotContains(self.get("person", self.people["deepak"].pk), "Mail a new password")

    def test_a_changed_email_ends_a_password_made_here_and_no_other(self):
        self.give_login("esha", WORD)
        self.user("deepak-login", person="deepak")
        for name in ("esha", "deepak"):
            person = self.person(name)
            person.personal_email = name + ".new@example.org"
            people.save("office", person, [], [])
        self.assertFalse(self.person("esha").user.has_usable_password(), "the reader of the old mailbox is out")
        self.assertTrue(self.person("deepak").user.check_password("pw-of-the-site"))

    def test_whoever_was_mailed_an_old_link_is_mailed_again(self):
        row = self.mail_row("esha")
        row.mailed_at = row.round.started_at
        row.save()
        self.act("esha", act="make", username="esha.example")
        self.assertEqual(mail.to_mail(mail.LINK, self.round), [self.people["esha"]])

    def test_management_cannot_make_logins(self):
        self.sign_in("management", c.READS)
        self.assertEqual(self.get("logins").status_code, 403)
        self.assertEqual(self.act("esha", act="make", username="esha.example").status_code, 403)
        self.assertIsNone(self.person("esha").user)

    def test_a_password_set_in_admin_is_in_the_history(self):
        self.give_login("esha")
        admin = self.user("admin", superuser=True)
        self.client.force_login(admin)
        self.client.post(reverse("admin:auth_user_password_change", args=[self.person("esha").user_id]), {"password1": "a-New-word-77", "password2": "a-New-word-77"})
        event = Event.objects.filter(person=self.people["esha"]).first()
        self.assertEqual((event.what, event.who), (logins.BY_ADMIN, "admin"))

    def test_nothing_secret_reaches_the_log(self):
        self.give_login("esha", WORD)
        with self.assertLogs("request_logger", level="DEBUG") as log:
            self.log_in("esha", "a-wrong-secret")
            self.log_in("esha")
            self.post_json("save", self.review("esha").key, code="1", value="1", note="private words")
        for text in (WORD, "a-wrong-secret", "private words", "esha@example.org"):
            self.assertNotIn(text, "\n".join(log.output))

    def test_results_of_people_below_for_every_login(self):
        """As for every other login; in an evaluation that counts everybody together nobody reads the report of somebody below."""
        self.finish("esha")
        rounds.close("office", self.round.pk)
        rounds.show_results("office", self.round.pk)
        self.enter("deepak")
        self.assertEqual(self.get("result", self.form("esha").key).status_code, 200)
        self.assertContains(self.get("home"), reverse("appraisal:results"))
        self.enter("farhan")
        self.assertEqual(self.get("result", self.form("esha").key).status_code, 403)
        self.assertNotContains(self.get("home"), reverse("appraisal:results"))
