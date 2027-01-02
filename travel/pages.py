"""What every page of travel shares: the language, the context, and one way to act and say what came of it."""

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import render

from travel import words
from travel.services.addresses import address_of
from travel.services.refused import Refused

SESSION_LANGUAGE = "travel_language"


def language_of(request, viewer):
    if viewer and viewer.person:
        return words.known(viewer.person.language)
    return words.known(request.session.get(SESSION_LANGUAGE, ""))


def page(request, viewer, template, context=None, status=200):
    """Renders travel/<template> with w (all words), language, viewer and tab. no_mail: mails cannot reach them (base.html says so)."""
    language = language_of(request, viewer)
    base = {"viewer": viewer, "language": language, "w": words.words(language), "languages": words.LANGUAGES, "tabs": tabs(viewer) if viewer else [],
            "no_mail": bool(viewer) and not address_of(viewer.person, viewer.user)}
    return render(request, "travel/" + template, dict(base, **(context or {})), status=status)


def why_not(refused, language):
    """The words of a Refused, with amounts written as money."""
    values = {name: words.rupees(value) if name == "amount" else value for name, value in refused.values.items()}
    return words.say(language, "no_" + refused.code, **values)


def act(request, viewer, work, done=""):
    """Runs work(). Says done, or why it was refused, on the next page. True when it was done."""
    language = language_of(request, viewer)
    try:
        work()
    except Refused as refused:
        messages.error(request, why_not(refused, language))
        return False
    if done:
        messages.success(request, words.words(language)[done])
    return True


def refused_json(request, viewer, refused, status=409):
    return JsonResponse({"error": refused.code, "text": why_not(refused, language_of(request, viewer))}, status=status)


def tabs(viewer):
    """[(code, name of the address, word)] of the places at the top of every page this viewer may open."""
    found = []
    if viewer.person:
        found.append(("trips", "travel:home", "tab_trips"))
    if viewer.is_manager or viewer.management:
        found.append(("manager", "travel:manager", "tab_manager"))
    if viewer.accounts:
        found.append(("accounts", "travel:accounts", "tab_accounts"))
    if viewer.reads_all:
        found.append(("reports", "travel:reports", "tab_reports"))
    if viewer.accounts:
        found.append(("settings", "travel:settings", "tab_settings"))
    return found if len(found) > 1 else []

