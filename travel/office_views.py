"""The pages of managers and accounts, and every act they have on a trip. Rights: travel/access.py; the acts: travel/services."""

import re

from django.contrib import messages
from django.db import transaction
from django.db.models import Case, Count, Q, When
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from travel import access, office_parts, pages, words, words_events
from travel import constants as c
from travel.models import Away, Event, Extra, Person, Rate, Trip, Work
from travel.services import addresses, expenses, mail, settling, trips, typed
from travel.services.history import note
from travel.services.money import totals
from travel.services.refused import Refused
from travel.services.report_pieces import totals_of

MOST_FOUND, MOST_DONE, MOST_AWAY = 100, 20, 366
manager_page = access.guard(lambda viewer: viewer.is_manager or viewer.management)
office_page = access.guard(lambda viewer: viewer.is_manager or viewer.reads_all)


def search(rows, text):
    """By name, city or trip number."""
    text = " ".join(text.split())[:80]
    return rows.filter(Q(number__icontains=text) | Q(place__name__icontains=text) | Q(place__name_mr__icontains=text) | Q(holder__name__icontains=text)
                       | Q(maker__name__icontains=text) | Q(travellers__person__name__icontains=text)).distinct()


def found_by(request, rows):
    """{"q", "results", "many"} of the search box, or nothing where nobody searched."""
    text = request.GET.get("q", "").strip()
    if not text:
        return {"q": "", "results": None}
    results = list(search(rows, text).prefetch_related("travellers__person")[:MOST_FOUND + 1])
    return {"q": text, "results": results[:MOST_FOUND], "many": len(results) > MOST_FOUND}


# ---------------------------------------------------------------- the manager

@manager_page
@require_GET
def manager(request, viewer):
    """What waits for this viewer's answer, and the other trips of people below them. Management answers here too, where nobody else can."""
    rows = access.trips(viewer)
    waiting = office_parts.questions(viewer, rows)
    below = viewer.below()
    others = rows if viewer.management else rows.filter(Q(maker__in=below) | Q(holder__in=below) | Q(travellers__person__in=below)).distinct()
    if viewer.person:
        others = others.exclude(access.on_trip(viewer.person))
    others = others.prefetch_related("travellers__person")
    seen = {one["trip"].pk for one in waiting if not one["extra"]}
    return pages.page(request, viewer, "office/manager.html", dict(
        found_by(request, others), tab="manager", waiting=waiting, live=list(others.filter(state__in=c.LIVE).exclude(pk__in=seen)),
        done=list(others.exclude(state__in=c.LIVE)[:MOST_DONE]), back=reverse("travel:manager"), today=timezone.localdate(), no_reasons=c.NO_REASONS,
        away=Away.objects.filter(person=viewer.person, last__gte=timezone.localdate()).order_by("first") if viewer.person else []))


def set_away(viewer, person, first, last):
    """Days on which the next senior answers instead of this person."""
    today = timezone.localdate()
    if last < first:
        raise Refused("days_order")
    if last < today or (last - first).days >= MOST_AWAY:
        raise Refused("of_away_days")
    Away.objects.create(person=person, first=first, last=last, set_by=viewer.login)
    note(None, c.ACCOUNTS if viewer.person != person else c.MANAGER, "set_away", viewer, text="{}: {} - {}".format(person.name, first, last))


def end_away(viewer, row):
    """Back earlier: today counts as a working day again. What is past stays as it was."""
    today = timezone.localdate()
    if row.first >= today:
        row.delete()
    else:
        row.last = today - trips.ONE
        row.save()
    note(None, c.ACCOUNTS if viewer.person != row.person else c.MANAGER, "set_back", viewer, text=row.person.name)


@manager_page
@require_POST
def away(request, viewer):
    def work():
        if viewer.person is None:
            raise Refused("not_yours")
        if request.POST.get("act") == "end":
            row = Away.objects.filter(person=viewer.person, pk=typed.number(request.POST.get("pk"))).first()
            if row is None:
                raise Refused("changed")
            end_away(viewer, row)
        else:
            set_away(viewer, viewer.person, typed.day(request.POST.get("first")), typed.day(request.POST.get("last")))
    pages.act(request, viewer, work, "saved")
    return redirect(reverse("travel:manager") + "#away")


