"""Travel: a request for an advance, the days of everybody on the trip, the expenses with their bills, and the money between
Shelter and the team.

People are appraisal.models.Person, the one staff list of the site. Nobody has a second entry or a second login here.
A trip is changed only through travel/services, which locks its row first; travel/access.py says who may.
"""

import secrets

from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from jsonfield import JSONField

from appraisal.models import Person, Team
from travel import constants as c
from utils.dated import Dated
from verification.models import AppendOnly


def new_key():
    """A random name for a page's address or a file, so it tells nothing and cannot be guessed."""
    return secrets.token_urlsafe(12)


def new_file_name():
    return secrets.token_hex(20)


def money(**more):
    return models.DecimalField(max_digits=9, decimal_places=2, **more)


class Access(models.Model):
    """A login that works on everybody's trips. Nothing else gives this right, also not being a super user. Given and taken in
    admin by accounts (travel/admin.py); the first one on the server (manage.py travel_access)."""

    user = models.OneToOneField(User, on_delete=models.PROTECT, related_name="travel_access", verbose_name="login")
    level = models.CharField("what they can do", max_length=12, choices=c.ACCESS_LEVELS, default=c.ACCOUNTS)
    given_by = models.CharField(max_length=150)
    given_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("user__username",)
        verbose_name = verbose_name_plural = "travel access"

    def __str__(self):
        return "{}: {}".format(self.user.get_username(), self.get_level_display().split(":")[0].lower())


class Setup(Dated):
    """One row: the rules that accounts may change without a developer (Travel > Settings)."""

    remind_hours = models.PositiveSmallIntegerField(default=24, help_text="A request without an answer is mailed again after so many hours; then the next level may answer too")
    close_days = models.PositiveSmallIntegerField(default=5, help_text="A request without an answer closes after so many days")
    due_days = models.PositiveSmallIntegerField(default=3, help_text="Working days after the trip in which the expenses are sent")
    saturday_works = models.BooleanField(default=False, help_text="Saturday counts as a working day")
    edge_day = models.PositiveSmallIntegerField(default=100, help_text="How much of a day's DA the first and the last day give, in percent")
    second_advance = models.BooleanField(default=True, help_text="A new advance may be asked for while an old one is open. Everybody sees a warning")
    paper_always = models.BooleanField(default=False, help_text="The original of every bill has to come to accounts, not only of those that are pasted")
    before_days = models.PositiveSmallIntegerField(default=60, help_text="How many days before the trip money may have been spent, for tickets and printing")
    accounts_email = models.EmailField(blank=True, help_text="One address for all mails to accounts. Empty: everybody with access for accounts")
    work_domain = models.CharField(max_length=80, blank=True, default="shelter-associates.org", help_text="Mail addresses that colleagues may see. All others get a copy of their own")
    home = models.CharField(max_length=60, blank=True, default="Pune", help_text="Where trips usually start")

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls()


class Place(Dated):
    """A city people travel to. The team may add one; accounts corrects the name."""

    name = models.CharField(max_length=60)
    name_mr = models.CharField("name in Marathi", max_length=80, blank=True)
    is_active = models.BooleanField(default=True, help_text="Offered in the form")

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=["name"], name="tr_place_once")]

    def __str__(self):
        return self.name


