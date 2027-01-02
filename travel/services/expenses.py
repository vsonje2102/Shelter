"""Expenses: the team writes them down, accounts checks them. The trip's row is locked first, as in trips.py."""

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from travel import access
from travel import constants as c
from travel.models import BillFile, Expense, ForWhom, Setup
from travel.services import bills, rates
from travel.services.history import note
from travel.services.money import paise, totals
from travel.services.refused import Refused
from travel.services.trips import allow, holder_only, lock, lock_seen, moved, reach, reason_of, same_version, whole

ONE = datetime.timedelta(days=1)
TYPED_RATE = "Typed by accounts for this trip"


class Draft:
    """What the form gives. people: everybody it was for."""

    def __init__(self, head, amount, day, people, what="", what_text="", mode="", pay=c.UPI, has_bill=True, proof="", give=c.PHOTO, paper="",
                 note="", rate=None):
        self.head, self.amount, self.day, self.people = head, paise(amount), day, list(people)
        self.what, self.what_text, self.mode = what, " ".join((what_text or "").split())[:120], mode
        self.pay, self.has_bill, self.proof, self.give, self.paper = pay, bool(has_bill), proof, give, paper
        self.note, self.rate = " ".join((note or "").split())[:300], rate

    def check(self, trip):
        if self.head not in c.EXPENSE_HEADS:
            raise Refused("head")
        if self.what and self.what not in c.WHATS[self.head]:
            raise Refused("what")
        if not self.what and not self.what_text:
            raise Refused("what")
        if self.mode not in dict(c.MODES) and self.mode:
            raise Refused("what")
        if not 0 < self.amount <= c.MOST:
            raise Refused("amount")
        first, last = reach(trip)
        if not first - ONE * Setup.get().before_days <= self.day <= last:
            raise Refused("day_outside")
        if self.day > timezone.localdate():
            raise Refused("day_ahead")
        own = set(trip.travellers.filter(state__in=(c.IN, c.WAITING)).values_list("person_id", flat=True))
        if not self.people or len({one.pk for one in self.people}) != len(self.people) or not {one.pk for one in self.people} <= own:
            raise Refused("people")
        if self.pay not in dict(c.PAY_WAYS) or self.give not in dict(c.GIVES) or (self.has_bill and self.give == c.NOTHING):
            raise Refused("give")
        if self.has_bill or self.give == c.NOTHING:
            self.proof = ""
        elif self.proof not in dict(c.PROOFS):
            raise Refused("give")
        if self.give in (c.PASTE, c.BOTH):
            self.paper = self.paper or c.PAPER_GUESS[self.head]
            if self.paper not in dict(c.PAPERS):
                raise Refused("paper")
        else:
            self.paper = ""


def rate_now(trip, head, mode="", people=1):
    """The fixed rate offered in the form, or None: a fare for these people, or local travel for a day."""
    if head == c.FARE:
        found = rates.fares(trip.origin, trip.place, trip.start)
        amount = found.get(mode, found.get(""))
        return amount * people if amount is not None else None
    if head == c.LOCAL:
        return rates.local_for(trip.place, trip.start)
    return None


def twin(trip, draft, but=None):
    """An expense of this trip with the same type, day and amount: most likely the same one, written down by two people."""
    rows = trip.expenses.filter(removed_at__isnull=True, head=draft.head, day=draft.day, amount=draft.amount).select_related("payer")
    return (rows.exclude(pk=but.pk) if but else rows).first()


def _needs_photo(one):
    return one.give in (c.PHOTO, c.BOTH)


def missing(trip):
    """Expenses that say "photo" and have none."""
    return [one for one in trip.expenses.filter(removed_at__isnull=True, give__in=(c.PHOTO, c.BOTH)).select_related("payer").prefetch_related("files")
            if not any(row.removed_at is None for row in one.files.all())]


def _says(one):
    return {"n": one.number, "amount": str(one.amount), "day": str(one.day), "head": one.head}


def save(viewer, trip, draft, uploads=(), **more):
    """Writes down an expense, or changes one. Everybody writes only what they paid themselves. See _save for the rest."""
    written = []
    try:
        return _save(viewer, trip, draft, uploads, written, **more)
    except IntegrityError:
        bills.forget(written)
        raise Refused("changed")   # the same form arrived twice at the same moment; the next try finds the expense
    except Exception:
        bills.forget(written)
        raise


