"""The pages of the team for their trips: the first page, asking for an advance, one trip, and everything that can be done with it.
Expenses are in expense_views.py. Who may do what is decided in access.py and in the services."""

from collections import OrderedDict

from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from travel import access, forms, office_parts, pages, team_parts, words
from travel import constants as c
from travel.models import Setup, Traveller
from travel.services import expenses, settling, suggest, trips
from travel.services.money import totals
from travel.services.refused import Refused

SHOWN_FINISHED = 6
PLACES_SHOWN = 8
DONE = {"withdraw": "tm_withdrawn_ok", "send": "tm_sent_ok", "pull": "tm_pulled_ok", "drop_days": "saved",
        "handed": "tm_thanks", "pass": "tm_thanks", "kept": "tm_thanks"}


def _home_of_office(viewer):
    """Somebody with a right here and no entry on the staff list has no trips of their own."""
    return "travel:accounts" if viewer.accounts else "travel:manager"


# ---------------------------------------------------------------- first page

@access.home_page
@require_GET
def home(request, viewer):
    if viewer.person is None:
        return redirect(_home_of_office(viewer))
    language, me = pages.language_of(request, viewer), viewer.person
    rows = sorted(access.trips(viewer).filter(access.on_trip(me)).prefetch_related("travellers__person"), key=team_parts.order_of)
    running = [one for one in rows if one.state in c.LIVE]
    finished = [one for one in rows if one.state not in c.LIVE]
    shown = running + finished[:SHOWN_FINISHED]
    last, cards = team_parts.newest(shown), []
    for one in shown:
        cards.append(dict(team_parts.card(viewer, one, language), news=team_parts.news(last[one.pk], viewer, language) if one.pk in last else None))
    return pages.page(request, viewer, "team/home.html", {
        "tab": "trips", "cards": cards,
        "older": finished[SHOWN_FINISHED:], "questions": team_parts.questions(viewer, language), "last": suggest.last_asked(me)})


@access.home_page
@require_POST
def language(request, viewer):
    """The person's language is kept on the staff list, so mails and the appraisal use it too."""
    picked = words.known(request.POST.get("language", ""))
    if viewer.person:
        viewer.person.language = picked
        viewer.person.save(update_fields=["language"])
    request.session[pages.SESSION_LANGUAGE] = picked
    back = request.POST.get("back", "")
    here = back.startswith("/") and url_has_allowed_host_and_scheme(back, {request.get_host()}, request.is_secure())
    return redirect(back if here else "travel:home")


@access.home_page
@require_GET
def token(request, viewer):
    """Who is signed in now, and a token for sending what waited on the phone."""
    return JsonResponse({"person": viewer.person.pk if viewer.person else None, "token": get_token(request)})


# ---------------------------------------------------------------- asking

def _ask_page(request, viewer, form, refused=None, start="", status=200):
    """The form. refused: what is wrong with it; the page then opens at that question."""
    language = pages.language_of(request, viewer)
    earlier = suggest.last_trips(viewer.person)
    along, places, works = suggest.went_along(viewer.person, earlier), suggest.places(earlier), suggest.works(earlier)
    picked = set(form.values["people"])
    staff = [one for one in forms.staff() if one.pk != viewer.person.pk]
    near = [one for one in staff if one.pk in along or form.trip and str(one.pk) in picked]
    return pages.page(request, viewer, "team/ask.html", {
        "tab": "trips", "form": form, "v": form.values, "trip": form.trip, "error": pages.why_not(refused, language) if refused else "",
        "open_step": form.step_of(refused) if refused else "", "start_step": start, "places": places[:PLACES_SHOWN],
        "more_places": places[PLACES_SHOWN:], "all_places": places, "last_place": earlier[0].place_id if earlier else None, "works": works, "near": near, "along": along,
        "staff": [one for one in staff if one not in near], "count": team_parts.try_count(form, viewer, language),
        "reasons": c.ASK_REASONS, "most_days": c.MOST_DAYS, "old_open": team_parts.old_open(viewer.person, language, form.trip),
        "today": timezone.localdate(),
        "soon": trips.days_between(timezone.localdate(), timezone.localdate() + trips.ONE * 6),
        "script_words": dict(team_parts.js_words(language, "tm_until", "tm_not_counted"), **team_parts.calendar_words(language))}, status)


