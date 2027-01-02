"""The office's pages for people: the hierarchy, one person, the Excel upload, and levels, teams and groups."""

from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Count, ProtectedError, Q
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from appraisal import access
from appraisal import constants as c
from appraisal.forms import NameForm, PersonForm
from appraisal.models import Audience, Feedback, Level, Person, Review, Round
from appraisal.services import excel, logins, mail, papers, paths
from appraisal.services import people_excel as people_file
from appraisal.services.audit import note
from appraisal.services.people import Tree

PEOPLE_ROWS, QUESTION_ROWS = "appraisal_people_rows", "appraisal_question_rows"
UPLOADS = {PEOPLE_ROWS, QUESTION_ROWS}
USUAL_LEVELS = 2
NOT_YOURS = "You are one of the people in this evaluation, so somebody else of the office runs it."
TOO_NEAR = "{} could be asked about you, so somebody else of the office has to do that."


def office(request, viewer, template, context, tab, status=200):
    """A page of the office. Rows of an upload that was checked but not saved hold contact details, so they are dropped as
    soon as another page is opened."""
    for name in UPLOADS - {context.get("keeps")}:
        request.session.pop(name, None)
    return render(request, "appraisal/office/" + template, dict(context, viewer=viewer, tab=tab), status=status)


def usual_levels():
    """How many levels up check somebody without a path, as the newest round has it."""
    return getattr(Round.objects.first(), "levels", USUAL_LEVELS)


def by_steps():
    """Do seniors check one after the other in the newest round? Only then do checking paths matter today."""
    newest = Round.objects.first()
    return bool(newest and not newest.together)


def pairs_of(person):
    """[(group id, group name)] for finding the checking path."""
    return [(row.group_id, row.group.name) for row in person.memberships.all()]


@access.office_page
@require_GET
def people(request, viewer):
    """Everybody as a tree, with who checks their form. Contact details are not on this page, only whether they are there."""
    tree = Tree()
    found = paths.Paths(tree)
    usual = usual_levels()
    groups = {}
    for person in Person.objects.prefetch_related("memberships__group"):
        groups[person.pk] = pairs_of(person)
    rows, steps = [], by_steps()
    for depth, person in tree.rows():
        mine = groups[person.pk]
        checkers, _, hints = found.seniors(person, mine, usual)
        missing = [words for words, lacks in (("login", not person.user_id), ("email", not person.personal_email), ("mobile", not person.mobile)) if lacks]
        missing += [words for words, lacks in (("level", not person.level_id), ("team", not person.team_id)) if lacks]
        rows.append({"person": person, "depth": min(depth, 6), "boss": tree.people.get(person.boss_id), "checkers": checkers,
                     "missing": (missing + hints if steps else missing) if person.is_active else [], "groups": [name for _, name in mine]})
    return office(request, viewer, "people.html", {
        "rows": rows, "no_login": sum(row["person"].is_active and not row["person"].user_id for row in rows), "working": sum(row["person"].is_active for row in rows), "by_steps": steps,
        "unmatched": papers.unmatched(30)}, "people")


@access.office_page
def person(request, viewer, pk=None):
    pk = int(pk) if pk else None
    found = get_object_or_404(Person.objects.select_related("user"), pk=pk) if pk else Person()
    me = access.own_entry(viewer)
    own, near = bool(pk and me and me.pk == pk), pk in access.could_write_on(viewer)
    form = PersonForm(request.POST or None, instance=found, own=own, near=near, me=me)
    before = found.personal_email
    path = getattr(found, "path", None) if pk else None
    steps = [paths.step_value(step) for step in path.steps.all()] if path else []
    trouble = ""
    if request.method == "POST":
        if not own:
            steps = [value for value in request.POST.getlist("step") if value]
        try:
            read = paths.read(steps)
            if any(step.kind == c.NAMED and step.person.pk == pk for step in read):
                raise ValueError("Nobody checks their own form.")
        except ValueError as problem:
            trouble = str(problem)
        if form.is_valid() and not trouble:
            try:
                saved = form.store(viewer.name)
            except ValidationError as problem:
                form.add_error(None, problem)
            else:
                if paths.save("person", saved, read):
                    note(viewer.name, "checking path set", person=saved, path=[paths.step_words(step) for step in read])
                messages.success(request, "{} is saved.".format(saved.name))
                for warning in after_saving(saved, pk, before):
                    messages.warning(request, warning)
                return redirect("appraisal:person", pk=saved.pk)
    context = {"form": form, "person": found, "steps": steps, "path_problem": trouble, "path_choices": paths.choices(pk),
               "logins": User.objects.filter(is_active=True, appraisal_person__isnull=True).order_by("username").values_list("username", flat=True),
               "papers": papers.unmatched(200), "own": own, "near": near, "by_steps": by_steps()}
    tree = Tree()
    context["staff"] = [(min(depth, 6), one) for depth, one in tree.rows()]
    if pk:
        context["checkers"], context["source"], context["hints"] = paths.Paths(tree).seniors(tree.people[pk], pairs_of(found), usual_levels())
        context["quiet"] = not own and access.evaluated_together(me).exclude(started_at=None).exists()
        context.update(login_of(found), visits=visits(found, me), address=logins.address())
        context["history"] = history(found, me)
    return office(request, viewer, "person.html", context, "people")


