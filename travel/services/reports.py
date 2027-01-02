"""The reports for accounts and management as tables, for the page and for Excel alike. What they add up is in report_pieces.py."""

from collections import Counter, OrderedDict

from django.db.models import Q
from django.utils import timezone
from django.utils.functional import cached_property

from appraisal.models import Person
from travel import constants as c
from travel import words
from travel.models import BillFile, Correction, Expense, Money, Place, Setup, Traveller, Trip, Work
from travel.services.money import with_left
from travel.services.report_pieces import (
    ACCEPTED, AS_ON, CORRECTION, DA, EXPENSE, EXPENSE_DAY, GONE, LAST_DAY, REJECTED, WAITING, WITHOUT, Sums, between, correction_piece,
    counted_days, inside, month_of, pieces_of, plain, totals_of, with_person)
from travel.services.trips import due_day

CHECKING = (c.SENT, c.FIX)                     # sent to accounts, and not finished
KINDS = ("people", "trips", "expenses", "types", "team", "projects", "cities", "advances", "settle", "nobill", "papers", "kept", "tally")
COST_KINDS = ("people", "trips", "expenses", "types", "projects", "cities", "nobill")      # add up the pieces
ALL = "all"
ADVANCES = "Travel advance"                    # the ledger in Tally

# ---------------------------------------------------------------- tables

TEXT, MONEY, COUNT, DAY, MONTH = "text", "money", "count", "day", "month"
KIND_OF = {code: kind for kind, codes in (
    (MONEY, "accepted waiting no_bill rejected advance balance open whole amount da paid due from_shelter from_team hand left cost spent holds"
            " given_back to_staff back to_pay pending"),
    (COUNT, "trips days count people after ago"), (DAY, "day start end counts since due_day checked"), (MONTH, "month")) for code in codes.split()}
WIDE = dict(person=24, designation=20, trip=16, holder=24, payer=20, for_whom=26, city=16, project=24, donor=22, work=24, what=30, head=26,
            no=7, bill=10, pay=10, status=14, state=20, reason=28, late=12, ref=22, voucher=12, debit=26, credit=20, cost_centre=26, way=12, number=18, narration=52)


class Column:
    """total: added up below the table. screen: also on the page, not only in Excel. source: (sheet, column, {column: "@own
    column" or a word}): where Excel finds the same figure by SUMIFS, in the book that has all sheets."""

    def __init__(self, code, title, kind=TEXT, total=False, screen=True, source=None, wide=None):
        self.code, self.title, self.kind, self.total, self.screen, self.source, self.wide = code, title, kind, total, screen, source, wide


class Row:
    """mark: "nb" (no bill, or late), "off" (does not count) or "". links: {column: (name of the address, key or filters)}."""

    def __init__(self, mark="", links=None, **values):
        self.mark, self.links, self.values = mark, links or {}, values


class Total:
    """One line below a table: the sum of every column with a total, or only of the rows that have these words."""

    def __init__(self, title, only=None):
        self.title, self.only = title, only or {}


class Table:
    def __init__(self, code, title, columns, rows, totals=None, note=""):
        self.code, self.title, self.columns, self.rows, self.note = code, title, columns, rows, note
        self.totals = totals if totals is not None else [Total("")]

    def sum(self, column, total=None):
        only = total.only if total else {}
        rows = [row.values for row in self.rows if all(row.values[name] == word for name, word in only.items())]
        return sum((row[column] for row in rows if row.get(column) is not None), c.ZERO if KIND_OF.get(column, MONEY) == MONEY else 0)


def head_name(code, language):
    """The type as on the settlement sheet that accounts knows; in Marathi the word of the forms."""
    return c.HEAD_NAMES[code] if words.known(language) == words.ENGLISH else words.words(language)["head_" + code]


def _by_name(name):
    return name.casefold()


