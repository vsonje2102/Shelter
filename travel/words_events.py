"""One simple sentence for everything that happens to a trip, for its history and for the mails; and the words around it in a
mail. The manager and accounts are named by their role only. See words.py."""

from django.utils.dateparse import parse_date

from travel import constants as c
from travel import words

TEXTS = {
    # who did it
    "ev_by_team": ("Team", "टीमने"), "ev_by_manager": ("Manager", "मॅनेजरने"), "ev_by_accounts": ("Accounts", "अकाउंट्सने"),
    "ev_by_management": ("Management", "व्यवस्थापनाने"), "ev_by_system": ("System", "सिस्टीमने"),
    # the request
    "ev_asked": ("Team asks for {amount}, for {days}.", "टीमने {amount} मागितले, {days}."),
    "ev_asked_none": ("Team asks for a trip without an advance, {days}.", "टीमने अ‍ॅडव्हान्स न घेता प्रवासाला मंजुरी मागितली, {days}."),
    "ev_asked_again": ("Team changed the request and sent it again: {amount}, for {days}.", "टीमने विनंती बदलून पुन्हा पाठवली: {amount}, {days}."),
    "ev_asked_again_none": ("Team changed the request and sent it again: no advance, {days}.", "टीमने विनंती बदलून पुन्हा पाठवली: अ‍ॅडव्हान्स नको, {days}."),
    "ev_withdrawn": ("Team took the request back.", "टीमने विनंती मागे घेतली."),
    "ev_lapsed": ("Nothing happened for {count}, so the request was closed.", "{count} काही झाले नाही, म्हणून विनंती बंद झाली."),
    "ev_approved": ("{who} approved {amount}. Accounts will pay next.", "{who} {amount} मंजूर केले. पुढे अकाउंट्स पैसे देईल."),
    "ev_approved_none": ("{who} approved the trip. No advance was asked for.", "{who} प्रवास मंजूर केला. अ‍ॅडव्हान्स मागितला नव्हता."),
    "ev_change_asked": ("{who} asks for a change", "{who} बदल सांगितला"),
    "ev_rejected": ("{who} did not approve", "{who} नामंजूर केले"),
    "ev_taken_back": ("{who} took back the approval", "{who} मंजुरी मागे घेतली"),
    "ev_taken_back_paid": ("The advance of {amount} has to come back, or is kept for the next trip.",
                           "{amount} अ‍ॅडव्हान्स परत द्यायचा आहे किंवा पुढच्या प्रवासासाठी ठेवायचा आहे."),
    # paying
    "ev_paid": ("Accounts paid {amount} on {day}.", "अकाउंट्सने {day} ला {amount} दिले."),
    "ev_paid_brought": ("{amount} kept from an earlier trip is used.", "आधीच्या प्रवासाचे {amount} वापरले."),
    "ev_paid_left": ("{amount} is not paid yet", "{amount} अजून दिलेले नाहीत"),
    "ev_struck": ("Accounts struck out a wrong entry, {kind} {amount}", "अकाउंट्सने चुकीची नोंद रद्द केली, {kind} {amount}"),
    "ev_kind_advance": ("advance", "अ‍ॅडव्हान्स"), "ev_kind_brought": ("kept from an earlier trip", "आधीच्या प्रवासातून आलेले"),
    "ev_kind_back": ("given back", "परत दिलेले"), "ev_kind_kept": ("kept for the next trip", "पुढच्या प्रवासासाठी ठेवलेले"),
    "ev_kind_to_staff": ("paid to the team", "टीमला दिलेले"), "ev_kind_later": ("kept money given back", "ठेवलेले पैसे परत दिलेले"),
    "ev_alone": ("The same person had approved this trip, because nobody else in accounts can do this.",
                 "याच व्यक्तीने हा प्रवास मंजूर केला होता, कारण अकाउंट्समध्ये हे करू शकणारे दुसरे कोणी नाही."),
    # days and people
    "ev_shorter": ("The trip is shorter now, {days}.", "प्रवास कमी दिवसांचा झाला, {days}."),
    "ev_days_asked": ("Team needs {count} more, {days}", "टीमला {count} जास्त हवे आहेत, {days}"),
    "ev_days_dropped": ("Team does not need more days after all.", "टीमला आता जास्त दिवस नको आहेत."),
    "ev_days_yes": ("{who} approved {count} more, {days}.", "{who} {count} जास्त मंजूर केले, {days}."),
    "ev_days_no": ("{who} did not approve {count} more", "{who} {count} जास्त नामंजूर केले"),
    "ev_person_asked": ("Team asks for one more person, {name}.", "टीमने आणखी एका व्यक्तीसाठी विचारले, {name}."),
    "ev_person_yes": ("{who} approved one more person, {name}.", "{who} आणखी एका व्यक्तीला मंजुरी दिली, {name}."),
    "ev_person_no": ("{who} did not approve one more person, {name}", "{who} आणखी एका व्यक्तीला मंजुरी दिली नाही, {name}"),
    "ev_person_off": ("{name} is not on this trip any more.", "{name} आता या प्रवासात नाहीत."),
    "ev_day_on": ("{day} counts for the daily money of {name}.", "{name} यांच्या भत्त्यात {day} धरला."),
    "ev_day_off": ("{day} does not count for the daily money of {name}.", "{name} यांच्या भत्त्यात {day} धरला नाही."),
    "ev_day_moved": ("{day} of {name} now counts on the trip {number}.", "{name} यांचा {day} आता {number} या प्रवासात धरला आहे."),
    # money inside the team
    "ev_handed": ("{giver} gave {amount} to {receiver}. One of them still has to say yes.", "{giver} यांनी {receiver} यांना {amount} दिले. एकाचा होकार बाकी आहे."),
    "ev_handed_yes": ("{giver} gave {amount} to {receiver}. Both said yes.", "{giver} यांनी {receiver} यांना {amount} दिले. दोघांचा होकार आहे."),
    "ev_handed_no": ("{giver} gave {amount} to {receiver}: the other one said no.", "{giver} यांनी {receiver} यांना {amount} दिले: समोरच्या व्यक्तीने नाही म्हटले."),
    "ev_handed_dropped": ("The entry was taken back: {amount} from {giver} to {receiver}.", "नोंद मागे घेतली: {giver} यांच्याकडून {receiver} यांना {amount}."),
    "ev_pass_asked": ("Accounts asks {name} to take over the advance, with {amount}.", "अकाउंट्सने {name} यांना अ‍ॅडव्हान्स सांभाळायला सांगितले, {amount} सह."),
    "ev_passed": ("{name} took over the advance, with {amount}.", "{name} यांनी अ‍ॅडव्हान्स सांभाळायला घेतला, {amount} सह."),
    "ev_pass_no": ("{name} did not take over the advance.", "{name} यांनी अ‍ॅडव्हान्स सांभाळायला घेतला नाही."),
    # expenses
    "ev_expense_added": ("Team added {number}: {head}, {amount}, {day}.", "टीमने {number} लिहिले: {head}, {amount}, {day}."),
    "ev_expense_changed": ("Team changed {number}: {head}, {amount}, {day}.", "टीमने {number} बदलले: {head}, {amount}, {day}."),
    "ev_expense_was": ("Before: {head}, {amount}, {day}.", "आधी: {head}, {amount}, {day}."),
    "ev_expense_removed": ("Team removed {number}: {head}, {amount}, {day}.", "टीमने {number} काढून टाकले: {head}, {amount}, {day}."),
    "ev_sent": ("Team sent the expenses: {amount}.", "टीमने खर्च पाठवला: {amount}."),
    "ev_sent_again": ("Team sent the expenses again: {amount}.", "टीमने खर्च पुन्हा पाठवला: {amount}."),
    "ev_sent_for": ("Accounts sent the expenses for {name}, who cannot sign in: {amount}.", "{name} यांना साइन इन करता येत नाही, म्हणून अकाउंट्सने खर्च पाठवला: {amount}."),
    "ev_no_bill": ("Without a bill: {count}.", "बिल नसलेले खर्च: {count}."),
    "ev_pulled_back": ("Team took the expenses back to correct them.", "टीमने दुरुस्तीसाठी खर्च परत घेतला."),
    "ev_fix_asked": ("{who} asks for a change in the expenses", "{who} खर्चात बदल सांगितला"),
    "ev_look_at": ("Look at {numbers}.", "{numbers} पाहा."),
    "ev_rate_typed": ("Accounts set the daily money of {name}: {amount} a day.", "अकाउंट्सने {name} यांचा भत्ता ठरवला: रोज {amount}."),
    "ev_checked": ("Accounts checked the expenses. Accepted: {amount}.", "अकाउंट्सने खर्च तपासला. स्वीकारले: {amount}."),
    "ev_check_again": ("Accounts is checking again", "अकाउंट्स पुन्हा तपासत आहे"),
    "ev_refused": ("Rejected: {numbers}.", "नाकारले: {numbers}."),
    # the end
    "ev_to_give": ("{amount} has to come back, or is kept for the next trip.", "{amount} परत द्यायचे आहेत किंवा पुढच्या प्रवासासाठी ठेवायचे आहेत."),
    "ev_to_get": ("Accounts still has to pay {amount}.", "अकाउंट्सकडून {amount} मिळायचे आहेत."),
    "ev_settled_back": ("Team gave back {amount} on {day}.", "टीमने {day} ला {amount} परत दिले."),
    "ev_settled_kept": ("{amount} is kept for the next trip.", "{amount} पुढच्या प्रवासासाठी ठेवले."),
    "ev_settled_kept_by": ("{name} keeps {amount} for the next trip. {name} still has to say yes.", "{amount} पुढच्या प्रवासासाठी {name} यांच्याकडे ठेवले. त्यांचा होकार बाकी आहे."),
    "ev_settled_to_staff": ("Accounts paid {amount} on {day}.", "अकाउंट्सने {day} ला {amount} दिले."),
    "ev_settled_to": ("Accounts paid {amount} to {name} on {day}.", "अकाउंट्सने {day} ला {name} यांना {amount} दिले."),
    "ev_kept_yes": ("{name} keeps {amount} for the next trip and said yes.", "पुढच्या प्रवासासाठी {amount} ठेवल्याचा होकार {name} यांनी दिला."),
    "ev_kept_no": ("{name} says: I do not have the {amount}.", "{name} यांनी सांगितले: माझ्याकडे {amount} नाहीत."),
    "ev_kept_back": ("{name} gave back {amount} on {day}. It had been kept for the next trip.", "{name} यांनी {day} ला {amount} परत दिले. ते पुढच्या प्रवासासाठी ठेवले होते."),
    "ev_closed": ("The trip is finished. The report is ready.", "प्रवास पूर्ण झाला. रिपोर्ट तयार आहे."),
    "ev_corrected": ("Accounts added a correction: {head}, {name}, {amount}", "अकाउंट्सने दुरुस्तीची नोंद केली: {head}, {name}, {amount}"),
    "ev_paper": ("The paper of {number} has come to accounts.", "{number} चा कागद अकाउंट्सकडे आला."),
    "ev_paper_not": ("The paper of {number} has not come to accounts after all.", "{number} चा कागद अकाउंट्सकडे अजून आलेला नाही."),
    # by itself
    "ev_reminder": ("Reminder: this request still waits for an answer.", "आठवण: या विनंतीला अजून उत्तर मिळालेले नाही."),
    "ev_reminder_days": ("Reminder: the question about more days still waits for an answer.", "आठवण: जास्त दिवसांच्या प्रश्नाला अजून उत्तर मिळालेले नाही."),
    "ev_reminder_person": ("Reminder: the question about one more person still waits for an answer.", "आठवण: आणखी एका व्यक्तीच्या प्रश्नाला अजून उत्तर मिळालेले नाही."),
    "ev_due_reminder": ("Reminder: send the expenses by {day}.", "आठवण: {day} पर्यंत खर्च पाठवा."),
    "ev_due_reminder_last": ("Reminder: today is the last day to send the expenses.", "आठवण: खर्च पाठवायचा आज शेवटचा दिवस आहे."),
    # rights
    "ev_access_given": ("The login {login} was given access to travel.", "{login} या लॉगिनला प्रवास विभागाचा प्रवेश दिला."),
    "ev_access_taken": ("The access of the login {login} was taken back.", "{login} या लॉगिनचा प्रवेश काढून घेतला."),
    "ev_set": ("{who} changed a setting", "{who} सेटिंग बदलली"),
    "ev_else": ("Something was changed on this trip.", "या प्रवासात काही बदल झाला."),
    # a mail: who does what next
    "ev_next_asked": ("The manager answers now. Without an answer the request closes on {day}.", "आता मॅनेजर उत्तर देतील. उत्तर न मिळाल्यास विनंती {day} ला बंद होईल."),
    "ev_next_change": ("The team changes the request and sends it again, before {day}.", "टीमने विनंती बदलून {day} च्या आधी पुन्हा पाठवायची आहे."),
    "ev_next_rejected": ("This request has ended. Nobody has to do anything.", "ही विनंती संपली. कोणालाही काही करायचे नाही."),
    "ev_next_lapsed": ("The team can make a new request.", "टीम नवीन विनंती करू शकते."),
    "ev_next_withdrawn": ("Nobody has to do anything.", "कोणालाही काही करायचे नाही."),
    "ev_next_approved": ("Accounts pays now.", "आता अकाउंट्स पैसे देईल."),
    "ev_next_open": ("The team adds the expenses and sends them by {day}.", "टीमने खर्च लिहून {day} पर्यंत पाठवायचा आहे."),
    "ev_next_sent": ("Accounts checks the expenses now.", "आता अकाउंट्स खर्च तपासेल."),
    "ev_next_fix": ("The team corrects the expenses and sends them again.", "टीमने खर्च दुरुस्त करून पुन्हा पाठवायचा आहे."),
    "ev_next_settle": ("Accounts notes how the rest of the money was settled.", "उरलेल्या पैशांचा हिशोब कसा झाला ते अकाउंट्स लिहील."),
    "ev_next_closed": ("Nobody has to do anything. The report can be opened in Shelter.", "कोणालाही काही करायचे नाही. रिपोर्ट शेल्टरमध्ये पाहता येईल."),
    "ev_next_ended": ("This request has ended. Nobody has to do anything.", "ही विनंती संपली. कोणालाही काही करायचे नाही."),
    "ev_next_days": ("The manager answers about more days now.", "आता मॅनेजर जास्त दिवसांबद्दल उत्तर देतील."),
    "ev_next_person": ("The manager answers about one more person now.", "आता मॅनेजर आणखी एका व्यक्तीबद्दल उत्तर देतील."),
    # a mail: around it
    "ev_open": ("Open the trip", "प्रवास उघडा"),
    "ev_before": ("Before this", "याआधी"),
    "ev_sign_in": ("The button asks for your Shelter username and password.", "बटण दाबल्यावर तुमचे शेल्टरचे युजरनेम आणि पासवर्ड विचारले जाईल."),
    "ev_no_reply": ("Answers are given in Shelter, with the button. A reply to this mail reaches nobody.",
                    "उत्तर शेल्टरमध्ये, बटण दाबून द्यायचे आहे. या मेलला दिलेले उत्तर कोणापर्यंतही पोहोचत नाही."),
    "ev_row_trip": ("Trip", "प्रवास"), "ev_row_place": ("City", "शहर"), "ev_row_days": ("Days", "दिवस"), "ev_row_people": ("People", "माणसे"),
    "ev_row_work": ("Work", "काम"), "ev_row_asked": ("Asked for", "मागितले"), "ev_row_approved": ("Approved", "मंजूर"),
    "ev_row_paid": ("Advance paid", "दिलेला अ‍ॅडव्हान्स"), "ev_row_spent": ("Spent", "खर्च"),
    "ev_row_back": ("To give back", "परत द्यायचे"), "ev_row_get": ("To be paid", "मिळायचे"),
}