class Work(Dated):
    """What a trip is for, as the team knows it, and the project and donor that accounts books it on."""

    name = models.CharField(max_length=100, unique=True)
    name_mr = models.CharField("name in Marathi", max_length=140, blank=True)
    project = models.CharField(max_length=140, blank=True)
    donor = models.CharField(max_length=140, blank=True)
    is_active = models.BooleanField(default=True, help_text="Offered in the form")

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Rate(Dated):
    """DA, a fare, or local travel for a day. The newest start on or before the first day of a trip counts; an older trip
    keeps the rate it was asked with."""

    kind = models.CharField(max_length=6, choices=c.RATE_KINDS)
    place = models.ForeignKey(Place, null=True, blank=True, on_delete=models.PROTECT, related_name="rates", help_text="Empty: every city")
    origin = models.ForeignKey(Place, null=True, blank=True, on_delete=models.PROTECT, related_name="+", help_text="Fares: from here; the way back costs the same")
    mode = models.CharField(max_length=8, choices=c.MODES, blank=True, help_text="Fares")
    team = models.ForeignKey(Team, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    person = models.ForeignKey(Person, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    amount = money(validators=[MinValueValidator(0)])
    starts = models.DateField()
    added_by = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ("kind", "place__name", "-starts", "-id")
        constraints = [models.CheckConstraint(check=Q(team__isnull=True) | Q(person__isnull=True), name="tr_rate_one_owner")]


class Away(Dated):
    """Days on which a manager does not answer: the next level does."""

    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="travel_away")
    first = models.DateField()
    last = models.DateField()
    set_by = models.CharField(max_length=150)

    class Meta:
        ordering = ("-first",)


class Counter(models.Model):
    """The last trip number of a year, locked while the next one is taken."""

    year = models.PositiveSmallIntegerField(unique=True)
    last = models.PositiveIntegerField(default=0)


class Trip(Dated):
    key = models.CharField(max_length=24, unique=True, default=new_key, editable=False)
    number = models.CharField(max_length=20, unique=True)
    sent_id = models.CharField(max_length=40, blank=True, editable=False, help_text="Made in the form; the same form sent twice makes one trip")
    maker = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="trips_made", help_text="Asked for the trip; their manager answers")
    holder = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="trips_held", help_text="Has the advance and settles with accounts")
    next_holder = models.ForeignKey(Person, null=True, blank=True, on_delete=models.PROTECT, related_name="+", help_text="Accounts passed the advance on; waits for their yes")
    next_amount = money(null=True, blank=True)
    origin = models.ForeignKey(Place, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    place = models.ForeignKey(Place, on_delete=models.PROTECT, related_name="trips")
    work = models.ForeignKey(Work, null=True, blank=True, on_delete=models.PROTECT, related_name="trips")
    purpose = models.CharField(max_length=200, blank=True)
    start = models.DateField()
    end = models.DateField()
    first_start = models.DateField(null=True, blank=True, help_text="As first approved")
    first_end = models.DateField(null=True, blank=True)
    state = models.CharField(max_length=10, choices=c.STATES, default=c.ASKED, db_index=True)
    version = models.PositiveIntegerField(default=1, help_text="Goes up with every act, so nobody answers what they have not seen")
    asked = money(default=c.ZERO, help_text="The advance asked for")
    counted = money(default=c.ZERO, help_text="What the system counted")
    lines = JSONField(default=dict, blank=True, help_text="How it was counted: {da, fare, hotel, local}")
    reason = models.CharField(max_length=20, blank=True, help_text="Why it is another amount")
    reason_text = models.CharField(max_length=300, blank=True)
    approved = money(null=True, blank=True)
    asked_at = models.DateTimeField(default=timezone.now, help_text="Last sent to the manager")
    back_at = models.DateTimeField(null=True, blank=True, help_text="Last sent back to the team for a change of the request")
    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    taken_back_at = models.DateTimeField(null=True, blank=True, help_text="Approval taken back: nothing of this trip counts any more")
    reminded_at = models.DateTimeField(null=True, blank=True)
    due_reminded_on = models.DateField(null=True, blank=True)
    last_expense = models.PositiveSmallIntegerField(default=0, help_text="The newest B number; never given twice, because it stands on the paper")
    thread_id = models.CharField(max_length=200, blank=True, editable=False, help_text="Message id of the first mail")

    class Meta:
        ordering = ("-start", "-id")
        constraints = [models.CheckConstraint(check=Q(end__gte=models.F("start")), name="tr_trip_days_in_order"),
                       models.UniqueConstraint(fields=["maker", "sent_id"], condition=~Q(sent_id=""), name="tr_trip_sent_once")]

    def __str__(self):
        return self.number

    @property
    def days(self):
        return (self.end - self.start).days + 1


class Traveller(Dated):
    """One person on one trip, with the DA rate that was found when the trip was asked for."""

    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="travellers")
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="travels")
    state = models.CharField(max_length=8, choices=c.TRAVELLER_STATES, default=c.IN)
    order = models.PositiveSmallIntegerField(default=1)
    rate = money(null=True, blank=True, help_text="DA for a day. Empty: accounts has no rate yet")
    rate_for = models.CharField(max_length=160, blank=True, help_text="Which rate it was")

    class Meta:
        ordering = ("order", "id")
        constraints = [models.UniqueConstraint(fields=["trip", "person"], name="tr_traveller_once")]


