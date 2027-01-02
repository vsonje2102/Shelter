"""The reports for accounts and management, and the Excel of one trip for everybody who may open that trip."""

import datetime
from urllib.parse import parse_qsl

from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from appraisal.services.excel import download
from travel import access, pages, words
from travel.services import report_pieces as pieces
from travel.services import reports as numbers
from travel.services import reports_excel
from travel.services import trip_excel as one_trip

GROUPS = (("totals", ("people", "types", "projects", "cities")), ("lists", ("trips", "expenses", "team")),
          ("follow", ("advances", "settle", "nobill", "papers", "kept")), ("books", ("tally",)))
PAGE_SIZE = 100
YEARS = 3


@access.reports_page
def reports(request, viewer):
    language, filters = pages.language_of(request, viewer), pieces.chosen(request.GET)
    return pages.page(request, viewer, "reports/index.html", {
        "tab": "reports", "groups": GROUPS, "query": filters.query(), "dates": numbers.dates_in_words(filters, language),
        "picked": numbers.picked_in_words(filters, language)})


@access.reports_page
def report_page(request, viewer, kind):
    if kind not in numbers.KINDS:
        raise Http404
    language, filters = pages.language_of(request, viewer), pieces.chosen(request.GET)
    found = numbers.Reports(filters, language)
    number = request.GET.get("page", "")
    tables = [shown(table, filters, int(number) if number.isdecimal() and len(number) < 6 else 1, language) for table in found.table(kind)]
    if kind == "people" and not filters.person:
        tables = tables[:1]    # open a person to see their trips
    return pages.page(request, viewer, "reports/report.html", {
        "tab": "reports", "kind": kind, "tables": tables, "filters": filters, "query": filters.query(), "notes": numbers.notes(filters, kind, language),
        "dates": numbers.dates_in_words(filters, language, kind), "picked": numbers.picked_in_words(filters, language), "picks": picks(filters, language, kind),
        "years": years(filters), "months": months(filters, language), "all_dates": filters.query(**{"from": "", "to": ""}),
        "is_all": filters.dates(kind) == (None, None), "sums": found.sums if kind in numbers.COST_KINDS else None,
        "asks_on": kind in pieces.AS_ON, "on": filters.on or timezone.localdate(), "today": timezone.localdate(), "others": parse_qsl(filters.query(on="")),
        "asks_day": kind in numbers.COST_KINDS, "asks_waiting": kind in numbers.COST_KINDS + ("papers", "team")})


@access.reports_page
def report_excel(request, viewer, kind):
    if kind not in numbers.KINDS + (numbers.ALL,):
        raise Http404
    filters = pieces.chosen(request.GET)
    return download(*reports_excel.book(filters, kind, pages.language_of(request, viewer), viewer.name))


@access.trip_page
def trip_excel(request, viewer, key):
    trip = access.trip_for(viewer, key)
    return download(*one_trip.book(trip, pages.language_of(request, viewer)))


# ---------------------------------------------------------------- what the page shows

def shown(table, filters, number, language):
    """A table for the template: the columns of the screen, one page of its rows, and its totals over all rows."""
    columns = [column for column in table.columns if column.screen]
    count = len(table.rows)
    last = max((count - 1) // PAGE_SIZE + 1, 1)
    number = min(max(number, 1), last)
    rows = []
    for row in table.rows[(number - 1) * PAGE_SIZE:number * PAGE_SIZE]:
        cells = [{"column": column, "text": cell(column.kind, row.values.get(column.code), language), "link": address(row.links.get(column.code), filters),
                  "empty": not row.values.get(column.code)} for column in columns]
        rows.append({"mark": row.mark, "cells": cells})
    totals = []
    for total in table.totals if count else ():
        first = next((place for place, column in enumerate(columns) if column.total), len(columns))
        cells = [cell(column.kind, table.sum(column.code, total), language) if column.total else "" for column in columns[first:]]
        totals.append({"title": total.title, "before": first, "cells": [{"column": column, "text": text} for column, text in zip(columns[first:], cells)]})
    return {"title": table.title, "note": table.note, "columns": columns, "rows": rows, "totals": totals, "count": count, "number": number, "last": last,
            "before": filters.query(page=number - 1) if number > 1 else "", "after": filters.query(page=number + 1) if number < last else ""}


def cell(kind, value, language):
    if value is None or value == "":
        return ""
    if kind == numbers.MONEY:
        return words.rupees(value)
    if kind == numbers.DAY:
        return words.day_words(value, language)
    if kind == numbers.MONTH:
        return month_words(value, language)
    return str(value)


def month_words(day, language):
    return "{} {}".format(words.MONTHS[words.known(language)][day.month - 1], day.year)


def address(link, filters):
    if not link:
        return ""
    name, value = link
    if name == "trip":
        return reverse("travel:trip", kwargs={"key": value})
    if name == "kept":
        return reverse("travel:trip", kwargs={"key": value}) + "#kept"
    return "{}?{}".format(reverse("travel:report_page", kwargs={"kind": name}), filters.query(**value))


def picks(filters, language, kind):
    """The lists to pick from: [{"name", "title", "options": [(value, text, picked)]}]."""
    texts, found = words.words(language), []
    for name, options in numbers.choices(language).items():
        if name == "person" and kind == "tally":
            continue
        picked = getattr(filters, name)
        found.append({"name": name, "title": texts["rp_f_" + name], "options": [(value, text, value == picked) for value, text in options]})
    return found


def years(filters):
    """Links to the last financial years."""
    first, _ = pieces.year_of(timezone.localdate())
    found = []
    for back in range(YEARS):
        start, end = pieces.year_of(first.replace(year=first.year - back))
        found.append(span_link(filters, "{}–{:02d}".format(start.year, end.year % 100), start, end))
    return found


def span_link(filters, text, start, end):
    return {"text": text, "query": filters.query(**{"from": start, "to": end}), "on": (filters.first, filters.last) == (start, end)}


def months(filters, language):
    """Links to the months of the financial year that is shown."""
    first, _ = pieces.year_of(filters.last or filters.first or timezone.localdate())
    found = []
    for place in range(12):
        start, end = pieces.month_of(datetime.date(first.year + (first.month + place - 1) // 12, (first.month + place - 1) % 12 + 1, 1))
        found.append(span_link(filters, month_words(start, language), start, end))
    return found