def after_saving(person, pk, email_before):
    """What the office should know after a change: a password that ended, waiting forms, a double name."""
    if not person.is_active:
        waiting = Review.objects.filter(person=person, state__in=(c.OPEN, c.WAITING), form__round__started_at__isnull=False,
                                        form__round__closed_at__isnull=True).exclude(form__state=c.OUT).count()
        if waiting:
            yield "{} forms still wait for {}. Change who checks them on the evaluation's page.".format(waiting, person.name)
    elif pk and email_before and email_before != person.personal_email and logins.may_reset(person.user):
        yield "The password mailed to the old address no longer works. Mail a new one."
    if not pk and Person.objects.filter(name__iexact=person.name).exclude(pk=person.pk).exists():
        yield "There is now more than one {} on the list.".format(person.name)


def history(person, me):
    """What was done with this entry. Mails and passwords of a round where the viewer is evaluated would hint at who was asked."""
    mine = access.evaluated_together(me)
    if person == me or not mine.exists():
        return person.events.select_related("round")[:20]
    return [] if mine.filter(closed_at__isnull=True).exists() else person.events.exclude(round__in=mine).select_related("round")[:20]


def login_of(person):
    """What the page of a person says about their login, or offers where there is none."""
    if not person.user_id:
        names = logins.Usernames()
        return {"suggested": names.suggest(person), "alike": names.like(person)}
    return {"limited": logins.is_limited(person.user), "may_reset": logins.may_reset(person.user), "has_password": person.user.has_usable_password()}


def visits(person, me):
    """Every evaluation this person can be mailed about. Of somebody asked only about the viewer, none."""
    asked = Feedback.objects.filter(person=person, form__round__closed_at__isnull=True).exclude(form__state=c.OUT).exclude(form__person=me)
    rounds = Round.objects.filter(Q(pk__in=Review.objects.filter(person=person).exclude(form__state=c.OUT).values("form__round")) | Q(pk__in=asked.values("form__round")))
    if person != me:
        rounds = rounds.exclude(pk__in=access.evaluated_together(me).values("pk"))
    return [{"round": round, "row": mail.row_of(round, person)} for round in rounds if mail.is_current(round)]


@access.office_page
@require_POST
def person_act(request, viewer, pk):
    """The login of one person: make or tie it, mail the login page, or give a new password."""
    found = get_object_or_404(Person.objects.select_related("user"), pk=pk)
    act, back = request.POST.get("act"), redirect("appraisal:person", pk=pk)
    back["Location"] += "#login"
    round = Round.objects.filter(pk=request.POST["round"]).first() if request.POST.get("round", "").isdecimal() else None
    me = access.own_entry(viewer)
    try:
        if act not in ("make", "mail") and found.pk in access.could_write_on(viewer):
            raise ValidationError(TOO_NEAR.format(found.name))
        if round and found != me and access.kept_from(viewer, round):
            raise ValidationError(NOT_YOURS)
        if act == "make":
            user = logins.make(viewer.name, found, request.POST.get("username"))
            messages.success(request, "{} has the login {} now. It opens only the appraisal and travel. The password goes with the first mail.".format(found.name, user.get_username()))
        elif act == "tie":
            if me and me.pk == found.pk:
                raise ValidationError("Somebody else of the office has to do that on your own entry.")
            user = logins.tie(viewer.name, found, request.POST.get("username"))
            messages.success(request, "{} signs in with {} from now on, with the password they already have.".format(found.name, user.get_username()))
        elif act in ("mail", "mail_password") and (round or act == "mail_password"):
            send_one(viewer, round, found, act == "mail_password")
            messages.success(request, "Mailed to {}.".format(found.name))
        elif act == "show_password":
            return show_password(request, viewer, found)
        else:
            raise Http404
    except ValidationError as problem:
        messages.error(request, " ".join(problem.messages))
    return back


