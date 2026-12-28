"""Allow old-date corrections for many entries from one file (CSV or XLSX).

Columns: slum (name or id), household number, form (tracking, daily or factsheet), days (1 to 30), reason, and
optionally entry date (DD-MM-YYYY, the day of the visit) to choose one entry when the household has several of that
form (Daily Reporting was often filled more than once). A day the entry already holds that is the same or later is
kept: a file never shortens it ("Already allowed until ...").
`check` reads only the web app's copy and says for every row what was found; nothing is written. `apply` checks the
rows again the same way and saves each ready row through safe_write (preview, then confirm) as its own logged
change, with the row's reason. A row whose live reading has a warning or an error is not written: it is reported,
to be done from the entry on the slum page where the warning can be read and ticked.

Households are matched as everywhere on the desk: whole numbers, leading zeros, spaces and case ignored, never a
part of a number (42 is 0042, never 142 or 420).
"""

import csv
import io
import re
from datetime import date, datetime

from django.urls import reverse
from openpyxl import load_workbook

from avni.client import AvniError
from mastersheet.sheet.legacy import normalize_household_number
from mastersheet.sheet_views import slum_index
from master.models import Slum
from sanitation_desk import permissions
from sanitation_desk.models import MIN_REASON_LENGTH
from sanitation_desk.services import budget, days, entries, old_date, safe_write, slum_view

MAX_ROWS = 500
MAX_BYTES = 2 * 1024 * 1024
APPLY_BATCH = 5          # rows per apply request: about 7 AVNI calls each, well inside the desk's minute
COLUMNS = ("slum", "household", "form", "days", "reason")
OPTIONAL = ("entry_date",)
WIDTH = 20               # cells read per spreadsheet row (XLSX): the six columns with room for a few others before them
HEADERS = {
    "slum": "slum", "slum id": "slum", "slum name": "slum",
    "household number": "household", "household": "household", "house number": "household", "house": "household",
    "household no": "household", "house no": "household",
    "form": "form", "days": "days", "reason": "reason",
    "entry date": "entry_date", "entry day": "entry_date", "visit date": "entry_date", "encounter date": "entry_date",
}
FORMS = {"tracking": "tracking", "toilet tracking": "tracking", "daily": "daily", "daily reporting": "daily",
         "factsheet": "factsheet", "family factsheet": "factsheet"}
READY = "ready"
STATES = {
    READY: "Ready", "slum_not_found": "Slum not found", "slum_ambiguous": "Several slums with this name",
    "household_not_found": "Household not found", "household_ambiguous": "Several households with this number",
    "several_entries": "Several entries", "no_entry": "No entry", "invalid_days": "Invalid days",
    "invalid_form": "Unknown form", "invalid_reason": "Reason missing or too short", "repeated": "Repeated row",
    "not_applied": "Not written", "unchanged": "Already allowed", "invalid_entry_date": "Invalid entry date",
}


def header_key(value):
    text = re.sub(r"[\s_]+", " ", str(value or "")).strip().lower()
    return HEADERS.get(text.rstrip(".").replace(".", ""))


def cell_text(value):
    """A cell as text: Excel's 578.0 is 578, a date cell is DD-MM-YYYY, blanks are empty."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.strftime("%d-%m-%Y")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def read_upload(name, data):
    """[{line, slum, household, form, days, reason, entry_date}] from a CSV or XLSX file. ValueError with the message
    to show. A spreadsheet is read row by row and only its first WIDTH columns; reading stops at the first row over
    MAX_ROWS, so a large sheet is never held whole, and the workbook is closed after."""
    lowered = (name or "").lower()
    if len(data) > MAX_BYTES:
        raise ValueError("This file is larger than 2 MB. Split it into smaller files.")
    if lowered.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("The file could not be read: save the CSV as UTF-8.")
        return rows_of(csv.reader(io.StringIO(text)), spreadsheet=False)
    if lowered.endswith((".xlsx", ".xlsm")):
        try:
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001 - any unreadable file gets the same plain answer
            raise ValueError("The file could not be read as a spreadsheet ({}).".format(type(exc).__name__))
        try:
            return rows_of(sheet_rows(book), spreadsheet=True)
        finally:
            book.close()
    raise ValueError("Upload a CSV or XLSX file.")


def sheet_rows(book):
    """The first sheet's rows, WIDTH cells each, one at a time."""
    rows = book.active.iter_rows(max_col=WIDTH, values_only=True)
    while True:
        try:
            row = next(rows)
        except StopIteration:
            return
        except Exception as exc:  # noqa: BLE001 - a broken sheet part gets the same plain answer
            raise ValueError("The file could not be read as a spreadsheet ({}).".format(type(exc).__name__))
        yield list(row)