class Said:
    """The values of one event, written out in one language."""

    def __init__(self, event, language):
        self.event, self.data, self.language = event, event.data or {}, language

    def text(self, _text, **values):
        return words.say(self.language, _text, **values)

    def rupees(self, name="amount", data=None):
        return words.rupees((data or self.data).get(name))

    def day(self, name="day", data=None):
        day = parse_date(str((data or self.data).get(name) or ""))
        return words.day_short(day, self.language) if day else ""

    def days(self):
        start, end = (parse_date(str(self.data.get(name) or "")) for name in ("start", "end"))
        return words.span(start, end, self.language) if start and end else ""

    def count(self, number):
        return self.text("day_1") if number == 1 else self.text("days_n", n=number)

    def head(self, data=None):
        return words.words(self.language).get("head_{}".format((data or self.data).get("head")), "")

    @property
    def who(self):
        return self.text("ev_by_" + self.event.role)

    @property
    def why(self):
        """The reason that was picked and the own words behind it."""
        reason, text = self.data.get("reason") or "", " ".join(str(self.data.get("text") or "").split())
        picked = "" if reason == "other" and text else words.words(self.language).get("why_" + reason, "")
        return ". ".join(part.rstrip(".") for part in (picked, text) if part)

    def because(self, sentence):
        """The sentence with its reason, if there is one."""
        why = self.why
        end = "" if why.endswith(("?", "!", "।")) else "."
        return "{}: {}{}".format(sentence, why, end) if why else sentence + "."

    def named(self, *names, **more):
        return dict({name: self.data.get(name, "") for name in names}, **more)


