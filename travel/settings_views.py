"""Settings, for accounts only: rates, cities, works, the rules, who can answer whom, and the guide for accounts and managers."""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_GET

from appraisal.models import Team
from appraisal.services import excel
from travel import access, office_views, pages, words
from travel import constants as c
from travel.models import Away, Event, Person, Place, Rate, Setup, Trip, Work
from travel.services import addresses, rates, rates_excel, typed
from travel.services.history import note
from travel.services.refused import Refused

# The rules of models.Setup that are numbers: (name, least, most). All have the words of_rule_<name> and of_rule_<name>_why.
NUMBERS = (("next_level_hours", 1, 240), ("close_days", 1, 60), ("due_days", 0, 60), ("edge_day", 0, 100), ("before_days", 0, 365))
TICKS = ("saturday_works", "second_advance", "paper_always")
TEXTS = (("home", 60), ("accounts_email", 254), ("work_domain", 80))


def settings_page(view):
    """Accounts only. A login that is not tied to a name on the staff list reads, and is told why it cannot change anything."""
    @access.accounts_page
    @wraps(view)
    def page(request, viewer, *args, **kwargs):
        if request.method == "POST" and viewer.person is None:
            messages.error(request, words.words(pages.language_of(request, viewer))["of_note_no_person"])
            return redirect(request.path)
        return view(request, viewer, *args, **kwargs)
    return page


def show(request, viewer, template, context):
    return pages.page(request, viewer, "office/" + template, dict(context, tab="settings", today=timezone.localdate()))


def log(viewer, what, text=""):
    """Changes of the settings are written down as those of a trip are; the settings page shows the last ones."""
    note(None, c.ACCOUNTS, what, viewer, text=text)


def one(model, pk):
    return get_object_or_404(model, pk=typed.number(pk))


# ---------------------------------------------------------------- the rules

@settings_page
def rules(request, viewer):
    setup = Setup.get()
    if request.method == "POST":
        pages.act(request, viewer, lambda: save_rules(request, viewer, setup), "saved")
        return redirect("travel:settings")
    return show(request, viewer, "settings.html", {
        "numbers": [(name, getattr(setup, name), least, most) for name, least, most in NUMBERS], "ticks": [(name, getattr(setup, name)) for name in TICKS],
        "texts": [(name, getattr(setup, name), most) for name, most in TEXTS],
        "changes": Event.objects.filter(Q(what__startswith="set_") | Q(what__startswith="access_"), trip__isnull=True).select_related("person").order_by("-id")[:20]})


def save_rules(request, viewer, setup):
    before = {name: str(getattr(setup, name)) for name in [row[0] for row in NUMBERS + TEXTS] + list(TICKS)}
    for name, least, most in NUMBERS:
        text = request.POST.get(name, "").strip()
        if not text.isdecimal() or not least <= typed.number(text) <= most:
            raise Refused("of_number", least=least, most=most)
        setattr(setup, name, typed.number(text))
    if setup.next_level_hours >= setup.close_days * 24:
        raise Refused("of_next_level_first")
    for name in TICKS:
        setattr(setup, name, bool(request.POST.get(name)))
    for name, most in TEXTS:
        setattr(setup, name, rates_excel.one_line(request.POST.get(name), most, ""))
    if setup.accounts_email and not addresses.usable(setup.accounts_email):
        raise Refused("of_email")
    setup.work_domain = setup.work_domain.lower().lstrip("@")
    setup.save()
    changed = ["{}: {} > {}".format(name, old, getattr(setup, name)) for name, old in before.items() if old != str(getattr(setup, name))]
    if changed:
        log(viewer, "set_rules", ", ".join(changed))


# ---------------------------------------------------------------- rates

