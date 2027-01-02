"""What the pages of the team show about a trip: questions that wait for one person, what comes next, the count of an advance,
the expenses, and the money inside the team. Nothing is decided here: sums, rights and states come from the services.
"""

from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from travel import access, words
from travel import constants as c
from travel.models import Event, Handover, Money, Trip
from travel.services import expenses, rates, trips
from travel.services.history import MAILED
from travel.services.money import totals
from travel.services.refused import Refused
from travel.words_events import line as event_line

TAG = {c.ASKED: "t-w", c.CHANGE: "t-b", c.FIX: "t-b", c.REJECTED: "t-b", c.ENDED: "t-b", c.SENT: "t-w", c.SETTLE: "t-w"}
MONEY_WORDS = {c.ADVANCE: "tm_paid_on", c.BROUGHT: "tm_brought", c.BACK: "tm_money_back", c.KEPT: "tm_money_kept", c.TO_STAFF: "tm_money_staff",
               c.LATER: "tm_money_later"}
TO_ANSWER = (c.OPEN, c.SENT, c.FIX, c.SETTLE, c.CLOSED)     # money in the team is confirmed until the end


def js_words(language, *names):
    """Words for a script, as {name: text} without the prefix."""
    texts = words.words(language)
    return {name.replace("tm_", "", 1): texts[name] for name in names}


def calendar_words(language):
    return {"months": words.MONTHS[language], "weekdays": words.WEEKDAYS[language]}


def days_words(number, language):
    """3 days, 1 day, 3.5 days."""
    number = Decimal(number).normalize()
    return words.say(language, "day_1") if number == 1 else words.say(language, "days_n", n="{:f}".format(number))


def name_of(person, viewer, language):
    return words.words(language)["tm_you"] if _is_me(person, viewer) else person.name


def why(language, data):
    """The reason of an act, as its event keeps it."""
    reason, text = data.get("reason") or "", data.get("text") or ""
    said = words.words(language).get("why_" + reason, "") if reason and (reason != "other" or not text) else ""
    return ". ".join(part for part in (said, text) if part)


# ---------------------------------------------------------------- questions for one person

def questions(viewer, language, trip=None):
    """What waits for a yes of this person: money of a team mate, the advance of somebody else, money kept for the next trip."""
    me, found = viewer.person, []
    if me is None:
        return found

    def add(one, act, pk, text, no="tm_not_yet"):
        found.append({"trip": one, "act": act, "pk": pk, "text": text, "no": words.words(language)[no]})

    handed = Handover.objects.filter(Q(giver=me) | Q(receiver=me), state=c.WAITING, trip__state__in=TO_ANSWER).exclude(noted_by=me)
    passed = Trip.objects.filter(next_holder=me, state__in=c.RUNNING).select_related("place", "holder")
    kept = Money.objects.filter(person=me, kind=c.KEPT, confirmed_at__isnull=True, struck_at__isnull=True, trip__state=c.SETTLE)
    if trip:
        handed, passed, kept = handed.filter(trip=trip), passed.filter(pk=trip.pk), kept.filter(trip=trip)
    for row in handed.select_related("trip__place", "giver", "receiver"):
        got = row.receiver_id == me.pk
        add(row.trip, "handed", row.pk, words.say(language, "tm_q_got" if got else "tm_q_gave", name=(row.giver if got else row.receiver).name,
                                                  amount=words.rupees(row.amount)))
    for one in passed:
        add(one, "pass", one.pk, words.say(language, "tm_q_pass", name=one.holder.name, amount=words.rupees(one.next_amount)), "no")
    for row in kept.select_related("trip__place"):
        add(row.trip, "kept", row.pk, words.say(language, "tm_q_kept", amount=words.rupees(row.amount)))
    return found


# ---------------------------------------------------------------- where the trip stands

def sent_back(trip, language):
    """Who sent the trip back or ended it, and why: {"text", "numbers"}, or None."""
    wanted = {c.CHANGE: ("change_asked",), c.REJECTED: ("rejected",), c.FIX: ("fix_asked",), c.ENDED: ("taken_back",), c.SETTLE: ("taken_back",)}
    if trip.state not in wanted or trip.state == c.SETTLE and not trip.taken_back_at:
        return None
    event = trip.events.filter(what__in=wanted[trip.state]).last()
    if event is None:
        return None
    return {"text": words.say(language, "tm_by_role", role=words.words(language)["role_" + event.role], why=why(language, event.data).rstrip(".") or
                              words.words(language)["state_" + trip.state]), "numbers": ", ".join(event.data.get("numbers") or ()), "event": event.pk}


