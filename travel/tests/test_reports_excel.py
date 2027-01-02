"""The Excel files: they open again, every formula comes to the number of the page, and no text ever becomes a formula."""

import datetime
import re
from decimal import Decimal
from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, range_boundaries

from travel import constants as c
from travel import words
from travel.models import Expense, Trip, Work
from travel.services import reports, reports_excel, settling, trip_excel, trips
from travel.services.money import totals
from travel.services.report_pieces import EXPENSE_DAY, Filters
from travel.services.reports import Reports
from travel.services.reports_excel import HEAD
from travel.tests.test_reports import Trips

BLUE = "008FB8EE"


def near(one, other):
    return abs(float(one) - float(other)) < .005


def same_word(cell, asked):
    return cell.casefold() == asked.casefold() if isinstance(cell, str) and isinstance(asked, str) else cell == asked


class Sheets:
    """A small calculator for the formulas that are used: SUM, SUMIFS, + and -, and cells of other sheets."""

    def __init__(self, content):
        self.book, self.saved = load_workbook(BytesIO(content)), load_workbook(BytesIO(content), data_only=True)

    def cells(self, sheet, text):
        name, _, cells = text.rpartition("!")
        sheet = self.book[name[1:-1].replace("''", "'")] if name else sheet
        left, top, right, bottom = range_boundaries(cells.replace("$", ""))
        return [(sheet, sheet.cell(row, column)) for row in range(top, bottom + 1) for column in range(left, right + 1)]

    def value(self, sheet, cell):
        return self.work_out(sheet, cell.value[1:]) if cell.data_type == "f" else cell.value

    def work_out(self, sheet, text):
        total = 0
        for sign, part in re.findall(r"""([+-]?)((?:SUM(?:IFS)?\((?:[^()"']|"(?:[^"]|"")*"|'(?:[^']|'')*')*\))|(?:'(?:[^']|'')*'!)?\$?[A-Z]+\$?\d+|\d+)""", text):
            total += (-1 if sign == "-" else 1) * self.part(sheet, part)
        return total

    def part(self, sheet, text):
        if text.isdigit():
            return int(text)
        if not text.startswith("SUM"):
            return self.value(*self.cells(sheet, text)[0]) or 0
        name, inside = text[:-1].split("(", 1)
        asked = re.findall(r'''((?:'(?:[^']|'')*'!)?[$A-Z0-9:]+|"(?:[^"]|"")*")''', inside)
        values = [self.value(*one) or 0 for one in self.cells(sheet, asked[0])]
        if name == "SUM":
            return sum(values)
        keep = [True] * len(values)
        for cells, word in zip(asked[1::2], asked[2::2]):
            word = word[1:-1].replace('""', '"') if word.startswith('"') else self.value(*self.cells(sheet, word)[0])
            keep = [one and same_word(cell.value, word) for one, (_, cell) in zip(keep, self.cells(sheet, cells))]
        return sum(value for value, one in zip(values, keep) if one)

    def check(self, test):
        """Every formula comes to what is saved beside it. Returns how many there are."""
        count = 0
        for sheet in self.book:
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.data_type == "f":
                        count += 1
                        test.assertRegex(re.sub(r"'(?:[^']|'')*'|\"[^\"]*\"", "", cell.value), r"^=[-+A-Z0-9$:,!()]+$")
                        test.assertTrue(set(re.findall(r"([A-Z]+)\(", re.sub(r"'(?:[^']|'')*'", "", cell.value))) <= {"SUM", "SUMIFS"})
                        saved = self.saved[sheet.title][cell.coordinate].value
                        test.assertTrue(near(self.work_out(sheet, cell.value[1:]), saved), (sheet.title, cell.coordinate, cell.value, saved))
        return count