def listed(today):
    """[(kind, rows that count or will count, older rows)], sorted by city and then by whom they are for."""
    groups, seen = {code: ([], []) for code, _ in c.RATE_KINDS}, set()
    for rate in Rate.objects.select_related("place", "origin", "team", "person").order_by("-starts", "-id"):
        ends = frozenset((rate.place_id, rate.origin_id)) if rate.kind == c.FARE else rate.place_id
        key = (rate.kind, ends, rate.mode, rate.team_id, rate.person_id)
        coming = rate.starts > today
        groups[rate.kind][key in seen and not coming].append({"rate": rate, "coming": coming})
        if not coming:
            seen.add(key)

    def place(row):
        names = [getattr(row["rate"], name) for name in ("place", "origin", "team", "person")]
        return [(name is not None, str(name or "").lower()) for name in names] + [row["rate"].mode, row["rate"].starts]
    return [(code, sorted(groups[code][0], key=place), sorted(groups[code][1], key=place)) for code, _ in c.RATE_KINDS]


@settings_page
def rates_page(request, viewer):
    if request.method == "POST":
        pages.act(request, viewer, lambda: change_rate(request, viewer), "saved")
        return redirect("travel:rates")
    today = timezone.localdate()
    change = Rate.objects.filter(pk=typed.number(request.GET.get("change"))).select_related("place", "origin", "team", "person").first()
    return show(request, viewer, "rates.html", dict(
        try_out(request, viewer, today), groups=listed(today), change=change, places=Place.objects.filter(is_active=True), teams=Team.objects.all(),
        staff=Person.objects.filter(is_active=True), modes=c.MODES, kinds=c.RATE_KINDS))


def change_rate(request, viewer):
    post = request.POST
    act = post.get("act")
    if act == "remove":
        rate = one(Rate, post.get("rate"))
        if rate.person_id and rate.person_id == viewer.person.pk:
            raise Refused("of_own_rate")
        text = rate_text(rate)
        rates_excel.remove(rate)
        return log(viewer, "set_rate_off", text)
    amount, starts = typed.amount(post.get("amount")), typed.day(post.get("starts"))
    if act == "newer":
        made = rates_excel.newer(one(Rate, post.get("rate")), amount, starts, viewer)
    elif act == "add":
        kind = post.get("kind")
        models = (("place", Place), ("origin", Place), ("team", Team), ("person", Person))
        pick = {name: one(model, post.get(name)) if post.get(name) else None for name, model in models}
        if kind != c.FARE:
            pick["origin"] = None
        if kind != c.DA:
            pick["team"] = pick["person"] = None
        made = rates_excel.add(rates_excel.Draft(kind, amount, starts, mode=post.get("mode", "") if kind == c.FARE else "", **pick), viewer)
    else:
        raise Http404
    if made:
        log(viewer, "set_rate", rate_text(made))


def rate_text(rate):
    way = "{} - {} {}".format(rate.origin, rate.place, rate.mode).strip() if rate.kind == c.FARE else rates.owner_words(rate)
    return "{}, {}: {}, {}".format(rate.get_kind_display(), way, words.rupees(rate.amount), rate.starts)


def try_out(request, viewer, today):
    """Which rates count for this person, city and day: the same search that a trip uses."""
    person = Person.objects.filter(pk=typed.number(request.GET.get("person"))).select_related("team").first()
    place = Place.objects.filter(pk=typed.number(request.GET.get("place"))).first()
    try:
        day = typed.day(request.GET.get("day"), today)
    except Refused:
        day = today
    found = {"try_person": person, "try_place": place, "try_day": day}
    if person and place:
        home = Place.objects.filter(name__iexact=Setup.get().home).first()
        found.update(tried=True, try_da=rates.da_for(person, place, day), try_local=rates.local_for(place, day), try_home=home,
                     try_fares=sorted(rates.fares(home, place, day).items()) if home else [])
    return found


# ---------------------------------------------------------------- Excel