def waits_for(trip, language):
    """One line: who has to do something, and until when. Returns (text, True when it is late)."""
    def day(value):
        return words.day_long(value, language)

    if trip.state in c.REQUEST:
        closes = timezone.localdate(trips.closes_at(trip))
        return words.say(language, "tm_closes" if trip.state == c.ASKED else "tm_closes_change", day=day(closes)), trip.state == c.CHANGE
    if trip.state in (c.OPEN, c.FIX) and timezone.localdate() >= trip.end:
        due = trips.due_day(trip)
        late = timezone.localdate() > due
        return words.say(language, "tm_late" if late else "tm_due", day=day(due)), late
    if trip.state == c.SETTLE:
        left = totals(trip).open
        return "{}: {}".format(words.words(language)["tm_give_back" if left > 0 else "tm_you_get"], words.rupees(abs(left))) if left else "", left > 0
    texts = {c.APPROVED: "tm_wait_pay", c.SENT: "tm_wait_check"}
    return (words.words(language)[texts[trip.state]] if trip.state in texts else ""), False


def may(viewer, trip):
    """What this person can do on the trip now, as names for the template."""
    writes, holds, asks = trip.state in c.WRITING, access.is_holder(viewer, trip), bool(viewer.person and viewer.person.pk == trip.maker_id)
    travels = access.travels(viewer, trip)
    return {"add": writes and travels, "send": writes and holds, "days": writes and holds, "da": writes and travels, "people": writes and holds,
            "team": travels and trip.state in TO_ANSWER[:-1] and trip.travellers.filter(state=c.IN).count() > 1,
            "pull": expenses.may_pull_back(viewer, trip), "edit": asks and trip.state in c.REQUEST, "withdraw": asks and trip.state in c.REQUEST,
            "again": asks and trip.state in c.DEAD}


def newest(rows):
    """{trip id: its newest event}: of those that are mailed, so that nobody without a mail address misses a step."""
    return {one.trip_id: one for one in Event.objects.filter(trip__in=rows, what__in=MAILED).order_by("trip_id", "-pk").distinct("trip_id")}


def news(event, viewer, language):
    """One event in one line. own: done with this login, so it is not news."""
    return {"pk": event.pk, "day": words.day_short(timezone.localdate(event.at), language), "text": event_line(event, language),
            "own": event.login == viewer.login}


def card(viewer, trip, language):
    """One trip on the first page, and on top of its own page."""
    back = sent_back(trip, language)
    text, late = waits_for(trip, language)
    return {"trip": trip, "tag": TAG.get(trip.state, ""), "back": back, "waits": text, "late": late, "may": may(viewer, trip),
            "people": [name_of(row.person, viewer, language) for row in trip.travellers.all() if row.state == c.IN]}


def order_of(trip):
    """On the first page: trips on which expenses are added now, then what runs, then what is over."""
    started = trip.start <= timezone.localdate()
    place = 0 if trip.state in (c.OPEN, c.FIX) and started else 1 if trip.state == c.CHANGE else 2 if trip.state in c.LIVE else 3
    return place, -trip.start.toordinal()


# ---------------------------------------------------------------- how an advance is counted

def counted(viewer, place, origin, start, end, people, language, trip=None):
    """The count as the form shows it. place and origin: None for a city that is not known yet."""
    taken = trips.taken([one.pk for one in people], start, end, trip)
    found, texts = rates.estimate(origin, place, start, end, people, taken), words.words(language)
    lines = []
    for person, days, rate, amount in found["da"]:
        if not days and any(one == person.pk for one, _ in taken):
            more = texts["tm_days_elsewhere"]
        elif rate is None:
            more = texts["tm_no_rate"]
        else:
            more = words.say(language, "tm_line_days", days=days_words(days, language), rate=words.rupees(rate))
        lines.append({"name": words.say(language, "tm_line_da", name=name_of(person, viewer, language)), "more": more,
                      "amount": words.rupees(amount) if rate is not None else "–"})
    for code in ("fare", "hotel", "local"):
        if code in found["missing"]:
            lines.append({"name": texts["tm_line_" + code], "more": texts["tm_no_rate"], "amount": "–"})
        elif found[code]:
            lines.append({"name": texts["tm_line_" + code], "more": "", "amount": words.rupees(found[code])})
    return {"lines": lines, "total": plain_amount(found["total"]), "total_text": words.rupees(found["total"]), "missing": bool(found["missing"]),
            "taken": taken_words(people, taken, viewer, language),
            "span": "{}, {}".format(days_words((end - start).days + 1, language), words.span(start, end, language))}


def plain_amount(value):
    return "{:.2f}".format(value).replace(".00", "")


def taken_words(people, taken, viewer, language):
    """"Rohit: 12 Jan, 13 Jan already on trip TR-2027-0003"."""
    found = []
    for person in people:
        on_trip = {}
        for (person_id, day), trip in sorted(taken.items(), key=lambda pair: pair[0][1]):
            if person_id == person.pk:
                on_trip.setdefault(trip.number, []).append(words.day_short(day, language))
        name = name_of(person, viewer, language)
        found += [words.say(language, "tm_taken", name=name, days=", ".join(days), number=number) for number, days in on_trip.items()]
    return found