class Books(Trips):
    def book(self, kind, language=words.ENGLISH, **more):
        name, content = reports_excel.book(Filters(picked=True, **more), kind, language, "Gauri Example")
        self.assertRegex(name, r"^travel-[a-z]+-[0-9a-z-]+\.xlsx$")
        return Sheets(content)

    def same_as_the_page(self, found, filters, kinds, language):
        report = Reports(filters, language)
        for kind in kinds:
            for table in report.table(kind):
                sheet = found.saved[table.title[:31]]
                self.assertEqual([cell.value for cell in sheet[HEAD]], [column.title for column in table.columns])
                for number, row in enumerate(table.rows, HEAD + 1):
                    for place, column in enumerate(table.columns, 1):
                        value, cell = row.values.get(column.code), sheet.cell(number, place)
                        if column.kind == reports.MONEY and value is not None:
                            self.assertTrue(near(value, cell.value), (table.code, cell.coordinate, value, cell.value))
                        elif column.kind in (reports.DAY, reports.MONTH) and value:
                            self.assertEqual(cell.value.date(), value)
                        else:
                            self.assertEqual(cell.value, value if value != "" else None)
                for number, total in enumerate(table.totals, HEAD + max(len(table.rows), 1) + 1):
                    for place, column in enumerate(table.columns, 1):
                        if column.total and place > 1:
                            self.assertTrue(near(sheet.cell(number, place).value, table.sum(column.code, total)))

    def test_the_book_with_everything(self):
        self.many(40)
        for language, more in ((words.ENGLISH, {"waiting": True}), (words.MARATHI, {"by": EXPENSE_DAY}), (words.ENGLISH, {"person": self.people["rohit"].pk, "waiting": True})):
            found = self.book(reports.ALL, language, **more)
            self.assertGreater(found.check(self), 150)
            self.same_as_the_page(found, Filters(picked=True, **more), reports.KINDS, language)
            self.assertIn(words.words(language)["rp_k_summary"], found.book.sheetnames[0])

    def test_each_report_by_itself_and_without_any_trip(self):
        for count in (0, 15):
            self.many(count)
            for kind in reports.KINDS:
                for language in (words.ENGLISH, words.MARATHI):
                    found = self.book(kind, language, waiting=True)
                    self.assertGreater(found.check(self), 0)
                    self.same_as_the_page(found, Filters(picked=True, waiting=True), [kind], language)
            self.assertGreater(self.book(reports.ALL).check(self), 0)

    def test_the_look_of_a_sheet(self):
        self.many(8)
        for sheet in self.book(reports.ALL, waiting=True).book:
            self.assertEqual((sheet.page_setup.orientation, sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight, sheet.sheet_properties.pageSetUpPr.fitToPage), ("landscape", 1, 1 if sheet.title == "Summary" else 0, True))
            self.assertEqual(sheet.cell(HEAD, 1).fill.fgColor.rgb, BLUE)
            self.assertEqual(sheet.cell(HEAD, 1).font.color.rgb, "002B2B2B")
            self.assertEqual((sheet.cell(HEAD, 1).border.left.style, sheet.cell(HEAD, 1).border.top.style), ("medium", "medium"))
            for row in sheet.iter_rows(min_row=HEAD, max_row=min(sheet.max_row, 30)):
                for cell in row:
                    if cell.value is not None:
                        self.assertTrue(all(getattr(cell.border, side).style for side in ("left", "right", "top", "bottom")), cell.coordinate)
            if sheet.title != "Summary":
                self.assertEqual((sheet.freeze_panes, sheet.print_title_rows), ("B5", "$1:$4"))
                self.assertTrue(sheet.auto_filter.ref.startswith("A4:"))
            for row in range(HEAD, sheet.max_row + 1):
                if sheet.cell(row, 1).value:
                    self.assertGreaterEqual(sheet.row_dimensions[row].height, 22)

    def test_text_never_becomes_a_formula(self):
        bad = ["=1+1", "+1+1", "-2+3", "@SUM(A1)", "=HYPERLINK(\"http://x\",\"y\")", "=cmd|' /C calc'!A0"]
        trip = self.checked()
        Work.objects.filter(pk=trip.work_id).update(project=bad[0], donor=bad[4], name=bad[3])
        for one, text in zip(Expense.objects.filter(trip=trip), bad):
            Expense.objects.filter(pk=one.pk).update(what="", what_text=text, reason="other", reason_text=text, state=c.REFUSED, note=text)
        self.people["kavya"].name = bad[1]
        self.people["kavya"].designation = bad[5]
        self.people["kavya"].save()
        Trip.objects.filter(pk=trip.pk).update(purpose=bad[2])
        for content in (reports_excel.book(Filters(picked=True), reports.ALL, words.ENGLISH, bad[0])[1], trip_excel.book(self.fresh(trip), words.ENGLISH)[1]):
            found, seen = Sheets(content), set()
            found.check(self)
            for sheet in found.book:
                for row in sheet.iter_rows():
                    for cell in row:
                        if cell.value in bad:
                            seen.add(cell.value)
                            self.assertTrue(cell.quotePrefix, cell.coordinate)
            self.assertGreaterEqual(len(seen), 4)
            self.assertNotIn(b"<f>1+1", self.unpacked(content))
            self.assertNotIn(b"<f>HYPERLINK", self.unpacked(content))

    @staticmethod
    def unpacked(content):
        import zipfile

        with zipfile.ZipFile(BytesIO(content)) as file:
            return b"".join(file.read(name) for name in file.namelist())

    def test_names_that_excel_would_read_as_something_else(self):
        for text, right in (("Mapping", True), ("नकाशा", True), ("=1", False), (">5", False), ("2027", False), ("May 2027", False), ("Any*", False), ("True", False), ("", False)):
            self.assertEqual(reports_excel.can_be_asked(text), right, text)
        trip = self.checked()
        for name in ("Any*", "May 2027", "12"):
            Work.objects.filter(pk=trip.work_id).update(project=name)
            found = self.book(reports.ALL)
            found.check(self)
            self.assertEqual(found.book["Projects"]["D5"].data_type, "n")

    def test_amounts_are_in_indian_groups(self):
        self.assertIn('[>=100000]"₹"##\\,##\\,##0.00', reports_excel.rupees(Decimal("250000")))
        self.assertEqual(reports_excel.rupees(Decimal("-250000")), '"₹"##\\,##\\,##0.00;-"₹"##\\,##\\,##0.00')


