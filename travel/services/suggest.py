"""What the forms offer first: simple counts of earlier trips and accepted expenses. A suggestion only fills the form.

What other people paid is shown as a middle amount, without a name and without their own words.
"""

from collections import OrderedDict
from decimal import Decimal
from statistics import median

from django.db.models import Q
from django.utils import timezone

from travel import constants as c
from travel.models import Expense, Place, Trip, Work
from travel.services.rates import YEAR

TRIPS_LOOKED_AT = 10
MOST_OWN, MOST = 4, 6


def last_trips(person):
    """The newest trips this person was on or asked for, without those that came to nothing."""
    rows = Trip.objects.filter(Q(maker=person) | Q(travellers__person=person, travellers__state=c.IN)).exclude(state__in=c.DEAD)
    return list(rows.select_related("place", "origin", "work").order_by("-start", "-pk").distinct()[:TRIPS_LOOKED_AT])


def last_asked(person):
    """The trip that "Same as before" copies."""
    return Trip.objects.filter(maker=person,
                               place__is_active=True).exclude(state__in=c.DEAD).select_related("place", "origin",
                                                                                               "work").order_by("-start", "-pk").first()


def _used_first(rows, used):
    """rows, with those that were used first. used: ids, the newest first."""
    order = {pk: place for place, pk in reversed(list(enumerate(used)))}
    return sorted(rows, key=lambda row: order.get(row.pk, len(used)))


def places(trips):
    return _used_first(Place.objects.filter(is_active=True), [one.place_id for one in trips])


def works(trips):
    return _used_first(Work.objects.filter(is_active=True), [one.work_id for one in trips if one.work_id])


def went_along(person, trips):
    """Ids of the people who came on the last trip."""
    if not trips:
        return []
    return [row.person_id for row in trips[0].travellers.filter(state=c.IN, person__is_active=True) if row.person_id != person.pk]


# ---------------------------------------------------------------- expenses

def _rows():
    return Expense.objects.filter(state=c.ACCEPTED, removed_at__isnull=True, trip__taken_back_at__isnull=True).order_by("-day", "-pk")


def _offer(one, amount, own):
    return {"head": one.head, "what": one.what, "what_text": one.what_text if own else "", "mode": one.mode, "amount": amount, "pay": one.pay if own
            else "", "own": own}


def paid_before(person, trip):
    """Up to six expenses to take with one tap: the person's own accepted ones, those in this city first, then the middle
    amounts of what others paid in this city in the last twelve months."""
    found = OrderedDict()
    own = list(_rows().filter(payer=person).select_related("trip")[:60])
    for one in sorted(own, key=lambda row: row.trip.place_id != trip.place_id):
        found.setdefault((one.head, one.what, one.what_text.lower(), one.mode), _offer(one, one.amount, True))
    found = OrderedDict(list(found.items())[:MOST_OWN])
    others = OrderedDict()
    rows = _rows().filter(trip__place=trip.place_id,
                          day__gte=timezone.localdate() - YEAR).exclude(payer=person).exclude(what="").exclude(head=c.HOTEL)
    for one in rows[:500]:
        others.setdefault((one.head, one.what, "", one.mode), []).append(one)
    for key, ones in sorted(others.items(), key=lambda pair: -len(pair[1])):
        if len(found) >= MOST:
            break
        middle = Decimal(median(one.amount for one in ones)).quantize(Decimal("1"))
        if key not in found and middle:
            found[key] = _offer(ones[0], middle, False)
    return list(found.values())