class Reports:
    """All reports for some filters, in one language. What a report needs is loaded once, when it is first asked for."""

    def __init__(self, filters, language, today=None):
        self.f, self.language, self.today = filters, words.known(language), today or timezone.localdate()
        self.w = words.words(self.language)
        self._labels = {}

    def table(self, kind):
        """The tables of one report. The first one is the report itself."""
        return getattr(self, kind)()

    # ------------------------------------------------------------ what is loaded

    def _load(self, rows, person=True):
        rows = rows.filter(self.f.of_trip())
        if person and self.f.person:
            rows = rows.filter(with_person(self.f.person))
        return totals_of(rows.select_related("place", "origin", "work", "maker", "holder").order_by("end", "number"))

    @cached_property
    def found(self):
        """{trip id: Totals} of the trips that count, and only when asked for of those that are still being checked."""
        first, last = self.f.first, self.f.last
        dates = between("end", first, last)
        if self.f.by == EXPENSE_DAY and (first or last):
            spent = Expense.objects.filter(between("day", first, last), removed_at__isnull=True).values("trip")
            dates |= between("end", first, None) & between("start", None, last) | Q(pk__in=spent)
        return self._load(Trip.objects.filter(dates, state__in=self._states()))

    def _states(self):
        return c.DONE + (CHECKING if self.f.waiting else ())

    @cached_property
    def corrections(self):
        rows = Correction.objects.filter(between("day", self.f.first, self.f.last), self.f.of_trip("trip__"))
        if self.f.person:
            rows = rows.filter(person=self.f.person)
        return list(rows.select_related("person", "trip__place", "trip__work", "trip__holder").order_by("day", "id"))

    @cached_property
    def pieces(self):
        """Every line of cost for these filters. All totals come from here."""
        found = [one for sums in self.found.values() for one in pieces_of(sums, self.f.by, self.f.first, self.f.last)]
        found += [correction_piece(row) for row in self.corrections]
        if self.f.person:
            found = [one for one in found if self.f.person in one.parts]
            for one in found:
                one.amount = one.parts[self.f.person]
        return found

    @cached_property
    def sums(self):
        return Sums(self.pieces)

    # ------------------------------------------------------------ words of a row

    @cached_property
    def staff(self):
        return {row.pk: row for row in Person.objects.select_related("team")}

    @cached_property
    def names(self):
        """{person id: name}. Two people of one name get something behind it, so that they are never added together."""
        twice = Counter(plain(row.name).casefold() for row in self.staff.values())
        names, used = {}, set()
        for pk, row in sorted(self.staff.items()):
            name = plain(row.name)
            if twice[name.casefold()] > 1:
                more = row.designation or (row.team.name if row.team else "")
                name = "{} ({})".format(name, more) if more else name
                start, number = name, 2
                while name.casefold() in used:
                    name, number = "{} {}".format(start, number), number + 1
            used.add(name.casefold())
            names[pk] = name
        return names

    def label(self, kind, text, empty=""):
        """One way to write a city, project or donor, also where it was typed in two ways."""
        text = plain(text)
        return self._labels.setdefault((kind, text.casefold()), text) if text else empty

    def city(self, trip):
        return self.label("city", words.named(trip.place, self.language))

    def project(self, trip):
        return self.label("project", trip.work.project if trip.work else "", self.w["rp_no_project"])

    def donor(self, trip):
        return self.label("donor", trip.work.donor if trip.work else "", self.w["rp_no_donor"])

    def where(self, trip):
        """What every row about a trip says."""
        return {"trip": trip.number, "city": self.city(trip), "project": self.project(trip), "donor": self.donor(trip),
                "work": plain(words.named(trip.work, self.language) or trip.purpose), "links": {"trip": ("trip", trip.key)}}

    def bought(self, expense):
        return plain(self.w.get("what_" + expense.what, "") or expense.what_text)

    def what(self, piece):
        if piece.kind == DA:
            return "DA, " + (self.w["day_1"] if piece.days == 1 else self.w["days_n"].format(n=piece.days))
        if piece.kind == CORRECTION:
            return "{}: {}".format(self.w["rp_correction"], piece.note)
        return self.bought(piece.expense)

    def reason(self, one):
        return ". ".join(text for text in (self.w.get("why_" + one.reason, "") if one.reason != "other" else "", one.reason_text) if text)

    def state(self, trip):
        return self.w["rp_state_gone"] if trip.taken_back_at and trip.state in c.DONE else self.w["rp_state_" + trip.state]

    def after(self, day):
        return max((self.today - day).days, 0)

    # ------------------------------------------------------------ columns

    def cols(self, codes):
        """Columns from their codes. Amounts are added up below the table. "+": a number that is added up too; "-": only in Excel."""
        found = []
        for name in codes.split():
            code = name.lstrip("+-")
            kind = KIND_OF.get(code, TEXT)
            found.append(Column(code, self.w["rp_c_" + code], kind, name[0] == "+" or kind == MONEY and code != "whole", name[0] != "-", wide=WIDE.get(code)))
        return found

    def _cost(self, sheet="", **own):
        """The columns of a report that adds up pieces. own: what its rows are, as words for SUMIFS on that sheet."""
        found = self.cols("accepted waiting no_bill rejected" if self.f.waiting else "accepted no_bill rejected")
        for column in found if sheet else ():
            asked = {"status": self.w["rp_" + (ACCEPTED if column.code == "no_bill" else column.code)]}
            if column.code == "no_bill":
                asked["bill"] = self.w["no_bill"]
            column.source = (sheet, "amount", dict(own, **asked))
        return found

    def _heads(self, sheet="", **own):
        found = []
        for code, _ in c.HEADS:
            name = head_name(code, self.language)
            source = (sheet, "amount", dict(own, status=self.w["rp_accepted"], head=name)) if sheet else None
            found.append(Column("head_" + code, name, MONEY, True, source=source))
        return found

    @staticmethod
    def _sums(sums, heads=False):
        found = {"accepted": sums.accepted, "waiting": sums.waiting, "no_bill": sums.no_bill, "rejected": sums.rejected}
        if heads:
            found.update(("head_" + code, sums.by_head[code]) for code, _ in c.HEADS)
        return found

    def _status_totals(self, rows):
        """A total for each status, so nothing that waits is mixed with what was accepted."""
        have = {row.values["status"] for row in rows}
        found = [(name, self.w["rp_" + name]) for name in (ACCEPTED, WAITING, REJECTED)]
        return [Total(word, {"status": word}) for name, word in found if name == ACCEPTED or word in have]

    # ------------------------------------------------------------ totals

    def days(self):
        """{(person id, trip id): days} that count, in these dates."""
        found = {}
        for sums in self.found.values():
            trip = sums.trip
            if trip.state not in c.DONE or trip.taken_back_at:
                continue
            for person, line in sums.lines.items():
                days = [day for day, _ in counted_days(line) if self.f.by == LAST_DAY or inside(day, self.f.first, self.f.last)]
                if days and self.f.person in (None, person):
                    found[person, trip.pk] = len(days)
        return found

    def _per_person(self, key):
        """{key(piece, person id): Sums} over every part of every person."""
        found = OrderedDict()
        for one in self.pieces:
            for person, part in one.parts.items():
                if self.f.person in (None, person):
                    found.setdefault(key(one, person), Sums()).add(one, part)
        return found

    def people(self):
        """What each person spent: their own DA, and an equal part of everything that was for them."""
        days, sums, rows = self.days(), self._per_person(lambda one, person: person), []
        for person, _ in days:
            sums.setdefault(person, Sums())
        for person in sorted(sums, key=lambda pk: _by_name(self.names[pk])):
            one = sums[person]
            trips = one.trips | {trip for who, trip in days if who == person}
            rows.append(Row(links={"person": ("people", {"person": person})}, person=self.names[person], designation=self.staff[person].designation,
                            trips=len(trips), days=sum(count for (who, _), count in days.items() if who == person), **self._sums(one, True)))
        costs, heads = self._cost("shares", person="@person"), self._heads("shares", person="@person")
        columns = self.cols("person -designation trips +days") + costs[:1] + heads + costs[1:]
        return [Table("people", self.w["rp_k_people"], columns, rows), self._person_trips(days)]

    def _person_trips(self, days):
        """Each trip of each person."""
        sums = self._per_person(lambda one, person: (person, one.trip.pk, one.label if one.kind == CORRECTION else ""))
        for person, trip in days:
            sums.setdefault((person, trip, ""), Sums())
        trips, rows = {row.trip_id: row.trip for row in self.corrections}, []
        trips.update((pk, one.trip) for pk, one in self.found.items())
        for key in sorted(sums, key=lambda key: (_by_name(self.names[key[0]]), trips[key[1]].start, key[1:])):
            person, pk, mend = key
            trip = trips[pk]
            state = "{} {}".format(self.w["rp_correction"], mend) if mend else self.state(trip)
            rows.append(Row(person=self.names[person], start=trip.start, end=trip.end, days=0 if mend else days.get((person, pk), 0), state=state,
                            **dict(self.where(trip), **self._sums(sums[key], True))))
        costs = self._cost()
        columns = self.cols("trip {}person city start end +days".format("-" if self.f.person else ""))
        columns += costs[:1] + self._heads() + costs[1:] + self.cols("state")
        return Table("person_trips", self.w["rp_k_person_trips"], columns, rows)

    def _grouped(self, code, key, order=_by_name, trips="trips", link=None):
        """One row for each group. key(piece) gives what the group is called."""
        found, rows = OrderedDict(), []
        for one in self.pieces:
            if one.status != GONE:
                found.setdefault(key(one), []).append(one)
        for name in sorted(found, key=order):
            sums = Sums(found[name])
            rows.append(Row(links={code: link(name, found[name][0].trip)} if link else None, trips=len(sums.trips), count=sums.count,
                            **dict(self._sums(sums), **{code: name})))
        columns = self.cols("{} {} +count".format(code, trips)) + self._cost("expenses", **{code: "@" + code})
        columns[0].wide = 34
        return Table(code, self.w["rp_k_" + code], columns, rows)

    def types(self):
        """The eight types, always all of them."""
        order = [head_name(code, self.language) for code, _ in c.HEADS]
        table = self._grouped("head", lambda one: head_name(one.head, self.language), order.index)
        have = {row.values["head"]: row for row in table.rows}
        table.rows = [have.get(name) or Row(head=name, trips=0, count=0, **self._sums(Sums())) for name in order]
        return [table]

    def projects(self):
        def link(name):
            return lambda group, trip: ("expenses", {name: trip.work and getattr(trip.work, name) or WITHOUT})
        return [self._grouped("project", lambda one: self.project(one.trip), trips="+trips", link=link("project")),
                self._grouped("donor", lambda one: self.donor(one.trip), trips="+trips", link=link("donor"))]

    def cities(self):
        return [self._grouped("city", lambda one: self.city(one.trip), trips="+trips", link=lambda name, trip: ("expenses", {"city": trip.place_id})),
                self._grouped("month", lambda one: one.counts.replace(day=1), None, link=lambda day, trip: ("expenses", {"from": day, "to": month_of(day)[1]}))]

    # ------------------------------------------------------------ lists

    def trips(self):
        """Every trip that counts, and every correction as a row of its own."""
        own, rows = OrderedDict(), []
        for one in self.pieces:
            if one.kind != CORRECTION:
                own.setdefault(one.trip.pk, []).append(one)
        for pk, found in self.found.items():
            trip = found.trip
            if pk not in own and not inside(trip.end, self.f.first, self.f.last):
                continue
            rows.append(Row(mark="off" if trip.taken_back_at else "", holder=self.names[trip.holder_id], people=len(found.team), start=trip.start, end=trip.end,
                            advance=found.paid, balance=found.balance, open=found.open, state=self.state(trip),
                            **dict(self.where(trip), **self._sums(Sums(own.get(pk, ()))))))
        for one in self.pieces:
            if one.kind == CORRECTION:
                rows.append(Row(holder=self.names[one.payer.pk], people=1, start=one.day, end=one.day, state="{} {}".format(self.w["rp_correction"], one.label),
                                **dict(self.where(one.trip), **self._sums(Sums([one])))))
        # The advance and the balance belong to the whole trip, so they say nothing beside a part of its cost.
        whole = self.f.by == LAST_DAY and not self.f.person
        columns = self.cols("trip holder people city start end project donor -work" + (" advance" if whole else "")) + self._cost()
        columns += self.cols("balance open state" if whole else "state")
        return [Table("trips", self.w["rp_k_trips"], columns, rows, note=self.w["rp_n_balance"] if whole else "")]

    def _bill(self, piece):
        return "" if piece.expense is None else self.w["yes"] if piece.expense.has_bill else self.w["no_bill"]

    def expenses(self, only=None, code="expenses"):
        """Every line of cost."""
        rows = []
        for one in self.pieces:
            if only and not only(one):
                continue
            paid = one.expense
            rows.append(Row(mark="nb" if one.without_bill else "off" if one.status in (REJECTED, GONE) else "", no=one.label, day=one.day,
                            payer=self.names[one.payer.pk], for_whom=", ".join(self.names[pk] for pk in one.parts), what=self.what(one),
                            head=head_name(one.head, self.language), bill=self._bill(one), pay=self.w["pay_" + paid.pay] if paid else "", whole=one.whole,
                            amount=one.amount, status=self.w["rp_" + one.status], reason=self.reason(paid) if paid and one.status == REJECTED else "",
                            counts=one.counts, month=one.counts.replace(day=1), **self.where(one.trip)))
        whole = " whole" if self.f.person else ""
        columns = self.cols("trip no day payer for_whom city project -donor -work what head bill -pay{} amount status reason -counts -month".format(whole))
        return [Table(code, self.w["rp_k_" + code], columns, rows, self._status_totals(rows))]

    def nobill(self):
        """Expenses without a bill, and rejected ones."""
        table = self.expenses(lambda one: one.kind == EXPENSE and one.status != GONE and (one.without_bill or one.status == REJECTED), "nobill")[0]
        none, rejected = self.w["no_bill"], self.w["rp_rejected"]
        table.totals = [Total("{}, {}".format(none, one.title), dict(one.only, bill=none)) for one in table.totals if one.title != rejected]
        table.totals.append(Total(rejected, {"status": rejected}))
        return [table]

    def shares(self):
        """Each person's part of each line of cost: behind the totals for each person. Only in the book with everything."""
        rows = []
        for one in self.pieces:
            for person, part in one.parts.items():
                if self.f.person in (None, person) and one.status != GONE:
                    rows.append(Row(mark="nb" if one.without_bill else "", no=one.label, person=self.names[person], what=self.what(one), amount=part,
                                    head=head_name(one.head, self.language), bill=self._bill(one), status=self.w["rp_" + one.status], **self.where(one.trip)))
        return Table("shares", self.w["rp_k_shares"], self.cols("trip no person what head bill amount status"), rows, self._status_totals(rows))

    # ------------------------------------------------------------ the trips themselves

    def team(self):
        """Who got what from Shelter and from each other, on trips of more than one person. Always the whole team."""
        rows = []
        for found in self.found.values():
            trip = found.trip
            if len(found.team) < 2 or not inside(trip.end, self.f.first, self.f.last):
                continue
            status = self.w["rp_accepted" if trip.state in c.DONE else "rp_waiting"]
            for line in found.team:
                rows.append(Row(end=trip.end, person=self.names[line.person.pk], days=len(counted_days(line)), da=line.da, paid=line.paid, due=line.due,
                                from_shelter=line.from_shelter - line.to_shelter, from_team=line.got - line.gave, hand=line.hand, left=line.left,
                                cost=line.cost, status=status, **self.where(trip)))
        columns = self.cols("trip city end person +days da paid due from_shelter from_team hand left cost status")
        return [Table("team", self.w["rp_k_team"], columns, rows, self._status_totals(rows), self.w["rp_n_team"])]

    def _open(self, states, kind):
        rows = Trip.objects.filter(between("end", *self.f.dates(kind)), state__in=states)
        return self._load(rows.filter(holder=self.f.person) if self.f.person else rows, person=False).values()

    def advances(self):
        """Advances that were not settled on a day, usually today: who had how much, since when, and whether the expenses were late.

        Every line of money counts on its own day. What was spent counts once accounts had finished checking by then, so the
        position on 31 March stays the same when it is asked for again in May."""
        on, due, rows = self.f.on or self.today, {}, []
        trips = Trip.objects.filter(between("end", *self.f.dates("advances")), ~Q(state=c.CLOSED) | Q(closed_at__date__gt=on),
                                    pk__in=Money.objects.filter(kind__in=(c.ADVANCE, c.BROUGHT), struck_at__isnull=True, day__lte=on).values("trip"))
        for found in self._load(trips.filter(holder=self.f.person) if self.f.person else trips, person=False).values():
            trip, until = found.trip, [row for row in found.money if row.day <= on]
            paid = [row for row in until if row.kind in (c.ADVANCE, c.BROUGHT)]
            back = sum((row.amount for row in until if row.kind == c.BACK or row.kind == c.KEPT and row.confirmed_at), c.ZERO)
            staff = sum((row.amount for row in until if row.kind == c.TO_STAFF), c.ZERO)
            checked = trip.checked_at is not None and timezone.localdate(trip.checked_at) <= on
            advance = sum(row.amount for row in paid)
            holds = advance - (found.spent if checked else 0) - back + staff
            if holds <= 0:
                continue
            if trip.end not in due:
                due[trip.end] = due_day(trip)
            sent = trip.sent_at is not None and timezone.localdate(trip.sent_at) <= on and not (on == self.today and trip.state in c.WRITING)
            late = not sent and on > due[trip.end]
            state = self.state(trip) if on == self.today else self.w["rp_state_settle" if checked else "check_new"]
            rows.append(Row(mark="nb" if late else "", holder=self.names[trip.holder_id], since=min(row.day for row in paid), end=trip.end,
                            after=max((on - trip.end).days, 0), due_day=due[trip.end], advance=advance, spent=found.spent if checked else None,
                            holds=holds, late=self.w["rp_late"] if late else "", state=state, **self.where(trip)))
        return [Table("advances", self.w["rp_k_advances"], self.cols("trip holder city -project since end after due_day advance spent holds late state"), rows)]

    def settle(self):
        """Checked trips whose balance is still open."""
        rows = []
        for found in self._open((c.SETTLE,), "settle"):
            trip = found.trip
            if found.open or found.pending:
                checked = timezone.localtime(trip.checked_at).date() if trip.checked_at else None
                rows.append(Row(holder=self.names[trip.holder_id], checked=checked, advance=found.paid, accepted=found.spent,
                                given_back=found.given_back, to_staff=found.to_staff, back=max(found.open, c.ZERO),
                                to_pay=max(-found.open, c.ZERO), pending=found.pending, **self.where(trip)))
        return [Table("settle", self.w["rp_k_settle"], self.cols("trip holder city checked advance accepted given_back to_staff back to_pay pending"), rows)]

    def papers(self):
        """Original bills that have not come to accounts. The person is who paid and has the paper."""
        trips = Trip.objects.filter(between("end", *self.f.dates("papers")), state__in=self._states(), taken_back_at__isnull=True)
        promised = Q(give__in=(c.PASTE, c.BOTH))
        if Setup.get().paper_always:
            # An e-ticket that came as a PDF has no paper.
            promised |= Q(has_bill=True, pk__in=BillFile.objects.filter(removed_at__isnull=True, is_pdf=False).values("expense_id"))
        waits = Expense.objects.filter(promised, self.f.of_trip("trip__"), trip__in=trips, removed_at__isnull=True, paper_at__isnull=True)
        waits = waits.exclude(state=c.REFUSED)
        if self.f.person:
            waits = waits.filter(payer=self.f.person)
        rows = []
        for one in waits.select_related("trip__place", "trip__work").order_by("trip__end", "trip__number", "number"):
            rows.append(Row(no=one.label, day=one.day, payer=self.names[one.payer_id], what=self.bought(one), head=head_name(one.head, self.language),
                            amount=one.amount, end=one.trip.end, after=self.after(one.trip.end), state=self.state(one.trip), **self.where(one.trip)))
        return [Table("papers", self.w["rp_k_papers"], self.cols("trip no day payer city -project what head amount end after state"), rows)]

    def kept(self):
        """What is left of the money that people kept for their next trip, today or on another day. Its own day counts."""
        on = self.f.on or self.today
        found = Money.objects.filter(between("day", *self.f.dates("kept")), self.f.of_trip("trip__"), kind=c.KEPT, struck_at__isnull=True,
                                     confirmed_at__isnull=False, day__lte=on)
        if self.f.person:
            found = found.filter(person=self.f.person)
        rows = []
        for row in with_left(found.select_related("trip__place", "trip__work").order_by("day", "id"), on):
            where = self.where(row.trip)
            where["links"]["amount"] = ("kept", row.trip.key)
            rows.append(Row(person=self.names[row.person_id], since=row.day, ago=(on - row.day).days, amount=row.left, **where))
        return [Table("kept", self.w["rp_k_kept"], self.cols("person trip city project since ago amount"), rows, note=self.w["rp_n_kept"])]

    # ------------------------------------------------------------ Tally

    def tally(self):
        """One row for each trip and type, and one for each payment, in English as the books are. What was spent takes from the ledger
        Travel advance what payments put into it. A row keeps its reference for ever, so a row that is entered already can be found
        again. Always whole trips, on the last day of the trip."""
        first, last = self.f.first, self.f.last
        if self.f.closed:
            asked = Trip.objects.filter(between("closed_at__date", first, last), state=c.CLOSED)
        else:
            asked = Trip.objects.filter(between("end", first, last), state__in=c.DONE)
        found, rows = self._load(asked, person=False), []
        for sums in found.values():
            for head, amount in sums.by_head.items():
                if amount:
                    rows.append(self._entry(sums.trip, head, sums.trip.end, "Journal", (c.HEAD_NAMES[head], ADVANCES), amount, sums.trip.holder_id, "Travel expenses"))
        mine = Q(between("day", first, last), self.f.of_trip("trip__"))
        for row in Correction.objects.filter(mine).select_related("trip__place", "trip__work"):
            rows.append(self._entry(row.trip, "K{}".format(row.pk), row.day, "Journal", (c.HEAD_NAMES[row.head], ADVANCES), row.amount, row.person_id,
                                    "Correction: " + row.reason))
            if row.way:     # money moved too
                rows.append(self._paid(row.trip, "K{}P".format(row.pk), row, row.amount > 0, "Money for a correction"))
        said = {c.ADVANCE: "Advance", c.TO_STAFF: "Balance paid to staff", c.BACK: "Balance given back", c.LATER: "Kept money given back"}
        # Kept money that came back after its trip was closed counts on its own day, like a correction: that month is still to be entered.
        paid = Money.objects.filter(Q(trip__in=list(found)) & ~Q(kind=c.LATER) | mine & Q(kind=c.LATER) if self.f.closed else mine,
                                    kind__in=said, struck_at__isnull=True)
        for row in paid.select_related("trip__place", "trip__work"):
            rows.append(self._paid(row.trip, "P{}".format(row.pk), row, row.kind not in (c.BACK, c.LATER), said[row.kind]))
        rows.sort(key=lambda row: (row.values["day"], row.values["ref"]))
        columns = self.cols("ref day voucher debit credit cost_centre donor amount person way number narration")
        totals = [Total(name, {"voucher": name}) for name in ("Journal", "Payment", "Receipt")]
        return [Table("tally", self.w["rp_k_tally"], columns, rows, totals, self.w["rp_n_tally"])]

    def _paid(self, trip, ref, row, out, what):
        """Money that left Shelter (out) or came back. UPI goes through the bank too."""
        here = "Cash" if row.way == c.CASH else "Bank"
        sides = (ADVANCES, here) if out else (here, ADVANCES)
        return self._entry(trip, ref, row.day, "Payment" if out else "Receipt", sides, abs(row.amount), row.person_id, what, row.way, row.number)

    def _entry(self, trip, ref, day, voucher, sides, amount, person, what, way="", number=""):
        name = self.names[person]
        return Row(links={"ref": ("trip", trip.key)}, ref="{}/{}".format(trip.number, ref), day=day, voucher=voucher, debit=sides[0], credit=sides[1],
                   cost_centre=plain(trip.work.project) if trip.work else "", donor=plain(trip.work.donor) if trip.work else "", amount=amount, person=name,
                   way=dict(c.MONEY_WAYS).get(way, ""), number=number,
                   narration="{}, {}, {}, {} {}, {}".format(what, trip.number, plain(trip.place.name), words.span(trip.start, trip.end), trip.end.year, name))


