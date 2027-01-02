"""Adds made-up people, rates and trips in every state to an empty test database, to try every page:

    manage.py seed_travel --example --password <one password for all of these logins>

It refuses where anybody is on the staff list, where there is a trip, or where DEBUG is off. Nobody is mailed."""

import datetime
import io
import os

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from appraisal.models import Level, Person, Team
from appraisal.services.logins import ONLY_APPRAISAL
from travel import constants as c
from travel.access import Viewer
from travel.management.commands.seed_travel_setup import PLACES
from travel.models import Access, Mail, Place, Rate, Setup, Trip, Work
from travel.services import expenses, mail, settling, trips
from travel.words import day_words

ONE = datetime.timedelta(days=1)
FONT = os.path.join(settings.BASE_DIR, "appraisal", "static", "appraisal", "fonts", "Roboto-Regular.ttf")
LEVELS = ("Director", "Manager", "Team leader", "Field staff")
# login, name, designation, level, team, login of the manager, language
PEOPLE = (
    ("asha", "Asha Example", "Director", 1, "Office", None, "en"),
    ("bharat", "Bharat Example", "Programme manager", 2, "Field", "asha", "en"),
    ("chitra", "Chitra Example", "Accounts manager", 2, "Office", "asha", "en"),
    ("gauri", "Gauri Example", "Accountant", 4, "Office", "chitra", "en"),
    ("deepak", "Deepak Example", "Team leader", 3, "Field", "bharat", "en"),
    ("kavya", "Kavya Example", "GIS officer", 4, "GIS", "deepak", "en"),
    ("rohit", "Rohit Example", "Field worker", 4, "Field", "deepak", "mr"),
    ("meena", "Meena Example", "Field worker", 4, "Field", "deepak", "mr"),
    ("farhan", "Farhan Example", "Field worker", 4, "Field", "deepak", "en"),
)
ACCESS = {"chitra": c.ACCOUNTS, "gauri": c.ACCOUNTS, "asha": c.MANAGEMENT}
WORKS = (("House numbering", "घर क्रमांक काम", "Example Project", "Example Donor A"), ("Toilet survey", "शौचालय सर्वेक्षण", "Example Project", "Example Donor B"),
         ("Training", "प्रशिक्षण", "Example Training", "Example Donor A"))
FARES = (("Nagpur", "train", 1100), ("Kolhapur", "bus", 450), ("Nashik", "bus", 400), ("Sangli", "bus", 420), ("Solapur", "train", 300))


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--example", action="store_true", required=True, help="Made-up people, rates and trips, for an empty test database")
        parser.add_argument("--password", required=True, help="For all of the made-up logins")

    def handle(self, *args, **options):
        logins = [row[0] for row in PEOPLE]
        if not settings.DEBUG or Person.objects.exists() or Trip.objects.exists() or User.objects.filter(username__in=logins).exists():
            raise CommandError("The example is only for an empty test database with DEBUG on.")
        with mail.later(), transaction.atomic():
            office = Example(options["password"])
            office.trips()
            Mail.objects.update(waits=False, sent_at=timezone.now(), error="Example: nobody was mailed")
        self.stdout.write("{} people and {} trips are added. Logins: {}.".format(len(logins), Trip.objects.count(), ", ".join(logins)))


def bill(seller, lines, day, tall=900, color="#fbfaf5"):
    """A drawn receipt as a photo."""
    wide, total = 640, sum(amount for _, amount in lines)
    picture = Image.new("RGB", (wide, tall), "#8d8f8a")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((24, 24, wide - 24, tall - 24), fill=color, outline="#555555")
    big, small = ImageFont.truetype(FONT, 38), ImageFont.truetype(FONT, 26)
    draw.text((60, 60), seller, fill="#222222", font=big)
    for place, text in enumerate(("To: Shelter Associates, Pune", "Date: " + day_words(day), "-" * 44)):
        draw.text((60, 130 + place * 40), text, fill="#333333", font=small)
    for place, (text, amount) in enumerate(list(lines) + [("TOTAL", total)]):
        draw.text((60, 280 + place * 48), text, fill="#222222", font=small)
        draw.text((wide - 180, 280 + place * 48), "Rs {}".format(amount), fill="#222222", font=small)
    draw.ellipse((wide - 240, tall - 200, wide - 90, tall - 70), outline="#5b6ea8", width=5)
    draw.text((wide - 205, tall - 155), "PAID", fill="#5b6ea8", font=small)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=85)
    return SimpleUploadedFile("bill.jpg", out.getvalue(), content_type="image/jpeg")


