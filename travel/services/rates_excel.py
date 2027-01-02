"""Rates and works as accounts writes them: on the page or as rows of an Excel file.

A file is checked by saving it for real and taking everything back, so the check says exactly what saving will do. Then the whole
file is saved, or nothing. A rate is never changed: a newer one with its own first day is added, so older trips keep theirs.
"""

import openpyxl
from django.db import transaction
from django.db.models import Q

from appraisal.models import Team
from appraisal.services import excel
from travel import constants as c
from travel import words
from travel.models import Person, Place, Rate, Traveller, Trip, Work
from travel.services import typed
from travel.services.refused import Refused

RATES, WORKS = "rates", "works"
SHEETS = {RATES: "Rates", WORKS: "Works"}
COLUMNS = {
    RATES: [("kind", "Kind"), ("city", "City"), ("origin", "From"), ("mode", "By"), ("team", "Team"), ("person", "Person"),
            ("amount", "Amount"), ("starts", "Starts")],
    WORKS: [("name", "Work"), ("name_mr", "Work in Marathi"), ("project", "Project"), ("donor", "Donor"), ("active", "Offered")],
}
NEEDED = {RATES: ("kind", "amount", "starts"), WORKS: ("name",)}
READ_ME = {
    RATES: ["One row is one rate. Keep the headings. Every row is checked before anything is saved.",
            "Kind: DA, Fare or Local. DA is the daily allowance. Local is local travel for one day.",
            "City: where the trip goes. Empty for DA and Local means every city. A new city is added by itself; the check shows it, so look at the spelling.",
            "From and By are for fares: the other city, and Train, Bus, Car, Flight or Auto. By may stay empty. The way back costs the same.",
            "Team or Person: only for DA, and only one of the two. Both empty means everybody. Write them as on the sheet Names.",
            "Amount: rupees, for DA and Local for one day, for a fare for one person and one way.",
            "Starts: the first day of this rate, like 2027-04-01 or 1/4/2027 (day, month, year).",
            "To change a rate, add a row with a newer day. Older trips keep the older rate."],
    WORKS: ["One row is one work. Keep the headings. Every row is checked before anything is saved.",
            "A work that is there already is found by its name and changed. A new name is added. Nothing is removed.",
            "To change only some things, delete the other columns. An empty cell empties it.",
            "Offered: yes or no. With no, the work is not offered for new trips."],
}
LANGUAGES = (words.ENGLISH, words.MARATHI)


def one_line(text, most, code="of_name"):
    text = " ".join((text or "").split())
    if len(text) > most:
        raise Refused("of_long", n=most)
    if not text and code:
        raise Refused(code)
    return text


# ---------------------------------------------------------------- one rate

class Draft:
    """A rate that somebody wants to add."""

    def __init__(self, kind, amount, starts, place=None, origin=None, mode="", team=None, person=None):
        self.kind, self.amount, self.starts, self.place, self.origin = kind, amount, starts, place, origin
        self.mode, self.team, self.person = mode, team, person

    def check(self, me=None):
        if self.kind not in dict(c.RATE_KINDS):
            raise Refused("of_kind")
        if self.kind == c.FARE:
            if self.place is None or self.origin is None or self.place.pk == self.origin.pk:
                raise Refused("of_two_cities")
            if self.mode and self.mode not in dict(c.MODES):
                raise Refused("of_mode")
        elif self.origin or self.mode:
            raise Refused("of_only_fare")
        if self.kind != c.DA and (self.team or self.person):
            raise Refused("of_only_da")
        if self.team and self.person:
            raise Refused("of_one_owner")
        if self.person and me and self.person.pk == me.pk:
            raise Refused("of_own_rate")

    def others(self):
        """The same rate with other first days. A fare is the same both ways."""
        rows = Rate.objects.filter(kind=self.kind, mode=self.mode, team=self.team, person=self.person)
        if self.kind == c.FARE:
            return rows.filter(Q(place=self.place, origin=self.origin) | Q(place=self.origin, origin=self.place))
        return rows.filter(place=self.place)


def add(draft, viewer):
    """The new Rate, or None where exactly this one is there already."""
    draft.check(viewer.person)
    there = draft.others().filter(starts=draft.starts).first()
    if there:
        if there.amount == draft.amount:
            return None
        raise Refused("of_rate_there", amount=there.amount)
    return Rate.objects.create(kind=draft.kind, place=draft.place, origin=draft.origin, mode=draft.mode, team=draft.team, person=draft.person,
                               amount=draft.amount, starts=draft.starts, added_by=viewer.login)


def newer(rate, amount, starts, viewer):
    """The same rate with another amount from a later day."""
    if starts <= rate.starts:
        raise Refused("of_later_day")
    return add(Draft(rate.kind, amount, starts, rate.place, rate.origin, rate.mode, rate.team, rate.person), viewer)


def is_used(rate):
    """May a trip have been counted with this rate? Then it stays, so that the amounts of that trip can be explained."""
    if rate.kind == c.DA:
        rows = Traveller.objects.filter(rate=rate.amount, trip__start__gte=rate.starts)
        rows = rows.filter(trip__place=rate.place) if rate.place_id else rows
        rows = rows.filter(person=rate.person) if rate.person_id else rows
        return rows.exists()
    rows = Trip.objects.filter(start__gte=rate.starts, asked_at__gte=rate.created_on)
    if rate.kind == c.FARE:
        return rows.filter(Q(place=rate.place, origin=rate.origin) | Q(place=rate.origin, origin=rate.place)).exists()
    return (rows.filter(place=rate.place) if rate.place_id else rows).exists()


