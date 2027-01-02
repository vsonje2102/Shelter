"""Who may see and do what in travel. Every page, file and export asks here, and nothing else decides.

Everybody comes in with their Shelter login; the entry on the staff list it is tied to says who they are here.

- The team: people see the trips they are on. Each one changes only what they paid themselves; the holder of the advance also
  sends the trip, changes its days and asks for one more person.
- The manager: the first senior of whoever asked, who is not on the trip, answers. They see the trips of everybody below them.
- Accounts (travel.Access) see every trip. After the manager approved they pay, check and settle.
- Management (travel.Access) reads everything, and answers where nobody above the traveller can.
- Whoever gave the approval that stands does not also pay, check or settle, as long as somebody else of accounts can.
- Nobody answers, pays, checks or settles a trip they are on themselves. An accounts login without an entry on the staff list
  only reads, because the site cannot tell which trips are its own. Somebody who has left reads nothing.
- Being a super user gives nothing here.
"""

import datetime
from functools import wraps

from django.contrib.auth.models import User
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import SuspiciousOperation
from django.db import ProgrammingError
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from appraisal.access import private
from appraisal.models import Person
from appraisal.services import logins
from appraisal.services.people import Tree
from travel import constants as c
from travel.models import Access, Away, BillFile, Expense, Setup, Traveller, Trip


class Viewer:
    def __init__(self, person, user):
        self.person, self.user = person, user
        self._level = self._tree = self._only_here = None

    @property
    def name(self):
        return self.person.name if self.person else self.user.get_username()

    @property
    def login(self):
        return self.user.get_username()

    @property
    def level(self):
        if self._level is None:
            self._level = working(Access.objects.filter(user_id=self.user.pk)).values_list("level", flat=True).first() or ""
        return self._level

    @property
    def accounts(self):
        return self.level == c.ACCOUNTS

    @property
    def management(self):
        return self.level == c.MANAGEMENT

    @property
    def reads_all(self):
        return bool(self.level)

    @property
    def only_here(self):
        """Their login opens only the staff's own pages, so there is no way back to the rest of the site."""
        if self._only_here is None:
            self._only_here = logins.is_limited(self.user)
        return self._only_here

    @property
    def tree(self):
        if self._tree is None:
            self._tree = Tree()
        return self._tree

    def below(self):
        return self.tree.below(self.person.pk) if self.person else set()

    @property
    def is_manager(self):
        return bool(self.below())


def working(rows, login="user__"):
    """Without people who have left: the right of a login ends with its person, also where the login itself is still on."""
    return rows.exclude(**{login + "appraisal_person__is_active": False})


def viewer_of(request):
    """The Viewer behind this request, or None. Looked up once per request."""
    if not hasattr(request, "_travel_viewer"):
        request._travel_viewer = _viewer(request)
    return request._travel_viewer


def _viewer(request):
    if not request.user.is_authenticated:
        return None
    person = Person.objects.filter(user=request.user, is_active=True).select_related("level", "team", "boss").first()
    return Viewer(person, request.user)


def uses_travel(user):
    """For the side menu: everybody on the staff list, accounts and management."""
    try:
        return bool(working(Access.objects.filter(user_id=user.pk)).exists()
                    or Person.objects.filter(user_id=user.pk, user__isnull=False, is_active=True).exists())
    except ProgrammingError:
        return False  # the tables are not there yet, and every page of the site draws the menu


# ---------------------------------------------------------------- which trips

def on_trip(person):
    """Trips this person is or may come to be on."""
    return Q(holder=person) | Q(maker=person) | Q(pk__in=_travels(person))


def _travels(person):
    return Traveller.objects.filter(person=person, state__in=(c.IN, c.WAITING)).values("trip_id")


def trips(viewer):
    """Every trip this viewer may open."""
    rows = Trip.objects.select_related("place", "origin", "work", "maker", "holder")
    if viewer.reads_all:
        return rows
    if viewer.person is None:
        return rows.none()
    below = viewer.below()
    return rows.filter(on_trip(viewer.person) | Q(maker__in=below) | Q(holder__in=below)
                       | Q(pk__in=Traveller.objects.filter(person__in=below, state__in=(c.IN, c.WAITING)).values("trip_id")))


