"""Which rate counts, and what a trip will probably cost."""

import datetime
from decimal import Decimal
from statistics import median

from django.db.models import Q
from django.utils import timezone

from travel import constants as c
from travel.models import Expense, Rate, Setup
from travel.services.money import paise

YEAR = datetime.timedelta(days=365)


def _newest(rows, day):
    return rows.filter(starts__lte=day).select_related("place", "team", "person").order_by("-starts", "-id").first()


def da_for(person, place, day):
    """The most exact rate: of this person, then of their team, then of everybody; each for this city first."""
    rows = Rate.objects.filter(kind=c.DA)
    owners = [Q(person=person)] + ([Q(team=person.team_id)] if person.team_id else []) + [Q(person__isnull=True, team__isnull=True)]
    for owner in owners:
        for where in (Q(place=place), Q(place__isnull=True)):
            found = _newest(rows.filter(owner, where), day)
            if found:
                return found
    return None


def fares(origin, place, day):
    """{mode: amount} between two cities, either way."""
    if origin is None or place is None:
        return {}
    found = {}
    way = Q(origin=origin, place=place) | Q(origin=place, place=origin)
    for mode, _ in c.MODES:
        rate = _newest(Rate.objects.filter(way, kind=c.FARE, mode=mode), day)
        if rate:
            found[mode] = rate.amount
    rate = _newest(Rate.objects.filter(way, kind=c.FARE, mode=""), day)
    if rate:
        found[""] = rate.amount
    return found


def local_for(place, day):
    for where in (Q(place=place), Q(place__isnull=True)):
        found = _newest(Rate.objects.filter(where, kind=c.LOCAL), day)
        if found:
            return found.amount
    return None


def owner_words(rate):
    who = rate.person.name if rate.person_id else rate.team.name if rate.team_id else "Everybody"
    return "{}, {}".format(who, rate.place.name if rate.place_id else "every city")


def set_rate(traveller, trip):
    """Finds the DA rate of a traveller. One that is there stays, so a later change of rates never alters a trip."""
    if traveller.rate is not None:
        return
    found = da_for(traveller.person, trip.place, trip.start)
    if found:
        traveller.rate, traveller.rate_for = found.amount, owner_words(found)
        traveller.save(update_fields=["rate", "rate_for"])


def fill(trip):
    """For trips asked while there was no rate: takes the one that is there now, until accounts has finished."""
    if trip.state in c.LIVE and trip.state != c.SETTLE:
        for row in trip.travellers.filter(rate__isnull=True).select_related("person"):
            set_rate(row, trip)


def hotel_night(place, day=None):
    """The middle amount of accepted hotel bills for one night and one person in this city, last twelve months. Only a guess for
    the form: an expense has no number of nights, so a bill is divided by the nights of its trip."""
    day = day or timezone.localdate()
    found = []
    rows = Expense.objects.filter(head=c.HOTEL, state=c.ACCEPTED, removed_at__isnull=True, trip__place=place, trip__taken_back_at__isnull=True,
                                  day__gte=day - YEAR).select_related("trip").prefetch_related("for_rows")
    by_trip = {}
    for one in rows:
        by_trip.setdefault(one.trip, []).append(one)
    for trip, bills in by_trip.items():
        nights = max((trip.end - trip.start).days, 1)
        people = {row.person_id for one in bills for row in one.for_rows.all()} or {trip.holder_id}
        found.append(sum(one.amount for one in bills) / nights / len(people))
    return Decimal(int(round(median(found) / 10) * 10)) if found else None


def edge_part(day, start, end):
    """Percent of the DA that this day gives."""
    return Setup.get().edge_day if day in (start, end) else 100


def estimate(origin, place, start, end, people, off=()):
    """What the trip will probably cost: {"da": [(person, days, rate or None, amount)], "fare", "hotel", "local", "total", "missing": [codes]}.
    off: {(person id, day)} that is already on another trip."""
    days, off = [start + datetime.timedelta(days=n) for n in range((end - start).days + 1)], set(off)
    lines, missing = [], []
    for person in people:
        rate = da_for(person, place, start)
        count = sum(Decimal(edge_part(day, start, end)) / 100 for day in days if (person.pk, day) not in off)
        lines.append((person, count, rate.amount if rate else None, paise(rate.amount * count) if rate else c.ZERO))
    if any(rate is None for _, _, rate, _ in lines):
        missing.append("da")
    fare = fares(origin, place, start)
    fare_sum = paise(min(fare.values()) * 2 * len(lines)) if fare else c.ZERO
    nights, night = len(days) - 1, hotel_night(place)
    hotel = paise(night * nights * len(lines)) if night else c.ZERO
    local = local_for(place, start)
    local_sum = paise(local * len(days)) if local else c.ZERO
    missing += [code for code, found in (("fare", fare), ("hotel", night or not nights), ("local", local)) if not found]
    return {"da": lines, "fare": fare_sum, "hotel": hotel, "local": local_sum, "missing": missing,
            "total": sum((line[3] for line in lines), c.ZERO) + fare_sum + hotel + local_sum}
