"""Setting up a server: who gives access, the commands, and that the web server hands out no bill."""

import io
import os
import re

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail as django_mail
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from appraisal.models import Person, Team
from appraisal.services import logins
from travel import access
from travel import constants as c
from travel.models import Access, Event, Mail, Place, Rate, Setup, Trip
from travel.tests.support import MEDIA, Case


def run(*args):
    out = io.StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


class AccessTests(Case):
    """Chitra and Gauri work for accounts. Gauri may open admin; a super user has no access."""

    def setUp(self):
        super().setUp()
        User.objects.filter(username="gauri").update(is_staff=True)
        self.boss = User.objects.create_superuser("super", "super@example.org", "pw-of-the-site")
        self.list, self.add = reverse("admin:travel_access_changelist"), reverse("admin:travel_access_add")

    def code(self, address, **body):
        return (self.client.post(address, body) if body else self.client.get(address)).status_code

    def take(self, key):
        row = Access.objects.get(user__username=key)
        return self.code(reverse("admin:travel_access_delete", args=[row.pk]), post="yes")

    def has(self, key):
        return Access.objects.filter(user__username=key).exists()

    def test_accounts_give_and_take_access(self):
        self.sign_in("gauri")
        self.assertEqual(self.code(self.list), 200)
        self.assertEqual(self.code(self.add, user=self.people["meena"].user_id, level=c.MANAGEMENT), 302)
        self.assertEqual(Access.objects.get(user__username="meena").given_by, "gauri")
        self.assertTrue(self.as_("meena").management)
        self.assertEqual((self.take("meena"), self.has("meena")), (302, False))
        self.assertEqual(list(Event.objects.order_by("pk").values_list("what", "login")), [("access_given", "gauri"), ("access_taken", "gauri")])

    def test_a_super_user_gets_nothing_and_cannot_get_in_as_accounts(self):
        self.client.force_login(self.boss)
        self.assertEqual((self.code(self.list), self.code(self.add), self.take("gauri")), (403, 403, 403))
        self.assertEqual(self.code(self.add, user=self.boss.pk, level=c.ACCOUNTS), 403)
        self.assertNotContains(self.client.get(reverse("admin:index")), self.list)
        self.assertFalse(access.uses_travel(self.boss))
        word = {"password1": "a-New-word-77", "password2": "a-New-word-77"}
        for key, wanted in (("gauri", 403), ("meena", 302)):
            self.assertEqual(self.code(reverse("admin:auth_user_password_change", args=[self.people[key].user_id]), **word), wanted, key)

    def test_management_without_accounts_gives_nothing(self):
        User.objects.filter(username="asha").update(is_staff=True, is_superuser=True)
        self.sign_in("asha")
        self.assertEqual(self.code(self.list), 403)

    def test_the_last_one_who_can_open_admin_stays(self):
        self.sign_in("gauri")
        self.assertEqual((self.take("gauri"), self.has("gauri")), (403, True), "Chitra has no Staff status")
        User.objects.filter(username="chitra").update(is_staff=True)
        Person.objects.filter(pk=self.people["chitra"].pk).update(is_active=False)
        self.assertEqual(self.take("gauri"), 403, "Chitra has left")
        Person.objects.filter(pk=self.people["chitra"].pk).update(is_active=True)
        self.assertEqual((self.take("gauri"), self.has("gauri")), (302, False))

    def test_the_appraisal_office_sets_no_password_of_somebody_with_travel_access(self):
        from django.contrib.auth.models import Group

        limited = Group.objects.create(name=logins.ONLY_APPRAISAL)
        for key in ("gauri", "meena"):
            user = self.people[key].user
            user.groups.add(limited)
            User.objects.filter(pk=user.pk).update(is_staff=False)
        self.assertEqual([logins.may_reset(User.objects.get(username=key)) for key in ("gauri", "meena")], [False, True])


