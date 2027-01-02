"""The reports as Excel: one report, or the book with every sheet. Book, below, is also what the Excel of one trip is made with.

Totals are formulas (SUM and SUMIFS), so they stay right when accounts corrects a line in the file. Each formula is saved with
its result, because phones and mail programs show a file without working it out. Text is always written as text, also when it
starts with = + - or @.
"""

import math
import re
import zipfile
from copy import copy
from io import BytesIO

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from travel import words
from travel.services import reports as numbers
from travel.services.report_pieces import AS_ON, OPEN_KINDS
from travel.services.reports import COUNT, DAY, MONEY, MONTH, TEXT

GREY, BLUE, YELLOW, INK, WHITE = "545454", "8FB8EE", "F5C518", "2B2B2B", "FFFFFF"
NO_BILL, TOTAL, OFF = "FDF4D1", "ECECEC", "ECECEC"
LINE, EDGE = Side(style="thin", color="A9ADB2"), Side(style="medium", color=GREY)
RUPEES = '[>=10000000]"₹"##\\,##\\,##\\,##0.00;[>=100000]"₹"##\\,##\\,##0.00;"₹"##,##0.00'
FORMATS = {COUNT: "0", DAY: "d mmm yyyy", MONTH: "mmm yyyy", TEXT: "@"}
WIDTHS = {MONEY: 15, COUNT: 10, DAY: 14, MONTH: 12, TEXT: 20}
HEAD = 4                                       # the row with the headings; the lines start below it
RESULT = re.compile(r'(<c r="([A-Z]+\d+)"[^>]*><f>[^<]*</f>)<v\s*(?:/>|></v>)')   # a formula, and the empty place behind it
MONTH_NAME = re.compile(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)


def rupees(value):
    """Indian groups. A number format has room for two limits only, so an amount below zero gets one of its own size."""
    if not value or value > 0:
        return RUPEES
    groups = "##,##0.00" if value > -100000 else "##\\,##\\,##0.00" if value > -10000000 else "##\\,##\\,##\\,##0.00"
    return '"₹"{0};-"₹"{0}'.format(groups)


def clean(text):
    return ILLEGAL_CHARACTERS_RE.sub("", str(text))[:32000]


def quoted(text):
    return '"{}"'.format(str(text).replace('"', '""'))


def can_be_asked(text):
    """False for a word that SUMIFS would read as a sign, a number, a date or a pattern and not as itself."""
    special = re.search(r"[*?~]", text) or MONTH_NAME.match(text) or text.casefold() in ("true", "false")
    return text[:1].isalpha() and not special and len(text) < 250