# ---------------------------------------------------------------- accounts

@access.accounts_page
@require_GET
def accounts(request, viewer):
    """Everything that accounts has to do, each kind in a list of its own."""
    rows = access.trips(viewer).prefetch_related("travellers__person")
    mine = viewer.person.pk if viewer.person else None
    lists = {name: [] for name in ("pay", "check", "settle", "team", "out", "asked", "stuck")}
    today, back, gone = timezone.localdate(), {}, access.cannot_sign_in()
    for trip_id, at in Event.objects.filter(what="fix_asked", trip__state=c.FIX).order_by("id").values_list("trip_id", "at"):
        back[trip_id] = at
    # Count(filter=...) needs PostgreSQL 9.4; the server has 9.3.
    live = list(rows.filter(state__in=c.LIVE).annotate(waiting=Count(Case(When(extras__state=c.WAITING, then="extras__id")), distinct=True)))
    sums = totals_of(trip for trip in live if trip.state not in c.REQUEST)
    for trip in live:
        row = {"trip": trip, "own": mine in {trip.maker_id, trip.holder_id} | {one.person_id for one in trip.travellers.all() if one.state != c.NOT_APPROVED}}
        row["gone"] = trip.state in c.WRITING and trip.holder_id in gone
        if trip.pk in sums:
            row["found"] = sums[trip.pk]
        if trip.state in (c.APPROVED, c.OPEN) and row["found"].to_pay:
            lists["pay"].append(row)
        if trip.state == c.OPEN:
            lists["out"].append(dict(row, **_out(trip, row["found"], today)))
        elif trip.state == c.SENT:
            spent = row["found"].expenses
            lists["check"].append(dict(row, left=sum(one.state == c.NEW for one in spent), no_bill=sum(not one.has_bill for one in spent)))
        elif trip.state == c.SETTLE:
            lists["settle"].append(dict(row, owed=-row["found"].open))
        elif trip.state in (c.CHANGE, c.FIX):
            since = trip.back_at if trip.state == c.CHANGE else back.get(trip.pk)
            lists["team"].append(dict(row, since=timezone.localdate(since) if since else None))
    for row in _unanswered(rows, viewer):
        lists["stuck" if row["stuck"] else "asked"].append(row)
    lists["out"].sort(key=lambda row: row["due"])
    lists["mails"] = mails_not_sent(pages.language_of(request, viewer))
    return pages.page(request, viewer, "office/accounts.html", dict(
        found_by(request, rows), tab="accounts", today=today, lists=lists, pay_sum=sum((row["found"].to_pay for row in lists["pay"]), c.ZERO),
        parts=[(name, len(lists[name])) for name in ("pay", "check", "settle", "out", "team", "asked") + (("mails",) if lists["mails"] else ())],
        without_mail=addresses.without_one(), no_rates=not Rate.objects.exists(), no_works=not Work.objects.filter(is_active=True).exists()))


def mails_not_sent(language):
    """What accounts should know about mails that somebody did not get: the trip, what the mail says, whom it did not reach and why."""
    rows = list(mail.not_sent())
    names = mail.names_of({who for row in rows for who in row.left}, words.say(language, "role_accounts")) if rows else {}
    return [{"row": row, "trip": row.trip, "day": timezone.localdate(row.created_on), "line": words_events.line(row.event, language),
             "who": [names.get(who, "?") for who in row.left], "refused": "refused" in row.left.values(), "given_up": row.tries - row.again_from >= mail.MOST_TRIES} for row in rows]


@access.accounts_page
@require_POST
def mail_again(request, viewer, pk):
    """Try again, pressed by accounts. Whoever has the mail already does not get it a second time."""
    language = pages.language_of(request, viewer)
    if viewer.person is None:
        messages.error(request, words.say(language, "of_note_no_person"))
    else:
        messages.success(request, words.say(language, "of_mail_again_done" if mail.try_again(typed.number(pk)) else "of_mail_again_gone"))
    return redirect(reverse("travel:accounts") + "#mails")


