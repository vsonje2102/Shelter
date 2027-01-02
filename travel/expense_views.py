"""Writing down an expense, changing it and removing it. The form is plain HTML; with a script it is sent in the background
(static/travel/expense.js, keep.js) and gets JSON back. Each expense has an id made on the phone, so one that is sent twice is
saved once."""

from functools import wraps

from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from travel import access, pages, team_parts, words
from travel import constants as c
from travel.forms import OWN, ExpenseForm
from travel.models import Setup
from travel.services import expenses, rates, suggest, trips
from travel.services.refused import Refused

SCRIPT_WORDS = ("tm_sending", "tm_sending_n", "tm_not_sent", "tm_kept_ok", "tm_kept_out", "tm_fixed", "remove", "tm_pdf", "tm_photos_q", "tm_photos_lost",
                "tm_take", "tm_one_more")
SAME = ("head", "amount", "day", "what", "what_text", "mode", "pay", "has_bill", "note")


def by_script(request):
    return request.META.get("HTTP_X_REQUESTED_WITH") == "XMLHttpRequest"


def answers_scripts(view):
    """A script always gets JSON: also when the sign-in is over, or when the trip is not there for this person any more."""
    @wraps(view)
    def answered(request, *args, **kwargs):
        if not by_script(request):
            return view(request, *args, **kwargs)
        viewer = access.viewer_of(request)
        if viewer is None:
            return access.private(JsonResponse({"error": "signed_out"}, status=401))
        try:
            return view(request, *args, **kwargs)
        except Http404:
            return access.private(pages.refused_json(request, viewer, Refused("not_yours"), status=404))
    return answered


# ---------------------------------------------------------------- the form

def _rates(trip):
    """The fixed rates for the script: {"local": "350", "fare": {mode: amount for one person}}."""
    local = rates.local_for(trip.place, trip.start)
    fares = rates.fares(trip.origin, trip.place, trip.start)
    return {"local": str(local) if local is not None else "", "fare": {mode: str(amount) for mode, amount in fares.items()}}


def _form_page(request, viewer, form, refused=None, start="", status=200):
    trip, language = form.trip, pages.language_of(request, viewer)
    today, values, editing = timezone.localdate(), form.values, form.expense is not None
    first, last = trips.reach(trip)
    fixed = _rates(trip)
    other = twin_words(trip, refused, viewer, language) if refused else ""
    script_data = {"rates": fixed, "papers": c.PAPER_GUESS, "trip": trip.key, "title": "{} {}".format(words.named(trip.place, language), trip.number)}
    return pages.page(request, viewer, "team/expense.html", {
        "tab": "", "trip": trip, "expense": form.expense, "v": values, "error": why_not(trip, refused, viewer, language) if refused else "", "twin": other,
        "open_step": form.step_of(refused) if refused else "", "start_step": start, "heads": c.EXPENSE_HEADS,
        "whats": [(head, c.WHATS[head]) for head in c.EXPENSE_HEADS], "modes": [code for code, _ in c.MODES],
        "days": [day for day in trips.days_between(first, last) if day <= today], "before_last": min(first - trips.ONE, today),
        "before_first": first - trips.ONE * Setup.get().before_days, "people": form.travellers(trip),
        "has_rates": bool(fixed["local"] or fixed["fare"]),
        "papers": [code for code, _ in c.PAPERS], "all_papers": Setup.get().paper_always,
        "files": [row for row in form.expense.files.filter(removed_at__isnull=True) if row.key in values["keep"]] if editing else [],
        "before": [] if editing else _suggestions(viewer, trip, language), "back": reverse("travel:trip", args=[trip.key]),
        "script_words": dict(team_parts.js_words(language, *SCRIPT_WORDS), **team_parts.calendar_words(language)), "script_data": script_data}, status)


def _suggestions(viewer, trip, language):
    texts = words.words(language)
    return [dict(one, name=texts["what_" + one["what"]] if one["what"] else one["what_text"], what=one["what"] or OWN,
                 amount_plain=team_parts.plain_amount(one["amount"])) for one in suggest.paid_before(viewer.person, trip)]


def twin_of(trip, refused):
    """The expense that looks like the same one."""
    return trip.expenses.filter(number=refused.values["n"]).select_related("payer").first() if refused.code == "twin" else None


def why_not(trip, refused, viewer, language):
    one = twin_of(trip, refused)
    own = one and one.payer_id == viewer.person.pk
    return words.say(language, "tm_twin_own", n=one.number) if own else pages.why_not(refused, language)