class OneTrip(Trips):
    def address(self, trip):
        return reverse("travel:trip_excel", kwargs={"key": trip.key})

    def test_who_may_have_it(self):
        trip = self.checked()
        for key, right in (("kavya", 200), ("rohit", 200), ("deepak", 200), ("bharat", 200), ("gauri", 200), ("asha", 200), ("meena", 404)):
            self.sign_in(key)
            answer = self.client.get(self.address(trip))
            self.assertEqual(answer.status_code, right, key)
        self.sign_in("kavya")
        answer = self.client.get(self.address(trip))
        self.assertEqual((answer["Cache-Control"], answer["Content-Disposition"]), ("no-store, private", 'attachment; filename="{}.xlsx"'.format(trip.number)))
        self.client.logout()
        self.assertEqual(self.client.get(self.address(trip)).status_code, 302)

    def test_the_sums_are_those_of_the_trip(self):
        made = self.many(25) + [self.request()]
        for trip in made:
            for language in (words.ENGLISH, words.MARATHI):
                found, sums, w = Sheets(trip_excel.book(trip, language)[1]), totals(trip), words.words(language)
                self.assertGreater(found.check(self), 5)
                sheet = found.saved.worksheets[0]
                figures = {row[0].value: row[15].value for row in sheet.iter_rows() if row[0].value and isinstance(row[15].value, (int, float))}
                for name, value in (("rp_t_total_a", sums.paid), ("rp_t_total_b", sums.spent), ("rp_t_balance", sums.balance), ("rp_t_open", sums.open)):
                    self.assertTrue(near(figures[w[name]], value), (trip.state, name, figures[w[name]], value))

    def test_it_says_everything_of_the_trip(self):
        trip = self.paid()
        self.spend(trip, amount=180, has_bill=False, proof=c.SHOT)
        self.spend(trip, by="rohit", amount="99.50", head=c.PRINT)
        row = trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 2000)
        trips.answer_handover(self.as_("rohit"), trip, row.pk, True)
        trip = self.checked(self.sent(trip), refuse=(2,))
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, totals(trip).open, self.today, c.UPI, "U7")
        settling.correct(self.as_("gauri"), trip, self.people["rohit"], c.LOCAL, 20, self.today, "Came later")
        sheet = Sheets(trip_excel.book(self.fresh(trip), words.ENGLISH)[1]).saved.worksheets[0]
        cells = {str(cell.value): cell for row in sheet.iter_rows() for cell in row if cell.value is not None}
        for text in ("Kavya Example", "Staff", "Pune to Nagpur", "Example Project", "Example Donor A", "DA, 4 days at ₹550", "No bill", "Came later", "Signature of staff", "UPI, U7",
                     "Rejected: Not for this trip") + tuple(name for _, name in c.HEADS):
            self.assertIn(text, cells)
        self.assertEqual(cells["No bill"].fill.fgColor.rgb, "00FDF4D1")
        self.assertEqual(cells["Hotel / Stay"].fill.fgColor.rgb, BLUE)
        line = cells["No bill"].row
        self.assertEqual((sheet.cell(line, 9).value, sheet.cell(line, 16).value, sheet.cell(line + 1, 17).value), (180, 180, 99.5))
        self.assertEqual(get_column_letter(sheet.max_column), "R")

    def test_a_year_old_trip_has_its_year(self):
        trip = self.trip(state=c.CLOSED, start=datetime.date(2026, 4, 2))
        sheet = Sheets(trip_excel.book(trip, words.ENGLISH)[1]).saved.worksheets[0]
        self.assertTrue(any("2 Apr 2026" in str(cell.value) for row in sheet.iter_rows(max_row=12) for cell in row))
