"""Reads what the two big forms of the team send: the request for an advance, and an expense.

Each form keeps what was typed (values), so that the page can show it again, and makes from it what the services take (trips.Ask,
expenses.Draft). What cannot be read is a Refused; step_of() says which question has the problem. The services check everything
else again. Amounts and numbers may be written with Devanagari digits and with commas.
"""

import datetime
import re
import secrets

from django.db.models import Q
from django.utils import timezone

from appraisal.models import Person
from travel import constants as c
from travel.models import Place, Setup, Work
from travel.services import expenses, trips, typed
from travel.services.refused import Refused

ONE = datetime.timedelta(days=1)
DIGITS = {ord("०") + number: str(number) for number in range(10)}
NEW, OWN, BEFORE = "new", "own", "before"
NOW, LATER, ONLY_PAPER = "now", "later", "paper"     # the photo of a bill


def plain(value):
    return str(value or "").strip().translate(DIGITS)


def amount(value):
    """१,२००, 1,200.50, ₹500 or 500/-."""
    return typed.amount(re.sub(r"/-$", "", plain(value)))


def day(value):
    try:
        return typed.day(plain(value))
    except Refused:
        raise Refused("tm_day")


def number(value):
    """A whole number above zero, or 0."""
    return typed.number(plain(value))


def unquantized(value):
    """An amount as somebody would type it: 1200, 99.50."""
    return "{:.2f}".format(value).replace(".00", "") if value is not None else ""


def new_sent_id():
    return secrets.token_urlsafe(12)


def people_of(ids, rows):
    """The people with these ids, in the order of the form. Refused where one of them is not among rows."""
    known = {str(one.pk): one for one in rows}
    ids = list(dict.fromkeys(ids))
    if not set(ids) <= set(known):
        raise Refused("people")
    return [known[one] for one in ids]


def staff():
    return Person.objects.filter(is_active=True).select_related("team")


# ---------------------------------------------------------------- the request

def place_of(picked, name, create=False):
    """The city that was picked or typed. None: a new one, which is made only when the request is sent."""
    if picked != NEW:
        found = Place.objects.filter(pk=number(picked)).first()
        if found is None:
            raise Refused("tm_place")
        return found
    name = " ".join((name or "").split())
    if not 2 <= len(name) <= 60 or not any(sign.isalpha() for sign in name):
        raise Refused("tm_place")
    found = Place.objects.filter(Q(name__iexact=name) | Q(name_mr=name)).order_by("-is_active", "pk").first()
    if found is None and create:
        found, _ = Place.objects.get_or_create(name=name)
    return found