def try_count(form, viewer, language):
    """The count for a form that is filled far enough, or None."""
    from travel.forms import place_of

    try:
        place, (start, end) = place_of(form.values["place"], form.values["place_new"]), form.days()
        return counted(viewer, place, form.origin(), start, end, form.people(), language, form.trip)
    except Refused:
        return None


def old_open(person, language, but=None):
    return [words.say(language, "tm_old_open", number=one.number, city=words.named(one.place, language)) for one in trips.older_open(person, but)]


# ---------------------------------------------------------------- the page of a trip

def what_words(one, language):
    texts = words.words(language)
    return texts.get("what_" + one.what, "") if one.what else one.what_text


def _is_me(person, viewer):
    return bool(viewer.person and person.pk == viewer.person.pk)


def said_paid(person, viewer, language):
    return words.words(language)["tm_you_paid"] if _is_me(person, viewer) else words.say(language, "tm_paid_by", name=person.name)


def said_for(person, viewer, language):
    return words.words(language)["tm_for_you"] if _is_me(person, viewer) else words.say(language, "tm_for_name", name=person.name)


def expense_rows(viewer, trip, found, language):
    writes, rows = trip.state in c.WRITING and access.travels(viewer, trip), []
    for one in sorted(found.expenses, key=lambda row: row.number):
        files = [row for row in one.files.all() if row.removed_at is None]
        people = [row.person_id for row in one.for_rows.all()]
        names = [found.lines[pk].person for pk in people if pk in found.lines]
        rows.append({"one": one, "what": what_words(one, language), "files": files, "lacks": one.give in (c.PHOTO, c.BOTH) and not files,
                     "paste": one.give in (c.PASTE, c.BOTH) and one.paper_at is None, "payer": said_paid(one.payer, viewer, language),
                     "whom": said_for(names[0], viewer, language) if len(people) == 1 and names else words.say(language, "tm_for_n", n=len(people)),
                     "why": why(language, {"reason": one.reason, "text": one.reason_text}),
                     "mine": writes and one.payer_id == viewer.person.pk and one.state != c.ACCEPTED})
    return rows


def da_rows(viewer, found, language):
    return [{"name": name_of(line.person, viewer, language), "days": days_words(line.days, language), "line": line,
             "waiting": days_words(line.waiting_days, language) if line.waiting_days else ""}
            for line in found.team if line.traveller and line.traveller.state == c.IN]


def team_money(viewer, trip, found, language):
    """Everybody but the holder: what they should have, what they have, and what is still open between them and the holder."""
    rows = []
    for line in found.team:
        if line.person.pk == trip.holder_id:
            continue
        name = ("tm_gets" if line.left < 0 else "tm_gives") + ("_you" if _is_me(line.person, viewer) else "")
        rows.append({"line": line, "name": name_of(line.person, viewer, language), "gets": max(-line.left, c.ZERO), "gives": max(line.left, c.ZERO),
                     "text": words.say(language, name, name=line.person.name, amount=words.rupees(abs(line.left))) if line.left else ""})
    return rows


def handovers(viewer, found, language):
    """Money handed over in the team, with who has to say yes."""
    rows = []
    for row in found.handovers:
        if row.state not in (c.YES, c.WAITING):
            continue
        other = row.receiver if row.noted_by_id == row.giver_id else row.giver
        rows.append({"row": row, "waits": other.name if row.state == c.WAITING else "",
                     "mine": bool(viewer.person and row.noted_by_id == viewer.person.pk),
                     "text": words.say(language, "tm_handed", giver=row.giver.name, receiver=row.receiver.name, amount=words.rupees(row.amount))})
    return rows


def advance(trip):
    """How the advance was counted when it was asked for: [(word, amount or None)]."""
    lines, missing = trip.lines or {}, (trip.lines or {}).get("missing", ())
    rows = [("head_da", None if "da" in missing and not Decimal(lines.get("da") or 0) else lines.get("da"))]
    rows += [("tm_line_" + code, None if code in missing else lines.get(code)) for code in ("fare", "hotel", "local")]
    return [(name, value) for name, value in rows if value is None or Decimal(value)]


def money_lines(found, language):
    """What was paid, given back or kept, as accounts noted it."""
    texts, rows = words.words(language), []
    for row in found.money:
        day = words.day_short(row.day, language)
        rows.append((words.say(language, MONEY_WORDS[row.kind], day=day, way=texts.get("pay_" + row.way, ""), name=row.person.name,
                               number=row.source.trip.number if row.source_id else ""), row.amount))
    return rows


def history(viewer, trip, language):
    return [{"at": timezone.localtime(one.at), "text": event_line(one, language), "login": one.login if viewer.reads_all else ""}
            for one in trip.events.select_related("trip")]