def rows_of(table, spreadsheet):
    """The rows under the heading row of `table` (an iterator of lists of cells); blank rows are left out."""
    table = iter(table)
    heading = next(table, None)
    if heading is None:
        raise ValueError("The file is empty.")
    keys = [header_key(cell) for cell in heading]
    missing = [column for column in COLUMNS if column not in keys]
    if missing:
        named = {"household": "household number"}
        raise ValueError("The first row must name the columns: slum, household number, form, days, reason. Missing: {}.{}".format(
            ", ".join(named.get(column, column) for column in missing),
            " Only the first {} columns of a spreadsheet are read.".format(WIDTH) if spreadsheet else ""))
    where = {column: keys.index(column) for column in COLUMNS + OPTIONAL if column in keys}
    rows = []
    for number, line in enumerate(table, 2):
        cells = {column: cell_text(line[index]) if index < len(line) else "" for column, index in where.items()}
        if not any(cells.values()):
            continue
        cells.setdefault("entry_date", "")
        rows.append(dict(cells, line=number))
        if len(rows) > MAX_ROWS:
            raise ValueError("This file has more than {} rows; at most {} rows are taken at once. Split it into smaller "
                             "files.".format(MAX_ROWS, MAX_ROWS))
    if not rows:
        raise ValueError("The file has no rows under its headings.")
    return rows


def clean_raw(row):
    """One row as the page sends it back for applying; ValueError when it is not in that shape."""
    if not isinstance(row, dict) or not isinstance(row.get("line"), int) or isinstance(row.get("line"), bool):
        raise ValueError
    cleaned = {"line": row["line"]}
    for column in COLUMNS + OPTIONAL:
        value = row.get(column, "" if column in OPTIONAL else None)
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError
        cleaned[column] = value
    return cleaned


