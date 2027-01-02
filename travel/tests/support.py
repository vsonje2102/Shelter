"""A small made-up office for the travel tests. Every person, rate and amount here is invented.

Asha (director) > Bharat (manager) > Deepak (team leader) > Kavya, Rohit; Bharat > Meena; Asha > Chitra (accounts lead) > Gauri.
Chitra and Gauri work for accounts, Asha has the management right.
"""

import datetime
import io
import shutil
import tempfile
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from appraisal.models import Person, Team
from appraisal.tests.support import watch_sql
from travel import constants as c
from travel.access import Viewer
from travel.models import Access, Place, Rate, Trip, Work
from travel.services import expenses, settling, trips

PEOPLE = (("asha", "Asha Example", "Office", None), ("bharat", "Bharat Example", "Field", "asha"), ("chitra", "Chitra Example", "Office", "asha"),
          ("deepak", "Deepak Example", "Field", "bharat"), ("meena", "Meena Example", "Field", "bharat"), ("gauri", "Gauri Example", "Office", "chitra"),
          ("kavya", "Kavya Example", "GIS", "deepak"), ("rohit", "Rohit Example", "Field", "deepak"))
ONE = datetime.timedelta(days=1)
MEDIA = tempfile.mkdtemp(prefix="travel-tests-")


def photo(wide=600, high=800, color="#dddddd", kind="JPEG", name="bill.jpg", **more):
    """A small picture with a few marks, so that two colours do not look alike."""
    picture = Image.new("RGB", (wide, high), color)
    for place in range(0, min(wide, high), max(8, min(wide, high) // 9)):
        picture.paste("#333333", (place, (place * 7) % high, min(place + wide // 12 + 1, wide), min((place * 7) % high + high // 10 + 1, high)))
    out = io.BytesIO()
    picture.save(out, kind, **more)
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/" + kind.lower())


@override_settings(MEDIA_ROOT=MEDIA, CACHES={name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "travel-" + name}
                                             for name in settings.CACHES})
class Case(TestCase):
    @classmethod
    def setUpTestData(cls):
        teams = {name: Team.objects.create(name=name) for name in ("Field", "GIS", "Office")}
        people = {}
        for key, name, team, boss in PEOPLE:
            user = User.objects.create_user(key, password="pw-of-the-site", email=key + "@shelter-associates.org")
            people[key] = Person.objects.create(name=name, team=teams[team], boss=people.get(boss), user=user, personal_email=key + "@example.org",
                                                designation="Staff")
        for key, level in (("chitra", c.ACCOUNTS), ("gauri", c.ACCOUNTS), ("asha", c.MANAGEMENT)):
            Access.objects.create(user=people[key].user, level=level, given_by="test")
        cls.pune, cls.nagpur, cls.thane = [Place.objects.create(name=name, name_mr=mr) for name, mr in
                                           (("Pune", "पुणे"), ("Nagpur", "नागपूर"), ("Thane", "ठाणे"))]
        cls.work = Work.objects.create(name="House numbering", name_mr="घर क्रमांक काम", project="Example Project", donor="Example Donor A")
        old = datetime.date(2020, 1, 1)
        Rate.objects.create(kind=c.DA, place=cls.nagpur, amount=500, starts=old)
        Rate.objects.create(kind=c.DA, place=cls.nagpur, team=teams["GIS"], amount=550, starts=old)
        Rate.objects.create(kind=c.DA, amount=400, starts=old)
        Rate.objects.create(kind=c.FARE, origin=cls.pune, place=cls.nagpur, mode="train", amount=1100, starts=old)
        Rate.objects.create(kind=c.LOCAL, place=cls.nagpur, amount=350, starts=old)

    def setUp(self):
        watch_sql(self)
        self.people = {key: Person.objects.get(name=name) for key, name, _, _ in PEOPLE}
        self.today = timezone.localdate()

    def tearDown(self):
        shutil.rmtree(MEDIA, ignore_errors=True)

    def as_(self, key):
        """The viewer behind this person's login, looked up afresh."""
        person = Person.objects.select_related("user", "boss").get(pk=self.people[key].pk)
        return Viewer(person if person.is_active else None, person.user)

    def sign_in(self, key):
        self.client.logout()
        self.client.force_login(self.people[key].user)

    # ------------------------------------------------ short ways to a trip in a state

    def request(self, by="kavya", others=("rohit",), start=None, days=4, amount=16000, place=None, **more):
        """Asked for. By default the trip ended yesterday, so that its expenses can be sent."""
        start = start or self.today - ONE * days
        data = trips.Ask(place or self.nagpur, start, start + ONE * (days - 1), [self.people[key] for key in others], amount, origin=self.pune,
                         work=self.work, reason=more.pop("reason", "more_travel"), **more)
        return trips.ask(self.as_(by), data)

    def fresh(self, trip):
        return Trip.objects.get(pk=trip.pk)

    def approved(self, **more):
        trip = self.request(**more)
        return trips.approve(self.as_(self.boss_of(trip.maker)), trip, trip.version)

    def boss_of(self, person):
        return next(key for key, one in self.people.items() if one.pk == person.boss_id)

    def paid(self, amount=None, **more):
        trip = self.approved(**more)
        if trip.asked:
            less = {} if amount is None or amount == trip.approved else {"reason": "part_now"}
            trip = trips.pay(self.as_("gauri"), trip, trip.version, trip.approved if amount is None else amount, self.today, c.BANK, "N1", **less)
        return trip

    def spend(self, trip, by="kavya", amount=100, head=c.LOCAL, people=None, day=None, photos=None, **more):
        """An expense with a bill photo, for everybody on the trip."""
        people = [self.people[key] for key in people] if people else [row.person for row in trip.travellers.filter(state=c.IN)]
        values = dict(what=c.WHATS[head][0], give=c.PHOTO)
        sure, sent_id = more.pop("sure", True), more.pop("sent_id", "")
        values.update(more)
        draft = expenses.Draft(head, amount, day or trip.start, people, **values)
        if photos is None:
            photos = [photo(color="#{:06x}".format(0x404040 + (int(Decimal(amount)) * 7919) % 0x7f7f7f))] if values["give"] in (c.PHOTO, c.BOTH) else []
        return expenses.save(self.as_(by), trip, draft, photos, sure=sure, sent_id=sent_id)

    def sent(self, trip=None, **more):
        trip = trip or self.paid(**more)
        if not trip.expenses.filter(removed_at__isnull=True).exists():
            self.spend(trip, amount=1200)
        trip = self.fresh(trip)
        return expenses.send(self.as_(self.key_of(trip.holder)), trip, trip.version)

    def key_of(self, person):
        return next(key for key, one in self.people.items() if one.pk == person.pk)

    def checked(self, trip=None, refuse=(), **more):
        """Every expense looked at; accounts has finished."""
        trip = trip or self.sent(**more)
        for one in trip.expenses.filter(removed_at__isnull=True):
            expenses.judge(self.as_("gauri"), one, one.version, one.number not in refuse, "not_this_trip" if one.number in refuse else "")
        trip = self.fresh(trip)
        return settling.finish(self.as_("gauri"), trip, trip.version)

    def refused(self, code, work, *args, **more):
        from travel.services.refused import Refused

        with self.assertRaises(Refused) as caught:
            work(*args, **more)
        self.assertEqual(caught.exception.code, code)
        return caught.exception