def _look_first(form):
    """Without a script the amount is counted here: an empty amount is no mistake, the page then shows the count."""
    return not form.values["amount"] and not form.values["no_advance"]


@access.team_page
def ask(request, viewer):
    if request.method != "POST":
        old = request.GET.get("same") or request.GET.get("again")
        if not old:
            return _ask_page(request, viewer, forms.AskForm.blank(viewer))
        old = access.trip_for(viewer, old)
        return _ask_page(request, viewer, forms.AskForm.from_trip(viewer, old, same=True), start="when")
    form = forms.AskForm.sent(viewer, request.POST)
    return _send_request(request, viewer, form, lambda: trips.ask(viewer, form.ask(), form.values["sent_id"]))


@access.team_page
def trip_edit(request, viewer, key):
    """The request once more, with what is there: before the manager answered, or after a change was asked for."""
    found = access.trip_for(viewer, key)
    if found.maker_id != viewer.person.pk or found.state not in c.REQUEST:
        messages.error(request, words.words(pages.language_of(request, viewer))["no_state" if found.maker_id == viewer.person.pk else "no_not_yours"])
        return redirect("travel:trip", key)
    if request.method != "POST":
        return _ask_page(request, viewer, forms.AskForm.from_trip(viewer, found), start="money")
    form = forms.AskForm.sent(viewer, request.POST, found)
    return _send_request(request, viewer, form, lambda: trips.ask_again(viewer, found, request.POST.get("version", ""), form.ask()))


def _send_request(request, viewer, form, work):
    language = pages.language_of(request, viewer)
    try:
        if _look_first(form):
            count = team_parts.try_count(form, viewer, language)
            if count and not count["missing"]:
                form.values["amount"] = count["total"]
                messages.info(request, words.words(language)["tm_look_amount"])
                return _ask_page(request, viewer, form, start="money")
        with transaction.atomic():
            found = work()
    except Refused as refused:
        return _ask_page(request, viewer, form, refused, status=409)
    messages.success(request, words.words(language)["tm_asked_ok"])
    return redirect("travel:trip", found.key)


@access.team_page
@require_GET
def ask_count(request, viewer):
    """What the trip will probably cost, while the form is filled."""
    language, trip = pages.language_of(request, viewer), None
    if request.GET.get("trip"):
        trip = access.trip_for(viewer, request.GET["trip"])
    found = team_parts.try_count(forms.AskForm.sent(viewer, request.GET, trip), viewer, language)
    return JsonResponse(found or {"lines": None})


# ---------------------------------------------------------------- one trip

@access.trip_page
@require_GET
def trip(request, viewer, key):
    one = access.trip_for(viewer, key)
    language, found = pages.language_of(request, viewer), totals(one)
    travellers = one.travellers.filter(state__in=(c.IN, c.WAITING)).select_related("person")
    shown = bool(found.expenses or found.money or one.state in c.DONE)
    context = {
        "tab": "", "trip": one, "card": team_parts.card(viewer, one, language), "may": team_parts.may(viewer, one), "own": access.is_own(viewer, one),
        "holder": access.is_holder(viewer, one), "travellers": [(team_parts.name_of(row.person, viewer, language), row.state) for row in travellers],
        "questions": team_parts.questions(viewer, language, one), "found": found, "advance": team_parts.advance(one),
        "days_waiting": _waiting_days(one),
        "people_waiting": [row.person.name for row in one.extras.filter(kind=c.PERSON, state=c.WAITING).select_related("person")],
        "expenses": team_parts.expense_rows(viewer, one, found, language), "da_rows": team_parts.da_rows(viewer, found, language),
        "team": team_parts.team_money(viewer, one, found, language), "handovers": team_parts.handovers(viewer, found, language),
        "history": team_parts.history(viewer, one, language), "money_lines": team_parts.money_lines(found, language), "owed": -found.open,
        "asked_why": team_parts.why(language, {"reason": one.reason, "text": one.reason_text}), "shown": shown,
        "running": one.state not in c.REQUEST + c.DEAD, "on_the_way": one.state == c.OPEN and timezone.localdate() < one.end,
        "sizes": any(row.give != c.NOTHING for row in found.expenses), "seen": one.events.last()}
    context.update(office_parts.context(viewer, one, found))
    return pages.page(request, viewer, "trip.html", context)