class AskForm:
    STEPS = {"tm_place": "where", "tm_day": "when", "tm_count": "when", "days_order": "when", "days_many": "when", "days_old": "when",
             "days_far": "when", "people": "who", "has_money": "who", "purpose": "work"}

    TYPED = ("place", "place_new", "origin", "origin_new", "start", "work", "purpose", "amount", "reason", "reason_text")

    def __init__(self, viewer, values, trip=None):
        self.viewer, self.values, self.trip = viewer, values, trip

    @classmethod
    def step_of(cls, refused):
        return cls.STEPS.get(refused.code, "money")

    @classmethod
    def blank(cls, viewer):
        """Starts at the city of the settings."""
        home = Setup.get().home
        place = Place.objects.filter(name__iexact=home).first() if home else None
        return cls(viewer, dict({name: "" for name in cls.TYPED}, origin=str(place.pk) if place else NEW, origin_new="" if place else home, days=1,
                                people=[], no_advance=False, sent_id=new_sent_id()))

    @classmethod
    def from_trip(cls, viewer, old, same=False):
        """What an earlier request says. same: for a new trip like it, from tomorrow on, with the amount counted anew."""
        form = cls.blank(viewer)
        people = [str(row.person_id) for row in old.travellers.select_related("person") if row.state == c.IN and row.person.is_active]
        form.values.update(place=str(old.place_id), days=old.days, people=people, work=str(old.work_id) if old.work_id else OWN, purpose=old.purpose)
        if old.origin_id:
            form.values.update(origin=str(old.origin_id), origin_new="")
        if same:
            form.values["start"] = str(timezone.localdate() + ONE)
        else:
            form.trip = old
            form.values.update(start=str(old.start), amount=unquantized(old.asked), no_advance=not old.asked, reason=old.reason,
                               reason_text=old.reason_text)
        return form

    @classmethod
    def sent(cls, viewer, data, trip=None):
        """From request.POST, or request.GET while the amount is counted."""
        values = {name: data.get(name, "").strip()[:300] for name in cls.TYPED}
        values.update(days=plain(data.get("days"))[:4], people=data.getlist("people")[:c.MOST_PEOPLE * 2], no_advance=bool(data.get("no_advance")),
                      sent_id=data.get("sent_id", "")[:40] or new_sent_id())
        return cls(viewer, values, trip)

    def days(self):
        """(first day, last day)."""
        start, count = day(self.values["start"]), number(self.values["days"])
        if not count:
            raise Refused("tm_count")
        if count > c.MOST_DAYS:
            raise Refused("days_many", n=c.MOST_DAYS)
        return start, start + ONE * (count - 1)

    def people(self):
        """Everybody, whoever asks first."""
        me = self.viewer.person
        others = people_of([one for one in self.values["people"] if one != str(me.pk)], staff())
        return [me] + others

    def origin(self, create=False):
        if self.values["origin"] in ("", NEW) and not self.values["origin_new"]:
            return None
        return place_of(self.values["origin"] or NEW, self.values["origin_new"], create)

    def ask(self):
        """trips.Ask of what was sent. A city that is not known yet is made here, so call it inside the transaction of the request."""
        values = self.values
        place, origin = place_of(values["place"], values["place_new"], create=True), self.origin(create=True)
        start, end = self.days()
        people = self.people()
        work = Work.objects.filter(pk=number(values["work"])).first() if values["work"] != OWN else None
        sum_asked = c.ZERO if values["no_advance"] else amount(values["amount"])
        reason = values["reason"]
        if not sum_asked and not reason:
            reason = "need_less"     # "No advance needed" says enough
        return trips.Ask(place, start, end, people, sum_asked, origin=origin, work=work, purpose="" if work else values["purpose"], reason=reason,
                         reason_text=values["reason_text"] if reason == "other" else "")


# ---------------------------------------------------------------- an expense