def send_one(viewer, round, person, new):
    """Shelter's login page to one person, with a new password if asked for or if their login has none yet."""
    if new and not logins.may_reset(person.user):
        raise ValidationError("This login is also for other parts of Shelter, so its password is not changed here.")
    password = logins.new_word(person.user) if mail.needs_password(person, mail.NEW if new else mail.MISSING) else ""
    kind = mail.ACCOUNT if round is None else mail.RESULT if round.results_at else mail.LINK
    problem = mail.send_to(kind, round, person, viewer.name, password)
    if problem:
        raise ValidationError("The mail did not go: {}.".format(problem))


def show_password(request, viewer, person):
    """For somebody without an email: a new password on this one page, and nowhere else or later."""
    if person.personal_email:
        raise ValidationError("{} has a personal email, so the password goes there.".format(person.name))
    me = access.own_entry(viewer)
    if me and me.pk == person.pk or not logins.can_sign_in(person):
        raise ValidationError("That is not possible for {}.".format(person.name))
    password = logins.new_word(person.user)
    logins.set_password(viewer.name, person, password, logins.SHOWN)
    return office(request, viewer, "password_once.html", {"person": person, "password": password, "address": logins.address()}, "people")


@access.office_page
def new_logins(request, viewer):
    """Everybody without a login in one table: make one, or tie the one they already use. Nothing is mailed from here."""
    waiting, near = list(logins.without_login()), access.could_write_on(viewer)
    if request.method == "POST":
        done = 0
        for person in waiting:
            choice = request.POST.get("do-{}".format(person.pk), "")
            try:
                if choice == "make":
                    logins.make(viewer.name, person, request.POST.get("name-{}".format(person.pk)))
                elif choice.startswith("tie:"):
                    if person.pk in near or person == access.own_entry(viewer):
                        raise ValidationError(TOO_NEAR.format(person.name))
                    logins.tie(viewer.name, person, choice[4:])
                else:
                    continue
                done += 1
            except ValidationError as problem:
                messages.error(request, "{}: {}".format(person.name, " ".join(problem.messages)))
        messages.success(request, "{} {} a login now. New ones get their password with the mail of the evaluation.".format(done, "person has" if done == 1 else "people have"))
        return redirect("appraisal:logins")
    names = logins.Usernames()
    rows = [{"person": person, "suggested": names.suggest(person), "alike": [] if person.pk in near else names.like(person)} for person in waiting]
    return office(request, viewer, "logins.html", {"rows": rows, "unsure": sum(bool(row["alike"]) for row in rows)}, "people")


@access.office_page
@require_GET
def whatsapp(request, viewer, pk, round_pk):
    """Opens WhatsApp with the message and the login page written; nothing is sent from here."""
    found, round = get_object_or_404(Person.objects.select_related("user"), pk=pk, is_active=True), get_object_or_404(Round, pk=round_pk)
    if found.pk in access.could_write_on(viewer) or found != access.own_entry(viewer) and access.kept_from(viewer, round):
        messages.error(request, TOO_NEAR.format(found.name))
        return redirect("appraisal:person", pk=pk)
    if not found.mobile or not logins.can_sign_in(found) or not mail.is_current(round):
        messages.error(request, "There is no mobile number, no login, or the evaluation is over.")
        return redirect("appraisal:person", pk=pk)
    note(viewer.name, "WhatsApp message opened", round=round, person=found)
    return HttpResponseRedirect(mail.whatsapp(round, found))


# ---------------------------------------------------------------- Excel

@access.office_page
def people_excel(request, viewer):
    context = {"title": "People from Excel", "template_url": "appraisal:people_template", "back": "appraisal:people", "what": "people", "keeps": PEOPLE_ROWS, "words": "One row per person. A person already on the list is changed, a new one is added. Nobody is removed."}
    own, near = access.own_entry(viewer), access.could_write_on(viewer)
    return upload(request, viewer, context, people_file, lambda rows: people_file.check(rows, own, near),
                  lambda rows: people_file.save(viewer.name, rows, own, near))