def upload(request, viewer, kind, back):
    """Step 1 reads and checks the file, step 2 shows every row, and only then Save writes: all rows or none."""
    kept, act, context, language = "travel_{}_rows".format(kind), request.POST.get("act"), {"kind": kind}, pages.language_of(request, viewer)
    rows = request.session.pop(kept, None)      # only the next step may use them, so an older check is never saved by mistake
    if act == "save" and rows:
        try:
            added, changed = rates_excel.save(kind, rows, viewer)
        except Refused as refused:
            context["problem"] = pages.why_not(refused, language)
        else:
            log(viewer, "set_" + kind + "_file", "+{}, {}".format(added, changed))
            messages.success(request, words.say(language, "of_file_saved", added=added, changed=changed))
            return redirect(back)
    elif request.method == "POST":
        try:
            rows = rates_excel.read(kind, request.FILES.get("file"))
        except excel.SheetProblem as problem:
            context["problem"], rows = words.say(language, "of_file_bad", text=problem), None
    if rows and request.method == "POST":
        context["plan"] = rates_excel.check(kind, rows, viewer)
        if not any(entry["problem"] for entry in context["plan"]):
            request.session[kept] = rows
    plan, heads = context.get("plan", ()), [heading for _, heading in rates_excel.COLUMNS[kind]]
    for entry in plan:
        entry["named"] = list(zip(heads, entry["cells"]))
        entry["text"] = pages.why_not(entry["problem"], language) if entry["problem"] else ""
    return show(request, viewer, "excel.html", dict(
        context, heads=heads, bad=sum(bool(entry["problem"]) for entry in plan),
        back_address=back, template_address="travel:{}_template".format(kind)))


@settings_page
def rates_upload(request, viewer):
    return upload(request, viewer, rates_excel.RATES, "travel:rates")


@settings_page
def works_upload(request, viewer):
    return upload(request, viewer, rates_excel.WORKS, "travel:works")


@settings_page
@require_GET
def rates_template(request, viewer):
    return excel.download("travel-rates.xlsx", rates_excel.template(rates_excel.RATES))


@settings_page
@require_GET
def works_template(request, viewer):
    return excel.download("travel-works.xlsx", rates_excel.template(rates_excel.WORKS))


# ---------------------------------------------------------------- cities and works

@settings_page
def places(request, viewer):
    if request.method == "POST":
        if request.POST.get("act") == "join":
            pages.act(request, viewer, lambda: join(viewer, one(Place, request.POST.get("pk")), one(Place, request.POST.get("into"))), "of_done_join")
        else:
            pages.act(request, viewer, lambda: save_named(request, viewer, Place, {"name": 60, "name_mr": 80}), "saved")
        return redirect("travel:places")
    rows = Place.objects.annotate(trip_count=Count("trips", distinct=True), rate_count=Count("rates", distinct=True))
    return show(request, viewer, "places.html", {"rows": rows, "change": Place.objects.filter(pk=typed.number(request.GET.get("change"))).first()})


@settings_page
def works(request, viewer):
    if request.method == "POST":
        pages.act(request, viewer, lambda: save_named(request, viewer, Work, {"name": 100, "name_mr": 140, "project": 140, "donor": 140}), "saved")
        return redirect("travel:works")
    known = {name: Work.objects.exclude(**{name: ""}).values_list(name, flat=True).distinct().order_by(name) for name in ("project", "donor")}
    return show(request, viewer, "works.html", {
        "rows": Work.objects.annotate(trip_count=Count("trips")), "change": Work.objects.filter(pk=typed.number(request.GET.get("change"))).first(),
        "projects": known["project"], "donors": known["donor"]})


def save_named(request, viewer, model, fields):
    """Adds or changes a city or a work."""
    row = one(model, request.POST["pk"]) if request.POST.get("pk") else model()
    for name, most in fields.items():
        setattr(row, name, rates_excel.one_line(request.POST.get(name), most, "of_name" if name == "name" else ""))
    if model.objects.filter(name__iexact=row.name).exclude(pk=row.pk).exists():
        raise Refused("of_name_there", name=row.name)
    row.is_active = not row.pk or bool(request.POST.get("is_active"))
    row.save()
    log(viewer, "set_place" if model is Place else "set_work", row.name + ("" if row.is_active else " (off)"))


