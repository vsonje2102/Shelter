"""The end of a trip: accounts finishes checking, the balance is settled, the trip closes. After that only new entries."""

from django.db import transaction
from django.utils import timezone

from travel import access
from travel import constants as c
from travel.models import Correction, Expense, Money
from travel.services.history import note
from travel.services.money import paise, totals, with_left
from travel.services.refused import Refused
from travel.services.trips import allow, close_when_even, lock, lock_seen, moved, use_kept, whole


def _accounts(viewer, trip):
    if not access.acts_for_accounts(viewer, trip):
        raise Refused("not_yours")


def in_the_way(trip, found=None):
    """Why accounts cannot finish yet: [(code, values)]."""
    found, why = found or totals(trip), []
    new = [one.label for one in found.expenses if one.state == c.NEW]
    if new:
        why.append(("unchecked", {"numbers": ", ".join(new)}))
    if trip.extras.filter(state=c.WAITING).exists():
        why.append(("extra_waits", {}))
    if found.without_rate:
        why.append(("without_rate", {"name": ", ".join(one.name for one in found.without_rate)}))
    if trip.next_holder_id:
        why.append(("pass_waits", {}))
    return why


@transaction.atomic
def finish(viewer, trip, version):
    """Every expense is looked at: the sums stand, and the balance has to be settled."""
    trip = lock_seen(trip, version, (c.SENT,))
    _accounts(viewer, trip)
    found = totals(trip)
    why = in_the_way(trip, found)
    if why:
        raise Refused(why[0][0], **why[0][1])
    moved(trip, c.SETTLE, checked_at=timezone.now())
    refused = [one.label for one in found.expenses if one.state == c.REFUSED]
    note(trip, c.ACCOUNTS, "checked", viewer, amount=str(found.spent), balance=str(found.balance), accepted=len(found.expenses) - len(refused), refused=refused)
    return close_when_even(trip, viewer, c.ACCOUNTS)


def lines_since(trip, rows):
    """Those of the trip's lines that were noted after the check was finished: how the balance was settled."""
    return [row for row in rows if row.struck_at is None and trip.checked_at and row.created_on >= trip.checked_at and row.kind != c.LATER]


@transaction.atomic
def check_again(viewer, trip, version, text):
    """The check was finished too early. Every expense keeps its mark. Not once a line settles something: that is struck out first."""
    trip = lock_seen(trip, version, (c.SETTLE,))
    _accounts(viewer, trip)
    text = " ".join((text or "").split())[:300]
    if not text:
        raise Refused("words")
    if trip.taken_back_at:
        raise Refused("state")
    if lines_since(trip, trip.money.all()):
        raise Refused("settled_partly")
    moved(trip, c.SENT, checked_at=None)
    note(trip, c.ACCOUNTS, "check_again", viewer, text=text)
    return trip


@transaction.atomic
def settle(viewer, trip, version, kind, amount, day, way="", number="", person=None, text=""):
    """One line that settles a part or all of the balance: given back, kept for the next trip, or paid to one of the team.
    Somebody else who keeps the money has to say yes first."""
    trip = lock_seen(trip, version, (c.SETTLE,))
    _accounts(viewer, trip)
    found, amount, person = totals(trip), paise(amount), person or trip.holder
    left = found.open - found.pending
    if day > timezone.localdate():
        raise Refused("day_ahead")
    if person.pk not in found.lines:
        raise Refused("people")
    if person.pk == viewer.person.pk:      # asked to join, not approved: the trip is not theirs, and still they note no money for themselves
        raise Refused("not_yours")
    if kind in (c.BACK, c.KEPT):
        if not 0 < amount <= left:
            raise Refused("amount_most", amount=max(left, c.ZERO))
        if kind == c.BACK and person.pk != trip.holder_id:
            raise Refused("people")
    elif kind == c.TO_STAFF:
        if not 0 < amount <= -left:
            raise Refused("amount_most", amount=max(-left, c.ZERO))
    else:
        raise Refused("way")
    if kind == c.KEPT:
        way = ""
    elif way not in dict(c.MONEY_WAYS):
        raise Refused("way")
    own = person.pk == trip.holder_id
    Money.objects.create(trip=trip, kind=kind, person=person, amount=amount, day=day, way=way, number=" ".join((number or "").split())[:60],
                         note=" ".join((text or "").split())[:300], confirmed_at=timezone.now() if kind != c.KEPT or own else None, noted_by=viewer.login)
    moved(trip)
    note(trip, c.ACCOUNTS, "settled", viewer, kind=kind, amount=str(amount), day=str(day), way=way, number=number, name="" if own else person.name)
    return close_when_even(trip, viewer, c.ACCOUNTS)