def _waiting_days(trip):
    return trip.extras.filter(kind=c.DAYS, state=c.WAITING).first()


@access.team_page
@require_POST
def trip_act(request, viewer, key):
    """The short acts of the team, each behind one button."""
    one, post = access.trip_for(viewer, key), request.POST
    version, pk, yes = post.get("version", ""), post.get("pk", ""), post.get("answer") == "yes"
    acts = {"withdraw": lambda: trips.withdraw(viewer, one, version), "drop_days": lambda: trips.drop_days(viewer, one, version),
            "send": lambda: expenses.send(viewer, one, version), "pull": lambda: expenses.pull_back(viewer, one, version),
            "handed": lambda: trips.answer_handover(viewer, one, pk, yes), "pass": lambda: trips.answer_pass(viewer, one, yes),
            "kept": lambda: settling.answer_kept(viewer, one, pk, yes)}
    act = post.get("act")
    if act == "again":
        return _again(request, viewer, one)
    done = act in acts and pages.act(request, viewer, acts[act], DONE[act])
    if act == "send" and not done and access.is_holder(viewer, one):
        return redirect("travel:send", key)
    return redirect("travel:home") if post.get("back") == "home" else redirect("travel:trip", key)


def _again(request, viewer, old):
    """A request that closed without an answer is sent once more with one tap. Where something has to be looked at, the form opens."""
    form = forms.AskForm.from_trip(viewer, old)
    form.trip = None
    if old.maker_id == viewer.person.pk and old.state == c.LAPSED and old.start >= timezone.localdate():
        try:
            with transaction.atomic():
                new = trips.ask(viewer, form.ask(), "again-" + old.key)
        except Refused:
            pass
        else:
            messages.success(request, words.words(pages.language_of(request, viewer))["tm_asked_ok"])
            return redirect("travel:trip", new.key)
    return redirect("{}?again={}".format(reverse("travel:ask"), old.key))


# ---------------------------------------------------------------- days and people

def _own_trip(request, viewer, key, holder=True):
    """(trip, None), or (trip, answer) where this person can change nothing here now."""
    one = access.trip_for(viewer, key)
    allowed = access.is_holder(viewer, one) if holder else access.travels(viewer, one)
    if allowed and one.state in c.WRITING:
        return one, None
    messages.error(request, words.words(pages.language_of(request, viewer))["no_state" if allowed else "no_not_yours"])
    return one, redirect("travel:trip", key)


@access.team_page
def days(request, viewer, key):
    """Days of the trip (whoever has the advance), and the days that count for DA (everybody their own, the holder all)."""
    one, stop = _own_trip(request, viewer, key, holder=False)
    if stop:
        return stop
    holder = access.is_holder(viewer, one)
    if request.method == "POST":
        if request.POST.get("act") == "da":
            pages.act(request, viewer, lambda: _set_days(viewer, one, request.POST), "tm_days_ok")
            return redirect("travel:days", key)
        return _change_days(request, viewer, one)
    language = pages.language_of(request, viewer)
    return pages.page(request, viewer, "team/days.html", {
        "trip": one, "holder": holder, "waiting": _waiting_days(one), "reasons": c.LONGER_REASONS, "people": _da_people(viewer, one, holder, language),
        "most": one.end + trips.ONE * c.MOST_DAYS,
        "script_words": dict(team_parts.js_words(language, "tm_longer", "tm_shorter", "day_1", "days_n"), **team_parts.calendar_words(language))})


