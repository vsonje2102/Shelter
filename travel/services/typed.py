"""What somebody typed or a cell of Excel holds: an amount and a day."""

import datetime
import re
from decimal import Decimal

from travel import constants as c
from travel.services.refused import Refused

AMOUNT = re.compile(r"^(\d{1,9}|\d{1,3}(,\d{2,3})*,\d{3})(\.\d{1,2})?$")   # 450,50 is no amount: read without its comma it would be 45050
DAY_FORMS = ("%Y-%m-%d", "%d-%m-%Y")


def amount(text):
    """1200, 1,200.50, ₹1,200 or Rs. 1,200/-. Refused where it is no amount, and never a guess."""
    text = re.sub(r"₹|^(Rs\.?|INR)|/-$", "", re.sub(r"\s", "", str(text or "")), flags=re.I)
    if not AMOUNT.match(text) or Decimal(text.replace(",", "")) > c.MOST:
        raise Refused("amount")
    return Decimal(text.replace(",", ""))


def day(text, empty=None):
    """2027-01-31, 31-1-2027, 31/1/2027 or 31.1.2027: the day stands before the month, as people here write it."""
    text = re.sub(r"[./]", "-", str(text or "").strip())
    if not text and empty:
        return empty
    for form in DAY_FORMS:
        try:
            found = datetime.datetime.strptime(text, form).date()
        except ValueError:
            continue
        if 2000 <= found.year <= 2100:
            return found
    raise Refused("of_day")


def number(text):
    """The id of a row, or 0."""
    text = str(text or "")
    return int(text) if re.match(r"^\d{1,9}$", text) else 0
