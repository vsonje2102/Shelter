"""Keeps a login of the group "Appraisal only" inside the staff's own pages: the appraisal and travel. Many pages of this site
ask only for a login, so without this a login made for a field worker would open them too."""

from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse

from appraisal.services.logins import is_limited

OPEN_TO_ALL = ("login", "logout", "password_reset", "password_change", "csp_report")


class AppraisalOnlyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        home = reverse("appraisal:home")
        if request.path.startswith((home, reverse("travel:home"))) or request.path in map(reverse, OPEN_TO_ALL) or not is_limited(request.user):
            return self.get_response(request)
        return redirect(home) if request.method in ("GET", "HEAD") else HttpResponseForbidden()