class CommandTests(TestCase):
    def test_the_first_access(self):
        for name in ("one", "two", "top"):
            User.objects.create_user(name, is_staff=name == "one")
        with self.assertRaisesMessage(CommandError, "no active login nobody"):
            run("travel_access", "one", "nobody")
        with self.assertRaisesMessage(CommandError, "one cannot be both"):
            run("travel_access", "one", "--management", "one")
        self.assertFalse(Access.objects.exists())
        said = run("travel_access", "one", "two", "--management", "top")
        self.assertEqual(dict(Access.objects.values_list("user__username", "level")), {"one": c.ACCOUNTS, "two": c.ACCOUNTS, "top": c.MANAGEMENT})
        self.assertIn("two has no Staff status", said)
        self.assertNotIn("one has no Staff status", said)
        self.assertIn("top is not tied to an entry on the staff list", said)
        self.assertEqual(Event.objects.filter(what="access_given").count(), 3)
        User.objects.create_user("three", is_staff=True)
        with self.assertRaisesMessage(CommandError, "already"):
            run("travel_access", "three")
        User.objects.filter(username__in=("one", "two")).update(is_active=False)
        run("travel_access", "three")
        self.assertEqual(Access.objects.get(user__username="three").level, c.ACCOUNTS)

    def test_one_of_accounts_needs_staff_status_first(self):
        """Later no administrator can tick it, because their logins are guarded, and nobody could ever give access in admin."""
        for name in ("one", "two"):
            User.objects.create_user(name)
        with self.assertRaisesMessage(CommandError, "Tick Staff status"):
            run("travel_access", "one", "two")
        self.assertFalse(Access.objects.exists())
        User.objects.filter(username="two").update(is_staff=True)
        self.assertIn("one has access", run("travel_access", "one", "two"))

    def test_the_empty_lists_are_filled_once(self):
        run("seed_travel_setup")
        self.assertEqual((Setup.objects.count(), Place.objects.count(), Rate.objects.count(), Person.objects.count(), Team.objects.count()), (1, 12, 0, 0, 0))
        self.assertFalse(Place.objects.filter(name_mr="").exists())
        Setup.objects.update(next_level_hours=48)
        Place.objects.filter(name="Satara").delete()
        self.assertIn("nothing is added", run("seed_travel_setup"))
        self.assertEqual((Setup.get().next_level_hours, Place.objects.count()), (48, 11))

    def test_the_example_is_for_an_empty_test_database_only(self):
        with self.assertRaises(CommandError):
            run("seed_travel", "--example", "--password", "x")
        self.assertFalse(Person.objects.exists())

    @override_settings(DEBUG=True, MEDIA_ROOT=MEDIA)
    def test_the_example_has_a_trip_in_every_state(self):
        run("seed_travel_setup")
        said = run("seed_travel", "--example", "--password", "pw-of-the-example")
        self.assertIn("kavya", said)
        self.assertEqual(set(Trip.objects.values_list("state", flat=True)), set(dict(c.STATES)))
        self.assertTrue(Trip.objects.filter(state=c.CLOSED, travellers__person__name="Rohit Example").exists())
        self.assertTrue(Trip.objects.filter(state=c.SENT, expenses__has_bill=False).exists())
        self.assertTrue(self.client.login(username="rohit", password="pw-of-the-example"))
        self.assertEqual(django_mail.outbox, [])
        self.assertFalse(Mail.objects.filter(sent_at__isnull=True).exists())
        self.assertTrue(logins.is_limited(User.objects.get(username="rohit")))
        with self.assertRaises(CommandError):
            run("seed_travel", "--example", "--password", "x")


class ServerTests(TestCase):
    def read(self, *path):
        with open(os.path.join(settings.BASE_DIR, *path), encoding="utf-8") as handle:
            return handle.read()

    def test_bills_are_denied_by_the_web_server_and_by_the_site(self):
        for name in ("prod.conf", "uat.conf"):
            text = self.read("deploy", "nginx", name)
            self.assertRegex(text, r"location \^~ /media/travel_ \{\s+deny all;\s+return 403;")
            self.assertLess(text.index("/media/travel_"), text.index("location /media/ {"))
        self.assertIn(self.client.get("/media/travel_bills/2027-01/x.jpg").status_code, (403, 404))

    def test_the_cron_script_runs_the_job(self):
        text = self.read("deploy", "TRAVEL_REMINDERS.sh")
        self.assertRegex(text, r"manage\.py run_job travel_reminders --trigger cron")
        self.assertTrue(re.search(r"^#\*/30 7-21 \* \* \* bash /srv/Shelter/deploy/TRAVEL_REMINDERS\.sh$", text, re.M))