def _change_days(request, viewer, one):
    post, asked = request.POST, []

    def work():
        start, end, reason = forms.day(post.get("start")), forms.day(post.get("end")), post.get("reason", "")
        text = post.get("reason_text", "") if reason == "other" else ""
        asked.append(trips.change_days(viewer, one, post.get("version", ""), start, end, reason, text)[1])
    if not pages.act(request, viewer, work):
        return redirect("travel:days", one.key)
    messages.success(request, words.words(pages.language_of(request, viewer))["tm_days_asked_ok" if asked[0] else "tm_days_ok"])
    return redirect("travel:trip", one.key)


def _da_people(viewer, one, holder, language):
    """The days of everybody whose DA this person may change, and where a day that is out counts instead."""
    rows = one.travellers.filter(state=c.IN).select_related("person").prefetch_related("day_rows")
    rows = [row for row in rows if holder or row.person_id == viewer.person.pk]
    taken, found = trips.taken([row.person_id for row in rows], one.start, one.end, one), []
    for row in rows:
        days_shown = []
        for day in row.day_rows.all():
            if day.state not in (c.COUNTS, c.OFF) or not one.start <= day.day <= one.end:
                continue
            other = taken.get((row.person_id, day.day)) if day.state == c.OFF else None
            days_shown.append({"day": day.day, "on": day.state == c.COUNTS, "other": other,
                               "fixed": bool(other and (row.person_id != viewer.person.pk or other.state not in c.WRITING + c.REQUEST))})
        found.append({"person": row.person, "name": team_parts.name_of(row.person, viewer, language), "days": days_shown,
                      "other": any(shown["other"] for shown in days_shown)})
    return found


@transaction.atomic
def _set_days(viewer, one, post):
    """Each day that is not as it was. shown: every day the page offered, so that a day without a tick is told from one that was not there."""
    ticked = set(post.getlist("day"))
    people = {str(row.person_id): row for row in one.travellers.filter(state=c.IN).select_related("person").prefetch_related("day_rows")}
    for shown in post.getlist("shown"):
        who, _, day = shown.partition("|")
        row, day = people.get(who), forms.day(day)
        if row is None:
            raise Refused("changed")
        now = next((one_day.state for one_day in row.day_rows.all() if one_day.day == day), None)
        if (now == c.COUNTS) != (shown in ticked):
            trips.set_day(viewer, one, row.person, day, shown in ticked)


@access.team_page
def people(request, viewer, key):
    """One more person, which the manager answers, or somebody who did not come after all."""
    one, stop = _own_trip(request, viewer, key)
    if stop:
        return stop
    if request.method == "POST":
        post = request.POST

        def work():
            picked = forms.staff().filter(pk=forms.number(post.get("person"))).first() if post.get("act") == "add" else \
                next((row.person for row in one.travellers.select_related("person") if str(row.person_id) == post.get("person")), None)
            if picked is None:
                raise Refused("people")
            (trips.add_person if post.get("act") == "add" else trips.take_off)(viewer, one, post.get("version", ""), picked)
        done = pages.act(request, viewer, work, "tm_person_ok" if post.get("act") == "add" else "tm_off_ok")
        return redirect("travel:trip" if done else "travel:people", key)
    rows = list(one.travellers.select_related("person"))
    there = {row.person_id for row in rows if row.state in (c.IN, c.WAITING)}
    return pages.page(request, viewer, "team/people.html", {"trip": one, "rows": [row for row in rows if row.person_id in there],
                                                           "staff": [person for person in forms.staff() if person.pk not in there]})


# ---------------------------------------------------------------- money in the team, and sending