def _asked(said):
    name = "ev_" + said.event.what
    return said.text(name, amount=said.rupees(), days=said.days()) if float(said.data.get("amount") or 0) else said.text(name + "_none", days=said.days())


def _approved(said):
    some = float(said.data.get("amount") or 0)
    return said.text("ev_approved", who=said.who, amount=said.rupees()) if some else said.text("ev_approved_none", who=said.who)


def _taken_back(said):
    found = said.because(said.text("ev_taken_back", who=said.who))
    return found + " " + said.text("ev_taken_back_paid", amount=said.rupees("paid")) if float(said.data.get("paid") or 0) else found


def _paid(said):
    some = {name: float(said.data.get(name) or 0) for name in ("amount", "brought", "left")}
    found = [said.text("ev_paid", amount=said.rupees(), day=said.day())] if some["amount"] else []
    if some["brought"]:
        found.append(said.text("ev_paid_brought", amount=said.rupees("brought")))
    if some["left"]:
        found.append(said.because(said.text("ev_paid_left", amount=said.rupees("left"))))
    return " ".join(found)


def _struck(said):
    return said.because(said.text("ev_struck", kind=said.text("ev_kind_" + said.data["kind"]), amount=said.rupees()))


def _with_days(said):
    """More days: asked for, approved or not."""
    return said.text("ev_" + said.event.what, who=said.who, count=said.count(said.data.get("n")), days=said.days())


