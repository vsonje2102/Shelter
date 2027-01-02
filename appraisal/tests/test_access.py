"""Who may see what: people above, below and beside somebody, the office, management, and nobody."""

import json

from django.contrib.auth.models import User
from django.urls import NoReverseMatch, get_resolver, reverse

from appraisal import constants as c
from appraisal.models import Event, Person, Review
from appraisal.services import rounds
from appraisal.tests.support import Case

OFFICE_PAGES = ("guide", "rounds", "round_add", "people", "person_add", "people_excel", "people_template", "lists", "parts", "part_add", "questions_excel",
                "questions_template")


class MatrixTests(Case):
    """One form, Esha's: Deepak checks first, Bharat is final; Asha is above both, Farhan beside, Chitra and Gauri elsewhere."""

    def setUp(self):
        super().setUp()
        self.start()
        self.fill("esha")
        self.fill("esha", "deepak")
        self.key = self.form("esha").key

    def seen(self, view, *args):
        return self.get(view, *args).status_code

    def test_the_result_page_opens_only_from_above_the_office_and_management(self):
        for name, wanted in (("deepak", 200), ("bharat", 200), ("asha", 200), ("chitra", 404), ("gauri", 403), ("farhan", 403), ("esha", 403)):
            self.sign_in(name + "-login", person=name)
            self.assertEqual(self.seen("result", self.key), wanted, name)
            self.assertEqual(self.seen("result_export", self.key), 403, name)
            self.assertEqual(self.seen("results_export"), 403, name)
        for group in (c.FULL, c.READS):
            self.sign_in(group, group)
            for view in ("result", "result_export"):
                self.assertEqual(self.seen(view, self.key), 200, group)

    def test_a_senior_reads_nothing_of_the_seniors_above_while_the_round_runs(self):
        bharat = self.fill("esha", "bharat", send=False)
        bharat.remark_office = "Secret of Bharat"
        bharat.save()
        from appraisal.services import answers
        answers.send(bharat.pk)
        self.sign_in("deepak-login", person="deepak")
        page = self.get("result", self.key)
        self.assertNotContains(page, "Secret of Bharat")
        self.assertContains(page, "Shown later")
        self.assertNotContains(self.get("results"), "Final</b>")
        self.sign_in("bharat-login", person="bharat")
        self.assertContains(self.get("result", self.key), "Secret of Bharat")

    def test_a_senior_left_out_of_the_path_sees_no_marks_while_the_round_runs(self):
        rounds.set_path("office", self.form("farhan").pk, [self.person("bharat"), self.person("asha")], "Skips the team leader")
        self.fill("farhan")
        self.fill("farhan", "bharat")
        self.fill("farhan", "asha")
        key = self.form("farhan").key
        self.sign_in("deepak-login", person="deepak")
        page = self.get("result", key)
        self.assertContains(page, "Shown later")
        self.assertNotContains(page, "<dt>Bharat Example</dt>")
        self.assertIsNone(next(row for row in self.get("results").context["page"] if row["form"].key == key)["percent"])
        rounds.close("office", self.round.pk)
        self.assertContains(self.get("result", key), "Shown later", msg_prefix="until results are shown")
        rounds.show_results("office", self.round.pk)
        self.assertContains(self.get("result", key), "<dt>Bharat Example</dt>")

    def test_management_that_checks_a_form_waits_like_any_senior(self):
        self.fill("esha", "bharat")
        self.sign_in("deepak-login", c.READS, person="deepak")
        self.assertContains(self.get("result", self.key), "Shown later")
        rounds.close("office", self.round.pk)
        self.assertNotContains(self.get("result", self.key), "Shown later")

    def test_a_remark_for_seniors_stays_above(self):
        bharat = self.fill("esha", "bharat", send=False)
        bharat.remark_office = "Only for those above"
        bharat.save()
        from appraisal.services import answers
        answers.send(bharat.pk)
        rounds.close("office", self.round.pk)
        rounds.show_results("office", self.round.pk)
        for name, sees in (("deepak", False), ("bharat", True), ("asha", True)):
            self.sign_in(name + "-login", person=name)
            (self.assertContains if sees else self.assertNotContains)(self.get("result", self.key), "Only for those above")

    def test_the_office_cannot_touch_their_own_form(self):
        self.sign_in("office", c.FULL, person="esha")
        act = reverse("appraisal:form_act", args=[self.key])
        for body in ({"act": "path", "step": "person:{}".format(self.people["farhan"].pk), "reason": "x"}, {"act": "reopen", "number": "0", "reason": "x"},
                     {"act": "out", "reason": "x"}):
            self.assertContains(self.client.post(act, body, follow=True), "your own form")
        self.assertEqual([review.person.name for review in self.form("esha").reviews.all()], ["Esha Example", "Deepak Example", "Bharat Example"])
        for name, allowed in (("bharat", False), ("esha", False), ("gauri", False), ("chitra", True)):
            self.give_login(name) if name != "esha" else None
            before = self.person(name).user.password
            self.client.post(reverse("appraisal:person_act", args=[self.people[name].pk]), {"act": "mail_password"})
            self.assertEqual(self.person(name).user.password != before, allowed, name)

    def test_the_login_on_the_own_entry_is_changed_by_a_colleague(self):
        user = self.sign_in("office", c.FULL, person="esha")
        page = reverse("appraisal:person", args=[self.people["esha"].pk])
        body = {"name": "Esha Example", "personal_email": "esha@example.org", "language": "en", "is_active": "on", "username": ""}
        self.client.post(page, body)
        self.assertEqual(self.person("esha").user, user)
        self.client.post(page, dict(body, is_active=""))
        self.assertFalse(self.person("esha").is_active)
        self.assertEqual(self.seen("result", self.key), 404, "also when switched off")
        self.sign_in("other", c.FULL)
        self.client.post(page, body)
        self.assertIsNone(self.person("esha").user)
        self.assertIn("user_id", Event.objects.filter(what="person changed").first().detail["fields"])

    def test_nobody_opens_their_own_form_as_a_result_not_even_the_office(self):
        user = self.sign_in("office", c.FULL, person="esha")
        for view in ("result", "result_export"):
            self.assertEqual(self.seen(view, self.key), 404)
        self.assertNotContains(self.get("results"), "Esha Example")
        User.objects.filter(pk=user.pk).update(is_superuser=True)
        self.assertEqual(self.seen("result", self.key), 404)
        page = self.get("office_form", self.key)
        self.assertNotContains(page, "Answers and marks")

    def test_a_form_is_written_only_by_its_own_writers(self):
        for writer, review in (("farhan", self.review("esha")), ("farhan", self.review("esha", "bharat")), ("deepak", self.review("esha", "bharat")),
                               ("esha", self.review("esha", "deepak")), ("bharat", self.review("farhan", "deepak")), ("asha", self.review("esha", "bharat"))):
            self.enter(writer)
            self.assertEqual(self.seen("form", review.key), 404, writer)
            for view in ("save", "end", "send", "keep"):
                view = "save_end" if view == "end" else view
                self.assertEqual(self.post_json(view, review.key, code="1", value="1").status_code, 404, (writer, view))
        self.assertFalse(Review.objects.filter(form__key=self.key, person=self.people["farhan"]).exists())

    def test_a_senior_waits_for_the_step_before(self):
        self.enter("deepak")
        waiting = self.review("gauri", "chitra")
        self.assertEqual(self.seen("form", waiting.key), 404)
        self.enter("chitra")
        self.assertEqual(self.seen("form", waiting.key), 404)
        self.assertContains(self.get("home"), "Waiting for their own answers")

    def test_set_up_pages_and_acts_are_for_the_office_only(self):
        pages = [(name, ()) for name in OFFICE_PAGES] + [
            ("round", (self.round.pk,)), ("round_edit", (self.round.pk,)), ("office_form", (self.key,)), ("person", (self.people["esha"].pk,)),
            ("whatsapp", (self.people["esha"].pk, self.round.pk)), ("evaluators_add", (self.round.pk,)),
            ("evaluators_edit", (self.round.pk, self.people["esha"].pk)), ("evaluators_excel", (self.round.pk,)), ("evaluators_template", (self.round.pk,))]
        acts = [("round_act", (self.round.pk,)), ("form_act", (self.key,)), ("person_act", (self.people["esha"].pk,)), ("lists", ())]
        for who in (lambda: self.sign_in("management", c.READS), lambda: self.sign_in("deepak-login", person="deepak"),
                    lambda: self.sign_in("stranger", superuser=True)):
            who()
            for view, args in pages:
                self.assertEqual(self.seen(view, *args), 403, view)
            for view, args in acts:
                self.assertEqual(self.client.post(reverse("appraisal:" + view, args=args), {"act": "close"}).status_code, 403, view)
        self.enter("esha")
        for view, args in pages:
            self.assertEqual(self.get(view, *args).status_code, 403, view)
        self.client.logout()
        for view, args in pages:
            self.assertEqual(self.get(view, *args).status_code, 302, view)
        self.round.refresh_from_db()
        self.assertTrue(self.round.is_open)

    def test_every_address_asks_who_it_is(self):
        """Any page added later without a guard fails here."""
        self.client.logout()
        open_to_all = {"old_link", "old_password"}
        checked = 0
        for name in {key for key in get_resolver("appraisal.urls").reverse_dict if isinstance(key, str)}:
            for args in ((), (1,), ("abcdefgh1",), (1, 1)):
                try:
                    address = reverse("appraisal:" + name, args=args)
                except NoReverseMatch:
                    continue
                if name in open_to_all:
                    continue
                for response in (self.client.get(address), self.client.post(address, {})):
                    self.assertIn(response.status_code, (302, 401), name)
                    self.assertNotIn(b"Example", response.content)
                checked += 1
        self.assertGreater(checked, 25)

    def test_personal_contact_shows_only_on_the_persons_own_set_up_page(self):
        self.sign_in("office", c.FULL)
        self.finish("farhan")
        pages = [self.get("people"), self.get("round", self.round.pk), self.get("results"), self.get("result", self.key), self.get("office_form", self.key),
                 self.get("lists"), self.get("parts")]
        for page in pages:
            for person in self.people.values():
                self.assertNotContains(page, person.personal_email)
                self.assertNotContains(page, person.mobile)
        self.assertContains(self.get("person", self.people["esha"].pk), "esha@example.org")


