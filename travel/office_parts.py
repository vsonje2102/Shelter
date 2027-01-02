"""What the manager and accounts see and may do on the page of a trip. Used by trip_views.trip.

context() gives `office`, which templates/travel/parts/office_panel.html draws, and `office_checks`: accounts checks the expenses
in the panel, so the page need not list them a second time. Sums come from services/money.py, rights from access.py.
"""

from decimal import Decimal

from django.utils import timezone

from travel import access
from travel import constants as c
from travel import words
from travel.models import Day, Expense, Money, Person, Setup
from travel.services import bills, expenses, rates, settling, trips
from travel.services.money import paise, totals, with_left

SMALL_PRINT = 3   # a photo that cannot be read at this place of PHOTO_SIZES is called small
LINES = ("da", "fare", "hotel", "local")


def language_of(viewer):
    return words.known(viewer.person.language) if viewer.person else words.ENGLISH


# ---------------------------------------------------------------- a question for the manager

def instead(trip, viewer, since):
    """Why somebody answers who is not the direct manager: a code for the words of_instead_<code>, or ""."""
    boss = trip.maker.boss
    if boss is None:
        return "none"
    if viewer.person is None or boss.pk == viewer.person.pk:
        return ""
    if boss.pk in access.people_of(trip):
        return "travels"
    if not boss.is_active:
        return "left"
    if boss.pk in access.away_today():
        return "away"
    return "login" if boss.pk in access.cannot_sign_in() else "late" if access.is_late(since) else ""


def extra_da(trip, extra):
    """(what the days that wait would give in DA, True where somebody has no rate yet)."""
    rows = Day.objects.filter(traveller__trip=trip, state=c.WAITING).select_related("traveller")
    rows = rows.filter(traveller__person=extra.person) if extra.kind == c.PERSON else rows.filter(traveller__state=c.IN)
    rows = list(rows)
    return sum((paise((row.traveller.rate or 0) * Decimal(row.part) / 100) for row in rows), c.ZERO), any(row.traveller.rate is None for row in rows)


def facts(viewer, trip, extra=None):
    """Everything that is needed to answer a request, or a question about more days or one more person."""
    since = extra.asked_at if extra else trip.asked_at
    people = [row for row in trip.travellers.select_related("person").prefetch_related("day_rows") if row.state in (c.IN, c.WAITING)]
    found = {
        "trip": trip, "extra": extra, "since": since, "since_day": timezone.localdate(since),
        "role": access.may_answer(viewer, trip, since), "instead": instead(trip, viewer, since),
        "people": [row.person.name for row in people if not extra or row.state == c.IN],
        "elsewhere": [] if extra else [row.person.name for row in people if any(day.state == c.OFF for day in row.day_rows.all())],
        "old": [(old, totals(old).paid) for old in trips.older_open(trip.maker, trip)],
    }
    if extra:
        found["da"], found["no_rate"] = extra_da(trip, extra)
        if extra.kind == c.DAYS:
            found["more"] = (extra.end - extra.start).days + 1 - trip.days
    else:
        missing = trip.lines.get("missing", ())
        found.update(closes=timezone.localdate(trips.closes_at(trip)), differs=trip.asked - trip.counted, less=trip.counted - trip.asked,
                     lines=[(code, Decimal(trip.lines.get(code) or 0), code in missing) for code in LINES])
    return found


def questions(viewer, rows):
    """[facts] of everything in these trips that this viewer may answer now; what waits longest comes first."""
    if viewer.person is None:
        return []
    found = [facts(viewer, trip) for trip in rows.filter(state=c.ASKED) if access.may_answer(viewer, trip, trip.asked_at)]
    for trip in rows.filter(state__in=c.RUNNING, extras__state=c.WAITING).distinct():
        found += extra_questions(viewer, trip)
    return sorted(found, key=lambda one: one["since"])


def extra_questions(viewer, trip):
    return [facts(viewer, trip, extra) for extra in trip.extras.filter(state=c.WAITING).select_related("person")
            if access.may_answer(viewer, trip, extra.asked_at)]


def who_can_answer(trip, since=None, tree=None):
    """([names], True where nobody at all can): people with a login who may answer now, or those with the management right."""
    people, management = access.answerers(trip, since, tree)
    closed, own = access.cannot_sign_in(), access.people_of(trip)
    able = [one.name for one in people if one.pk not in closed]
    if management:
        able += [user.appraisal_person.name for user in access.management_people() if hasattr(user, "appraisal_person")
                 and user.appraisal_person.is_active and user.appraisal_person.pk not in own and user.appraisal_person.name not in able]
    return able, not able


# ---------------------------------------------------------------- checking

