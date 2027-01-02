"""Fills the empty lists of travel on a new server: the rules and the cities, with their names in Marathi.

No rates, no people and no logins. A list that holds anything is left as it is, so it is safe on every deploy.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from travel.models import Place, Setup

PLACES = (("Pune", "पुणे"), ("Pimpri-Chinchwad", "पिंपरी-चिंचवड"), ("Navi Mumbai", "नवी मुंबई"), ("Thane", "ठाणे"), ("Mumbai", "मुंबई"),
          ("Kolhapur", "कोल्हापूर"), ("Ichalkaranji", "इचलकरंजी"), ("Nashik", "नाशिक"), ("Nagpur", "नागपूर"), ("Sangli", "सांगली"),
          ("Satara", "सातारा"), ("Solapur", "सोलापूर"))


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args, **options):
        if Setup.objects.exists():
            self.stdout.write("The rules are there, nothing is added.")
        else:
            Setup.objects.create()
            self.stdout.write("The rules are added as planned. Accounts change them under Travel > Settings.")
        if Place.objects.exists():
            self.stdout.write("There are cities already, nothing is added.")
        else:
            for name, marathi in PLACES:
                Place.objects.create(name=name, name_mr=marathi)
            self.stdout.write("{} cities are added. The rates are for accounts to fill in.".format(len(PLACES)))