def _person(said):
    return said.text("ev_" + said.event.what, who=said.who, **said.named("name"))


def _day(said):
    return said.text("ev_" + said.event.what, day=said.day(), **said.named("name", "number"))


def _between(said):
    return said.text("ev_" + said.event.what, amount=said.rupees(), **said.named("giver", "receiver", "name"))


def _expense(said):
    def one(name, data):
        return said.text(name, number="B{}".format(said.data.get("n")), head=said.head(data), amount=said.rupees(data=data), day=said.day(data=data))

    found, was = one("ev_" + said.event.what, said.data), said.data.get("was")
    differs = was and any(was.get(name) != said.data.get(name) for name in ("head", "amount", "day"))
    return found + " " + one("ev_expense_was", was) if differs else found


def _sent(said):
    found = said.text("ev_" + said.event.what, amount=said.rupees(), **said.named("name"))
    return found + " " + said.text("ev_no_bill", count=said.data["no_bill"]) if said.data.get("no_bill") else found


def _fix_asked(said):
    found, numbers = said.because(said.text("ev_fix_asked", who=said.who)), said.data.get("numbers")
    return found + " " + said.text("ev_look_at", numbers=", ".join(numbers)) if numbers else found


def _checked(said):
    found, balance = [said.text("ev_checked", amount=said.rupees())], float(said.data.get("balance") or 0)
    if said.data.get("refused"):
        found.append(said.text("ev_refused", numbers=", ".join(said.data["refused"])))
    if balance:
        found.append(said.text("ev_to_give" if balance > 0 else "ev_to_get", amount=said.rupees("balance").lstrip("-")))
    return " ".join(found)