def upload(request, viewer, context, file, check, save):
    """Step 1 reads and checks the file; step 2 shows every row; only then Save writes, all rows or none."""
    act, kept = request.POST.get("act"), context["keeps"]
    if act == "save" and request.session.get(kept):
        try:
            added, changed = save(request.session[kept])
        except excel.SheetProblem as problem:
            context["problem"] = str(problem)
            context["plan"] = check(request.session[kept])
        else:
            del request.session[kept]
            note(viewer.name, "{} uploaded".format(context["what"]), added=added, changed=changed)
            messages.success(request, "{} added, {} changed.".format(added, changed))
            return redirect(context["back"])
    elif act == "check" and request.FILES.get("file"):
        request.session.pop(kept, None)
        try:
            rows = excel.read(request.FILES["file"], file.SHEET, file.COLUMNS, file.NEEDED)
            context["plan"] = check(rows)
            if not any(entry["problem"] for entry in context["plan"]):
                request.session[kept] = rows
        except excel.SheetProblem as problem:
            context["problem"] = str(problem)
    else:
        request.session.pop(kept, None)
        if request.method == "POST":
            context["problem"] = "Pick a file first."
    plan = context.get("plan") or []
    context.update(bad=sum(bool(entry["problem"]) for entry in plan), adds=sum(entry.get("action") == "add" for entry in plan),
                   changes=sum(entry.get("action") == "change" for entry in plan), same=sum(entry.get("action") == "same" for entry in plan))
    return office(request, viewer, "excel.html", context, context["what"])


@access.office_page
@require_GET
def people_template(request, viewer):
    return excel.download("people-template.xlsx", people_file.template())


# ---------------------------------------------------------------- levels, teams, groups

@access.office_page
def lists(request, viewer):
    """Levels, teams and groups, each with a checking path of its own if wanted."""
    if request.method == "POST":
        return change_list(request, viewer)
    kinds = []
    for kind, title, words in (("level", "Levels", "1 is the top. A level decides which questions and which path somebody gets."),
                               ("team", "Teams", "For filters, questions of a team and a path of a team."),
                               ("group", "Groups", "Any other way to sort people, like Accounts or Drivers.")):
        rows = []
        people = "memberships" if kind == "group" else "people"
        for row in NameForm.MODELS[kind].objects.annotate(people_count=Count(people)).select_related("path"):
            path = getattr(row, "path", None)
            steps = list(path.steps.all()) if path else []
            rows.append({"row": row, "people": row.people_count, "steps": [paths.step_value(step) for step in steps],
                         "words": [paths.step_words(step) for step in steps]})
        kinds.append({"kind": kind, "title": title, "words": words, "rows": rows})
    return office(request, viewer, "lists.html", {"kinds": kinds, "path_choices": paths.choices()}, "lists")


def change_list(request, viewer):
    back = redirect("appraisal:lists")
    form = NameForm(request.POST)
    act = request.POST.get("act")
    model = NameForm.MODELS.get(request.POST.get("kind"))
    if model is None:
        raise Http404
    row = get_object_or_404(model, pk=request.POST["pk"]) if request.POST.get("pk", "").isdecimal() else None
    if act == "delete" and row:
        part = Audience.objects.filter(**{request.POST["kind"]: row}).select_related("part").first()
        if part:
            messages.error(request, "The questions {} are meant for {}. Change who gets them first.".format(part.part, row.name))
            return back
        try:
            name = row.name
            row.delete()
            note(viewer.name, "{} removed".format(request.POST["kind"]), name=name)
            messages.success(request, "{} is removed.".format(name))
        except ProtectedError:
            messages.error(request, "{} is still used by people or paths.".format(row.name))
        return back
    if not form.is_valid():
        messages.error(request, "Write a name of at most 80 characters, and a place from 1 to 99.")
        return back
    found = form.cleaned_data
    if model.objects.filter(name__iexact=found["name"]).exclude(pk=row.pk if row else None).exists():
        messages.error(request, "{} is already there.".format(found["name"]))
        return back
    try:
        steps = paths.read(request.POST.getlist("step"))
    except ValueError as problem:
        messages.error(request, str(problem))
        return back
    row = row or model()
    row.name = found["name"]
    if model is Level:
        row.rank = found["rank"] or 1
    row.save()
    if paths.save(found["kind"], row, steps):
        note(viewer.name, "checking path set", of="{} {}".format(found["kind"], row.name), path=[paths.step_words(step) for step in steps])
    messages.success(request, "{} is saved.".format(row.name))
    return back