def twin_words(trip, refused, viewer, language):
    """The expense that looks like the same one, in one line."""
    one = twin_of(trip, refused)
    if one is None:
        return ""
    texts = words.words(language)
    return " · ".join([one.label, team_parts.what_words(one, language) or texts["head_" + one.head], words.day_short(one.day, language),
                       words.rupees(one.amount), texts["pay_" + one.pay], team_parts.said_paid(one.payer, viewer, language)])


# ---------------------------------------------------------------- saving

def _check_person(request, viewer):
    """What waited on a phone is never saved for somebody else who signed in there later."""
    if request.POST.get("person", str(viewer.person.pk)) != str(viewer.person.pk):
        raise Refused("tm_person")


def _saved_already(form, draft, uploads):
    """The same change was saved a moment ago, and only its answer got lost on the way to the phone."""
    one = form.expense
    one.refresh_from_db()
    if one.version != int(form.values["version"]) + 1 or any(getattr(one, name) != getattr(draft, name) for name in SAME):
        return False
    return one.give not in (c.PHOTO, c.BOTH) or one.files.filter(removed_at__isnull=True).count() == len(uploads) + len(form.values["keep"])


def _save(request, viewer, form):
    uploads, more = request.FILES.getlist("photos"), {}
    _check_person(request, viewer)
    draft = form.draft()
    if form.expense:
        more = {"expense": form.expense, "version": form.values["version"], "keep": form.values["keep"]}
    try:
        return expenses.save(viewer, form.trip, draft, uploads, sent_id=form.values["sent_id"], sure=request.POST.get("sure") == "1", **more)
    except Refused as refused:
        if refused.code == "changed" and form.expense and form.values["version"].isdecimal() and _saved_already(form, draft, uploads):
            return form.expense
        raise


def _say_saved(request, one, language):
    """What to do next with this expense: a photo that is missing, a paper that gets its number."""
    lacks = one.give in (c.PHOTO, c.BOTH) and not one.files.filter(removed_at__isnull=True).exists()
    names = ["tm_saved_later"] if lacks else []
    if one.give in (c.PASTE, c.BOTH):
        names.append("tm_write_label" if lacks else "tm_saved_paper")
    for name in names or ["tm_saved_n"]:
        messages.success(request, words.say(language, name, label=one.label))


def _answer(request, viewer, form):
    """Saves what was sent, and answers a script with JSON and everybody else with a page."""
    language = pages.language_of(request, viewer)
    try:
        one = _save(request, viewer, form)
    except Refused as refused:
        if not by_script(request):
            return _form_page(request, viewer, form, refused, status=409)
        answer = {"error": refused.code, "text": why_not(form.trip, refused, viewer, language), "step": form.step_of(refused),
                  "other": twin_words(form.trip, refused, viewer, language)}
        return JsonResponse(answer, status=409)
    _say_saved(request, one, language)
    address = reverse("travel:trip", args=[form.trip.key])
    return JsonResponse({"ok": True, "key": one.key, "next": address}) if by_script(request) else redirect(address)


@answers_scripts
@access.team_page
def expense_add(request, viewer, key):
    trip = access.trip_for(viewer, key)
    if request.method == "POST":
        return _answer(request, viewer, ExpenseForm.sent(viewer, trip, request.POST))
    if trip.state not in c.WRITING or not access.travels(viewer, trip):
        return _not_now(request, viewer, trip, "no_state" if access.travels(viewer, trip) else "no_not_yours")
    return _form_page(request, viewer, ExpenseForm.blank(viewer, trip, request.GET), start="day" if request.GET.get("amount") else "")


@answers_scripts
@access.team_page
def expense(request, viewer, key):
    one = access.expense_for(viewer, key)
    if request.method == "POST":
        return _answer(request, viewer, ExpenseForm.sent(viewer, one.trip, request.POST, one))
    if one.payer_id != viewer.person.pk:
        return _not_now(request, viewer, one.trip, "no_not_yours")
    if one.trip.state not in c.WRITING or one.state == c.ACCEPTED:
        return _not_now(request, viewer, one.trip, "no_accepted_already" if one.state == c.ACCEPTED else "no_state")
    return _form_page(request, viewer, ExpenseForm.from_expense(viewer, one), start="photos" if request.GET.get("step") == "photos" else "look")


def _not_now(request, viewer, trip, why):
    messages.error(request, words.words(pages.language_of(request, viewer))[why])
    return redirect("travel:trip", trip.key)


@access.team_page
@require_POST
def expense_act(request, viewer, key):
    """Removes an expense that was written down by mistake."""
    one = access.expense_for(viewer, key)
    if request.POST.get("act") == "remove":
        pages.act(request, viewer, lambda: expenses.remove(viewer, one, request.POST.get("version", "")), "tm_removed")
    return redirect("travel:trip", one.trip.key)