def trip_for(viewer, key):
    """The trip, or 404. A trip of others answers exactly like one that is not there."""
    found = trips(viewer).filter(key=key).first()
    if found is None:
        raise Http404
    return found


def expense_for(viewer, key):
    found = Expense.objects.filter(key=key, removed_at__isnull=True).select_related("trip", "payer").first()
    if found is None or not trips(viewer).filter(pk=found.trip_id).exists():
        raise Http404
    return found


def file_for(viewer, key):
    """A bill photo: whoever may open the trip."""
    found = BillFile.objects.filter(key=key, removed_at__isnull=True, expense__removed_at__isnull=True).select_related("expense").first()
    if found is None or not trips(viewer).filter(pk=found.expense.trip_id).exists():
        raise Http404
    return found


# ---------------------------------------------------------------- whose trip it is

def people_of(trip):
    """Ids of everybody whose own trip this is, also who waits to join it, who was taken off it after it was asked for, and who did
    something on it as one of the team before the request was changed."""
    found = set(trip.travellers.exclude(state=c.NOT_APPROVED).values_list("person_id", flat=True))
    found |= set(trip.events.filter(role=c.TEAM, person__isnull=False).values_list("person_id", flat=True))
    return found | {trip.maker_id, trip.holder_id}


def is_own(viewer, trip):
    """Also where the login was tied to another entry of the staff list since: what it did as one of the team still counts."""
    return bool(viewer.person and (viewer.person.pk in people_of(trip) or trip.events.filter(role=c.TEAM, login=viewer.login).exists()))


def is_holder(viewer, trip):
    return bool(viewer.person and viewer.person.pk == trip.holder_id)


def travels(viewer, trip):
    """On the trip and approved for it: may write down what they paid."""
    return bool(viewer.person and trip.travellers.filter(person=viewer.person, state=c.IN).exists())


# ---------------------------------------------------------------- the manager

def away_today(day=None):
    day = day or timezone.localdate()
    return set(Away.objects.filter(first__lte=day, last__gte=day).values_list("person_id", flat=True))


def can_sign_in(person):
    return bool(person.is_active and person.user and person.user.is_active)


def cannot_sign_in():
    return set(Person.objects.filter(Q(is_active=False) | Q(user__isnull=True) | Q(user__is_active=False)).values_list("pk", flat=True))


def chain(trip, tree=None):
    """Seniors of whoever asked, nearest first, without anybody whose own trip it is."""
    own = people_of(trip)
    return [one for one in (tree or Tree()).active_above(trip.maker_id) if one.pk not in own]


def is_late(since):
    return bool(since and timezone.now() >= since + datetime.timedelta(hours=Setup.get().next_level_hours))


def answerers(trip, since=None, tree=None):
    """(people who may answer now, nearest first; True when also somebody with the Management right may).

    The first senior answers. Somebody who is marked away or has no login is passed over, and after so many hours without
    an answer (Setup.next_level_hours) the next level may answer as well. Above the top, or where nobody is left, management answers."""
    gone, late, found, here = away_today() | cannot_sign_in(), is_late(since or trip.asked_at), [], 0
    for person in chain(trip, tree):
        found.append(person)
        if person.pk in gone:
            continue
        here += 1
        if here == (2 if late else 1):
            return found, False
    return found, True


def may_answer(viewer, trip, since=None):
    """The role in which this viewer may approve or reject (a request, more days, one more person), or ""."""
    if viewer.person is None or is_own(viewer, trip):
        return ""
    people, management = answerers(trip, since, viewer.tree)
    if viewer.person.pk in {one.pk for one in people}:
        return c.MANAGER
    return c.MANAGEMENT if management and viewer.management else ""


def other_manager(viewer, trip):
    """The direct manager of somebody else on the trip: may ask for a change, and does not approve."""
    if viewer.person is None or is_own(viewer, trip):
        return False
    return trip.travellers.filter(state__in=(c.IN, c.WAITING), person__boss=viewer.person).exists()


