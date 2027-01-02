"""Rates and works from Excel: the whole file or nothing, and a clear sentence for every wrong row."""

import datetime
import io

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile

from appraisal.services.excel import SheetProblem
from travel import constants as c
from travel.models import Person, Place, Rate, Work
from travel.services import rates_excel, typed
from travel.services.rates_excel import RATES, WORKS
from travel.tests.support import Case


def sheet(kind, rows, heads=None):
    """An uploaded file with these rows under the headings of the template."""
    book = openpyxl.load_workbook(io.BytesIO(rates_excel.template(kind)))
    page = book[rates_excel.SHEETS[kind]]
    if heads:
        page.delete_rows(1)
        page.append(heads)
    for row in rows:
        page.append(row)
    out = io.BytesIO()
    book.save(out)
    return SimpleUploadedFile("rates.xlsx", out.getvalue())


class FileTests(Case):
    def plan(self, kind, rows, **more):
        return rates_excel.check(kind, rates_excel.read(kind, sheet(kind, rows, **more)), self.as_("gauri"))

    def codes(self, kind, rows):
        return [entry["problem"].code if entry["problem"] else entry["action"] for entry in self.plan(kind, rows)]

    def test_good_rates(self):
        day, before = datetime.date(2027, 4, 1), Rate.objects.count()
        rows = [["DA", "Nagpur", None, None, None, None, 600, day], ["daily money (da)", "नागपूर", None, None, "gis", None, "₹1,650.50", "1/4/2027"],
                ["DA", None, None, None, None, "rohit example", 700, "2027-04-01"], ["Fare", "Nagpur", "Pune", "Bus", None, None, 900, "1.4.2027"],
                ["Fare", "Sangli", "Pune", None, None, None, 500, day], ["Local", "Sangli", None, None, None, None, 200, day],
                ["DA", "Nagpur", None, None, None, None, 500, datetime.date(2020, 1, 1)]]
        plan = self.plan(RATES, rows)
        self.assertEqual([entry["action"] for entry in plan], ["add"] * 6 + ["same"])
        self.assertEqual(plan[4]["new"], ["Sangli"])
        self.assertEqual((Rate.objects.count(), Place.objects.filter(name="Sangli").exists()), (before, False), "a check saves nothing")
        read = rates_excel.read(RATES, sheet(RATES, rows))
        self.assertEqual(rates_excel.save(RATES, read, self.as_("gauri")), (6, 0))
        self.assertEqual(Rate.objects.count(), before + 6)
        found = Rate.objects.get(team__name="GIS", starts=day)
        self.assertEqual((found.place, str(found.amount), found.added_by), (self.nagpur, "1650.50", "gauri"))
        self.assertEqual(Rate.objects.get(mode="bus").origin, self.pune)

    def test_every_wrong_row_says_what_is_wrong(self):
        Person.objects.create(name="Kavya Example")
        day = "2027-04-01"
        rows = [(["Taxi", "Nagpur", None, None, None, None, 5, day], "of_kind"), (["DA", "Nagpur", None, None, None, None, "five", day], "amount"),
                (["DA", "Nagpur", None, None, None, None, -5, day], "amount"), (["DA", "Nagpur", None, None, None, None, 5, "soon"], "of_day"),
                (["DA", "Nagpur", None, None, None, None, 5, None], "of_day"), (["DA", "Nagpur", None, None, "Kitchen", None, 5, day], "of_no_team"),
                (["DA", "Nagpur", None, None, None, "Nobody Example", 5, day], "of_no_person"), (["DA", "Nagpur", None, None, None, "Kavya Example", 5, day], "of_two_people"),
                (["DA", "Nagpur", None, None, "GIS", "Rohit Example", 5, day], "of_one_owner"), (["DA", None, None, None, None, "Gauri Example", 5, day], "of_own_rate"),
                (["DA", "Nagpur", "Pune", None, None, None, 5, day], "of_only_fare"), (["Local", "Nagpur", None, None, "GIS", None, 5, day], "of_only_da"),
                (["Fare", "Nagpur", None, None, None, None, 5, day], "of_two_cities"), (["Fare", "Nagpur", "nagpur", None, None, None, 5, day], "of_two_cities"),
                (["Fare", "Nagpur", "Pune", "Camel", None, None, 5, day], "of_mode"), (["DA", "Nagpur", None, None, None, None, 999, "2020-01-01"], "of_rate_there"),
                (["Fare", "Pune", "Nagpur", "Train", None, None, 999, "2020-01-01"], "of_rate_there"), (["DA", "x" * 61, None, None, None, None, 5, day], "of_long")]
        self.assertEqual(self.codes(RATES, [row for row, _ in rows]), [code for _, code in rows])
        good = ["DA", "Nagpur", None, None, None, None, 600, day]
        self.assertEqual(self.codes(RATES, [good, good]), ["add", "of_row_twice"])
        self.assertEqual(self.codes(RATES, [good, good[:6] + [601, day]]), ["add", "of_rate_there"])

    def test_one_wrong_row_and_nothing_is_saved(self):
        before = Rate.objects.count()
        rows = rates_excel.read(RATES, sheet(RATES, [["DA", "Sangli", None, None, None, None, 600, "2027-04-01"], ["DA", "Nagpur", None, None, None, None, "x", "2027-04-01"]]))
        self.refused("of_file_changed", rates_excel.save, RATES, rows, self.as_("gauri"))
        self.assertEqual((Rate.objects.count(), Place.objects.filter(name="Sangli").exists()), (before, False))

    def test_files_that_are_none(self):
        for upload in (None, SimpleUploadedFile("rates.xlsx", b"no excel"), SimpleUploadedFile("rates.csv", b"DA,1"), SimpleUploadedFile("rates.xls", b"no excel"),
                       sheet(RATES, []), sheet(RATES, [[1, 2]], heads=["Kind", "Amount"])):
            with self.assertRaises(SheetProblem):
                rates_excel.read(RATES, upload)

    def test_merged_cells_are_refused(self):
        """A city written once over three rows would read as a rate for every city in the other two."""
        rows = [["DA", "Nagpur", None, None, "GIS", None, 550, "2027-04-01"], ["DA", None, None, None, None, None, 500, "2027-04-01"]]
        book = openpyxl.load_workbook(sheet(RATES, rows))
        book.worksheets[0].merge_cells("B2:B3")
        out = io.BytesIO()
        book.save(out)
        with self.assertRaisesMessage(SheetProblem, "B2:B3"):
            rates_excel.read(RATES, SimpleUploadedFile("rates.xlsx", out.getvalue()))

    def test_a_formula_is_never_kept_as_one(self):
        Place.objects.create(name="=1+1")
        book = openpyxl.load_workbook(io.BytesIO(rates_excel.template(RATES)))
        self.assertEqual({cell.data_type for row in book["Names"].iter_rows() for cell in row if cell.value}, {"s"})
        self.assertEqual(self.codes(RATES, [["DA", "Nagpur", None, None, None, None, "=2+3", "2027-04-01"]]), ["amount"])

    def test_works(self):
        rows = [["house numbering", "", "New Project", "Example Donor B", "no"], ["Survey", "सर्वे", "Example Project", "", ""],
                ["Toilets", "", "", "", "maybe"], ["", "x", "", "", ""]]
        self.assertEqual(self.codes(WORKS, rows), ["change", "add", "of_yes_no", "of_name"])
        rates_excel.save(WORKS, rates_excel.read(WORKS, sheet(WORKS, rows[:2])), self.as_("gauri"))
        work = Work.objects.get(pk=self.work.pk)
        self.assertEqual((work.name, work.name_mr, work.project, work.donor, work.is_active), ("House numbering", "", "New Project", "Example Donor B", False))
        self.assertEqual(self.codes(WORKS, rows[:2]), ["same", "same"])
        only = self.plan(WORKS, [["Survey", "Other Project"]], heads=["Work", "Project"])
        self.assertEqual(only[0]["action"], "change")
        rates_excel.save(WORKS, rates_excel.read(WORKS, sheet(WORKS, [["Survey", "Other Project"]], heads=["Work", "Project"])), self.as_("gauri"))
        self.assertEqual(Work.objects.get(name="Survey").name_mr, "सर्वे", "what has no column stays")