def wrong_days(trip):
    """{day: code} of days outside the trip that the manager did not approve, or has not answered about."""
    found = {}
    for day, state in Day.objects.filter(traveller__trip=trip, state__in=(c.NOT_APPROVED, c.WAITING)).values_list("day", "state"):
        if not trip.start <= day <= trip.end:
            found[day] = "day_no" if state == c.NOT_APPROVED else "day_waits"
    return found


def doubles(trip, rows, people):
    """{expense id: [others]}: the same type, day and amount paid by somebody of this trip, here or on another trip."""
    found = {}
    others = Expense.objects.filter(removed_at__isnull=True, payer__in=people, day__in={one.day for one in rows}, amount__in={one.amount for one in rows})
    for other in others.select_related("trip"):
        for one in rows:
            if other.pk != one.pk and (other.head, other.day, other.amount) == (one.head, one.day, one.amount):
                found.setdefault(one.pk, []).append(other)
    return found


def _place(trip, other):
    return other.label if other.trip_id == trip.pk else "{}, {}".format(other.trip.number, other.label)


def warnings(trip, rows, people, language):
    """{expense id: [texts]}: what accounts should look at twice. Nothing of it stops an expense."""
    bad_days, twins, marks, found = wrong_days(trip), doubles(trip, rows, people), bills.looks(), {}
    for one in rows:
        texts = found[one.pk] = []

        def warn(code, **values):
            texts.append(words.say(language, "of_warn_" + code, **values))

        files = [row for row in one.files.all() if row.removed_at is None]
        if one.give in (c.PHOTO, c.BOTH) and not files:
            warn("no_photo")
        for row in files:
            for other in bills.same_as(row, marks):
                if other.expense_id != one.pk:
                    warn("same_file" if other.print_mark == row.print_mark else "same_look", where=_place(trip, other.expense))
            if bills.is_blurred(row, SMALL_PRINT if row.size is None else row.size):
                warn("small")
        for other in twins.get(one.pk, ()):
            warn("double", where=_place(trip, other))
        if one.day in bad_days:
            warn(bad_days[one.day])
        elif one.day < trip.start:
            warn("before")
        elif one.day > trip.end:
            warn("after")
    return found


def check_row(one, texts=()):
    return {"one": one, "files": [row for row in one.files.all() if row.removed_at is None], "warnings": texts,
            "people": [row.person.name for row in one.for_rows.all()], "original": one.give in (c.PASTE, c.BOTH) and one.paper_at is None}


def check_part(viewer, trip, found):
    rows = list(Expense.objects.filter(trip=trip, removed_at__isnull=True).select_related("payer").prefetch_related("files", "for_rows__person"))
    texts = warnings(trip, rows, set(found.lines), language_of(viewer))
    return {"rows": [check_row(one, texts[one.pk]) for one in rows]}


def finish_part(viewer, trip, found, texts=None):
    """What is left before accounts can finish, in words. texts: the warnings of its expenses, where they are known already."""
    values = [(code, dict(more)) for code, more in settling.in_the_way(trip, found)]
    # All at once only what can be seen here and has no warning: not a bill that still has to come on paper, nor the same photo twice.
    seen = [one for one in found.expenses if one.state == c.NEW and one.has_bill and not (one.give == c.PASTE and one.paper_at is None)]
    if texts is None:
        texts = warnings(trip, seen, set(found.lines), language_of(viewer)) if seen else {}
    return {"left": sum(one.state == c.NEW for one in found.expenses), "with_bill": [one for one in seen if not texts[one.pk]],
            "way": [words.say(language_of(viewer), "no_" + code, **more) for code, more in values]}


# ---------------------------------------------------------------- money

def noted_before(number, but=None):
    """Payments on any trip that carry this payment number already."""
    number = " ".join((number or "").split())[:60]
    rows = Money.objects.filter(number__iexact=number, struck_at__isnull=True).select_related("trip", "person") if number else Money.objects.none()
    return list(rows.exclude(pk=but.pk) if but else rows)


def _may_strike(trip, row):
    """As trips.strike decides it."""
    if row.struck_at or trip.state not in (c.OPEN, c.SENT, c.FIX, c.SETTLE, c.CLOSED) or trip.state == c.CLOSED and row.kind != c.LATER:
        return False
    return not (row.kind == c.KEPT and row.used_in.filter(struck_at__isnull=True).exists())


def money_part(trip, works):
    rows = trip.money.select_related("person", "source__trip")
    return [{"row": row, "strike": works and _may_strike(trip, row),
             "also": sorted({one.trip.number for one in noted_before(row.number, row)}) if row.struck_at is None else []} for row in rows]


def parts_to_pay(found):
    """[(person, amount)] where Shelter pays everybody their own part. Together never more than what is open: money that the
    holder still has for the team does not come from Shelter a second time."""
    left, parts = -(found.open - found.pending), []
    for line in sorted(found.team, key=lambda one: one.person.pk == found.trip.holder_id):
        part = min(-line.left, left)
        if part > 0:
            parts.append((line.person, part))
            left -= part
    return parts


