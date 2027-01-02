"""A small made-up office: a director, two managers, a team leader and field staff, with questions and a round.

Asha (director) > Bharat (manager) > Deepak (team leader) > Esha, Farhan; Asha > Chitra (manager) > Gauri.
"""

import datetime
import json
import re

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import caches
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse

from appraisal import constants as c
from appraisal.management.commands.seed_appraisal import example
from appraisal.models import Access, Form, Person, Review, Round
from appraisal.services import answers, logins, mail, rounds

WORD = "khr4-mw7p-t6xa"
TOO_NEW = re.compile(r"\bFILTER \(|SKIP LOCKED|ORDINALITY|JSONB|WITHIN GROUP|MAKE_INTERVAL|GROUPING SETS|ARRAY_POSITION|TABLESAMPLE", re.I)


def watch_sql(test):
    """Fails the test at SQL that the server does not know: it has PostgreSQL 9.3 (utils/db_compat.py), the developers a newer one."""
    def look(execute, sql, params, many, context):
        if TOO_NEW.search(str(sql)):
            raise AssertionError("PostgreSQL 9.3 does not know this: {}".format(sql))
        return execute(sql, params, many, context)
    watching = connection.execute_wrapper(look)
    watching.__enter__()
    test.addCleanup(watching.__exit__, None, None, None)


@override_settings(CACHES={name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "appraisal-" + name}
                           for name in settings.CACHES})
class Case(TestCase):
    def setUp(self):
        watch_sql(self)
        caches["auth_throttle"].clear()
        example()
        self.round = Round.objects.get()
        self.people = {person.name.split()[0].lower(): person for person in Person.objects.all()}

    def start(self, **more):
        for name, value in more.items():
            setattr(self.round, name, value)
        self.round.save()
        rounds.start("office", self.round.pk, set())
        self.round.refresh_from_db()

    def person(self, name):
        return Person.objects.get(pk=self.people[name].pk)

    def form(self, name):
        return Form.objects.get(round=self.round, person=self.people[name])

    def review(self, name, by=None):
        return Review.objects.get(form=self.form(name), person=self.people[by or name])

    def user(self, name, *levels, person=None, superuser=False):
        user = User.objects.create_user(name, password="pw-of-the-site", is_superuser=superuser, is_staff=superuser)
        for level in levels:
            Access.objects.create(user=user, level=level, given_by="test")
        if person:
            Person.objects.filter(pk=self.people[person].pk).update(user=user)
            self.people[person].user = user
        return user

    def fill(self, name, by=None, send=True, **values):
        """Answers everything a writer has to, with the best answer unless given: fill("esha", q3="yes")."""
        review = self.review(name, by)
        done = set()
        while True:
            open_ones = [code for code, _ in answers.missing(Review.objects.get(pk=review.pk)) if code and code not in done]
            if not open_ones:
                break
            code = open_ones[0]
            question = next(one for one in review.form.questions if one["code"] == code)
            answers.save(review.pk, code, values.get("q" + code, self.best(question, review)), remark="Seen at work")
            done.add(code)
        if send:
            answers.send(review.pk)
        return Review.objects.get(pk=review.pk)

    def best(self, question, review):
        if question["kind"] in c.PICK_KINDS:
            return max(question["options"], key=lambda option: option["points"])["code"]
        if review.step != c.PERSON_STEP:
            return str(question["most"]) if question["scored"] else "seen"
        return {c.NUMBER: "3", c.DATE: "2026-05-01", c.TEXT: "The van was late"}[question["kind"]]

    def finish(self, name):
        """Own answers and every step of the path, all with the best marks."""
        self.fill(name)
        for review in self.form(name).reviews.filter(step__gt=c.PERSON_STEP).order_by("step"):
            self.fill(name, next(key for key, person in self.people.items() if person.pk == review.person_id))

    def sign_in(self, name, *levels, **more):
        user = User.objects.filter(username=name).first() or self.user(name, *levels, **more)
        self.client.force_login(user)
        return user

    def mail_row(self, name):
        """What is kept about the mails of this person in the round."""
        return mail.row_of(self.round, self.person(name))

    def give_login(self, name, word=""):
        """The login of this person; one that opens only the appraisal is made where there is none."""
        person = self.person(name)
        user = person.user or logins.make("office", person, name + ".example")
        if word:
            user.set_password(word)
            user.save()
        self.people[name].user = user
        return user

    def enter(self, name):
        """Signs in as this person, as after the login page."""
        self.client.logout()
        self.client.force_login(self.give_login(name))

    def log_in(self, name, word=WORD):
        """Types username and password on the login page, from the address in a mail."""
        self.client.logout()
        return self.client.post(logins.address(), {"username": self.give_login(name).get_username(), "password": word})

    def post_json(self, view, *args, **body):
        return self.client.post(reverse("appraisal:" + view, args=args), json.dumps(body), content_type="application/json")

    def get(self, view, *args, **query):
        return self.client.get(reverse("appraisal:" + view, args=args), query)


def day(text):
    return datetime.datetime.strptime(text, "%Y-%m-%d").date()