def _out(trip, found, today):
    """How long the advance is open, and until when the expenses have to come."""
    paid = [row.day for row in found.money if row.kind in (c.ADVANCE, c.BROUGHT)]
    due = trips.due_day(trip)
    return {"days": (today - min(paid)).days if paid else None, "due": due, "late": today > due}


def _unanswered(rows, viewer):
    """Requests and questions that wait for a manager, with who can answer them."""
    asked = [(trip, None, trip.asked_at) for trip in rows.filter(state=c.ASKED)]
    extras = Extra.objects.filter(state=c.WAITING, trip__state__in=c.RUNNING).select_related("trip__place", "trip__maker", "trip__holder", "person")
    asked += [(extra.trip, extra, extra.asked_at) for extra in extras]
    for trip, extra, since in sorted(asked, key=lambda one: one[2]):
        names, stuck = office_parts.who_can_answer(trip, since, viewer.tree)
        people, management = access.answerers(trip, since, viewer.tree)
        closes = None if extra else timezone.localdate(trips.closes_at(trip))
        yield {"trip": trip, "extra": extra, "since": timezone.localdate(since), "closes": closes, "who": names, "stuck": stuck,
               "no_mail": not stuck and not mail.reaches(people, management)}


# ---------------------------------------------------------------- acts on a trip

def back_to(request, trip, place=""):
    """The list that the act came from, if that is a page of travel; otherwise the trip."""
    back, home = request.POST.get("back", ""), reverse("travel:home")
    if not re.match("^" + re.escape(home) + r"[A-Za-z0-9_/?=&%+.-]*$", back) or ".." in back or "//" in back:
        back = reverse("travel:trip", args=[trip.key])
    return HttpResponseRedirect(back + ("#" + place if place else ""))


class Posted:
    """What a form of the panel sent, read or refused."""

    def __init__(self, request, trip):
        self.post, self.trip = request.POST, trip

    def get(self, name):
        return self.post.get(name, "")

    def number(self, name):
        return typed.number(self.get(name))

    @property
    def version(self):
        return self.number("version")

    @property
    def why(self):
        return self.get("reason"), self.get("text")

    def amount(self, name="amount"):
        return typed.amount(self.get(name))

    def day(self, name="day"):
        return typed.day(self.get(name), timezone.localdate())

    def person(self, name="person"):
        found = Person.objects.filter(pk=self.number(name)).first()
        if found is None:
            raise Refused("people")
        return found

    def expense(self):
        found = self.trip.expenses.filter(key=self.get("expense"), removed_at__isnull=True).select_related("trip", "payer").first()
        if found is None:
            raise Refused("changed")
        return found


def approve(viewer, trip, p):
    trips.approve(viewer, trip, p.version)


def ask_change(viewer, trip, p):
    trips.ask_change(viewer, trip, p.version, *p.why)


def reject(viewer, trip, p):
    trips.reject(viewer, trip, p.version, *p.why)


def extra_yes(viewer, trip, p):
    trips.answer_extra(viewer, trip, p.version, p.number("extra"), True)


def extra_no(viewer, trip, p):
    trips.answer_extra(viewer, trip, p.version, p.number("extra"), False, *p.why)


def take_back(viewer, trip, p):
    trips.take_back(viewer, trip, p.version, *p.why)


def ask_fix(viewer, trip, p):
    numbers = [one for one in map(typed.number, p.post.getlist("numbers")) if one]
    expenses.ask_fix(viewer, trip, p.version, *p.why, numbers=numbers)


def pay(viewer, trip, p):
    amount = p.amount() if p.get("amount").strip() else c.ZERO      # all of it may come from money that was kept
    use = [one for one in map(typed.number, p.post.getlist("use")) if one]
    trips.pay(viewer, trip, p.version, amount, p.day(), p.get("way"), p.get("number"), *p.why, use=use)


