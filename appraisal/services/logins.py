"""The Shelter login of a person: the only way into the appraisal.

- Somebody who already works with this site keeps that login. The office ties it to their entry and never changes it.
- For everybody else the office makes one. It is in the group "Appraisal only", and appraisal/middleware.py lets it open
  nothing but the appraisal and travel. To let somebody in elsewhere too, an administrator takes the login out of that group.
- A new login has no password. One is made when it is mailed, or shown once to the office where there is no email. Shelter
  keeps its hash as for every login, so a lost one is replaced and never looked up.
"""

import re
import secrets
import unicodedata

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse

from appraisal.models import Access, Person
from appraisal.services.audit import note
from shelter.auth_throttle import forget_failures

ONLY_APPRAISAL = "Appraisal only"
# How the history of a person names the ways a password was given.
MAILED, SHOWN, BY_ADMIN = "password mailed", "password shown to the office", "password set in admin"
# No letters or digits that look alike on a phone: no 0 o, 1 l i, 5 s, 2 z, 8 b.
SIGNS = "acdefghjkmnpqrtuvwxy34679"
SHOWN_AT_MOST = 4


def address():
    """Shelter's login page. After signing in it goes on to the person's own forms. The same for everybody, so no secret."""
    return "{}{}?next={}".format((settings.BASE_APP_URL or "").rstrip("/"), reverse("login"), reverse("appraisal:home"))


def is_limited(user):
    """True for a login that opens only the appraisal and travel."""
    return bool(user.is_authenticated and not user.is_staff and not user.is_superuser and user.groups.filter(name=ONLY_APPRAISAL).exists())


def may_reset(user):
    """May the appraisal office give this login a new password? Only one that opens nothing else and sees nothing of others: with
    the password they could come in as them, also into everybody's travel money."""
    return bool(user and is_limited(user) and not user.groups.exclude(name=ONLY_APPRAISAL).exists()
                and not user.user_permissions.exists() and not Access.objects.filter(user=user).exists() and not hasattr(user, "travel_access"))


def can_sign_in(person):
    return bool(person.user_id and person.user.is_active)


# ---------------------------------------------------------------- make or tie

def without_login():
    return Person.objects.filter(is_active=True, user__isnull=True).select_related("team", "level").order_by("name")


def plain(text):
    """Lower case letters and digits only, with a space between words."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z]+|\d+", text))


class Usernames:
    """Free usernames and likely logins for a whole list, with one look at the table."""

    def __init__(self):
        self.taken = {name.lower() for name in User.objects.values_list("username", flat=True)}
        self.free = [(user, set(plain("{0.username} {0.first_name} {0.last_name}".format(user)).split()), plain(user.username).replace(" ", ""))
                     for user in User.objects.filter(is_active=True, appraisal_person__isnull=True).order_by("username")]

    def suggest(self, person):
        """Like asha.example; with a number behind it where that is taken."""
        words = [word for word in plain(person.name).split() if word.isalpha()]
        start = ".".join(words[:1] + words[1:][-1:]) or "staff.{}".format(person.pk)
        name, number = start, 1
        while name in self.taken:
            number += 1
            name = "{}{}".format(start, number)
        self.taken.add(name)
        return name

    def like(self, person):
        """Logins that may be this person's own, best first. Only a hint: the office decides."""
        words = plain(person.name).split()
        if not words:
            return []
        first, last, email = words[0], words[-1], (person.personal_email or "").lower()
        found = []
        for user, known, joined in self.free:
            if email and user.email.lower() == email or {first, last} <= known or joined in (first + last, last + first):
                found.append((0, user))
            elif joined == first or len(words) > 1 and joined in (first + last[0], first[0] + last):
                found.append((1, user))
        return [user for _, user in sorted(found, key=lambda one: one[0])][:SHOWN_AT_MOST]


def locked(person):
    """The entry, held until the transaction ends, so that two presses make or tie one login."""
    found = Person.objects.select_for_update().get(pk=person.pk)
    if found.user_id:
        raise ValidationError("{} already has the login {}.".format(found.name, found.user.get_username()))
    return found


def give(person, user):
    """From now on this is their login. Whoever was mailed before had another way in, so the evaluation is mailed again."""
    person.user = user
    person.save()
    person.links.update(mailed_at=None, result_mailed_at=None)


@transaction.atomic
def make(who, person, username):
    """A new login that opens only the appraisal and travel. Nobody can sign in with it before a password is mailed or shown."""
    person, username = locked(person), (username or "").strip()
    User.username_validator(username)
    if len(username) > 150:
        raise ValidationError("A username has at most 150 characters.")
    if User.objects.filter(username__iexact=username).exists():
        raise ValidationError("The username {} is taken. Use another, or tie that login if it is theirs.".format(username))
    first, _, last = person.name.partition(" ")
    user = User.objects.create_user(username, first_name=first[:30], last_name=last[:150])
    user.groups.add(Group.objects.get_or_create(name=ONLY_APPRAISAL)[0])
    give(person, user)
    note(who, "login made", person=person, login=username)
    return user


@transaction.atomic
def tie(who, person, username):
    """Ties a login that is already there. What it may do on the rest of the site stays as it is."""
    person = locked(person)
    user = User.objects.filter(username=username, is_active=True).first()
    if user is None:
        raise ValidationError("There is no login {} on this site.".format(username))
    other = Person.objects.filter(user=user).first()
    if other:
        raise ValidationError("The login {} already belongs to {}.".format(username, other.name))
    give(person, user)
    note(who, "login tied", person=person, login=username)
    return user


# ---------------------------------------------------------------- passwords of logins that open only the appraisal and travel

def new_word(user):
    """Like "khr4-mw7p-t6xa": short enough to type on a phone, and good enough for Shelter's own rules."""
    while True:
        text = "-".join("".join(secrets.choice(SIGNS) for _ in range(4)) for _ in range(3))
        try:
            validate_password(text, user)
        except ValidationError:
            continue
        return text


def set_password(who, person, text, what, round=None):
    """Every open visit with the password before ends."""
    user = person.user
    if not may_reset(user):
        raise ValidationError("This login is also for other parts of Shelter, so its password is not changed here.")
    user.set_password(text)
    user.save(update_fields=["password"])
    forget_failures(user.get_username())
    note(who, what, person=person, round=round)


def end_password(who, person, round=None):
    """Nobody signs in with this login until a new password is mailed or shown."""
    if may_reset(person.user) and person.user.has_usable_password():
        person.user.set_unusable_password()
        person.user.save(update_fields=["password"])
        note(who, "password ended", person=person, round=round)


def end_those_shown_to(names, people, round):
    """Ends the passwords of these people that one of `names` has seen or set last: they could still know them."""
    for person in Person.objects.filter(pk__in=people, user__isnull=False).select_related("user"):
        last = person.events.filter(what__in=(MAILED, SHOWN, BY_ADMIN)).first()
        if last and last.what != MAILED and last.who in names:
            end_password(last.who, person, round)
