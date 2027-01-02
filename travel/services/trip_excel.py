"""One trip as Excel, in the layout of the settlement sheet that the office knows: who and where, every expense with a column for
each type, the advance, the balance, who paid, and the signatures. Every sum is the one of money.Totals."""

import re

from travel import constants as c
from travel import words
from travel.services.money import totals, uses_of
from travel.services.report_pieces import GONE, REJECTED, pieces_of
from travel.services.reports import DAY, MONEY, TEXT, head_name
from travel.services.reports_excel import BLUE, NO_BILL, OFF, TOTAL, Book

# No., date, particulars, mode, paid by, for whom, bill | the eight types | total, not counted, checked
WIDTHS = (7, 14, 32, 12, 20, 24, 10) + (16,) * 8 + (16, 14, 24)
FIRST, LAST, SUM, NOT, CHECK = 8, 15, 16, 17, 18        # columns
LETTERS = " ABCDEFGHIJKLMNOPQR"


def days_of(number):
    """4, or 4.5 where the first day counts half."""
    return "{:f}".format(number.normalize())


class Sheet:
    def __init__(self, trip, language):
        self.trip, self.language, self.w = trip, words.known(language), words.words(language)
        self.found, self.book = totals(trip), Book()
        self.sheet = self.book.sheet(trip.number, WIDTHS)
        self.row = 5

    def put(self, column, value, kind=TEXT, to=None, **look):
        """One cell of this row, or several drawn as one."""
        self.book.put(self.sheet, self.row, column, value, kind, **look)
        if to:
            for place in range(column + 1, to + 1):
                self.book.put(self.sheet, self.row, place, None, **{name: value for name, value in look.items() if name != "result"})
            self.sheet.merge_cells(start_row=self.row, start_column=column, end_row=self.row, end_column=to)

    def next(self, *texts, least=24):
        """Sets the height of this row and goes on. texts: [(text, width)]."""
        self.book.high(self.sheet, self.row, texts, least)
        self.row += 1

    def heading(self, text):
        self.put(1, text, to=CHECK, bold=True, size=12, lines=False)
        self.next(least=28)

    def heads(self, *cells):
        """One row of headings: (column, text, last column or None)."""
        for column, text, to in cells:
            self.put(column, text, to=to, bold=True, fill=BLUE, side="right" if FIRST <= column <= NOT and not to else "left")
        self.next(*[(text, sum(WIDTHS[column - 1:to or column]) - 3) for column, text, to in cells], least=34)

    def total_row(self, title, columns, top, end=CHECK):
        """Sums of these columns over the rows from top up to here. columns: {column: result}. end: the last column of the table."""
        last, first = self.row - 1, min(columns)
        self.put(1, title, to=first - 1, bold=True, fill=TOTAL)
        for column in range(first, end + 1):
            if column in columns:
                self.put(column, "=SUM({0}{1}:{0}{2})".format(LETTERS[column], top, last), MONEY, bold=True, fill=TOTAL, result=columns[column])
            else:
                self.put(column, None, fill=TOTAL)
        self.next(least=28)

    # ------------------------------------------------------------ the parts of the sheet

    def make(self):
        w = self.w
        state = w["rp_state_gone" if self.trip.taken_back_at else "rp_state_" + self.trip.state]
        self.book.band(self.sheet, "Shelter Associates", "{}. {}".format(w["rp_t_title"], state), CHECK)
        self.who()
        if self.trip.taken_back_at:
            self.heading(w["rp_t_gone"])
        spent = self.expenses()
        self.money(spent)
        self.people()
        self.corrections()
        self.signatures()
        return self.book.saved()

    def who(self):
        """Name, designation, place, dates, project, donor, purpose."""
        trip, w, top = self.trip, self.w, self.row
        place = words.named(trip.place, self.language)
        if trip.origin:
            place = w["rp_span"].format(a=words.named(trip.origin, self.language), b=place)
        going = [line for line in self.found.lines.values() if line.traveller and line.traveller.state == c.IN]
        together = [line.person.name for line in going if line.person.pk != trip.holder_id]
        dates = w["rp_span"].format(a=words.day_words(trip.start, self.language), b=words.day_words(trip.end, self.language))
        days = w["day_1"] if trip.days == 1 else w["days_n"].format(n=trip.days)
        left = ((w["rp_t_name"], trip.holder.name), (w["rp_c_designation"], trip.holder.designation), (w["rp_t_place"], place),
                (w["rp_t_dates"], "{} ({})".format(dates, days)),
                (w["rp_t_people"], ", ".join(together) or w["nobody"]))
        right = ((w["rp_t_number"], trip.number), (w["rp_c_work"], words.named(trip.work, self.language)),
                 (w["rp_c_project"], trip.work.project if trip.work else ""),
                 (w["rp_c_donor"], trip.work.donor if trip.work else ""), (w["rp_t_purpose"], trip.purpose))
        for (one, own), (two, other) in zip(left, right):
            self.put(1, one, to=2, bold=True, fill=BLUE)
            self.put(3, own, to=7)
            self.put(8, two, to=9, bold=True, fill=BLUE)
            self.put(10, other, to=CHECK)
            self.next((own, sum(WIDTHS[2:7])), (other, sum(WIDTHS[9:])))
        self.book.frame(self.sheet, top, self.row - 1, CHECK)
        self.row += 1

    def expenses(self):
        """A row for the DA of each person and for each expense. Gives back the cell with the total."""
        w, found = self.w, self.found
        self.heading(w["rp_t_spent"])
        head = self.row
        names = [w[name] for name in ("rp_c_no", "rp_c_day", "rp_t_particulars", "rp_t_mode", "rp_c_payer", "rp_c_for_whom", "rp_c_bill")]
        names += [head_name(code, self.language) for code, _ in c.HEADS] + [w["total"], w["rp_t_off"], w["rp_t_check"]]
        self.heads(*[(place, name, None) for place, name in enumerate(names, 1)])
        top = self.row
        for line in found.lines.values():
            if line.days:
                days = w["day_1"] if line.days == 1 else w["days_n"].format(n=days_of(line.days))
                text = w["rp_t_da" if line.rate is not None else "rp_t_da_none"].format(days=days, rate=words.rupees(line.rate))
                self.expense("DA", self.trip.start, text, "", line.person.name, line.person.name, None, c.DA, line.da, True, "")
        names = {pk: line.person.name for pk, line in found.lines.items()}
        pieces = [one for one in pieces_of(found) if one.expense]
        for piece in sorted(pieces, key=lambda one: (one.day, one.expense.number)):
            one = piece.expense
            what = w.get("what_" + one.what, "") or one.what_text
            check = w["rp_gone"] if piece.status == GONE else w["check_" + one.state]
            why = ". ".join(text for text in (w.get("why_" + one.reason, "") if one.reason != "other" else "", one.reason_text) if text)
            what = "{}. {}".format(what, one.note) if one.note else what
            self.expense(piece.label, one.day, what, w.get("mode_" + one.mode, ""), one.payer.name, ", ".join(names[pk] for pk in piece.parts),
                         one.has_bill, one.head, one.amount, piece.status not in (REJECTED, GONE), ": ".join(text for text in (check, why) if text))
        if self.row == top:
            self.put(1, w["rp_nothing"], to=CHECK)
            self.next()
        by_head = {FIRST + place: found.by_head[code] for place, (code, _) in enumerate(c.HEADS)}
        off = sum((one.amount for one in pieces if one.status in (REJECTED, GONE)), c.ZERO)
        self.total_row(w["rp_t_total_b"], {**by_head, SUM: found.spent, NOT: off}, top)
        self.book.frame(self.sheet, head, self.row - 1, CHECK)
        self.row += 1
        return "{}{}".format(LETTERS[SUM], self.row - 2)

    def expense(self, number, day, what, mode, payer, people, bill, head, amount, counts, check):
        fill = NO_BILL if bill is False else "" if counts else OFF
        self.put(1, number, bold=True, fill=fill)
        self.put(2, day, DAY, fill=fill)
        for column, text in ((3, what), (4, mode), (5, payer), (6, people)):
            self.put(column, text, fill=fill)
        self.put(7, "" if bill is None else self.w["yes"] if bill else self.w["no_bill"], bold=bill is False, fill=fill)
        for place, (code, _) in enumerate(c.HEADS):
            self.put(FIRST + place, amount if counts and code == head else None, MONEY, fill=fill)
        self.put(SUM, "=SUM({0}{2}:{1}{2})".format(LETTERS[FIRST], LETTERS[LAST], self.row), MONEY, bold=True, fill=fill, result=amount if counts else c.ZERO)
        self.put(NOT, None if counts else amount, MONEY, fill=fill)
        self.put(CHECK, check, fill=fill)
        self.next(*[(text, WIDTHS[column - 1]) for column, text in ((3, what), (5, payer), (6, people), (CHECK, check))])

    def money_row(self, row):
        pending = row.kind == c.KEPT and row.confirmed_at is None
        self.put(1, None)
        self.put(2, row.day, DAY)
        self.put(3, self.w["rp_c_pending"] if pending else self.w["rp_m_" + row.kind], to=4)
        self.put(5, row.person.name, to=7)
        number = [self.w.get("pay_" + row.way, ""), row.number, row.source.trip.number if row.source_id else "", row.note]
        for one in uses_of(row) if row.kind == c.KEPT else ():
            said = "rp_t_used" if one.kind == c.BROUGHT else "rp_t_later"
            number.append(words.say(self.language, said, amount=words.rupees(one.amount), day=words.day_words(one.day, self.language), number=one.trip.number))
        number = ", ".join(text for text in number if text)
        self.put(FIRST, number, to=LAST)
        self.put(SUM, None if pending else row.amount, MONEY)
        self.put(NOT, row.amount if pending else None, MONEY)
        self.put(CHECK, None)
        self.next((number, sum(WIDTHS[FIRST - 1:LAST])))

    def sum_row(self, title, formula, result, note=""):
        self.put(1, title, to=LAST, bold=True, fill=TOTAL)
        self.put(SUM, formula, MONEY, bold=True, fill=TOTAL, result=result)
        self.put(NOT, note, to=CHECK, fill=TOTAL)
        self.next((note, sum(WIDTHS[NOT - 1:])), least=28)
        return "{}{}".format(LETTERS[SUM], self.row - 1)

    def money(self, spent):
        """Advance, expenses, balance, and how it was settled."""
        w, found = self.w, self.found
        self.heading(w["rp_t_advance"])
        head = self.row
        self.heads((1, "", None), (2, w["rp_c_day"], None), (3, w["rp_t_particulars"], 4), (5, w["rp_c_person"], 7), (FIRST, w["rp_c_number"], LAST),
                   (SUM, w["rp_c_amount"], None), (NOT, w["rp_t_off"], None), (CHECK, "", None))
        cells = []
        for kinds in ((c.ADVANCE, c.BROUGHT), (c.BACK, c.KEPT), (c.TO_STAFF,)):
            top = self.row
            for row in found.money:
                if row.kind in kinds:
                    self.money_row(row)
            cells.append("SUM({0}{1}:{0}{2})".format(LETTERS[SUM], top, self.row - 1) if self.row > top else "0")
            if c.ADVANCE in kinds:
                paid = self.sum_row(w["rp_t_total_a"], "=" + cells[0], found.paid)
                total = self.sum_row(w["rp_t_total_b"], "=" + spent, found.spent)
                balance = self.sum_row(w["rp_t_balance"], "={}-{}".format(paid, total), found.balance, w["rp_t_balance_note"])
        self.sum_row(w["rp_t_open"], "={}-{}+{}".format(balance, cells[1], cells[2]), found.open)
        self.book.frame(self.sheet, head, self.row - 1, CHECK)
        self.row += 1

    def people(self):
        """What each person should have, and what they have."""
        w, lines = self.w, self.found.team
        if not lines:
            return
        self.heading(w["rp_t_who"])
        head, codes = self.row, ("da", "paid", "due", "from_shelter", "from_team", "hand", "left", "cost")
        self.heads((1, w["rp_c_person"], 5), (6, w["rp_c_designation"], None), (7, w["rp_c_days"], None),
                   *[(FIRST + place, w["rp_c_" + code], None) for place, code in enumerate(codes)])
        top, sums = self.row, [c.ZERO] * len(codes)
        for line in lines:
            values = (line.da, line.paid, line.due, line.from_shelter - line.to_shelter, line.got - line.gave, line.hand, line.left, line.cost)
            self.put(1, line.person.name, to=5, bold=True)
            self.put(6, line.person.designation)
            self.put(7, days_of(line.days), side="right")
            for place, value in enumerate(values):
                self.put(FIRST + place, value, MONEY)
                sums[place] += value
            self.next((line.person.designation, WIDTHS[5]))
        self.total_row(w["total"], {FIRST + place: value for place, value in enumerate(sums)}, top, LAST)
        self.book.frame(self.sheet, head, self.row - 1, LAST)
        self.row += 1

    def corrections(self):
        w, rows = self.w, list(self.trip.corrections.select_related("person"))
        if not rows:
            return
        self.heading(w["rp_t_corrections"])
        head = self.row
        self.heads((1, w["rp_c_no"], None), (2, w["rp_c_day"], None), (3, w["rp_c_person"], 4), (5, w["rp_c_head"], 7),
                   (FIRST, w["rp_c_reason"], LAST), (SUM, w["rp_c_amount"], None))
        top = self.row
        for row in rows:
            self.put(1, "K{}".format(row.pk), bold=True)
            self.put(2, row.day, DAY)
            self.put(3, row.person.name, to=4)
            self.put(5, head_name(row.head, self.language), to=7)
            self.put(FIRST, row.reason, to=LAST)
            self.put(SUM, row.amount, MONEY)
            self.next((row.reason, sum(WIDTHS[FIRST - 1:LAST])))
        self.total_row(w["total"], {SUM: sum((row.amount for row in rows), c.ZERO)}, top, SUM)
        self.book.frame(self.sheet, head, self.row - 1, SUM)
        self.row += 1

    def signatures(self):
        top = self.row
        boxes = ((1, 5, "staff"), (6, 11, "checked"), (12, CHECK, "authorised"))
        for first, last, name in boxes:
            self.put(first, None, to=last)
        self.next(least=64)
        for first, last, name in boxes:
            self.put(first, self.w["rp_t_sign_" + name], to=last, bold=True, side="center")
        self.next()
        self.book.frame(self.sheet, top, self.row - 1, CHECK)


def book(trip, language):
    """(file name, bytes)."""
    return "{}.xlsx".format(re.sub(r"[^A-Za-z0-9-]", "-", trip.number)), Sheet(trip, language).make()