def may_ask_change(viewer, trip):
    """The role in which this viewer may send a request or expenses back to the team, or ""."""
    if acts_for_accounts(viewer, trip) and trip.state not in c.REQUEST:
        return c.ACCOUNTS
    found = may_answer(viewer, trip)
    return found or (c.MANAGER if other_manager(viewer, trip) else "")


def may_take_back(viewer, trip):
    """The role in which this viewer may take an approval back, or ""."""
    if acts_for_accounts(viewer, trip):
        return c.ACCOUNTS
    found = may_answer(viewer, trip, timezone.now())
    if not found and viewer.person and not is_own(viewer, trip):
        gave = trip.events.filter(what="approved", person=viewer.person).last()
        found = gave.role if gave else ""
    return found


def acts_for_accounts(viewer, trip):
    return bool(viewer.accounts and viewer.person and not is_own(viewer, trip) and not leaves_it(viewer, trip))


def gave_approval(viewer, trip):
    """Whether the approval that the trip runs on is theirs."""
    gave = trip.events.filter(what="approved").last() if trip.approved_at else None
    return bool(gave and (viewer.person and gave.person_id == viewer.person.pk or gave.login == viewer.login))


def leaves_it(viewer, trip):
    """Approved by this viewer, and somebody else of accounts can do the rest: one person alone never lets money go out."""
    if not gave_approval(viewer, trip):
        return False
    others = [Viewer(user.appraisal_person, user) for user in accounts_people() if user.pk != viewer.user.pk and hasattr(user, "appraisal_person")]
    return any(not is_own(one, trip) for one in others)


def may_send_for(viewer, trip):
    """Accounts sends the expenses of somebody who cannot sign in any more: they left, or their login is off."""
    return trip.state in c.WRITING and not can_sign_in(trip.holder) and acts_for_accounts(viewer, trip)


def accounts_people():
    """Logins that work for accounts, with their entry on the staff list where there is one."""
    return working(User.objects.filter(is_active=True, travel_access__level=c.ACCOUNTS), "").select_related("appraisal_person")


def management_people():
    return working(User.objects.filter(is_active=True, travel_access__level=c.MANAGEMENT), "").select_related("appraisal_person")


# ---------------------------------------------------------------- guards

FORMS = ("ask", "trip_edit", "days", "people", "team_money")      # where something was typed: back to the same page after signing in


def wants_json(request):
    return request.path.endswith(".json")


def refuse(request):
    """Nobody is signed in: Shelter's login page, which leads back here."""
    if wants_json(request):
        return JsonResponse({"error": "signed_out"}, status=401)
    stays = request.method == "GET" or request.resolver_match.url_name in FORMS
    return redirect_to_login(request.get_full_path() if stays else reverse("travel:home"))


def has_nul(request):
    values = [one for sent in (request.GET, request.POST) for _, several in sent.lists() for one in several]
    return any("\0" in one for one in values + [file.name or "" for _, several in request.FILES.lists() for file in several])


def guard(allowed):
    def decorate(view):
        @wraps(view)
        def guarded(request, *args, **kwargs):
            viewer = viewer_of(request)
            if viewer is None:
                return private(refuse(request))
            if has_nul(request):
                raise SuspiciousOperation("A sign that no form sends")      # answered with 400; the database would break on it
            if not allowed(viewer):
                if wants_json(request):
                    return private(JsonResponse({"error": "not_allowed"}, status=403))
                return private(render(request, "travel/not_allowed.html", {"viewer": viewer}, status=403))
            try:
                return private(view(request, viewer, *args, **kwargs))
            except Http404:
                if wants_json(request):
                    return private(JsonResponse({"error": "not_there"}, status=404))
                raise
        return guarded
    return decorate


home_page = guard(lambda viewer: viewer.person is not None or viewer.reads_all)
team_page = guard(lambda viewer: viewer.person is not None)
trip_page = home_page          # the view then asks trip_for()
reports_page = guard(lambda viewer: viewer.reads_all)
accounts_page = guard(lambda viewer: viewer.accounts)