def _settled(said):
    kind, name = said.data.get("kind"), said.data.get("name")
    if kind == c.BROUGHT:
        return said.text("ev_paid_brought", amount=said.rupees())
    code = {c.BACK: "back", c.KEPT: "kept_by" if name else "kept", c.TO_STAFF: "to" if name else "to_staff"}[kind]
    return said.text("ev_settled_" + code, amount=said.rupees(), day=said.day(), name=name)


def _corrected(said):
    return said.because(said.text("ev_corrected", head=said.head(), amount=said.rupees(), **said.named("name")))


def _reminder(said):
    about = said.data.get("about")
    return said.text("ev_reminder_" + about if about in (c.DAYS, c.PERSON) else "ev_reminder")


def _plain(said):
    return said.text("ev_" + said.event.what)


def _reason(said):
    return said.because(said.text("ev_" + said.event.what, who=said.who))


def _paper(said):
    return said.text("ev_" + said.event.what, number="B{}".format(said.data.get("n")))


SENTENCES = {
    "asked": _asked, "asked_again": _asked, "withdrawn": _plain, "approved": _approved, "change_asked": _reason, "rejected": _reason,
    "lapsed": lambda said: said.text("ev_lapsed", count=said.count(said.data.get("days"))), "taken_back": _taken_back, "paid": _paid, "struck": _struck,
    "shorter": lambda said: said.text("ev_shorter", days=said.days()), "days_asked": lambda said: said.because(_with_days(said)), "days_dropped": _plain,
    "days_yes": _with_days, "days_no": lambda said: said.because(_with_days(said)), "person_asked": _person, "person_yes": _person,
    "person_no": lambda said: said.because(_person(said)), "person_off": _person, "day_on": _day, "day_off": _day, "day_moved": _day,
    "handed": _between, "handed_yes": _between, "handed_no": _between, "handed_dropped": _between, "pass_asked": _between, "passed": _between, "pass_no": _between,
    "expense_added": _expense, "expense_changed": _expense, "expense_removed": _expense, "sent": _sent, "sent_again": _sent, "sent_for": _sent, "pulled_back": _plain,
    "fix_asked": _fix_asked, "rate_typed": _between, "checked": _checked, "check_again": _reason, "settled": _settled, "kept_yes": _between, "kept_no": _between, "closed": _plain,
    "kept_back": lambda said: said.text("ev_kept_back", amount=said.rupees(), day=said.day(), **said.named("name")), "corrected": _corrected, "paper": _paper, "paper_not": _paper, "reminder": _reminder,
    "due_reminder": lambda said: said.text("ev_due_reminder_last" if said.data.get("last") else "ev_due_reminder", day=said.day()),
    "access_given": lambda said: said.text("ev_" + said.event.what, **said.named("login")),
    "access_taken": lambda said: said.text("ev_" + said.event.what, **said.named("login")),
}


def line(event, language):
    """What this event says, without the name of the manager or of accounts and without payment numbers."""
    said = Said(event, language)
    try:
        if event.what.startswith("set_"):       # rates, people away and the like: on no trip
            return said.because(said.text("ev_set", who=said.who))
        found = SENTENCES[event.what](said)
        return found + " " + said.text("ev_alone") if said.data.get("alone") else found
    except (KeyError, TypeError, ValueError):
        return said.text("ev_else")   # a code of an older version: the history must open all the same
