"""The fixed lists of the travel app. Words that people read are in travel/words*.py, keyed by these codes."""

from decimal import Decimal

ZERO = Decimal("0.00")
MOST = Decimal("9999999.99")

# What a travel access row gives (travel.Access). Everybody on the staff list uses their own trips without one.
ACCOUNTS, MANAGEMENT = "accounts", "management"
ACCESS_LEVELS = ((ACCOUNTS, "Accounts: pays, checks and settles, sets the rates"),
                 (MANAGEMENT, "Management: reads everything, and answers where nobody above the traveller can"))

# Who did something, in mails, history and reports: never a name.
TEAM, MANAGER, SYSTEM = "team", "manager", "system"
ROLES = ((TEAM, "Team"), (MANAGER, "Manager"), (ACCOUNTS, "Accounts"), (MANAGEMENT, "Management"), (SYSTEM, "System"))

# ---------------------------------------------------------------- a trip
ASKED = "asked"          # the manager has to answer
CHANGE = "change"        # the request is back with the team
REJECTED = "rejected"
LAPSED = "lapsed"        # nobody answered for five days
WITHDRAWN = "withdrawn"  # by the team, before an answer
APPROVED = "approved"    # accounts has to pay
OPEN = "open"            # paid, or nothing was asked for: expenses are added
SENT = "sent"            # accounts is checking the expenses
FIX = "fix"              # the expenses are back with the team
SETTLE = "settle"        # checked; money has to go back or be paid
CLOSED = "closed"
ENDED = "ended"          # the approval was taken back before any payment

STATES = ((ASKED, "Waiting for manager"), (CHANGE, "Change needed"), (REJECTED, "Not approved"), (LAPSED, "Closed without an answer"),
          (WITHDRAWN, "Taken back by the team"), (APPROVED, "Approved"), (OPEN, "On trip"), (SENT, "Accounts is checking"),
          (FIX, "Change needed"), (SETTLE, "Money to settle"), (CLOSED, "Finished"), (ENDED, "Approval taken back"))
REQUEST = (ASKED, CHANGE)                       # before the approval
DEAD = (REJECTED, LAPSED, WITHDRAWN, ENDED)     # nothing came of it: no money, no days
WRITING = (APPROVED, OPEN, FIX)                 # the team adds and changes expenses and days
RUNNING = (APPROVED, OPEN, SENT, FIX)           # approved, and accounts has not finished
LIVE = REQUEST + RUNNING + (SETTLE,)            # a day on such a trip is taken
DONE = (SETTLE, CLOSED)                         # accounts has finished checking

# ---------------------------------------------------------------- days and people of a trip
COUNTS, WAITING, NOT_APPROVED, OFF = "counts", "waiting", "no", "off"
DAY_STATES = ((COUNTS, "Counted"), (WAITING, "Waiting for the manager"), (NOT_APPROVED, "Not approved"), (OFF, "Taken out"))
IN, LEFT = "in", "left"
TRAVELLER_STATES = ((IN, "On the trip"), (WAITING, "Waiting for the manager"), (NOT_APPROVED, "Not approved"), (LEFT, "Taken off"))

DAYS, PERSON = "days", "person"
EXTRA_KINDS = ((DAYS, "More days"), (PERSON, "One more person"))
YES, NO, DROPPED = "yes", "no", "dropped"
EXTRA_STATES = ((WAITING, "Waiting"), (YES, "Approved"), (NO, "Not approved"), (DROPPED, "Taken back by the team"))

# ---------------------------------------------------------------- expenses: the eight types of the settlement sheet
FARE, LOCAL, PRINT, DA, POST, POWER, HOTEL, OTHER = "fare", "local", "print", "da", "post", "power", "hotel", "other"
HEADS = ((FARE, "Flight / Train / Bus"), (LOCAL, "Local travel / cab / other"), (PRINT, "Print / Stationery"), (DA, "Daily allowance"),
         (POST, "Courier / postage / internet"), (POWER, "Electricity"), (HOTEL, "Hotel / Stay"), (OTHER, "Miscellaneous / other"))