class Example:
    def __init__(self, password):
        self.today = timezone.localdate()
        levels = {rank: Level.objects.get_or_create(name=name, defaults={"rank": rank})[0] for rank, name in enumerate(LEVELS, 1)}
        teams = {name: Team.objects.get_or_create(name=name)[0] for name in ("Field", "GIS", "Office")}
        Setup.objects.all().delete()
        Setup.objects.create(work_domain="example.org")
        self.people, limited = {}, Group.objects.get_or_create(name=ONLY_APPRAISAL)[0]
        for login, name, designation, rank, team, boss, language in PEOPLE:
            # Field staff have a private address and a login that opens only the staff's own pages.
            field = rank == 4 and login not in ACCESS
            user = User.objects.create_user(login, email="" if field else login + "@example.org", password=password, first_name=name.split()[0], last_name="Example")
            if field:
                user.groups.add(limited)
            if ACCESS.get(login) == c.ACCOUNTS:
                User.objects.filter(pk=user.pk).update(is_staff=True)
            self.people[login] = Person.objects.create(name=name, designation=designation, level=levels[rank], team=teams[team], boss=self.people.get(boss),
                                                       language=language, user=user, personal_email=login + "@example.com" if field else "")
        for login, level in ACCESS.items():
            Access.objects.create(user=self.people[login].user, level=level, given_by="example")
        for name, marathi in PLACES:
            Place.objects.get_or_create(name=name, defaults={"name_mr": marathi})
        self.places = {place.name: place for place in Place.objects.all()}
        self.works = [Work.objects.get_or_create(name=name, defaults={"name_mr": marathi, "project": project, "donor": donor})[0]
                      for name, marathi, project, donor in WORKS]
        since = self.today - ONE * 400
        for amount, place, team in ((500, "Nagpur", None), (550, "Nagpur", "GIS"), (400, None, None), (450, "Mumbai", None)):
            Rate.objects.create(kind=c.DA, place=self.places.get(place), team=teams.get(team), amount=amount, starts=since, added_by="chitra")
        for city, mode, amount in FARES:
            Rate.objects.create(kind=c.FARE, origin=self.places["Pune"], place=self.places[city], mode=mode, amount=amount, starts=since, added_by="chitra")
        for city, amount in (("Nagpur", 350), ("Kolhapur", 250)):
            Rate.objects.create(kind=c.LOCAL, place=self.places[city], amount=amount, starts=since, added_by="chitra")

    # ------------------------------------------------ short ways

    def as_(self, login):
        return Viewer(self.people[login], self.people[login].user)

    def asked(self, login, others, city, first, last, amount, work=0, **more):
        data = trips.Ask(self.places[city], self.today + ONE * first, self.today + ONE * last, [self.people[one] for one in others], amount,
                         origin=self.places["Pune"], work=self.works[work], reason="more_travel", **more)
        return trips.ask(self.as_(login), data)

    def approved(self, login, *args, **more):
        trip = self.asked(login, *args, **more)
        return trips.approve(self.as_("bharat" if login == "deepak" else "deepak"), trip, trip.version)

    def paid(self, *args, **more):
        trip = self.approved(*args, **more)
        return trips.pay(self.as_("gauri"), trip, trip.version, trip.approved, min(trip.start, self.today), c.BANK, "EXAMPLE{}".format(trip.pk))

    def spend(self, trip, login, head, amount, day, seller="", people=None, tall=900, **more):
        """day: counted from the first day of the trip. seller: who wrote the bill, which is drawn; without one there is no bill."""
        people = [self.people[one] for one in people] if people else [row.person for row in trip.travellers.filter(state=c.IN).select_related("person")]
        day, values = trip.start + ONE * day, dict({"what": c.WHATS[head][0]}, **more)
        if not seller:
            values.update(has_bill=False, give=values.get("give", c.NOTHING), pay=c.CASH)
        drawn = values.get("give", c.PHOTO) in (c.PHOTO, c.BOTH)
        photos = [bill(seller or "UPI payment", [("Amount", amount)], day, tall)] if drawn else []
        return expenses.save(self.as_(login), trip, expenses.Draft(head, amount, day, people, **values), photos, sure=True)

    def fresh(self, trip):
        return Trip.objects.get(pk=trip.pk)

    def sent(self, trip):
        trip = self.fresh(trip)
        return expenses.send(Viewer(trip.holder, trip.holder.user), trip, trip.version)

    def checked(self, trip, refuse=()):
        for one in trip.expenses.filter(removed_at__isnull=True):
            no = one.number in refuse
            expenses.judge(self.as_("gauri"), one, one.version, not no, "not_this_trip" if no else "")
        trip = self.fresh(trip)
        return settling.finish(self.as_("gauri"), trip, trip.version)

    # ------------------------------------------------ one trip for every state

    def trips(self):
        self.finished()
        self.to_settle()
        self.to_check()
        self.on_the_way()
        self.back_for_a_change()
        late = self.paid("farhan", [], "Nashik", -30, -28, 3000)
        self.spend(late, "farhan", c.FARE, 400, 0, "Example Travels")
        self.approved("meena", [], "Solapur", 5, 7, 4000, 2)
        self.asked("kavya", ["rohit"], "Nagpur", 10, 13, 16000)
        self.asked("bharat", [], "Mumbai", 4, 5, 3000, 2)
        change = self.asked("rohit", [], "Thane", 20, 21, 9000)
        trips.ask_change(self.as_("deepak"), change, change.version, "too_high", "A bus is enough")
        no = self.asked("farhan", [], "Satara", 8, 9, 2500)
        trips.reject(self.as_("deepak"), no, no.version, "dates")
        gone = self.asked("farhan", [], "Sangli", 12, 12, 800)
        trips.withdraw(self.as_("farhan"), gone, gone.version)
        back = self.approved("deepak", [], "Mumbai", 15, 16, 2500)
        trips.take_back(self.as_("gauri"), back, back.version, "cancelled")
        late = self.asked("rohit", [], "Navi Mumbai", 25, 26, 1500)
        Trip.objects.filter(pk=late.pk).update(asked_at=timezone.now() - ONE * 6)
        trips.lapse(late)

    def finished(self):
        """The made-up trip of the plan: two people, one day more for one of them, and a rejected expense."""
        trip = self.paid("kavya", ["rohit"], "Nagpur", -45, -42, 16000)
        start = trip.start
        self.spend(trip, "kavya", c.FARE, 2200, 0, "Example Railways", rate=2200)
        self.spend(trip, "kavya", c.LOCAL, 180, 0, give=c.PHOTO, proof=c.SHOT)
        self.spend(trip, "kavya", c.HOTEL, 5400, 0, "Example Hotel", tall=1100, give=c.BOTH, paper=c.FULL)
        self.spend(trip, "rohit", c.LOCAL, 700, 1, give=c.PASTE, paper=c.HALF, proof=c.VOUCHER)
        self.spend(trip, "kavya", c.PRINT, 640, 2, "Example Prints")
        trip = self.fresh(trip)
        trip, more = trips.change_days(self.as_("kavya"), trip, trip.version, start, start + ONE * 4, "not_finished")
        trip = trips.answer_extra(self.as_("deepak"), trip, trip.version, more.pk, True)
        trip = trips.set_day(self.as_("rohit"), trip, self.people["rohit"], start + ONE * 4, False)
        self.spend(trip, "kavya", c.LOCAL, 650, 3, "Example Taxi", tall=1900, give=c.BOTH, paper=c.BIGGER)
        self.spend(trip, "kavya", c.OTHER, 400, 3, "Example Tea House", what="tea")
        self.spend(trip, "rohit", c.OTHER, 120, 3, give=c.PASTE, proof=c.VOUCHER)
        self.spend(trip, "kavya", c.LOCAL, 200, 4, people=["kavya"])
        self.spend(trip, "kavya", c.OTHER, 150, 4, "Example Snacks", people=["kavya"], what="", what_text="Snacks on the train")
        row = trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 2820)
        trips.answer_handover(self.as_("rohit"), trip, row.pk, True)
        trip = self.checked(self.sent(trip), refuse=(10,))
        settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, 760, self.today, c.UPI, "EXAMPLE-BACK")

    def to_settle(self):
        trip = self.paid("meena", [], "Sangli", -20, -18, 4000, 1)
        self.spend(trip, "meena", c.FARE, 420, 0, "Example Bus")
        self.spend(trip, "meena", c.HOTEL, 1600, 0, "Example Lodge", give=c.BOTH, paper=c.HALF)
        self.checked(self.sent(trip))

    def to_check(self):
        """Waits for accounts, with expenses that have no bill."""
        trip = self.paid("kavya", ["rohit"], "Kolhapur", -9, -7, 9000, 1)
        self.spend(trip, "kavya", c.FARE, 900, 0, "Example Bus", rate=900)
        self.spend(trip, "rohit", c.LOCAL, 260, 0, give=c.PASTE, proof=c.VOUCHER)
        self.spend(trip, "kavya", c.HOTEL, 3200, 0, "Example Hotel")
        self.spend(trip, "rohit", c.LOCAL, 90, 1, what="to_work")
        self.spend(trip, "kavya", c.PRINT, 310, 1, "Example Prints", give=c.PASTE)
        self.sent(trip)

    def on_the_way(self):
        """On the trip now: a question about more days, and money that waits for a yes."""
        trip = self.paid("deepak", ["farhan"], "Nashik", -2, 1, 8000)
        self.spend(trip, "deepak", c.FARE, 800, 0, "Example Bus", rate=800)
        self.spend(trip, "farhan", c.OTHER, 240, 1, "Example Paints")
        trips.hand_over(self.as_("deepak"), trip, self.people["deepak"], self.people["farhan"], 1500)
        trip = self.fresh(trip)
        trips.change_days(self.as_("deepak"), trip, trip.version, trip.start, trip.end + ONE, "no_ticket")

    def back_for_a_change(self):
        trip = self.paid("meena", [], "Ichalkaranji", -12, -10, 3000, 2)
        self.spend(trip, "meena", c.FARE, 460, 0, "Example Bus")
        self.spend(trip, "meena", c.LOCAL, 150, 1, "Example Auto")
        trip = self.sent(trip)
        first = trip.expenses.get(number=1)
        expenses.judge(self.as_("gauri"), first, first.version, True)
        expenses.ask_fix(self.as_("gauri"), trip, trip.version, "not_clear", "", [2])