def _save(viewer, trip, draft, uploads, written, sent_id="", expense=None, version=None, keep=None, sure=False):
    """keep: keys of photos that stay (None: all). sure: it is not the same one as its twin. The same sent_id twice gives back the
    expense that is there. written: gets every file that was written, so that save() can take them away again."""
    with transaction.atomic():
        trip = lock(trip)
        if viewer.person is None or not access.travels(viewer, trip):
            raise Refused("not_yours")
        known = trip.expenses.filter(payer=viewer.person, sent_id=sent_id[:40]).first() if sent_id and expense is None else None
        if known:
            return known
        if trip.state not in c.WRITING:
            raise Refused("state")
        draft.check(trip)
        same = None if sure else twin(trip, draft, expense)
        if same:
            raise Refused("twin", n=same.number, name=same.payer.name)
        before = None
        if expense is None:
            trip.last_expense += 1
            trip.save(update_fields=["last_expense"])
            one = Expense(trip=trip, number=trip.last_expense, payer=viewer.person, sent_id=(sent_id or "x{}".format(trip.last_expense))[:40])
        else:
            one = Expense.objects.select_for_update().get(pk=expense.pk)
            if one.payer_id != viewer.person.pk or one.trip_id != trip.pk:
                raise Refused("not_yours")
            if one.removed_at or version is not None and not same_version(version, one):
                raise Refused("changed")
            if one.state == c.ACCEPTED:
                raise Refused("accepted_already")
            before = _says(one)
            one.version += 1
        for name in ("head", "amount", "day", "what", "what_text", "mode", "pay", "has_bill", "proof", "give", "paper", "note", "rate"):
            setattr(one, name, getattr(draft, name))
        one.state, one.reason, one.reason_text, one.checked_by, one.checked_at = c.NEW, "", "", "", None
        one.save()
        one.for_rows.all().delete()
        ForWhom.objects.bulk_create([ForWhom(expense=one, person=person) for person in draft.people])
        files = one.files.filter(removed_at__isnull=True)
        if keep is not None:
            files.exclude(key__in=keep).update(removed_at=timezone.now())
        if not _needs_photo(one):
            files.update(removed_at=timezone.now())
            uploads = ()
        if files.count() + len(uploads) > c.MOST_FILES:
            raise Refused("files_many", n=c.MOST_FILES)
        for upload in uploads:
            written.append(bills.keep(one, upload))
        note(trip, c.TEAM, "expense_changed" if before else "expense_added", viewer, **dict(_says(one), **({"was": before} if before else {})))
        return one


@transaction.atomic
def remove(viewer, expense, version):
    trip = lock(expense.trip, None, c.WRITING)
    one = Expense.objects.select_for_update().get(pk=expense.pk)
    if viewer.person is None or one.payer_id != viewer.person.pk:
        raise Refused("not_yours")
    if one.removed_at or not same_version(version, one):
        raise Refused("changed")
    if one.state == c.ACCEPTED:
        raise Refused("accepted_already")
    one.removed_at = timezone.now()
    one.save()
    note(trip, c.TEAM, "expense_removed", viewer, **_says(one))
    return trip


def may_size(viewer, trip):
    """The size of a bill in the printed report: the team and accounts, until the trip is closed."""
    return trip.state in c.RUNNING + (c.SETTLE,) and (access.travels(viewer, trip) or access.acts_for_accounts(viewer, trip))


@transaction.atomic
def set_size(viewer, row, size):
    """Bigger or smaller in the report. None: fitted by itself."""
    trip = lock(row.expense.trip)
    if not may_size(viewer, trip) or row.is_pdf:
        raise Refused("not_yours")
    if size is not None and whole(size) not in range(len(c.PHOTO_SIZES)):
        raise Refused("size")
    size = None if size is None else whole(size)
    BillFile.objects.filter(pk=row.pk).update(size=size)
    row.size = size
    return row


@transaction.atomic
def set_paper(viewer, expense, paper):
    trip = lock(expense.trip)
    expense = trip.expenses.get(pk=expense.pk)
    if not may_size(viewer, trip) or expense.removed_at or expense.give not in (c.PASTE, c.BOTH):
        raise Refused("not_yours")
    if paper not in dict(c.PAPERS):
        raise Refused("paper")
    Expense.objects.filter(pk=expense.pk).update(paper=paper)
    expense.paper = paper
    return expense


# ---------------------------------------------------------------- sending to accounts

@transaction.atomic
def send(viewer, trip, version):
    """The holder sends the expenses of everybody."""
    trip = lock_seen(trip, version, c.WRITING)
    holder_only(viewer, trip)
    again = trip.state == c.FIX or trip.sent_at is not None
    found = _to_accounts(trip, missing(trip))
    note(trip, c.TEAM, "sent_again" if again else "sent", viewer, **_sent(found))
    return trip