def strike(viewer, trip, p):
    trips.strike(viewer, trip, p.version, p.number("row"), p.get("text"))


def accept(viewer, trip, p):
    expenses.judge(viewer, p.expense(), p.version, True)


def refuse(viewer, trip, p):
    expenses.judge(viewer, p.expense(), p.version, False, *p.why)


def undo(viewer, trip, p):
    expenses.unjudge(viewer, p.expense())


def accept_all(viewer, trip, p):
    expenses.accept_with_bill(viewer, trip, dict(one.split(":", 1) for one in p.post.getlist("seen") if ":" in one))


def rate(viewer, trip, p):
    expenses.set_rate(viewer, trip, p.version, p.person(), p.amount())


def finish(viewer, trip, p):
    settling.finish(viewer, trip, p.version)


def settle(viewer, trip, p):
    person = p.person() if p.get("person") else None
    settling.settle(viewer, trip, p.version, p.get("kind"), p.amount(), p.day(), p.get("way"), p.get("number"), person, p.get("text"))


@transaction.atomic
def settle_each(viewer, trip, p):
    """Shelter pays everybody their own part: one line for each person, all of them or none."""
    version, people = p.version, [typed.number(one) for one in p.post.getlist("each")]
    if not people:
        raise Refused("people")
    for person in people:
        who = Person.objects.filter(pk=person).first()
        if who is None:
            raise Refused("people")
        version = settling.settle(viewer, trip, version, c.TO_STAFF, p.amount("amount-{}".format(person)), p.day(), p.get("way"),
                                  p.get("number-{}".format(person)), who).version


def settle_with_kept(viewer, trip, p):
    settling.settle_with_kept(viewer, trip, p.version, p.number("row"))


def kept_back(viewer, trip, p):
    settling.kept_back(viewer, trip, p.version, p.number("row"), p.amount(), p.day(), p.get("way"), p.get("number"))


def check_again(viewer, trip, p):
    settling.check_again(viewer, trip, p.version, p.get("text"))


def send_for(viewer, trip, p):
    expenses.send_for(viewer, trip, p.version)


def pass_on(viewer, trip, p):
    person = p.person()
    trips.pass_on(viewer, trip, p.version, person, c.ZERO if person.pk == trip.holder_id else p.amount())


def correct(viewer, trip, p):
    amount = -p.amount() if p.get("sign") == "less" else p.amount()
    settling.correct(viewer, trip, p.person(), p.get("head"), amount, p.day(), p.get("text"), p.get("way"), p.get("number"),
                     seen=p.get("seen"))


def paper(viewer, trip, p):
    settling.paper_came(viewer, p.expense(), timezone.localdate() if p.get("came") else None)


@transaction.atomic
def papers(viewer, trip, p):
    """Every paper of the trip has come."""
    for one in office_parts.papers_part(totals(trip)):
        if one.paper_at is None:
            settling.paper_came(viewer, one, timezone.localdate())


# What the forms post as "act": (the work, the word that says it is done, where the page opens again).
ACTS = {
    "approve": (approve, "of_done_approve", ""), "change": (ask_change, "of_done_change", ""), "reject": (reject, "of_done_reject", ""),
    "extra_yes": (extra_yes, "of_done_approve", ""), "extra_no": (extra_no, "of_done_reject", ""), "take_back": (take_back, "of_done_take_back", ""),
    "fix": (ask_fix, "of_done_change", ""), "pay": (pay, "of_done_pay", ""), "strike": (strike, "of_done_strike", ""),
    "accept": (accept, "", "check"), "refuse": (refuse, "", "check"), "undo": (undo, "", "check"), "accept_all": (accept_all, "saved", "office"),
    "rate": (rate, "saved", ""), "finish": (finish, "of_done_finish", ""), "settle": (settle, "saved", ""), "settle_each": (settle_each, "saved", ""),
    "settle_with_kept": (settle_with_kept, "saved", ""), "kept_back": (kept_back, "saved", "money"), "check_again": (check_again, "of_done_again", ""),
    "send_for": (send_for, "of_done_sent_for", ""), "pass_on": (pass_on, "of_done_pass", ""),
    "correct": (correct, "of_done_correct", ""), "paper": (paper, "", "papers"),
    "papers": (papers, "saved", "papers"),
}
CHECKS = ("accept", "refuse", "undo")
PAYS = ("pay", "settle", "settle_each", "settle_with_kept", "kept_back", "correct")
SETTLES = ("settle", "settle_each", "settle_with_kept")


