"""What keeps the site healthy: files of removed bills go, half files do not stay, the page of accounts stays quick, and a server
that has the code but not yet the tables still opens its admin."""

import datetime
import os
from unittest import mock

from django.contrib.auth.models import User
from django.db import ProgrammingError, connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from notification.models import JobRun
from notification.services import execute
from travel.models import Access, BillFile, Expense
from travel.services import bills, expenses
from travel.tests.support import MEDIA, ONE, Case, photo

LONG_AGO = datetime.timedelta(days=bills.REMOVED_DAYS + 1)


def files():
    return sorted(name for _, _, names in os.walk(os.path.join(MEDIA, bills.FOLDER)) for name in names)


class RemovedFilesTests(Case):
    def setUp(self):
        super().setUp()
        self.trip = self.paid()
        self.stays, self.goes = self.spend(self.trip, amount=100), self.spend(self.trip, amount=200)

    def run_job(self):
        execute.execute("travel_reminders", handle_sigterm=False)
        return JobRun.objects.latest("pk").steps.get(name="removed_files")

    def test_a_removed_expense_loses_its_file_after_thirty_days_and_not_before(self):
        row, other = self.goes.files.get(), self.stays.files.get()
        bills._small(row)
        self.assertEqual(len(files()), 3)
        expenses.remove(self.as_("kavya"), self.goes, self.goes.version)
        self.run_job()
        self.assertEqual(len(files()), 3, "removed today")
        Expense.objects.filter(pk=self.goes.pk).update(removed_at=timezone.now() - LONG_AGO)
        for _ in range(2):      # nothing is left for the second run
            self.assertEqual(self.run_job().status, "success")
            self.assertEqual(files(), [os.path.basename(other.path)])
        row.refresh_from_db()
        self.assertEqual((row.path, bool(row.print_mark)), ("", True))

    def test_a_photo_taken_out_of_an_expense_goes_too(self):
        BillFile.objects.filter(expense=self.goes).update(removed_at=timezone.now() - LONG_AGO)
        self.assertEqual(bills.delete_removed(), (1, 0))
        self.assertEqual(bills.delete_removed(), (0, 0))

    def test_what_the_disk_refuses_is_tried_again(self):
        BillFile.objects.filter(expense=self.goes).update(removed_at=timezone.now() - LONG_AGO)
        with mock.patch.object(bills.os, "remove", side_effect=PermissionError):
            self.assertEqual(bills.delete_removed(), (0, 1))
        self.assertEqual(bills.delete_removed(), (1, 0))

    def test_a_full_disk_leaves_no_half_file(self):
        def full(path, mode):
            with open(path, mode) as handle:
                handle.write(b"half")
            raise OSError(28, "No space left on device")
        before = files()
        with mock.patch.object(bills, "open", full, create=True), self.assertRaises(OSError):
            self.spend(self.trip, amount=300, photos=[photo()])
        self.assertEqual(files(), before)
        self.assertEqual(self.trip.expenses.count(), 2)


class AccountsPageTests(Case):
    def queries(self):
        with CaptureQueriesContext(connection) as found:
            self.assertEqual(self.client.get(reverse("travel:accounts")).status_code, 200)
        return len(found)

    def test_more_trips_on_the_way_cost_hardly_more_queries(self):
        self.paid()
        self.sign_in("gauri")
        few = self.queries()
        for place in range(1, 5):
            self.sent(start=self.today - ONE * (4 + 5 * place), amount=9000)
        self.assertLess(self.queries() - few, 12)


class NotMigratedTests(Case):
    """The code is there and the tables of travel are not yet."""

    def test_admin_opens_without_the_table(self):
        self.client.force_login(User.objects.create_superuser("root", "root@example.org", "pw-of-the-site"))
        addresses = [reverse("admin:index"), reverse("admin:auth_user_change", args=[self.people["kavya"].user.pk])]
        with mock.patch.object(Access.objects, "filter", side_effect=ProgrammingError):
            for address in addresses:
                self.assertEqual(self.client.get(address).status_code, 200, address)