# ---------------------------------------------------------------- what the filters offer, and how a report says what is in it

def choices(language):
    """{filter: [(value, name)]}: only people, cities and work that are on a trip."""
    works, w = Work.objects.filter(pk__in=Trip.objects.values("work")), words.words(language)
    found = OrderedDict([
        ("person", [(row.pk, row.name) for row in Person.objects.filter(pk__in=Traveller.objects.values("person")).order_by("name", "id")]),
        ("city", [(row.pk, words.named(row, language)) for row in Place.objects.filter(pk__in=Trip.objects.values("place"))]),
    ])
    for name in ("project", "donor"):
        texts = {text.casefold(): text for text in (plain(getattr(row, name)) for row in works) if text}
        found[name] = [(text, text) for text in sorted(texts.values(), key=_by_name)] + [(WITHOUT, w["rp_no_" + name])]
    found["work"] = [(row.pk, words.named(row, language)) for row in works]
    return found


def dates_in_words(filters, language, kind=""):
    if kind in AS_ON and filters.on:
        return "{}. {}".format(words.say(language, "rp_as_on_day", day=words.day_words(filters.on, language)), _between_words(filters, language, kind))
    return _between_words(filters, language, kind)


def _between_words(filters, language, kind):
    first, last = filters.dates(kind)
    a, b = (words.day_words(day, language) if day else "" for day in (first, last))
    return words.say(language, "rp_span" if a and b else "rp_since_day" if a else "rp_until_day" if b else "rp_dates_all", a=a, b=b)


def picked_in_words(filters, language):
    """["Person: Asha Example"], without the dates."""
    w, found = words.words(language), []
    for name, options in choices(language).items():
        value = getattr(filters, name)
        if value:
            found.append("{}: {}".format(w["rp_f_" + name], next((text for one, text in options if one == value), value)))
    return found


def notes(filters, kind, language):
    """Said above every report: which date counts, and what is in it."""
    w = words.words(language)
    if kind == "kept":
        return [w["rp_d_kept"]]
    if kind == "tally":
        return [w["rp_d_closed" if filters.closed else "rp_d_tally"]]
    if kind == "advances":
        return [w["rp_d_as_on"], w["rp_d_end"]]
    if kind == "settle":
        return [w["rp_d_open"]]
    checked = w["rp_n_waiting" if filters.waiting else "rp_n_checked"]
    if kind in ("papers", "team"):
        return [w["rp_d_open" if kind == "papers" else "rp_d_trip"], checked]
    found = [w["rp_d_day" if filters.by == EXPENSE_DAY else "rp_d_trip"], w["rp_d_correction"], checked]
    return found + ([w["rp_n_part"]] if filters.person else [])
