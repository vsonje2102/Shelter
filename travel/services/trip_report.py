"""The printed report of one trip: what stands in it, and its HTML. In English, as the settlement sheet was; what people typed
stays as they typed it. All sums come from money.totals, and layout.py places the bills.

There are two: the full report, with boxes to paste papers in, and the short one for printing, which has the same facts and the
same photos in less room and a list of the papers that are attached behind it. Both are made from data(trip), by one template.
placed(trip) is also what the page "Bills in the report" draws, so the page shows what the paper of the full report will show.
"""

import base64
import math
import os
from collections import Counter
from functools import lru_cache

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from travel import constants as c
from travel import words
from travel.services import bills, layout
from travel.services.money import totals, uses_of
from travel.services.settling import lines_since

EN = words.ENGLISH
CHECKED, UNCHECKED, TAKEN_BACK = "checked", "unchecked", "taken_back"
DOTS, DOTS_SHORT = 170, 240                      # to an inch, for photos in the PDF: the smaller ones of the short report need more
MOST_DOTS = 45 * 1000 * 1000                     # of all photos together: about 9 MB; with very many photos each gets fewer
LINE_ONE, LINE_TWO, LINE_BIGGER = 11.0, 17.0, 24.0
SHORT_ONE, SHORT_TWO = 6.5, 10.5                 # marked lines of the short report
ONE_LINE = 88                                    # signs
ROW, LETTERS, HEADING, CLOSING = 5.95, 4.0, 10.3, 24.5    # heights in the tables of the short report
FIRST = 13.0                                     # more room on the first page, which has no head of its own
SPARE = 6.0                                      # rather a little too much: a row that fits after all moves up by itself
SIGN = 1.62                                      # width of a letter in the label of a card there
PART = 17.0                                      # of "Bottom half" or "Part 2 of 4"
MOST_BESIDE = 12                                 # travellers: with more, the table of their daily allowance stands alone
BLUE_LINE = .6                                   # of a paste box; the dark dashes for a copier stand inside it
NARROW = 70.0                                    # a card this small has its label in three short lines
FEW = 4                                          # so many names or sentences are still easy to read in one place
FONTS = os.path.join(settings.BASE_DIR, "appraisal", "static", "appraisal", "fonts")
PICTURES = os.path.join(settings.BASE_DIR, "travel", "static", "travel", "report")
TYPES = {c.FARE: "Train, bus", c.LOCAL: "Local travel", c.PRINT: "Printing", c.POST: "Courier, internet", c.POWER: "Electricity", c.HOTEL: "Hotel",
         c.OTHER: "Other"}
# Small steps that only fill the history. Changes of an expense count once the expenses were sent.
SMALL_STEPS = ("expense_added", "day_on", "day_off", "paper", "paper_not", "reminder", "due_reminder")
AFTER_SENDING = ("expense_changed", "expense_removed")


def ready(trip):
    """The report is there once the expenses were sent, and for an approval that was taken back after the payment."""
    return trip.sent_at is not None or trip.state in c.DONE


def standing(trip):
    return TAKEN_BACK if trip.taken_back_at else CHECKED if trip.state in c.DONE else UNCHECKED


# ---------------------------------------------------------------- the bills

def _label_wide(one):
    """Width of the part of a label of the short report that is never cut off: number, amount, day, "No bill" and "Not accepted"."""
    return 8.5 + 1.8 * len(one.label) + 1.8 * len(words.rupees(one.amount)) + 9.5 + (0 if one.has_bill else 13) + (22 if one.state == c.REFUSED else 0)


def _file_cards(one, look=layout.FULL):
    """Cards of the photos and PDFs of one expense."""
    cards = []
    for row in [row for row in one.files.all() if row.removed_at is None] if one.give in (c.PHOTO, c.BOTH) else []:
        if row.is_pdf or not row.width or not row.height:
            cards.append(layout.line(one, _line_high(one, row.name, look), row, look))
            continue
        for place, (top, bottom) in enumerate(layout.parts(row.width, row.height, look)):
            cards.append(layout.photo(one, row.width, bottom - top, row.size, row, place, look, bills.shape(row)))
            if look is layout.SHORT:
                cards[-1].label_wide = _label_wide(one) + (PART if bottom - top < row.height else 0)
    return cards