HEAD_NAMES = dict(HEADS)
EXPENSE_HEADS = tuple(code for code, _ in HEADS if code != DA)   # DA is counted from the days, never typed
# What it was, offered as buttons: head -> codes (words "what_<code>").
WHATS = {FARE: ("going", "coming"), LOCAL: ("to_hotel", "to_work", "to_station"), HOTEL: ("room",), PRINT: ("maps", "forms"),
         POST: ("internet", "parcel"), POWER: ("light",), OTHER: ("paint", "tea")}
MODES = (("train", "Train"), ("bus", "Bus"), ("car", "Car"), ("flight", "Flight"), ("auto", "Auto, taxi"))

UPI, CASH, BANK = "upi", "cash", "bank"
PAY_WAYS = ((UPI, "UPI"), (CASH, "Cash"))
PHOTO, PASTE, BOTH, NOTHING = "photo", "paste", "both", "none"
GIVES = ((PHOTO, "Photo"), (PASTE, "Paste the paper"), (BOTH, "Both"), (NOTHING, "Nothing"))
SHOT, VOUCHER = "shot", "voucher"
PROOFS = ((SHOT, "UPI screenshot"), (VOUCHER, "Signed cash voucher"))   # only where there is no bill

# The size of a paper that is pasted: millimetres inside the box. "full" gets a sheet of its own, "bigger" only a marked line.
SMALL, HALF, FULL, BIGGER = "small", "half", "full", "bigger"
PAPERS = ((SMALL, "Small, like a bus ticket"), (HALF, "Half page"), (FULL, "Full page"), (BIGGER, "Bigger than a page"))
PAPER_MM = {SMALL: (90, 120), HALF: (150, 212)}
PAPER_GUESS = {FARE: SMALL, LOCAL: SMALL, PRINT: HALF, POST: SMALL, POWER: FULL, HOTEL: HALF, OTHER: SMALL}
# Plus and minus step through these parts of the biggest picture that fits on a page. None: fitted by itself.
PHOTO_SIZES = (.25, .35, .45, .6, .8, 1.0)

NEW, ACCEPTED, REFUSED = "new", "accepted", "rejected"
CHECK_STATES = ((NEW, "Not checked"), (ACCEPTED, "Accepted"), (REFUSED, "Rejected"))

# ---------------------------------------------------------------- money between Shelter and the team
ADVANCE, BROUGHT, BACK, KEPT, TO_STAFF, LATER = "advance", "brought", "back", "kept", "to_staff", "later"
MONEY_KINDS = ((ADVANCE, "Advance paid"), (BROUGHT, "Kept from an earlier trip"), (BACK, "Given back"), (KEPT, "Kept for the next trip"),
               (TO_STAFF, "Paid to staff"), (LATER, "Kept money given back after the trip was closed"))
USES = (BROUGHT, LATER)                         # lines that take something from money that was kept (Money.source)
MONEY_WAYS = ((BANK, "Bank"), (UPI, "UPI"), (CASH, "Cash"))

# ---------------------------------------------------------------- rates
RATE_KINDS = ((DA, "Daily allowance"), (FARE, "Fare between cities"), (LOCAL, "Local travel for a day"))

# Reasons offered as buttons (words "why_<code>"). "other" always asks for a few words.
ASK_REASONS = ("more_travel", "buy", "need_less", "other")
NO_REASONS = ("too_high", "dates", "cancelled", "old_open", "other")
BILL_REASONS = ("not_clear", "not_this_trip", "no_match", "wrong_name", "old_bill", "other")
LONGER_REASONS = ("not_finished", "no_ticket", "asked_to_stay", "other")
PAY_REASONS = ("part_now", "less_needed", "other")
ALL_REASONS = tuple(sorted(set(ASK_REASONS + NO_REASONS + BILL_REASONS + LONGER_REASONS + PAY_REASONS)))
MOST_DAYS = 60
MOST_PEOPLE = 30
MOST_FILES = 8