class Day(models.Model):
    """One day of one person on one trip. The constraint below is what stops a second DA for the same day on another trip."""

    traveller = models.ForeignKey(Traveller, on_delete=models.CASCADE, related_name="day_rows")
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="+")
    day = models.DateField()
    state = models.CharField(max_length=8, choices=c.DAY_STATES, default=c.COUNTS)
    part = models.PositiveSmallIntegerField(default=100, help_text="Percent of the DA of a day")

    class Meta:
        ordering = ("day",)
        constraints = [models.UniqueConstraint(fields=["traveller", "day"], name="tr_day_once"),
                       models.UniqueConstraint(fields=["person", "day"], condition=Q(state__in=(c.COUNTS, c.WAITING)), name="tr_one_da_a_day")]


class Extra(Dated):
    """More days, or one more person: the manager answers, and nothing of it counts before."""

    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="extras")
    kind = models.CharField(max_length=6, choices=c.EXTRA_KINDS)
    start = models.DateField(null=True, blank=True)
    end = models.DateField(null=True, blank=True)
    person = models.ForeignKey(Person, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=20, blank=True)
    reason_text = models.CharField(max_length=300, blank=True)
    state = models.CharField(max_length=8, choices=c.EXTRA_STATES, default=c.WAITING)
    asked_at = models.DateTimeField(default=timezone.now)
    reminded_at = models.DateTimeField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    answer_reason = models.CharField(max_length=20, blank=True)
    answer_text = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ("id",)
        constraints = [models.UniqueConstraint(fields=["trip"], condition=Q(kind=c.DAYS, state=c.WAITING), name="tr_one_open_change_of_days")]


class Expense(Dated):
    """Paid by one person, for one or more people of the trip."""

    key = models.CharField(max_length=24, unique=True, default=new_key, editable=False)
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="expenses")
    number = models.PositiveSmallIntegerField(help_text="Shown as B3")
    sent_id = models.CharField(max_length=40, help_text="Made on the phone; the same expense sent twice is saved once")
    payer = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="travel_expenses")
    head = models.CharField(max_length=6, choices=c.HEADS)
    what = models.CharField(max_length=20, blank=True, help_text="One of the offered answers")
    what_text = models.CharField(max_length=120, blank=True, help_text="Or in their own words")
    mode = models.CharField(max_length=8, choices=c.MODES, blank=True)
    amount = money()
    rate = money(null=True, blank=True, help_text="The fixed rate, where it was taken")
    day = models.DateField()
    pay = models.CharField(max_length=4, choices=c.PAY_WAYS, default=c.UPI)
    has_bill = models.BooleanField(default=True)
    proof = models.CharField(max_length=8, choices=c.PROOFS, blank=True, help_text="Without a bill: what can be shown instead")
    give = models.CharField(max_length=5, choices=c.GIVES, default=c.PHOTO)
    paper = models.CharField(max_length=6, choices=c.PAPERS, blank=True, help_text="Size of the paper that is pasted")
    note = models.CharField(max_length=300, blank=True)
    version = models.PositiveIntegerField(default=1)
    state = models.CharField(max_length=8, choices=c.CHECK_STATES, default=c.NEW)
    reason = models.CharField(max_length=20, blank=True)
    reason_text = models.CharField(max_length=300, blank=True)
    checked_by = models.CharField(max_length=150, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    paper_at = models.DateField(null=True, blank=True, help_text="The original has come to accounts")
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("number",)
        constraints = [models.UniqueConstraint(fields=["trip", "number"], name="tr_expense_number_once"),
                       models.UniqueConstraint(fields=["trip", "payer", "sent_id"], name="tr_expense_sent_once")]

    @property
    def label(self):
        return "B{}".format(self.number)


class ForWhom(models.Model):
    """Somebody the expense was for. Its amount is divided equally among them."""

    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="for_rows")
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ("id",)
        constraints = [models.UniqueConstraint(fields=["expense", "person"], name="tr_for_once")]


class BillFile(Dated):
    """A photo or PDF of a bill, kept under media/travel_bills, which no web server hands out: travel/access.py decides."""

    key = models.CharField(max_length=24, unique=True, default=new_key, editable=False)
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="files")
    path = models.CharField(max_length=120, help_text="Under media/, a random name; empty once the file of a removed photo is deleted")
    is_pdf = models.BooleanField(default=False)
    name = models.CharField(max_length=120, blank=True, help_text="As it was called on the phone; only for a PDF")
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    size = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Place in PHOTO_SIZES; empty: fitted by itself")
    weight = models.PositiveIntegerField(default=0, help_text="Bytes")
    print_mark = models.CharField(max_length=64, blank=True, db_index=True, help_text="sha256 of what was sent: the same file again")
    look_mark = models.CharField(max_length=16, blank=True, db_index=True, help_text="How the picture looks, coarsely: the same bill photographed again")
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("id",)