def bill_cards(expenses):
    """(cards for layout.pages, expenses whose paper gets a sheet of its own), in the order of the expenses."""
    cards, sheets = [], []
    for one in expenses:
        before = len(cards)
        cards += _file_cards(one)
        if one.give in (c.PASTE, c.BOTH):
            if one.paper == c.FULL:
                sheets.append(one)
            elif one.paper == c.BIGGER:
                cards.append(layout.line(one, LINE_BIGGER, c.BIGGER))
            else:
                cards.append(layout.paste(one, one.paper or c.SMALL))
        elif len(cards) == before:
            cards.append(layout.line(one, _line_high(one)))
    return cards, sheets


def what_of(one, trip=None):
    """What an expense was, in words: the answer that was picked, or their own."""
    said = words.words(EN)
    if one.head == c.FARE and one.what and trip is not None and trip.origin_id and trip.place_id:
        ends = (trip.origin.name, trip.place.name)
        text = "{} to {}".format(*(ends if one.what == "going" else reversed(ends)))
    else:
        text = said.get("what_" + one.what, "") if one.what else one.what_text
    text = text or said["head_" + one.head]
    return "{}, {}".format(text, said["mode_" + one.mode].lower()) if one.mode else text


def _cut(text, most):
    text = " ".join((text or "").split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def _line_high(one, name="", look=layout.FULL):
    signs = len(what_of(one)) + len(name) + 45
    return (SHORT_TWO if signs > ONE_LINE * 1.2 else SHORT_ONE) if look is layout.SHORT else LINE_TWO if signs > ONE_LINE else LINE_ONE


def _paper_of(one):
    return "voucher" if one.proof == c.VOUCHER else "UPI screenshot" if one.proof == c.SHOT else "bill"


def _caption(card, trip, wide):
    """What stands under the number of a card, or beside it in the short report. Where the end may be cut off, the part comes first."""
    one, short = card.bill, card.look is layout.SHORT
    if card.kind != layout.PHOTO:
        return _paper_of(one)
    found = [words.words(EN)["proof_" + one.proof] if one.proof else what_of(one, trip)]
    photos = [row.pk for row in one.files.all() if row.removed_at is None and not row.is_pdf]
    if len(photos) > 1:
        found.append("photo {} of {}".format(photos.index(card.thing.pk) + 1, len(photos)))
    parts = layout.parts(card.thing.width, card.thing.height, card.look)
    if len(parts) > 1:
        found.append(("top half", "bottom half")[card.part] if len(parts) == 2 else "part {} of {}".format(card.part + 1, len(parts)))
    text = ", ".join(reversed(found) if short or wide < NARROW or len(parts) > 1 else found)
    text = text[:1].upper() + text[1:]
    if not short:
        return text
    room = int((wide - _label_wide(one) - (0 if wide < NARROW else 8)) / SIGN)
    return _cut(text, room) if room > 5 else ""


def placed(trip, expenses=None):
    """([pages of cards], [expenses with a sheet of their own]). The pages are lists of layout.Placed."""
    if expenses is None:
        expenses = trip.expenses.filter(removed_at__isnull=True).prefetch_related("files")
    cards, sheets = bill_cards(expenses)
    return layout.pages(cards), sheets


def originals(expenses, trip):
    """The papers that are attached behind the short report."""
    size = {c.SMALL: "Small", c.HALF: "Half page", c.FULL: "Full page", c.BIGGER: "Bigger than a page"}
    found = []
    for one in expenses:
        if one.give in (c.PASTE, c.BOTH):
            paper = _paper_of(one)
            found.append(dict(_bill(one), what="{}{}: {}".format(paper[0].upper(), paper[1:], _cut(what_of(one, trip), 90)), size=size[one.paper or c.SMALL]))
    return found


def _without(expenses):
    """Sentences on expenses that have neither a photo nor a paper."""
    found = [("No photo and no paper", [one.label for one in expenses if one.give == c.NOTHING]),
             ("The photo is missing", [one.label for one in expenses if one.give in (c.PHOTO, c.BOTH) and not _file_cards(one)])]
    return ["{}: {}.".format(text, ", ".join(labels)) for text, labels in found if labels]


def line_kind(card):
    """What a marked line across the page is for."""
    if card.thing is None:
        return "photo" if card.bill.give == c.PHOTO else "nothing"
    return "bigger" if card.thing == c.BIGGER else "pdf"


def _mm(**sides):
    return ";".join("{}:{:.2f}mm".format(name, size) for name, size in sides.items())


def _dots(pages, most=DOTS):
    """Dots to an inch for the photos of this report."""
    area = sum(one.picture[0] * one.picture[1] for page in pages for one in page if one.picture)
    return min(most, math.sqrt(MOST_DOTS / area) * 25.4) if area else most


def _drawn(one, trip, dots):
    """One card for the template: where it stands, and what is in it."""
    card, bill, label = one.card, one.card.bill, one.card.look.label
    found = {"kind": card.kind, "box": _mm(left=one.x + layout.SIDE, top=one.y, width=one.wide, height=one.high), "bill": _bill(bill),
             "narrow": one.wide < NARROW, "caption": _caption(card, trip, one.wide), "what": _cut(what_of(bill, trip), 90)}
    if card.kind == layout.PHOTO:
        wide, high = one.picture
        line = .3                                # the line around a card; what stands inside is measured from there
        found["image"] = _mm(left=(one.wide - wide) / 2 - line, top=label + (one.high - label - high) / 2 - line, width=wide, height=high)
        top, bottom = layout.parts(card.thing.width, card.thing.height, card.look)[card.part]
        content = bills.printed(card.thing, wide / 25.4 * dots, top, bottom)
        found["source"] = _inside(content, "image/jpeg") if content else ""
    elif card.kind == layout.LINE:
        found["line"] = line_kind(card)
        found["name"] = _cut(card.thing.name or "bill.pdf", 60) if found["line"] == "pdf" else ""
    return found


# ---------------------------------------------------------------- the tables

class Names:
    """First names, and the whole name where two people of the trip share the first one."""

    def __init__(self, people):
        self.known = Counter(self.first(name) for name in {person.pk: person.name for person in people}.values())

    @staticmethod
    def first(name):
        return (name.split() or [name])[0]

    def __call__(self, person):
        return person.name if self.known[self.first(person.name)] > 1 else self.first(person.name)


def _why(reason, text):
    picked = "" if not reason or reason == "other" and text else words.words(EN).get("why_" + reason, "")
    return ". ".join(part.rstrip(". ") for part in (picked, text) if part)


def _bill(one):
    return {"label": one.label, "day": words.day_short(one.day), "date": words.day_words(one.day), "amount": one.amount, "has_bill": one.has_bill,
            "refused": one.state == c.REFUSED}


def _dates(start, end):
    return "{} {}".format(words.span(start, end), end.year) if start.year == end.year else "{} to {}".format(words.day_words(start), words.day_words(end))


def _days(number):
    return "1 day" if number == 1 else "{} days".format(number)


def _number(days):
    return "{:f}".format(days.normalize()) if days else "0"


def _joined(names):
    return names[0] if len(names) == 1 else "{} and {}".format(", ".join(names[:-1]), names[-1])


def _listed(days):
    return ", ".join(words.day_short(day) for day in days) if len(days) < FEW else _days(len(days))


def _days_note(trip, line):
    """What is special about the days of one person: came later, left earlier, days that are not counted."""
    rows = sorted(line.traveller.day_rows.all(), key=lambda row: row.day)
    of = {state: [row.day for row in rows if row.state == state] for state in (c.COUNTS, c.WAITING, c.NOT_APPROVED, c.OFF)}
    counted, found = of[c.COUNTS], []
    if counted and (counted[0], counted[-1]) != (trip.start, trip.end):
        found.append(words.span(counted[0], counted[-1]))
    out = [day for day in of[c.OFF] if counted and counted[0] < day < counted[-1]]
    if out:
        found.append("without " + _listed(out))
    less = {row.part: [] for row in rows if row.state == c.COUNTS and row.part != 100}
    for row in rows:
        if row.state == c.COUNTS and row.part in less:
            less[row.part].append(words.day_short(row.day))
    found += ["{} at {}%".format(_joined(days), part) for part, days in less.items()]
    if of[c.WAITING]:
        found.append("{} not approved yet".format(_listed(of[c.WAITING])))
    if of[c.NOT_APPROVED]:
        found.append("{} not approved".format(_listed(of[c.NOT_APPROVED])))
    return ", ".join(found)


def _people(trip, found):
    """Everybody of the team: DA, what they paid, and what Shelter and the team gave them before the trip was settled."""
    rows = []
    for line in found.team:
        given = sum((row.amount for row in found.money if row.person_id == line.person.pk and row.kind in (c.ADVANCE, c.BROUGHT)), c.ZERO)
        hand = given + line.got - line.gave
        rows.append({"name": line.person.name, "days": _number(line.days), "rate": line.rate, "da": line.da, "paid": line.paid, "due": line.due,
                     "hand": hand, "left": abs(hand - line.due), "gets": hand < line.due, "gives": hand > line.due,
                     "travels": bool(line.traveller and line.traveller.state == c.IN), "note": _days_note(trip, line) if line.traveller else ""})
    return rows


def _expenses(trip, found, names):
    known = {line.person.pk: line.person for line in found.lines.values()}      # so that not every name is asked from the database
    on_trip = {line.person.pk for line in found.lines.values() if line.traveller and line.traveller.state == c.IN}
    rows = []
    for one in found.expenses:
        people = [known.get(row.person_id) or row.person for row in one.for_rows.all()]
        if len(people) > 1 and {person.pk for person in people} == on_trip:
            whom = "Both" if len(people) == 2 else "Everybody"
        else:
            whom = "{} people".format(len(people)) if len(people) > 2 else " and ".join(names(person) for person in people)
        by = words.words(EN)["mode_" + one.mode] if one.head == c.FARE and one.mode else TYPES[one.head]
        rows.append(dict(_bill(one), what=what_of(one, trip), type=by, payer=names(one.payer), pay=one.get_pay_display(), whom=whom, note=one.note,
                         why=_why(one.reason, one.reason_text), at=one.day))
    return rows


def _to_look_at(trip, found, rows):
    """[(mark, text, amount)]: what accounts and an auditor look at first."""
    look, nobill = [], [row for row in rows if not row["has_bill"]]
    if nobill:
        text = "{} of {} expenses: {}".format(len(nobill), len(rows), ", ".join(row["label"] for row in nobill))
        look.append(("nobill", text, sum(row["amount"] for row in nobill)))
    for row in rows:
        if row["refused"]:
            look.append(("refused", "{}, {}.{}".format(row["label"], row["what"], " " + row["why"] + "." if row["why"] else ""), row["amount"]))
    early = [row for row in rows if row["at"] < trip.start]
    if early:
        look.append(("Before the trip", ", ".join("{} on {}".format(row["label"], row["day"]) for row in early), sum(row["amount"] for row in early)))
    travellers = [line.traveller for line in found.lines.values() if line.traveller]
    outside = {row.day for one in travellers for row in one.day_rows.all() if row.state in (c.NOT_APPROVED, c.WAITING)}
    days = [row for row in rows if row["at"] in outside and not trip.start <= row["at"] <= trip.end]
    if days:
        look.append(("Day not approved", ", ".join("{} on {}".format(row["label"], row["day"]) for row in days), sum(row["amount"] for row in days)))
    for row in rows:
        if row["note"]:
            look.append(("Note", "{}, {}. {}".format(row["label"], row["what"], row["note"]), row["amount"]))
    return look


def _by(row):
    return " ".join(part for part in (row.get_way_display() if row.way else "", row.number) if part)


def _money(trip, found):
    """Every payment that stands. Struck out ones are only in the history."""
    rows = []
    for row in found.money:
        name = row.person.name
        if row.kind == c.LATER:
            continue        # said with the line that kept the money
        if row.kind == c.BROUGHT:
            what = "Kept by {} from {}".format(name, row.source.trip.number if row.source else "an earlier trip")
        elif row.kind == c.KEPT:
            used = _used(row) if row.confirmed_at else "waits for a yes of " + name
            what = "Kept by {} for the next trip{}".format(name, ", " + used if used else "")
        else:
            what = {c.ADVANCE: "Advance paid to {}", c.BACK: "Given back by {}", c.TO_STAFF: "Paid to {}"}[row.kind].format(name)
            why = _why(row.reason, row.note)
            what += ". " + why if why else ""
        rows.append({"day": words.day_words(row.day), "what": what, "by": _by(row), "amount": row.amount, "kind": row.kind, "way": row.get_way_display()})
    return rows


def _used(row):
    """What became of kept money: "used on TR-2027-0014", or each part with its amount."""
    uses, said = uses_of(row), []
    for one in uses:
        by = " ({})".format(_by(one)) if _by(one) else ""
        said.append("used on " + one.trip.number if one.kind == c.BROUGHT else "given back on {}{}".format(words.day_words(one.day), by))
    if len(uses) == 1 and uses[0].amount == row.amount:
        return said[0]
    return ", ".join("{} {}".format(words.rupees(one.amount), text) for one, text in zip(uses, said))


def _closing(trip, found, money):
    """Sentences on how the balance was settled."""
    said = {c.BACK: "{} was given back by {} on {}.", c.TO_STAFF: "{} was paid to staff by {} on {}.", c.KEPT: "{} was kept for the next trip."}
    rows = [row for row in money if row["kind"] in said]
    lines = [said[row["kind"]].format(words.rupees(row["amount"]), row["way"] if row["way"] == "UPI" else row["way"].lower(), row["day"]) for row in rows]
    lines += ["{} that {} had kept from an earlier trip was used.".format(words.rupees(row.amount), row.person.name)
              for row in lines_since(trip, found.money) if row.kind == c.BROUGHT]
    if not lines and not found.balance:
        lines = ["Nothing had to be given back or paid."]
    if found.open:
        lines.append("{} still has to be {}.".format(words.rupees(abs(found.open)), "given back" if found.open > 0 else "paid to staff"))
    if trip.closed_at:
        lines.append("Accounts closed the trip on {}.".format(words.day_words(timezone.localtime(trip.closed_at).date())))
    return lines


def _changes(trip):
    """More days and more people that were asked for after the approval."""
    answers = {c.YES: "Approved", c.NO: "Not approved", c.WAITING: "Not answered yet"}
    rows = []
    for row in trip.extras.select_related("person").exclude(state=c.DROPPED):
        what = "One more person, {}".format(row.person.name) if row.kind == c.PERSON else "Other days, {}".format(_dates(row.start, row.end))
        rows.append({"what": what, "why": _why(row.reason, row.reason_text), "answer": answers[row.state], "because": _why(row.answer_reason, row.answer_text),
                     "day": words.day_words(timezone.localtime(row.answered_at or row.asked_at).date()), "ok": row.state == c.YES})
    return rows


def _length(trip):
    """5 days, 1 added and approved."""
    text, first = _days(trip.days), (trip.first_end - trip.first_start).days + 1 if trip.first_start and trip.first_end else trip.days
    if trip.days > first:
        text += ", {} added and approved".format(trip.days - first)
    elif trip.days < first:
        text += ", {} fewer than planned".format(first - trip.days)
    return text


def _paid_on(money):
    rows = [row for row in money if row["kind"] in (c.ADVANCE, c.BROUGHT)]
    if not rows:
        return "No advance"
    if len(rows) > 1:
        return "{} parts, see below".format(len(rows))
    return rows[0]["day"] + (", " + rows[0]["way"].lower().replace("upi", "UPI") if rows[0]["way"] else ", kept from a trip before")


def _facts(trip, money, team):
    others = [line["name"] for line in team if line["travels"] and line["name"] != trip.holder.name]
    work = trip.work
    where = "{} to {} and back".format(trip.origin.name, trip.place.name) if trip.origin else trip.place.name
    return [("Advance to" if money else "Settled by", trip.holder.name,
             "Travelled with", ", ".join(others) if 0 < len(others) <= FEW else "{} people, see below".format(len(others)) if others else "Nobody"),
            ("Designation", trip.holder.designation or "", "Place", where),
            ("Dates", _dates(trip.start, trip.end), "Days", _length(trip)),
            ("Project", (work.project or work.name) if work else "", "Donor", work.donor if work else ""),
            ("Purpose", ". ".join(part for part in (work.name if work else "", trip.purpose) if part), "Paid on", _paid_on(money))]


def _when(moment):
    moment = timezone.localtime(moment)
    return "{}, {}".format(words.day_words(moment.date()), moment.strftime("%I:%M %p").lstrip("0"))


def _history(trip):
    from travel import words_events

    rows, sent = [], False
    for event in trip.events.select_related("person"):
        sent = sent or event.what in ("sent", "sent_for")
        if event.what in SMALL_STEPS or event.what in AFTER_SENDING and not sent:
            continue
        # The manager and accounts are named by their role, never by name.
        who = event.person.name if event.role == c.TEAM and event.person else words.words(EN)["role_" + event.role]
        rows.append((words_events.line(event, EN), who, _when(event.at)))
    return rows


def _balance(trip, found, now):
    if now == TAKEN_BACK:
        return "To give back or keep for the next trip"
    text = "To give back" if found.balance > 0 else "To pay to staff" if found.balance < 0 else "Nothing to give or pay"
    return text + (" (A minus B)" if now == CHECKED else ", if all is accepted (A minus B)")


def data(trip):
    """Everything of the report but the photos."""
    found, now = totals(trip), standing(trip)
    team, money = _people(trip, found), _money(trip, found)
    names = Names([line.person for line in found.lines.values()])
    rows = _expenses(trip, found, names)
    spent = [(c.HEAD_NAMES[code], amount) for code, amount in found.by_head.items() if amount]
    nothing = [c.HEAD_NAMES[code].lower() for code, amount in found.by_head.items() if not amount]
    handed = [{"giver": row.giver.name, "receiver": row.receiver.name, "amount": row.amount, "yes": row.state == c.YES,
               "day": words.day_words(timezone.localtime(row.answered_at).date()) if row.state == c.YES and row.answered_at else ""}
              for row in found.handovers if row.state in (c.YES, c.WAITING)]
    parts = {name: [row for row in money if (row["kind"] in (c.ADVANCE, c.BROUGHT)) == first] for name, first in (("in", True), ("out", False))}
    corrections = [{"day": words.day_words(row.day), "name": row.person.name, "type": c.HEAD_NAMES[row.head], "why": row.reason,
                    "amount": row.amount, "by": _by(row)}
                   for row in trip.corrections.select_related("person")]
    changes = _changes(trip)
    return {
        "trip": trip, "now": now, "checked": now != UNCHECKED, "mark": {UNCHECKED: "Not checked yet", TAKEN_BACK: "Approval taken back"}.get(now, ""),
        "dates": _dates(trip.start, trip.end), "made": _when(timezone.now()),
        "paid": found.paid, "spent": found.spent, "balance": abs(found.balance), "balance_word": _balance(trip, found, now),
        "facts": _facts(trip, money, team), "types": spent, "nothing": _joined_or(nothing) if spent else "",
        "travellers": [line for line in team if line["travels"]], "da": found.da, "team": team if len(team) > 1 else [],
        "no_rate": _joined([person.name for person in found.without_rate]) if found.without_rate else "",
        "team_paid": found.expenses_sum, "team_hand": sum((line["hand"] for line in team), c.ZERO), "gives": found.balance > 0, "gets": found.balance < 0,
        "handed": handed, "handed_few": len(handed) < FEW, "look": _to_look_at(trip, found, rows),
        "changes": changes if len(changes) > 1 or any(not row["ok"] for row in changes) else [],
        "money": money if len(parts["in"]) > 1 or len(parts["out"]) > 1 or any(row["kind"] in (c.BROUGHT, c.KEPT) for row in money) else [],
        "closing": _closing(trip, found, money) if now != UNCHECKED else [],
        "corrections": corrections, "corrected": found.spent + sum((row["amount"] for row in corrections), c.ZERO),
        "expenses": rows, "claimed": found.claimed, "refused": found.refused, "refused_labels": ", ".join(row["label"] for row in rows if row["refused"]),
        "history": _history(trip), "totals": found,
    }


def _joined_or(names):
    return _joined(names).replace(" and ", " or ") if names else ""


# ---------------------------------------------------------------- the HTML

def _inside(content, kind):
    """A file inside the document itself, because the PDF service cannot read ours."""
    return "data:{};base64,{}".format(kind, base64.b64encode(content).decode("ascii"))


@lru_cache(maxsize=None)
def _file(folder, name, kind):
    with open(os.path.join(folder, name), "rb") as handle:
        return _inside(handle.read(), kind)


def _rows(texts, wides):
    """Heights of the rows of a table of the short report: their texts, and how many signs go into a line of each column."""
    return [ROW + LETTERS * (max([1] + [math.ceil(len(str(text)) / wide) for text, wide in zip(row, wides)]) - 1) for row in texts]


def _taken(report, papers, without):
    """About how much of its last page the text of the short report fills, in mm. The rows of bills follow the text by themselves;
    this only helps to choose rows that go well into what is left."""
    team, look = report["team"], report["look"]
    types = [ROW] * (len(report["types"]) + 2)
    allowance = [ROW] + _rows([(line["name"],) for line in report["travellers"]], (22,)) + [ROW]
    allowance += [3.7 for line in report["travellers"] if line["note"]]
    beside = [max(sum(types) + (5 if report["nothing"] else 0), sum(allowance))]
    tables = [(not report["beside"] and report["types"], types), (not report["beside"] and report["travellers"], allowance),
              (team, [ROW] + _rows([(line["name"],) for line in team], (26,)) + [ROW + (5 if report["handed"] else 0)]),
              (report["handed"] and not report["handed_few"], [ROW] * (len(report["handed"]) + 1)),
              (report["changes"], [ROW] + _rows([(row["what"], row["why"], row["answer"] + row["because"] + row["day"]) for row in report["changes"]],
                                                (46, 34, 34))),
              (look, [ROW] + _rows([(text,) for _, text, _ in look], (72,))),
              (report["money"], [ROW] + _rows([(row["what"], row["by"]) for row in report["money"]], (48, 26))),
              (report["corrections"], [ROW] + [3.7 + row for row in _rows([(row["name"], row["why"]) for row in report["corrections"]], (34, 42))]
               + [ROW]),
              (True, [CLOSING if report["closing"] else CLOSING - 4]),
              (report["expenses"], [ROW] + _rows([(row["what"], row["payer"] + ", " + row["pay"], row["whom"]) for row in report["expenses"]], (42, 14, 12))),
              (report["expenses"], [ROW + 1.6 - HEADING]),
              (report["history"], [ROW] + _rows([(what, who) for what, who, _ in report["history"]], (60, 28))),
              (papers, [ROW] + _rows([(row["what"] + ("" if row["has_bill"] else " No bill"),) for row in papers], (50,)) + [5.0]),
              (without, [5.0 - (HEADING if papers else 0)])]
    used, high = 65.0 + (13 if report["mark"] else 0), layout.SHORT.high + FIRST     # head, figures and facts
    for shown, rows in [(report["beside"], beside)] + tables:
        if not shown:
            continue
        start = HEADING + sum(rows[:2])                              # a heading never stands alone
        for more, again in [(start, start)] + [(row, ROW + row) for row in rows[2:]]:    # the head of a table comes again
            used += more
            if used > high:
                used, high = again, layout.SHORT.high
    return min(used + HEADING + SPARE - (high - layout.SHORT.high), layout.SHORT.high)


def html(trip, short=False):
    """short: the same report in less room, for printing."""
    report = data(trip)
    expenses, look = report["totals"].expenses, layout.SHORT if short else layout.FULL
    report["beside"] = short and bool(report["types"]) and 0 < len(report["travellers"]) <= MOST_BESIDE and report["now"] != TAKEN_BACK
    if short:
        sheets, papers, without = [], originals(expenses, trip), _without(expenses)
        cards = [card for one in expenses for card in _file_cards(one, look)]
        strips = layout.strips(cards, _taken(report, papers, without))
        pages = [cards for _, cards in strips]
        heights = [_mm(height=high) for high, _ in strips]
    else:
        papers, without = [], []
        pages, sheets = placed(trip, expenses)
        heights = [""] * len(pages)
    dots = _dots(pages, DOTS_SHORT if short else DOTS)
    sizes = {"page_high": look.high, "head_high": layout.HEAD, "label_high": look.label, "border": BLUE_LINE, "gap": look.gap}
    return render_to_string("travel/report/report.html", dict(
        report, short=short, pages=[(high, [_drawn(one, trip, dots) for one in page]) for high, page in zip(heights, pages)], papers=papers, without=without,
        sheets=[dict(_bill(one), what=_cut(what_of(one, trip), 90)) for one in sheets], **{name: "{:.2f}".format(size) for name, size in sizes.items()},
        logo=_file(PICTURES, "logo-white.png", "image/png"),
        fonts=[(family, weight, _file(FONTS, "{}-{}.ttf".format(name, cut), "font/ttf"))
               for family, name in (("Latin", "Roboto"), ("Devanagari", "NotoSansDevanagari"))
               for weight, cut in (("normal", "Regular"), ("bold", "SemiBold"))]))