class TypedTests(Case):
    def test_amounts(self):
        for text, amount in (("1200", "1200"), ("₹ 1,23,456.50", "123456.50"), ("Rs. 75", "75"), ("१२३", "123"), ("0", "0"), ("rs 1,200/-", "1200"), ("INR 1,00,000", "100000")):
            self.assertEqual(str(typed.amount(text)), amount)
        for text in ("", None, "12.345", "-1", "1e5", "NaN", "Infinity", "12 apples", "99999999999", "0x10", "450,50", "1.250,00", "1,2"):
            self.refused("amount", typed.amount, text)

    def test_days(self):
        for text in ("2027-01-31", "31-1-2027", "31/01/2027", " 31.1.2027 "):
            self.assertEqual(typed.day(text), datetime.date(2027, 1, 31))
        self.assertEqual(typed.day("", self.today), self.today)
        for text in ("", "31/2/2027", "1/31/2027", "1/1/1999", "2027", "tomorrow", "31/1/27"):
            self.refused("of_day", typed.day, text)

    def test_numbers(self):
        self.assertEqual([typed.number(text) for text in ("12", "", None, "-1", "x", "1" * 10, "1.5")], [12, 0, 0, 0, 0, 0, 0])


class UsedTests(Case):
    def rate(self, **more):
        return Rate.objects.get(**more)

    def test_a_rate_that_a_trip_may_have_used_stays(self):
        unused = Rate.objects.create(kind=c.DA, place=self.nagpur, amount=777, starts=self.today)
        other = Rate.objects.create(kind=c.LOCAL, place=self.thane, amount=300, starts=datetime.date(2020, 1, 1))
        self.request()
        for more in ({"amount": 500}, {"amount": 550}, {"kind": c.FARE}, {"amount": 350}):
            self.refused("of_rate_used", rates_excel.remove, self.rate(**more))
        rates_excel.remove(unused)
        rates_excel.remove(other)
        rates_excel.remove(self.rate(amount=400))      # for every city, and nobody got it
        self.assertEqual(Rate.objects.count(), 4)

    def test_an_older_trip_keeps_its_rate(self):
        trip = self.request(days=4)
        rates_excel.newer(self.rate(amount=550), typed.amount("900"), self.today - datetime.timedelta(days=30), self.as_("gauri"))
        self.assertEqual(trip.travellers.get(person=self.people["kavya"]).rate, 550)
        self.refused("of_later_day", rates_excel.newer, self.rate(amount=550), typed.amount("901"), datetime.date(2020, 1, 1), self.as_("gauri"))