class ExpenseForm:
    TYPED = ("head", "what", "what_text", "mode", "fixed", "amount", "day", "day_before", "pay", "has_bill", "proof", "given", "original", "paper", "note",
             "pdf_only")
    STEPS = {"head": "head", "what": "what", "tm_mode": "mode", "amount": "amount", "amount_most": "amount", "tm_day": "day", "day_outside": "day",
             "day_ahead": "day", "people": "people", "tm_pay": "pay", "tm_bill": "bill", "tm_proof": "proof", "give": "photos", "paper": "paper",
             "files_many": "photos", "photo_bad": "photos", "photo_large": "photos"}

    def __init__(self, viewer, trip, values, expense=None):
        self.viewer, self.trip, self.values, self.expense = viewer, trip, values, expense

    @classmethod
    def step_of(cls, refused):
        return cls.STEPS.get(refused.code, "look")

    @classmethod
    def blank(cls, viewer, trip, given=None):
        """given: a suggestion that was tapped (request.GET)."""
        today, values = timezone.localdate(), {name: "" for name in cls.TYPED}
        first, last = trips.reach(trip)
        if first <= today <= last:
            values["day"] = str(today)
        values.update(given=NOW, original="yes" if Setup.get().paper_always else "no")
        values.update(people=[str(one.pk) for one in cls.travellers(trip)], keep=[], sent_id=new_sent_id(), version="")
        for name in ("head", "what", "what_text", "mode", "amount", "pay"):
            values[name] = (given or {}).get(name, "")[:120] or values[name]
        return cls(viewer, trip, values)

    @classmethod
    def from_expense(cls, viewer, one):
        first, last = trips.reach(one.trip)
        inside, keep = first <= one.day <= last, [row.key for row in one.files.all() if row.removed_at is None]
        given = ONLY_PAPER if one.give == c.PASTE else NOW if keep or one.give == c.NOTHING else LATER
        return cls(viewer, one.trip, {
            "head": one.head, "what": one.what or OWN, "what_text": one.what_text, "mode": one.mode, "fixed": "yes" if one.rate is not None else "no",
            "amount": unquantized(one.amount), "day": str(one.day) if inside else BEFORE, "day_before": "" if inside else str(one.day),
            "people": [str(row.person_id) for row in one.for_rows.all()], "pay": one.pay, "has_bill": "yes" if one.has_bill else "no",
            "proof": "" if one.has_bill else one.proof or c.NOTHING, "given": given,
            "original": "yes" if one.give in (c.PASTE, c.BOTH) else "no", "paper": one.paper, "pdf_only": "",
            "note": one.note, "keep": keep, "sent_id": one.sent_id, "version": one.version}, one)

    @classmethod
    def sent(cls, viewer, trip, data, expense=None):
        values = {name: data.get(name, "").strip()[:300] for name in cls.TYPED}
        values.update(people=data.getlist("people")[:c.MOST_PEOPLE * 2], keep=data.getlist("keep"), version=data.get("version", ""),
                      sent_id=data.get("sent_id", "")[:40] or new_sent_id())
        return cls(viewer, trip, values, expense)

    @staticmethod
    def travellers(trip):
        return [row.person for row in trip.travellers.filter(state__in=(c.IN, c.WAITING)).select_related("person")]

    def people(self):
        """Everybody it was for. A trip of one person does not ask."""
        own = self.travellers(self.trip)
        return own if len(own) == 1 else people_of(self.values["people"], own)

    def draft(self):
        """expenses.Draft of what was sent."""
        values = self.values
        if values["head"] not in c.EXPENSE_HEADS:
            raise Refused("head")
        what = values["what"] if values["what"] != OWN else ""
        mode = values["mode"] if values["head"] == c.FARE else ""
        if values["head"] == c.FARE and not mode:
            raise Refused("tm_mode")
        people, rate = self.people(), None
        if values["fixed"] == "yes":
            rate = expenses.rate_now(self.trip, values["head"], mode, len(people))
        paid = rate if rate is not None else amount(values["amount"])
        spent_on = day(values["day_before"] if values["day"] == BEFORE else values["day"])
        if values["pay"] not in dict(c.PAY_WAYS):
            raise Refused("tm_pay")
        has_bill, proof, give = self.bill()
        return expenses.Draft(values["head"], paid, spent_on, people, what=what, what_text="" if what else values["what_text"], mode=mode,
                              pay=values["pay"], has_bill=has_bill, proof=proof, give=give, paper=values["paper"], note=values["note"], rate=rate)

    def bill(self):
        """(has a bill, what is shown instead, how it is given)."""
        values = self.values
        if values["has_bill"] not in ("yes", "no"):
            raise Refused("tm_bill")
        if values["has_bill"] == "yes":
            return True, "", self.give()
        if values["proof"] not in dict(c.PROOFS) and values["proof"] != c.NOTHING:
            raise Refused("tm_proof")
        if values["proof"] == c.NOTHING:
            return False, "", c.NOTHING
        return False, values["proof"], c.PHOTO if values["proof"] == c.SHOT else self.give()     # a screenshot has no original

    def give(self):
        """A photo, the original paper after printing, or both. A photo that comes later is a photo; the trip is not sent without it."""
        if self.values["given"] == ONLY_PAPER:
            return c.PASTE
        return c.BOTH if self.values["original"] == "yes" and not self.values["pdf_only"] else c.PHOTO