class Book:
    def __init__(self):
        self.book = Workbook()
        self.book.remove(self.book.active)
        self.looks, self.results = {}, {}

    def sheet(self, title, widths, tab=BLUE, landscape=True):
        sheet = self.book.create_sheet(re.sub(r"[\[\]:*?/\\]", " ", clean(title))[:31])
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.tabColor = tab
        sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        sheet.page_setup.orientation = "landscape" if landscape else "portrait"
        sheet.page_setup.paperSize, sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 9, 1, 0
        sheet.page_margins.left = sheet.page_margins.right = .35
        sheet.page_margins.top, sheet.page_margins.bottom, sheet.page_margins.footer = .45, .7, .3
        sheet.oddFooter.center.text = "&P / &N"
        for place, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(place)].width = width
        self.results[sheet.title] = {}
        return sheet

    def put(self, sheet, row, column, value, kind=TEXT, bold=False, fill="", color=INK, size=10, side="", lines=True, result=None):
        """One cell. result: what a formula comes to; then value is the formula."""
        cell = sheet.cell(row, column)
        if result is not None:
            cell.value = value
            self.results[sheet.title][cell.coordinate] = result
        elif value is not None and kind == TEXT:
            cell.value = clean(value)
            cell.data_type = "s"
        elif value is not None:
            cell.value = value
        shown = rupees(value if result is None else result) if kind == MONEY else FORMATS[kind]
        look = (shown, bold, fill, color, size, side or ("right" if kind in (MONEY, COUNT) else "left"), lines)
        if look not in self.looks:
            self.looks[look] = self._look(cell, look)
        cell._style = self.looks[look]
        return cell

    @staticmethod
    def _look(cell, look):
        shown, bold, fill, color, size, side, lines = look
        cell.number_format = shown
        cell.font = Font(name="Arial", size=size, bold=bold, color=color)
        cell.alignment = Alignment(horizontal=side, vertical="center", wrap_text=True, indent=0 if side == "center" else 1)
        if fill:
            cell.fill = PatternFill("solid", fgColor=fill)
        if lines:
            cell.border = Border(left=LINE, right=LINE, top=LINE, bottom=LINE)
        cell.quotePrefix = shown == FORMATS[TEXT]    # stays text when somebody edits the cell
        return cell._style

    def high(self, sheet, row, texts, least=22):
        """Height for the cell with the most lines. texts: [(text, width of its column)]."""
        lines = max([sum(int(math.ceil(max(len(part), 1) / max(width - 3.0, 1))) for part in str(text).split("\n")) for text, width in texts if text] or [1])
        sheet.row_dimensions[row].height = min(max(least, 14 * lines + 8), 400)

    def frame(self, sheet, top, bottom, right, left=1):
        """A full border around a table."""
        for row in range(top, bottom + 1):
            for column in {left, right} if top < row < bottom else range(left, right + 1):
                cell = sheet.cell(row, column)
                edges = [EDGE if outer else LINE for outer in (column == left, column == right, row == top, row == bottom)]
                look = (tuple(cell._style),) + tuple(side.style for side in edges)
                if look not in self.looks:
                    cell._style = copy(cell._style)     # cells of one look share it
                    cell.border = Border(*edges)
                    self.looks[look] = cell._style
                cell._style = self.looks[look]

    def band(self, sheet, title, note, width):
        """Name of the sheet, and what is in it."""
        for row, text, size, bold in ((1, title, 15, True), (2, note, 10, False)):
            for column in range(1, width + 1):
                self.put(sheet, row, column, text if column == 1 else None, bold=bold, fill=GREY, color=WHITE, size=size, lines=False)
            sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=width)
        for column in range(1, width + 1):
            self.put(sheet, 3, column, None, fill=YELLOW, lines=False)
        sheet.row_dimensions[1].height, sheet.row_dimensions[3].height = 30, 4
        self.high(sheet, 2, [(note, sum(sheet.column_dimensions[get_column_letter(place)].width for place in range(1, width + 1)))], 24)

    def saved(self):
        """The file, with the result of every formula beside it."""
        raw, out = BytesIO(), BytesIO()
        self.book.save(raw)
        with zipfile.ZipFile(raw) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
            for name in old.namelist():
                content, number = old.read(name), re.match(r"xl/worksheets/sheet(\d+)\.xml$", name)
                if number:
                    results = self.results[self.book.worksheets[int(number.group(1)) - 1].title]
                    content = RESULT.sub(lambda found: "{}<v>{}</v>".format(found.group(1), results[found.group(2)]), content.decode("utf-8")).encode("utf-8")
                new.writestr(name, content)
        return out.getvalue()


def sheet_name(sheet):
    return "'{}'".format(sheet.title.replace("'", "''"))


