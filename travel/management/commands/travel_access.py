"""Gives the first logins access to travel: manage.py travel_access <login> [<login> ...] [--management <login> ...]

The logins named first work for accounts; those after --management read everything and answer where nobody above the traveller
can. Only while no active login works for accounts. After that, accounts give and take access in admin. So one of them needs Staff
status before: once they have access, no administrator without it can change their logins any more."""

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from travel import constants as c
from travel.access import working
from travel.models import Access
from travel.services.history import note


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("logins", nargs="+", help="Logins of accounts")
        parser.add_argument("--management", nargs="+", default=[], metavar="login", help="Logins of management")

    @transaction.atomic
    def handle(self, *args, **options):
        if working(Access.objects.filter(level=c.ACCOUNTS, user__is_active=True)).exists():
            raise CommandError("Somebody works for accounts already. They can give access in admin, under Travel access.")
        twice = set(options["logins"]) & set(options["management"])
        if twice:
            raise CommandError("{} cannot be both. Nobody was given access.".format(", ".join(sorted(twice))))
        said = []
        for level, logins in ((c.ACCOUNTS, options["logins"]), (c.MANAGEMENT, options["management"])):
            for login in logins:
                user = User.objects.filter(username=login, is_active=True).first()
                if user is None:
                    raise CommandError("There is no active login {}. Nobody was given access.".format(login))
                Access.objects.update_or_create(user=user, defaults={"level": level, "given_by": "server"})
                note(None, c.SYSTEM, "access_given", login=login, level=level)
                said.append("{} has access: {}.".format(login, level))
                if level == c.ACCOUNTS and not user.is_staff:
                    said.append("  {} has no Staff status, so the admin page that gives access to others does not open for it.".format(login))
                if not hasattr(user, "appraisal_person"):
                    said.append("  {} is not tied to an entry on the staff list, so it can read and change nothing.".format(login))
        if not User.objects.filter(username__in=options["logins"], is_staff=True).exists():
            raise CommandError("Tick Staff status for one of these logins first, in admin under Users, and look at their emails. Afterwards only accounts "
                               "can change them, and admin opens only with Staff status. Nobody was given access.")
        self.stdout.write("\n".join(said))
