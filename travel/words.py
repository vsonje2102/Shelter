"""Every word that people read in travel, in simple English and Marathi, and how money and days are written.

The texts stand in words_team.py (the team's pages), words_office.py (manager and accounts), words_events.py (history and
mails) and words_shared.py (used by more than one of them). Each is {name: (English, Marathi)}. A text without Marathi is a
mistake that tests/test_words.py finds. Hindi is not written yet: people with Hindi on the staff list read English.
"""

from decimal import Decimal
from functools import lru_cache
from importlib import import_module

from appraisal.constants import ENGLISH, MARATHI

PARTS = ("words_shared", "words_team", "words_office", "words_events", "words_reports", "words_bills")
LANGUAGES = ((ENGLISH, "English"), (MARATHI, "मराठी"))
MONTHS = {ENGLISH: ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
          MARATHI: ("जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर")}
WEEKDAYS = {ENGLISH: ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
            MARATHI: ("सोमवार", "मंगळवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")}


def known(language):
    return MARATHI if language == MARATHI else ENGLISH


@lru_cache(maxsize=None)
def words(language):
    """{name: text} in this language."""
    place, found = 1 if known(language) == MARATHI else 0, {}
    for part in PARTS:
        for name, pair in import_module("travel." + part).TEXTS.items():
            if name in found:
                raise ValueError("The text {} stands in two files".format(name))
            found[name] = pair[place] or pair[0]
    return found


def say(language, _text, **values):
    """One text with its values filled in, of which one may be called name."""
    return words(language)[_text].format(**values)


def rupees(amount):
    """₹1,23,456 or ₹99.50: Indian groups, digits as on the bill in both languages, paise only where there are some."""
    amount = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    sign, digits = "-" if amount < 0 else "", "{:.2f}".format(abs(amount))
    whole, part = digits.split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "{}₹{}{}".format(sign, ",".join(groups + [tail]), "" if part == "00" else "." + part)


def day_short(day, language=ENGLISH):
    return "{} {}".format(day.day, MONTHS[known(language)][day.month - 1])


def day_words(day, language=ENGLISH):
    return "{} {}".format(day_short(day, language), day.year)


def day_long(day, language=ENGLISH):
    return "{}, {}".format(WEEKDAYS[known(language)][day.weekday()], day_words(day, language))


def span(start, end, language=ENGLISH):
    """11 to 15 Jan; 30 Jan to 2 Feb."""
    if start == end:
        return day_short(start, language)
    first = str(start.day) if (start.year, start.month) == (end.year, end.month) else day_short(start, language)
    return ("{} ते {}" if known(language) == MARATHI else "{} to {}").format(first, day_short(end, language))


def named(row, language):
    """A city or a work in this language."""
    return (getattr(row, "name_mr", "") or row.name) if known(language) == MARATHI and row else row.name if row else ""