class Handover(Dated):
    """Money from one person of the team to another. It counts once the other says yes."""

    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="handovers")
    giver = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="+")
    receiver = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="+")
    amount = money()
    state = models.CharField(max_length=8, choices=c.EXTRA_STATES, default=c.WAITING)
    noted_by = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="+", help_text="The other one confirms")
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("id",)


class Money(Dated):
    """Money between Shelter and a person of the trip, as accounts noted it. A wrong line is struck out, never changed."""

    trip = models.ForeignKey(Trip, on_delete=models.PROTECT, related_name="money")
    kind = models.CharField(max_length=8, choices=c.MONEY_KINDS)
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="travel_money", help_text="Who got it, gave it or keeps it")
    amount = money()
    day = models.DateField()
    way = models.CharField(max_length=4, choices=c.MONEY_WAYS, blank=True)
    number = models.CharField("payment number", max_length=60, blank=True)
    reason = models.CharField(max_length=20, blank=True, help_text="Why less than approved was paid")
    note = models.CharField(max_length=300, blank=True)
    source = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="used_in",
                               help_text="brought, later: the line that kept the money. Together they never use more than it has")
    confirmed_at = models.DateTimeField(null=True, blank=True, help_text="kept by another person: they said yes")
    noted_by = models.CharField(max_length=150)
    struck_at = models.DateTimeField(null=True, blank=True)
    struck_by = models.CharField(max_length=150, blank=True)
    struck_why = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ("id",)
        constraints = [models.CheckConstraint(check=Q(kind__in=c.USES, source__isnull=False) | ~Q(kind__in=c.USES) & Q(source__isnull=True),
                                              name="tr_money_from_kept"),
                       models.CheckConstraint(check=Q(amount__gt=0), name="tr_money_above_zero")]


class Correction(AppendOnly):
    """A change to a finished trip. The trip itself stays as it was closed."""

    trip = models.ForeignKey(Trip, on_delete=models.PROTECT, related_name="corrections")
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="+")
    head = models.CharField(max_length=6, choices=c.HEADS)
    amount = money(help_text="More spent: above zero. Less: below zero")
    day = models.DateField()
    way = models.CharField(max_length=4, choices=c.MONEY_WAYS, blank=True)
    number = models.CharField("payment number", max_length=60, blank=True)
    reason = models.CharField(max_length=300)
    noted_by = models.CharField(max_length=150)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("id",)


class Event(AppendOnly):
    """Who did what on a trip, by role. Everybody on the trip reads it, and every mail says one of these lines.
    `login` is for accounts only."""

    trip = models.ForeignKey(Trip, null=True, blank=True, on_delete=models.PROTECT, related_name="events")
    at = models.DateTimeField(default=timezone.now, db_index=True)
    role = models.CharField(max_length=12, choices=c.ROLES)
    person = models.ForeignKey(Person, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    login = models.CharField(max_length=150, blank=True)
    what = models.CharField(max_length=30)
    data = JSONField(default=dict)

    class Meta:
        ordering = ("id",)


class Mail(Dated):
    """One event to be mailed. Written together with the event, sent right after, and tried again by the job where that failed.

    sent_at is set once a mail has left. Whoever did not get it then stands in `left`, and only they are tried again."""

    event = models.OneToOneField(Event, on_delete=models.PROTECT, related_name="mail")
    trip = models.ForeignKey(Trip, on_delete=models.PROTECT, related_name="mails")
    waits = models.BooleanField(default=True, db_index=True, help_text="Somebody still has to get it")
    sent_at = models.DateTimeField(null=True, blank=True)
    left = JSONField(default=dict, blank=True, help_text="Who did not get it: {person-3, login-5 or accounts: refused or failed}. No addresses")
    tries = models.PositiveSmallIntegerField(default=0)
    again_from = models.PositiveSmallIntegerField(default=0, help_text="Tries before accounts pressed Try again: the most tries are counted from here")
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ("id",)


class PdfToEmpty(models.Model):
    """A report that may still lie with the PDF service. The row goes once an empty page is written over it."""

    report_id = models.CharField(max_length=48, unique=True)
    made_at = models.DateTimeField(default=timezone.now)