def settle_part(trip, found):
    left = found.open - found.pending
    others = [row.person for row in trip.travellers.filter(state=c.IN).select_related("person") if row.person_id != trip.holder_id]
    return {"left": left, "owed": -left, "others": others, "parts": parts_to_pay(found) if left < 0 and others else [],
            "kept": [(row, min(row.left, -left)) for row in trips.kept_for(trip.holder, trip)] if left < 0 else [],
            "again": not trip.taken_back_at and not settling.lines_since(trip, found.money),
            "waits": [row for row in found.money if row.kind == c.KEPT and row.confirmed_at is None]}


def papers_part(found):
    """Expenses whose original has to come. An e-ticket that came as a PDF has no paper."""
    always = Setup.get().paper_always
    return [one for one in found.expenses if one.state != c.REFUSED and (one.give in (c.PASTE, c.BOTH) or always and one.has_bill and any(
        row.removed_at is None and not row.is_pdf for row in one.files.all()))]


# ---------------------------------------------------------------- the page

def notice(viewer, trip):
    """Why this login can do nothing here: a code for the words of_note_<code>, or ""."""
    if viewer.accounts and viewer.person is None:
        return "no_person"
    if viewer.reads_all and access.is_own(viewer, trip):
        return "own"
    if viewer.accounts and trip.state in c.RUNNING + c.DONE and access.leaves_it(viewer, trip):
        return "approved"
    return ""


def context(viewer, trip, found):
    """found: money.Totals of the trip."""
    works, state = access.acts_for_accounts(viewer, trip), trip.state
    office = {"trip": trip, "found": found, "works": works, "note": notice(viewer, trip), "today": timezone.localdate(), "ways": c.MONEY_WAYS,
              "balance": abs(found.open),
              "no_reasons": c.NO_REASONS, "bill_reasons": c.BILL_REASONS, "pay_reasons": c.PAY_REASONS}
    may_change = access.may_ask_change(viewer, trip)
    if state == c.ASKED:
        if may_change:
            office["question"] = facts(viewer, trip)
        elif viewer.accounts:
            office["first"], office["stuck"] = who_can_answer(trip, trip.asked_at, viewer.tree)
    if state in c.RUNNING:
        office["extras"] = extra_questions(viewer, trip) if viewer.person else []
        office["take_back"] = access.may_take_back(viewer, trip)
    if state == c.SENT and may_change:
        office["fix"] = {"numbers": [one.number for one in found.expenses]}
    if viewer.reads_all:
        office["money"] = money_part(trip, works)
        office["corrections"] = list(trip.corrections.select_related("person"))
    if works:
        _accounts(viewer, trip, found, office)
    office["any"] = any(office.get(name) for name in ("note", "question", "first", "stuck", "extras", "take_back", "fix", "money", "corrections", "works"))
    return {"office": office, "office_checks": bool(office.get("check"))}


def _accounts(viewer, trip, found, office):
    state = trip.state
    if state in (c.APPROVED, c.OPEN) and found.to_pay:
        office["pay"] = {"left": found.to_pay, "kept": trips.kept_for(trip.holder), "first": not found.money}
    if state == c.APPROVED and not found.money:
        office["before"], office["take_back"] = True, ""     # to reject it says the same
    if state in c.RUNNING:
        office["rates"] = [(person, getattr(rates.da_for(person, trip.place, trip.start), "amount", None)) for person in found.without_rate]
        office["rates"] += [(row.person, row.rate) for row in trip.travellers.filter(state=c.IN, rate_for=expenses.TYPED_RATE).select_related("person")]
        office["pass_to"] = [row.person for row in trip.travellers.filter(state=c.IN).select_related("person") if row.person_id != trip.holder_id]
        holder = found.lines.get(trip.holder_id)
        office["pass_amount"] = max(holder.left, c.ZERO) if holder else c.ZERO
        office["send_for"] = access.may_send_for(viewer, trip)
        office["over"] = office["today"] >= trip.end
    if state == c.SENT:
        office["check"] = check_part(viewer, trip, found)
        office["finish"] = finish_part(viewer, trip, found, {row["one"].pk: row["warnings"] for row in office["check"]["rows"]})
    if state == c.SETTLE:
        office["settle"] = settle_part(trip, found)
    if state == c.CLOSED:
        office["kept"] = with_left(row for row in found.money if row.kind == c.KEPT and row.person_id != viewer.person.pk)
        office["correct"] = {"people": list(Person.objects.filter(pk__in=access.people_of(trip))), "heads": c.HEADS}
    if state in (c.SENT, c.SETTLE, c.CLOSED):
        office["papers"] = papers_part(found)
        office["papers_wait"] = any(one.paper_at is None for one in office["papers"])