@transaction.atomic
def join(viewer, old, into):
    """One city that was typed twice: trips and rates of the first go to the second, and the first is gone."""
    if old.pk == into.pk:
        raise Refused("of_two_cities")
    if Rate.objects.filter(Q(place=old, origin=into) | Q(place=into, origin=old)).exists():
        raise Refused("of_join_fare")
    for rate in Rate.objects.filter(Q(place=old) | Q(origin=old)):
        place, origin = into if rate.place_id == old.pk else rate.place, into if rate.origin_id == old.pk else rate.origin
        joined = rates_excel.Draft(rate.kind, rate.amount, rate.starts, place, origin, rate.mode, rate.team, rate.person)
        if joined.others().filter(starts=rate.starts).exists():
            raise Refused("of_join_rates", name=into.name)
    for model in (Trip, Rate):
        model.objects.filter(place=old).update(place=into)
        model.objects.filter(origin=old).update(origin=into)
    log(viewer, "set_join", "{} > {}".format(old.name, into.name))
    old.delete()


# ---------------------------------------------------------------- people

@settings_page
def people(request, viewer):
    """Who has a login, a manager, a mail id and a rate. The staff list itself is kept by the appraisal office. Of a mail id only
    where it stands is shown, because many are private."""
    if request.method == "POST":
        pages.act(request, viewer, lambda: change_away(request, viewer), "saved")
        return redirect("travel:office_people")
    today, tree = timezone.localdate(), viewer.tree
    place = Place.objects.filter(pk=typed.number(request.GET.get("place"))).first()
    closed, rate_of = access.cannot_sign_in(), da_finder(place, today) if place else None
    managing = [user.appraisal_person for user in access.management_people() if hasattr(user, "appraisal_person") and user.appraisal_person.is_active]
    away = {}
    for row in Away.objects.filter(last__gte=today).order_by("first"):
        away.setdefault(row.person_id, []).append(row)
    users, rows = {user.pk: user for user in User.objects.filter(appraisal_person__is_active=True).only("email")}, []
    for person in sorted((one for one in tree.people.values() if one.is_active), key=lambda one: one.name.lower()):
        seniors = [one for one in tree.active_above(person.pk) if one.pk not in closed]
        rows.append({"person": person, "boss": tree.people.get(person.boss_id), "login": person.pk not in closed, "away": away.get(person.pk, ()),
                     "stuck": not seniors and not any(one.pk != person.pk for one in managing), "by_management": not seniors,
                     "mail": addresses.found(person, users.get(person.user_id))[1],
                     "rate": rate_of(person) if rate_of else None})
    only, no_mail = request.GET.get("mail") == "none", [row for row in rows if row["mail"] in (addresses.MISSING, addresses.BAD)]
    return show(request, viewer, "people.html", {
        "rows": no_mail if only else rows, "only_no_mail": only, "without_mail": len(no_mail), "all": len(rows),
        "stuck": [row["person"].name for row in rows if row["stuck"]], "no_login": sum(not row["login"] for row in rows),
        "places": Place.objects.filter(is_active=True), "place": place,
        "managers": [row["person"] for row in rows if any(one.is_active for one in tree.reports[row["person"].pk])]})


def da_finder(place, day):
    """Finds the DA rate of one person after the other. Without a rate of their own, everybody in a team has the same."""
    own, known = set(Rate.objects.filter(kind=c.DA, person__isnull=False).values_list("person_id", flat=True)), {}

    def find(person):
        key = ("person", person.pk) if person.pk in own else ("team", person.team_id)
        if key not in known:
            known[key] = rates.da_for(person, place, day)
        return known[key]
    return find


def change_away(request, viewer):
    if request.POST.get("act") == "end":
        office_views.end_away(viewer, one(Away, request.POST.get("pk")))
    else:
        office_views.set_away(viewer, one(Person, request.POST.get("person")), typed.day(request.POST.get("first")), typed.day(request.POST.get("last")))


# ---------------------------------------------------------------- the guide

GUIDE = ("way", "manager", "away", "accounts", "check", "settle", "tally", "people", "wrong", "set_up", "old")


@office_views.office_page
@require_GET
def guide(request, viewer):
    """Who does what, step by step. Words of_guide_<part> are lines: the first one is the heading."""
    texts = words.words(pages.language_of(request, viewer))
    parts = [dict(zip(("name", "title", "lines"), (name, lines[0], lines[1:]))) for name in GUIDE for lines in [texts["of_guide_" + name].split("\n")]]
    return pages.page(request, viewer, "office/guide.html", {"tab": "settings" if viewer.accounts else "manager", "parts": parts})