def collapse(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


class Finder(object):
    """Slums the user may open, and each slum's households from the copy, read once per file."""

    def __init__(self, user):
        self.user = user
        self.allowed = {row["id"]: row for row in slum_index(user)}
        self.homes = {}

    def slum(self, text):
        """(slum or None, state, message)."""
        text = text.strip()
        if text.isdigit():
            ids = [int(text)] if int(text) in self.allowed else []
        else:
            ids = [pk for pk, row in self.allowed.items() if collapse(row["name"]) == collapse(text)]
        if not text or not ids:
            return None, "slum_not_found", "No slum “{}” among the slums you can open. Write its name as on the desk, or its id.".format(text)
        if len(ids) > 1:
            places = ", ".join(sorted("{} (id {}, {})".format(self.allowed[pk]["name"], pk, self.allowed[pk]["city"]) for pk in ids))
            return None, "slum_ambiguous", "Several slums are called “{}”: {}. Write the slum id instead.".format(text, places)
        slum = Slum.objects.select_related("electoral_ward__administrative_ward__city__name").get(pk=ids[0])
        if not permissions.slum_allowed(self.user, slum):
            return None, "slum_not_found", "No slum “{}” among the slums you can open.".format(text)
        return slum, READY, ""

    def households(self, slum):
        if slum.pk not in self.homes:
            found = slum_view.households(slum)
            by_number = {}
            for row in found.values():
                by_number.setdefault((normalize_household_number(row["number"]) or "").upper(), []).append(row)
            self.homes[slum.pk] = (found, by_number)
        return self.homes[slum.pk]


def check(user, rows, finder=None):
    """Every row with what was found for it. Reads the web app's copy only."""
    finder = finder or Finder(user)
    checked, taken = [], {}
    for raw in rows:
        checked.append(check_one(finder, raw, taken))
    return checked


def check_one(finder, raw, taken):
    row = {"line": raw["line"], "raw": dict(raw), "slum_id": None, "slum_name": "", "number": raw["household"], "household_uuid": "",
           "form": "", "form_label": raw["form"], "entry_uuid": "", "entry_day": "", "days": None, "until": "", "until_shown": "",
           "reason": raw["reason"], "state": READY, "message": ""}

    def refuse(state, message):
        row.update(state=state, state_label=STATES[state], message=message)
        return row

    slum, state, message = finder.slum(raw["slum"])
    if slum is None:
        return refuse(state, message)
    row.update(slum_id=slum.pk, slum_name=slum.name)
    kind = FORMS.get(collapse(raw["form"]))
    if kind is None:
        return refuse("invalid_form", "Form “{}” is not one of: tracking, daily, factsheet.".format(raw["form"]))
    profile = entries.PROFILES[kind]
    row.update(form=kind, form_label=profile.label)
    count = old_date.days_from(raw["days"])
    if count is None:
        return refuse("invalid_days", "Days “{}” must be a whole number from {} to {}.".format(raw["days"], old_date.MIN_DAYS, old_date.MAX_DAYS))
    day = old_date.until(count)
    row.update(days=count, until=day.isoformat(), until_shown=days.show(day))
    if len(raw["reason"].strip()) < MIN_REASON_LENGTH:
        return refuse("invalid_reason", "Write the reason in at least {} characters.".format(MIN_REASON_LENGTH))
    found, by_number = finder.households(slum)
    text = raw["household"].strip()
    matches = [found[text]] if text in found else by_number.get((normalize_household_number(text) or "").upper(), []) if text else []
    if not matches:
        return refuse("household_not_found", "No household “{}” in {}.".format(text, slum.name))
    if len(matches) > 1:
        return refuse("household_ambiguous", "{} households hold number {} in {}: open the slum and choose there.".format(
            len(matches), text, slum.name))
    household = matches[0]
    row.update(number=household["number"], household_uuid=household["uuid"])
    listed = (household.get("all_entries") or {}).get(kind) or []
    if not listed:
        return refuse("no_entry", "House {} has no {}.".format(household["number"], profile.noun))
    written = (raw.get("entry_date") or "").strip()
    if written:
        wanted = days.strict_day(written)
        if wanted is None:
            return refuse("invalid_entry_date", "Entry date “{}” is not a date. Write it as DD-MM-YYYY.".format(written))
        on_day = [entry for entry in listed if entry["day"] == wanted.isoformat()]
        if not on_day:
            return refuse("no_entry", "House {} has no {} of {}. {}".format(
                household["number"], profile.noun, days.show(wanted), entries_text(listed, profile)))
        if len(on_day) > 1:
            return refuse("several_entries", "House {} has {} {} of {}: open it on the slum page and allow the right one "
                          "there.".format(household["number"], len(on_day), plural_noun(profile.noun), days.show(wanted)))
        listed = on_day
    elif len(listed) > 1:
        return refuse("several_entries", "House {} has {}: add its entry date (DD-MM-YYYY) in an “entry date” column to choose one.".format(
            household["number"], entries_text(listed, profile, own=False)))
    row.update(entry_uuid=listed[0]["uuid"], entry_day=listed[0]["day_shown"])
    if listed[0]["uuid"] in taken:
        return refuse("repeated", "The same entry is on line {} already.".format(taken[listed[0]["uuid"]]))
    taken[listed[0]["uuid"]] = raw["line"]
    row["state_label"] = STATES[READY]
    return row


def entries_text(listed, profile, own=True):
    """'2 daily reporting entries, of 12-11-2026 and 03-10-2026' (newest first); with own, 'It has ... .'."""
    shown = [entry["day_shown"] or "no date" for entry in listed]
    dates = shown[0] if len(shown) == 1 else "{} and {}".format(", ".join(shown[:-1]), shown[-1])
    count = "1 {}".format(profile.noun) if len(listed) == 1 else "{} {}".format(len(listed), plural_noun(profile.noun))
    return "It has {}, of {}.".format(count, dates) if own else "{}, of {}".format(count, dates)


def plural_noun(noun):
    return noun[:-1] + "ies" if noun.endswith("y") else noun + "s"


def counts(rows):
    ready = sum(1 for row in rows if row["state"] == READY)
    return {"rows": len(rows), "ready": ready, "not_ready": len(rows) - ready}


def apply(user, rows, api=None):
    """Check the rows again, then save each ready one as its own change. [row with state and message]."""
    api = api or safe_write.default_api()
    checked, busy = check(user, rows), ""
    for row in checked:
        if row["state"] != READY:
            continue
        if busy:
            row.update(state="not_applied", state_label=STATES["not_applied"], message=busy)
            continue
        try:
            apply_one(user, row, api)
        except budget.Busy as exc:
            busy = "Not sent: {}".format(exc)
            row.update(state="not_applied", state_label=STATES["not_applied"], message=busy)
        except safe_write.Refused as exc:
            row.update(state="not_applied", state_label=STATES["not_applied"], message=str(exc))
        except AvniError as exc:
            row.update(state="not_applied", state_label=STATES["not_applied"], message="AVNI did not answer as expected ({}). Nothing was changed.".format(exc.status_code))
    return checked


def apply_one(user, row, api):
    slum = Slum.objects.get(pk=row["slum_id"])
    # only_longer: a day the entry already holds that is the same or later is kept (a file never shortens it)
    item = {"uuid": row["entry_uuid"], "wanted": {"set": {old_date.FLAG: row["until"]}, "only_longer": True}}
    reviewed = safe_write.preview(user, slum, row["form"], [item], api=api)
    record = reviewed["records"][0]
    problems = record["errors"] + [warning["text"] for warning in record["warnings"]]
    if problems:
        row.update(state="not_applied", state_label=STATES["not_applied"], message="Not written: " + " ".join(problems) +
                   (" Allow it from the entry on the slum page, where the warning can be checked." if not record["errors"] else ""))
        return
    if not reviewed["token"]:
        said = [note for note in record["notes"] if note.startswith("Already allowed until")]
        row.update(state="unchanged", state_label=STATES["unchanged"],
                   message=said[0] if said else old_date.already_text(days.strict_day(row["until"])))
        return
    change_set = safe_write.confirm(user, reviewed["token"], [], old_date.CATEGORY, row["reason"], api=api)
    saved = change_set.records.first()
    row.update(state=saved.status, state_label=saved.get_status_display(), message=saved.error,
               url=reverse("sanitation_desk:change_detail", args=[change_set.pk]))