@transaction.atomic
def settle_with_kept(viewer, trip, version, pk):
    """Shelter has to pay, and the holder still keeps money from an earlier trip: that is used instead, as much as is needed."""
    trip = lock_seen(trip, version, (c.SETTLE,))
    _accounts(viewer, trip)
    found = totals(trip)
    owed = found.pending - found.open
    if owed <= 0:
        raise Refused("nothing_to_pay")
    used = use_kept(viewer, trip, [pk], owed, timezone.localdate())
    moved(trip)
    note(trip, c.ACCOUNTS, "settled", viewer, kind=c.BROUGHT, amount=str(used))
    return close_when_even(trip, viewer, c.ACCOUNTS)


@transaction.atomic
def kept_back(viewer, trip, version, pk, amount, day, way, number=""):
    """Money that was kept came back after its trip was closed. The trip stays as it was; less is kept from now on."""
    trip = lock_seen(trip, version, (c.CLOSED,))
    _accounts(viewer, trip)
    row = trip.money.select_for_update().filter(pk=whole(pk), kind=c.KEPT, confirmed_at__isnull=False, struck_at__isnull=True).first()
    if row is None or not with_left([row]):      # that also sets row.left
        raise Refused("changed")
    amount, number = paise(amount), " ".join((number or "").split())[:60]
    if row.person_id == viewer.person.pk:
        raise Refused("not_yours")
    if day > timezone.localdate():
        raise Refused("day_ahead")
    if not 0 < amount <= row.left:
        raise Refused("amount_most", amount=row.left)
    if way not in dict(c.MONEY_WAYS):
        raise Refused("way")
    Money.objects.create(trip=trip, kind=c.LATER, person=row.person, amount=amount, day=day, way=way, number=number, source=row, noted_by=viewer.login)
    moved(trip)
    note(trip, c.ACCOUNTS, "kept_back", viewer, name=row.person.name, amount=str(amount), day=str(day))
    return trip


@transaction.atomic
def answer_kept(viewer, trip, pk, yes):
    """The person named by accounts says that they have the money for their next trip."""
    trip = lock(trip, None, (c.SETTLE,))
    row = trip.money.select_for_update().filter(pk=whole(pk), kind=c.KEPT, confirmed_at__isnull=True, struck_at__isnull=True).first()
    if row is None:
        raise Refused("changed")
    if viewer.person is None or viewer.person.pk != row.person_id:
        raise Refused("not_yours")
    if yes:
        row.confirmed_at = timezone.now()
    else:
        row.struck_at, row.struck_by, row.struck_why = timezone.now(), viewer.login, "The person did not get the money"
    row.save()
    moved(trip)
    note(trip, c.TEAM, "kept_yes" if yes else "kept_no", viewer, name=row.person.name, amount=str(row.amount))
    return close_when_even(trip, viewer, c.TEAM)


@transaction.atomic
def correct(viewer, trip, person, head, amount, day, reason, way="", number="", seen=None):
    """A new entry on a finished trip. Nothing of the trip itself changes. seen: how many corrections the page showed, so that a form
    that is sent twice makes one."""
    trip = lock(trip, None, (c.CLOSED,))
    _accounts(viewer, trip)
    if seen is not None and str(seen) != str(trip.corrections.count()):
        raise Refused("changed")
    amount, reason = paise(amount), " ".join((reason or "").split())[:300]
    if not reason:
        raise Refused("words")
    if not amount or abs(amount) > c.MOST:
        raise Refused("amount")
    if head not in c.HEAD_NAMES or way and way not in dict(c.MONEY_WAYS):
        raise Refused("way")
    if person.pk not in access.people_of(trip):
        raise Refused("people")
    if day > timezone.localdate():
        raise Refused("day_ahead")
    row = Correction.objects.create(trip=trip, person=person, head=head, amount=amount, day=day, way=way, number=(number or "")[:60], reason=reason,
                                    noted_by=viewer.login)
    note(trip, c.ACCOUNTS, "corrected", viewer, amount=str(amount), head=head, text=reason, name=person.name)
    return row


@transaction.atomic
def paper_came(viewer, expense, day):
    """The original paper has come to accounts, or not after all (day: None). Also after the trip is closed."""
    trip = lock(expense.trip)
    allow(access.acts_for_accounts(viewer, trip))
    Expense.objects.filter(pk=expense.pk).update(paper_at=day)
    note(trip, c.ACCOUNTS, "paper" if day else "paper_not", viewer, n=expense.number)
    return expense