@transaction.atomic
def send_for(viewer, trip, version):
    """Accounts does it for a holder who cannot sign in any more. A photo that is missing stops nothing: nobody can add it."""
    trip = lock_seen(trip, version, c.WRITING)
    if not access.may_send_for(viewer, trip):
        raise Refused("not_yours")
    found = _to_accounts(trip)
    note(trip, c.ACCOUNTS, "sent_for", viewer, name=trip.holder.name, **_sent(found))
    return trip


def _to_accounts(trip, lacks=()):
    if timezone.localdate() < trip.end:
        raise Refused("still_travelling")
    if lacks:
        raise Refused("photos", numbers=", ".join(one.label for one in lacks))
    rates.fill(trip)
    moved(trip, c.SENT, sent_at=timezone.now())
    return totals(trip)


def _sent(found):
    return {"amount": str(found.spent), "count": len(found.expenses), "no_bill": sum(not one.has_bill for one in found.expenses)}


def may_pull_back(viewer, trip):
    return trip.state == c.SENT and access.is_holder(viewer, trip) and not trip.expenses.filter(removed_at__isnull=True, checked_at__isnull=False).exists()


@transaction.atomic
def pull_back(viewer, trip, version):
    """The holder takes the expenses back to correct them, as long as accounts has not looked at the first one."""
    trip = lock_seen(trip, version, (c.SENT,))
    if not may_pull_back(viewer, trip):
        raise Refused("checking")
    moved(trip, c.OPEN)
    note(trip, c.TEAM, "pulled_back", viewer)
    return trip


# ---------------------------------------------------------------- checking

def _checker(viewer, trip):
    trip = lock(trip, None, (c.SENT,))
    if not access.acts_for_accounts(viewer, trip):
        raise Refused("not_yours")
    return trip


def _mark(one, viewer, state, reason="", text=""):
    one.state, one.reason, one.reason_text = state, reason, text
    one.checked_by, one.checked_at = (viewer.login, timezone.now()) if state != c.NEW else ("", None)
    one.version += 1
    one.save()


@transaction.atomic
def judge(viewer, expense, version, yes, reason="", text=""):
    """Accounts accepts or rejects one expense. Refused where it was changed, or answered by a colleague, after the page was opened."""
    _checker(viewer, expense.trip)
    one = Expense.objects.select_for_update().get(pk=expense.pk)
    if one.removed_at or not same_version(version, one):
        raise Refused("changed")
    if not yes:
        reason, text = reason_of(c.BILL_REASONS, reason, text)
    _mark(one, viewer, c.ACCEPTED if yes else c.REFUSED, "" if yes else reason, "" if yes else text)
    return one


@transaction.atomic
def unjudge(viewer, expense):
    _checker(viewer, expense.trip)
    one = Expense.objects.select_for_update().get(pk=expense.pk)
    _mark(one, viewer, c.NEW)
    return one


@transaction.atomic
def accept_with_bill(viewer, trip, seen):
    """Accepts every expense that has a bill and was not looked at. seen: {key: version} of the page. Returns how many."""
    trip, done = _checker(viewer, trip), 0
    for one in trip.expenses.select_for_update().filter(removed_at__isnull=True, state=c.NEW, has_bill=True):
        if same_version(seen.get(one.key), one):
            _mark(one, viewer, c.ACCEPTED)
            done += 1
    return done


@transaction.atomic
def ask_fix(viewer, trip, version, reason, text="", numbers=()):
    """The expenses go back to the team. What is accepted already stays accepted."""
    trip = lock_seen(trip, version, (c.SENT,))
    role = allow(access.may_ask_change(viewer, trip))
    reason, text = reason_of(c.BILL_REASONS, reason, text)
    known = [one.label for one in trip.expenses.filter(removed_at__isnull=True, number__in=[whole(n) for n in numbers if whole(n)])]
    moved(trip, c.FIX)
    note(trip, role, "fix_asked", viewer, reason=reason, text=text, numbers=known)
    return trip


@transaction.atomic
def set_rate(viewer, trip, version, person, amount):
    """Accounts types the DA rate of a traveller for whom the list has none. A typed one can be typed again until the trip is checked."""
    trip = lock_seen(trip, version, c.RUNNING)
    if not access.acts_for_accounts(viewer, trip):
        raise Refused("not_yours")
    row = trip.travellers.filter(person=person, state=c.IN).first()
    amount = paise(amount)
    if row is None or row.rate is not None and row.rate_for != TYPED_RATE:
        raise Refused("changed")
    if not 0 <= amount <= 100000:
        raise Refused("amount")
    row.rate, row.rate_for = amount, TYPED_RATE
    row.save()
    moved(trip)
    note(trip, c.ACCOUNTS, "rate_typed", viewer, name=person.name, amount=str(amount))
    return trip
