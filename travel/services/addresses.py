"""The mail address of a person. The one saved on their Shelter login comes first; only where there is none that can be used, the
one on the staff list counts, so that field staff whose login was made by the appraisal office get their mails too."""

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from appraisal.models import Person

LOGIN, STAFF, MISSING, BAD = "login", "staff", "missing", "bad"


def usable(text):
    """The address without spaces around it, or "" where no mail can go to it."""
    text = (text or "").strip()
    try:
        validate_email(text)
    except ValidationError:
        return ""
    return text


def found(person, user):
    """(address, where it stands): from the login, from the staff list, or "" and whether it is missing or not valid."""
    both = ((user.email if user else "", LOGIN), (person.personal_email if person else "", STAFF))
    for text, where in both:
        if usable(text):
            return usable(text), where
    return "", BAD if any((text or "").strip() for text, _ in both) else MISSING


def address_of(person, user=None):
    """Where their mails go, or "". A login without an entry on the staff list: address_of(None, user). Who has left gets none."""
    user = user or (person.user if person else None)
    if person and not person.is_active or user and not user.is_active:
        return ""
    return found(person, user)[0]


def works_here(address, domain):
    """False: a private address, which colleagues must not see."""
    return bool(domain) and address.lower().endswith("@" + domain.lower().lstrip("@"))


def without_one():
    """How many people on the staff list get no mail."""
    return sum(not found(person, person.user)[0] for person in Person.objects.filter(is_active=True).select_related("user"))