@office_page
@require_POST
def office_act(request, viewer, key):
    """One act of the manager or of accounts. The services decide whether it is theirs and still possible."""
    trip = access.trip_for(viewer, key)
    act = request.POST.get("act", "")
    if act not in ACTS:
        raise Http404
    work, done, place = ACTS[act]
    posted = Posted(request, trip)
    if act in PAYS and not request.POST.get("sure") and access.acts_for_accounts(viewer, trip):      # a manager learns nothing of other payments
        before = [row for name, number in request.POST.items() if name.startswith("number") for row in office_parts.noted_before(number)]
        lines, waits = closing(viewer, trip, work, posted) if act in SETTLES else ([], [])
        if before or lines:
            return look(request, viewer, trip, before, lines, waits)
    if act in CHECKS and request.POST.get("quick"):
        return quick_check(request, viewer, trip, work, posted)
    if not pages.act(request, viewer, lambda: work(viewer, trip, posted), done):
        return back_to(request, trip)
    return back_to(request, trip, next_to_check(trip, posted) if place == "check" else place)


def closing(viewer, trip, work, posted):
    """(the lines that this act notes, who still has to say yes) where nothing is open after it: the trip closes, and a closed trip can
    not be changed. The act is done and undone again, so nothing of it stays and nobody gets a mail."""
    known = set(trip.money.values_list("pk", flat=True))
    try:
        with transaction.atomic():
            work(viewer, trip, posted)
            found = totals(Trip.objects.get(pk=trip.pk))
            transaction.set_rollback(True)
    except Refused:
        return [], []       # the act itself says why
    if found.open != found.pending:
        return [], []
    return [row for row in found.money if row.pk not in known], [row.person.name for row in found.money if row.kind == c.KEPT and not row.confirmed_at]


def look(request, viewer, trip, before, lines, waits):
    """Nothing is noted before somebody has looked: the payment number stands on a payment already, or this line closes the trip."""
    fields = [(name, value) for name, values in request.POST.lists() if name != "csrfmiddlewaretoken" for value in values]
    return pages.page(request, viewer, "office/again.html", {"tab": "accounts", "trip": trip, "before": before, "lines": lines, "waits": ", ".join(waits),
                                                            "fields": fields})


def next_to_check(trip, posted):
    """B number of the next expense that nobody looked at, so that the page opens there."""
    here = trip.expenses.filter(key=posted.get("expense")).first()
    waits = list(trip.expenses.filter(removed_at__isnull=True, state=c.NEW).order_by("number").values_list("number", flat=True))
    later = [one for one in waits if here and one > here.number]
    return "b{}".format((later or waits)[0]) if waits else "finish"


def quick_check(request, viewer, trip, work, posted):
    """The same act for office.js: only what changed comes back, so the bill photos are not loaded again."""
    try:
        work(viewer, trip, posted)
    except Refused as refused:
        return pages.refused_json(request, viewer, refused)
    one, found = posted.expense(), totals(trip)
    office = {"trip": trip, "found": found, "balance": abs(found.open), "bill_reasons": c.BILL_REASONS,
              "finish": office_parts.finish_part(viewer, trip, found)}
    parts = {"b{}-answer".format(one.number): "office/check_answer.html", "of-sums": "office/sums.html", "of-all": "office/accept_all.html",
             "finish": "office/finish.html"}
    return JsonResponse({"parts": {name: pages.page(request, viewer, template, {"office": office, "trip": trip, "one": one}).content.decode()
                                   for name, template in parts.items()}, "next": next_to_check(trip, posted)})