def remove(rate):
    if is_used(rate):
        raise Refused("of_rate_used")
    rate.delete()


# ---------------------------------------------------------------- rows of a file

def _codes(pairs, name):
    """{what somebody may write, in small letters: code}"""
    found = {}
    for code, label in pairs:
        for text in [code, label] + [words.words(language).get(name + code, code) for language in LANGUAGES]:
            found[text.lower()] = code
    return found


class Names:
    """Cities, teams and people by name whatever the capitals. Read once for a whole file."""

    def __init__(self):
        self.kinds, self.modes = _codes(c.RATE_KINDS, "of_rate_"), _codes(c.MODES, "mode_")
        self.places = {}
        for place in Place.objects.all():
            self.places[place.name.lower()] = place
            if place.name_mr:
                self.places.setdefault(place.name_mr.lower(), place)
        self.teams = {team.name.lower(): team for team in Team.objects.all()}
        self.people = {}
        for person in Person.objects.filter(is_active=True):
            self.people.setdefault(person.name.lower(), []).append(person)

    def place(self, text, new):
        if not text:
            return None
        key = " ".join(text.lower().split())
        if key not in self.places:
            self.places[key] = Place.objects.create(name=one_line(text, 60))
            new.append(self.places[key].name)
        return self.places[key]

    def team(self, text):
        if text and text.lower() not in self.teams:
            raise Refused("of_no_team", name=text)
        return self.teams[text.lower()] if text else None

    def person(self, text):
        found = self.people.get(" ".join(text.lower().split()), [])
        if text and len(found) != 1:
            raise Refused("of_two_people" if found else "of_no_person", name=text)
        return found[0] if text else None


def _rate_row(row, names, viewer, new):
    kind = names.kinds.get(row["kind"].lower())
    if kind is None:
        raise Refused("of_kind")
    mode = row.get("mode", "").lower()
    if mode and mode not in names.modes:
        raise Refused("of_mode")
    amount, starts = typed.amount(row["amount"]), typed.day(row["starts"])
    team, person = names.team(row.get("team", "")), names.person(row.get("person", ""))
    place, origin = names.place(row.get("city", ""), new), names.place(row.get("origin", ""), new)
    draft = Draft(kind, amount, starts, place, origin, names.modes.get(mode, ""), team, person)
    return "add" if add(draft, viewer) else "same"


def _work_row(row, names, viewer, new):
    name = one_line(row["name"], 100)
    work = Work.objects.filter(name__iexact=name).first() or Work(name=name)
    before = (work.pk, work.name_mr, work.project, work.donor, work.is_active)
    for field, most in (("name_mr", 140), ("project", 140), ("donor", 140)):
        if field in row:
            setattr(work, field, one_line(row[field], most, ""))
    if "active" in row:
        work.is_active = excel.yes(row["active"], True)
        if work.is_active is None:
            raise Refused("of_yes_no")
    if before == (work.pk, work.name_mr, work.project, work.donor, work.is_active) and work.pk:
        return "same"
    work.save()
    return "change" if before[0] else "add"


def _store(kind, rows, viewer):
    """[{"row", "cells", "action", "new", "problem"}]: what became of every row."""
    plan, names, work, seen = [], Names() if kind == RATES else None, _rate_row if kind == RATES else _work_row, {}
    for row in rows:
        entry = {"row": row["row"], "cells": [row.get(key, "") for key, _ in COLUMNS[kind]], "action": "", "new": [], "problem": None}
        plan.append(entry)
        try:
            same = "|".join(entry["cells"]).lower() if kind == RATES else row["name"].lower()
            if same in seen:
                raise Refused("of_row_twice", n=seen[same])
            seen[same] = row["row"]
            entry["action"] = work(row, names, viewer, entry["new"])
        except Refused as refused:
            entry["problem"] = refused
    return plan


def read(kind, upload):
    return excel.read(upload, SHEETS[kind], COLUMNS[kind], NEEDED[kind])


def check(kind, rows, viewer):
    """The plan of this file. Nothing is saved."""
    plan = []
    excel.tried(lambda: plan.extend(_store(kind, rows, viewer)))
    return plan


@transaction.atomic
def save(kind, rows, viewer):
    """All rows or none. Returns how many were added and changed."""
    plan = _store(kind, rows, viewer)
    if any(entry["problem"] for entry in plan):
        raise Refused("of_file_changed")
    return excel.counted(plan)


def template(kind):
    """An empty sheet with the headings, how to fill it, and the names that may be written."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = SHEETS[kind]
    sheet.append([heading + (" *" if key in NEEDED[kind] else "") for key, heading in COLUMNS[kind]])
    excel.head_row(sheet, width=20)
    sheet.freeze_panes = "A2"
    notes = book.create_sheet("Read me")
    for text in READ_ME[kind]:
        notes.append([text])
    notes.column_dimensions["A"].width = 140
    if kind == RATES:
        lists = (("City", Place.objects.filter(is_active=True)), ("Team", Team.objects.all()), ("Person", Person.objects.filter(is_active=True)))
        known = book.create_sheet("Names")
        for column, (heading, rows) in enumerate(lists, 1):
            known.cell(1, column, heading)
            for line, name in enumerate(rows.values_list("name", flat=True), 2):
                cell = known.cell(line, column, name)
                cell.data_type = "s"       # a name that starts with = is no formula
        excel.head_row(known, width=32)
    return excel.saved(book)