class Report:
    """Writes the tables of some reports into a Book."""

    def __init__(self, filters, language, kinds, everything=False):
        self.language, self.filters, self.w = words.known(language), filters, words.words(language)
        self.found = numbers.Reports(filters, language)
        self.book = Book()
        self.tables = [(kind, table) for kind in kinds for table in self.found.table(kind)]
        if everything:
            self.tables.append(("expenses", self.found.shares()))
        self.sheets = {}

    def about(self, kind):
        """What is in a sheet, in words."""
        picked = [numbers.dates_in_words(self.filters, self.language, kind)] + numbers.picked_in_words(self.filters, self.language)
        return " ".join([" · ".join(picked) + "."] + numbers.notes(self.filters, kind, self.language))

    def make(self):
        """All sheets first, so that a formula can ask any of them."""
        for kind, table in self.tables:
            widths = [max(column.wide or WIDTHS[column.kind], self._widest(table, column)) for column in table.columns]
            self.sheets[table.code] = self.book.sheet(table.title, widths, YELLOW if kind in OPEN_KINDS + ("nobill",) else BLUE)
        for kind, table in self.tables:
            self._fill(self.sheets[table.code], table, self.about(kind) + (" " + table.note if table.note else ""))

    @staticmethod
    def _widest(table, column):
        """An amount is never shown as ####."""
        return len(words.rupees(table.sum(column.code))) + 7 if column.kind == MONEY and column.total else 0

    @staticmethod
    def last_row(table):
        return HEAD + max(len(table.rows), 1)

    def letter(self, table, code):
        return get_column_letter([column.code for column in table.columns].index(code) + 1)

    def lines_of(self, table, code, other=False):
        """The cells of one column: O5:O99, with the name of the sheet when another sheet asks."""
        letter = self.letter(table, code)
        cells = "${0}${1}:${0}${2}".format(letter, HEAD + 1, self.last_row(table))
        return "{}!{}".format(sheet_name(self.sheets[table.code]), cells) if other else cells

    def _asked(self, table, column, row, number):
        """The SUMIFS that gives this cell from the full list, or None where the list is not in this book."""
        sheet, amount, where = column.source or ("", "", {})
        source = next((one for _, one in self.tables if one.code == sheet), None)
        if source is None or source is table:
            return None
        asked = []
        for name, word in where.items():
            own = word[1:] if word.startswith("@") else ""
            value = row.values[own] if own else word
            if isinstance(value, str) and not can_be_asked(value):
                return None
            asked += [self.lines_of(source, name, True), "${}{}".format(self.letter(table, own), number) if own else quoted(word)]
        return "=SUMIFS({})".format(",".join([self.lines_of(source, amount, True)] + asked))

    def _fill(self, sheet, table, note):
        put, width, last = self.book.put, len(table.columns), self.last_row(table)
        wide = [sheet.column_dimensions[get_column_letter(place)].width for place in range(1, width + 1)]
        self.book.band(sheet, table.title, note, width)
        for place, column in enumerate(table.columns, 1):
            put(sheet, HEAD, place, column.title, bold=True, fill=BLUE, side="right" if column.kind in (MONEY, COUNT) else "left")
        self.book.high(sheet, HEAD, [(column.title, one - 4) for column, one in zip(table.columns, wide)], 34)
        for number, row in enumerate(table.rows, HEAD + 1):
            fill = {"nb": NO_BILL, "off": OFF}.get(row.mark, "")
            for place, column in enumerate(table.columns, 1):
                value = row.values.get(column.code)
                formula = self._asked(table, column, row, number)
                put(sheet, number, place, formula or value, column.kind, bold=place == 1, fill=fill, result=value if formula else None)
            self.book.high(sheet, number, [(row.values.get(column.code), one) for column, one in zip(table.columns, wide) if column.kind == TEXT])
        if not table.rows:
            for place in range(1, width + 1):
                put(sheet, last, place, self.w["rp_nothing"] if place == 1 else None)
            self.book.high(sheet, last, [(self.w["rp_nothing"], wide[0])])
        for number, total in enumerate(table.totals, last + 1):
            self._total(sheet, table, total, number)
        self.book.frame(sheet, HEAD, last + len(table.totals), width)
        sheet.freeze_panes = "B{}".format(HEAD + 1)
        sheet.auto_filter.ref = "A{}:{}{}".format(HEAD, get_column_letter(width), last)
        sheet.print_title_rows = "$1:${}".format(HEAD)

    def _total(self, sheet, table, total, number):
        for place, column in enumerate(table.columns, 1):
            look = {"bold": True, "fill": TOTAL}
            if place == 1:
                self.book.put(sheet, number, place, total.title or self.w["total"], **look)
            elif column.total:
                asked = [part for name, word in total.only.items() for part in (self.lines_of(table, name), quoted(word))]
                formula = "={}({})".format("SUMIFS" if asked else "SUM", ",".join([self.lines_of(table, column.code)] + asked))
                self.book.put(sheet, number, place, formula, column.kind, result=table.sum(column.code, total), **look)
            else:
                self.book.put(sheet, number, place, None, **look)
        self.book.high(sheet, number, [(total.title, sheet.column_dimensions["A"].width)], 26)

    def total_cell(self, code, column, place=0):
        """(formula that points at a total of another sheet, its result)."""
        table = next(one for _, one in self.tables if one.code == code)
        formula = "={}!{}{}".format(sheet_name(self.sheets[code]), self.letter(table, column), self.last_row(table) + 1 + place)
        return formula, table.sum(column, table.totals[place])

    def summary(self, maker):
        """The first sheet of the book: what it is, the main figures, and the same total from every sheet."""
        w, put, width = self.w, self.book.put, 3
        sheet = self.book.sheet(w["rp_k_summary"], [46, 24, 74], GREY)
        sheet.page_setup.fitToHeight = 1
        self.book.band(sheet, w["rp_k_summary"], w["rp_n_waiting" if self.filters.waiting else "rp_n_checked"], width)
        tables = {one.code: one for _, one in self.tables}

        def line(title, code, column, place=0, more=""):
            return title, self.total_cell(code, column, place), w["rp_sheet"].format(name=self.sheets[code].title) + more
        about = [(w["rp_made"], words.day_words(self.found.today, self.language), ""), (w["rp_made_by"], maker, ""),
                 (w["rp_dates"], numbers.dates_in_words(self.filters, self.language), " ".join(numbers.notes(self.filters, "types", self.language)[:2])),
                 (w["rp_picked"], ", ".join(numbers.picked_in_words(self.filters, self.language)) or w["rp_no_filter"], "")]
        figures = [line(total.title, "expenses", "amount", place) for place, total in enumerate(tables["expenses"].totals)]
        figures += [line(w["no_bill"], "nobill", "amount"), line(w["rp_k_advances"], "advances", "holds"), line(w["rp_c_back"], "settle", "back"),
                    line(w["rp_c_to_pay"], "settle", "to_pay"), line(w["rp_k_kept"], "kept", "amount"),
                    line(w["rp_k_papers"], "papers", "amount", more=" ({})".format(len(tables["papers"].rows)))]
        same = [line(self.sheets[code].title, code, "accepted") for code in ("people", "person_trips", "trips", "head", "project", "donor", "city", "month")]
        same.append(line(self.sheets["shares"].title, "shares", "amount"))
        row = HEAD
        for lines in (about, figures, same):
            top = row
            first = w["rp_same"] if lines is same else w["rp_what"]
            for place, text in enumerate((first, "", "") if lines is about else (first, w["rp_figure"], w["rp_where"]), 1):
                put(sheet, row, place, text, bold=True, fill=BLUE, side="right" if place == 2 else "left")
            sheet.row_dimensions[row].height = 26
            for row, (what, figure, where) in enumerate(lines, row + 1):
                put(sheet, row, 1, what, bold=True)
                if isinstance(figure, tuple):
                    put(sheet, row, 2, figure[0], MONEY, bold=True, result=figure[1])
                else:
                    put(sheet, row, 2, figure, side="right")
                put(sheet, row, 3, where)
                self.book.high(sheet, row, [(what, 46), (figure if isinstance(figure, str) else "", 24), (where, 74)])
            self.book.frame(sheet, top, row, width)
            row += 2
        self.book.book.move_sheet(sheet, -len(self.book.book.worksheets) + 1)


def book(filters, kind, language, maker):
    """(file name, bytes) of one report, or of everything."""
    everything = kind == numbers.ALL
    report = Report(filters, language, numbers.KINDS if everything else (kind,), everything)
    report.make()
    if everything:
        report.summary(maker)
    report.book.book.active = 0
    first, last = filters.dates(kind)
    dates = "-to-".join(day.isoformat() for day in (first, last) if day) or timezone.localdate().isoformat()
    if kind in AS_ON and filters.on:
        dates = "as-on-" + filters.on.isoformat()
    return "travel-{}-{}.xlsx".format(kind, dates), report.book.saved()
