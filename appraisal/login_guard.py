"""Keeps a login with access to the appraisal or to travel out of the hands of super users without it: a new password would let
them in. And where an administrator sets the password of somebody on the staff list, the history of that person says so."""

from django.contrib import messages
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.db import ProgrammingError

from appraisal.access import guards_login
from appraisal.models import Person
from appraisal.services import logins
from appraisal.services.audit import note
from travel.access import Viewer
from travel.models import Access

WORDS = ("This login has access to the staff appraisal or to everybody's travel. Only they, or somebody else with full access to it, "
         "can change it.")


def guards_travel(user, other):
    """The same as appraisal.access.guards_login, for a login that works on everybody's trips."""
    try:
        return user.pk != other.pk and Access.objects.filter(user=other).exists() and not Viewer(None, user).accounts
    except ProgrammingError:
        return False    # the table is not there yet


class GuardedLogins:
    """For the user admin. It stops the views themselves, because admin_view_permission answers has_change_permission in its own way."""

    def is_guarded(self, request, pk):
        other = self.get_object(request, unquote(pk)) if pk else None
        return other is not None and (guards_login(request.user, other) or guards_travel(request.user, other))

    def user_change_password(self, request, id, form_url=""):
        if self.is_guarded(request, id):
            raise PermissionDenied
        response = super().user_change_password(request, id, form_url)
        person = Person.objects.filter(user=unquote(id)).first() if request.method == "POST" and response.status_code == 302 else None
        if person:
            note(request.user.get_username(), logins.BY_ADMIN, person=person)
        return response

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if self.is_guarded(request, object_id):
            if request.method != "GET":
                raise PermissionDenied
            messages.warning(request, WORDS)
        return super().changeform_view(request, object_id, form_url, extra_context)