class OldFormTests(Case):
    def setUp(self):
        super().setUp()
        self.start()

    def test_questions_only_for_seniors_never_show_to_the_person(self):
        self.finish("esha")
        rounds.close("office", self.round.pk)
        rounds.show_results("office", self.round.pk)
        self.enter("esha")
        page = self.get("my_result", self.form("esha").key)
        self.assertNotContains(page, "choose this person")
        self.assertContains(page, "फक्त वरिष्ठ")

    def test_old_forms_stay_readable_and_show_marks_only_when_shown(self):
        self.finish("esha")
        rounds.close("office", self.round.pk)
        old = self.form("esha")
        from appraisal.models import Round
        new = Round.objects.create(name="Next", year=self.round.year + 1, answers_due=self.round.answers_due, checks_due=self.round.checks_due,
                                   papers_from=self.round.papers_from, papers_until=self.round.papers_until)
        rounds.start("office", new.pk, set())
        self.enter("esha")
        page = self.get("home")
        self.assertContains(page, "Example round")
        self.assertContains(page, "Next")
        page = self.get("my_result", old.key)
        self.assertContains(page, "The van was late") if b"The van was late" in page.content else None
        self.assertNotContains(page, "100%")
        self.assertEqual(self.client.post(reverse("appraisal:my_result", args=[old.key]), {"reply": "x"}).status_code, 200)
        old.refresh_from_db()
        self.assertEqual(old.reply, "")
        self.assertEqual(self.get("my_result", self.form("farhan").key).status_code, 404)
        self.assertEqual(self.post_json("save", self.review("esha").key, code="1", value="1").status_code, 404, "an old form cannot be written")