@access.team_page
def team_money(request, viewer, key):
    """"I gave ₹2,820 to Rohit": between whoever has the advance and everybody else. The other one says yes."""
    one, me, language = access.trip_for(viewer, key), viewer.person, pages.language_of(request, viewer)
    if not team_parts.may(viewer, one)["team"]:
        messages.error(request, words.words(language)["no_state" if access.travels(viewer, one) else "no_not_yours"])
        return redirect("travel:trip", key)
    found = totals(one)
    others = [line for line in found.lines.values() if line.traveller and line.traveller.state == c.IN and line.person.pk != me.pk
              and one.holder_id in (me.pk, line.person.pk)]
    if request.method == "POST":
        other = next((line.person for line in others if str(line.person.pk) == request.POST.get("person")), None)

        def work():
            if other is None:
                raise Refused("people")
            giver, receiver = (me, other) if request.POST.get("way") == "gave" else (other, me)
            trips.hand_over(viewer, one, giver, receiver, forms.amount(request.POST.get("amount")))
        done = pages.act(request, viewer, work, "tm_hand_ok")
        return redirect("travel:trip" if done else "travel:team_money", key)
    rows = []
    for line in others:
        still = -line.left if one.holder_id == me.pk else found.lines[me.pk].left      # above zero: I have to give
        rows.append({"person": line.person, "give": still > 0, "amount": team_parts.plain_amount(abs(still)) if still else "", "even": not still})
    noted = team_parts.handovers(viewer, found, language)
    return pages.page(request, viewer, "team/team_money.html", {"trip": one, "rows": rows, "handovers": noted})


@access.team_page
@require_GET
def send(request, viewer, key):
    """A last look before the expenses go to accounts: what is missing, who has not got money yet, and the sums."""
    one, stop = _own_trip(request, viewer, key)
    if stop:
        return stop
    found, language = totals(one), pages.language_of(request, viewer)
    team = team_parts.team_money(viewer, one, found, language)
    rows = team_parts.expense_rows(viewer, one, found, language)
    return pages.page(request, viewer, "team/send.html", {
        "trip": one, "found": found, "owed": -found.open,
        "lacks": [row for row in rows if row["lacks"]], "refused": [row for row in rows if row["one"].state == c.REFUSED],
        "early": timezone.localdate() < one.end, "waiting": _waiting_days(one), "team": [row for row in team if row["gets"] or row["gives"]],
        "count": len(rows), "no_bill": sum(not row["one"].has_bill for row in rows), "back": team_parts.sent_back(one, language)})


# ---------------------------------------------------------------- own totals, and the guide

@access.team_page
@require_GET
def mine(request, viewer):
    """What each finished trip cost for this person: their DA and their part of everything that was for them."""
    me = viewer.person
    ids = Traveller.objects.filter(person=me).values("trip_id")
    rows = list(access.trips(viewer).filter(pk__in=ids, state__in=c.DONE, taken_back_at__isnull=True).prefetch_related("corrections"))
    years = sorted({one.start.year for one in rows}, reverse=True)
    year = forms.number(request.GET.get("year"))
    found, by_head, whole = [], OrderedDict((code, c.ZERO) for code, _ in c.HEADS), c.ZERO
    for one in rows:
        if year and one.start.year != year:
            continue
        line = totals(one).lines.get(me.pk)
        if line is None or line.traveller.state != c.IN and not line.cost:
            continue
        corrected = sum((row.amount for row in one.corrections.all() if row.person_id == me.pk), c.ZERO)
        parts = [(code, line.da if code == c.DA else line.by_head.get(code, c.ZERO)) for code, _ in c.HEADS]
        for code, part in parts:
            by_head[code] += part
        whole += line.cost + corrected
        found.append({"trip": one, "parts": [pair for pair in parts if pair[1]], "corrected": corrected, "cost": line.cost + corrected})
    return pages.page(request, viewer, "team/mine.html", {"rows": found, "by_head": [pair for pair in by_head.items() if pair[1]], "whole": whole,
                                                         "corrected": sum((row["corrected"] for row in found), c.ZERO), "years": years, "year": year})


@access.team_page
@require_GET
def guide(request, viewer):
    return pages.page(request, viewer, "team/guide.html", {"due_days": Setup.get().due_days})
