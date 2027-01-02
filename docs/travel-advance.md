# Travel: advances and their settlement

Ask for a trip and its advance, get the manager's answer, get paid, write down the expenses with their bills, have them checked, and
settle the rest. In simple English and Marathi, on a phone or a computer. App: `travel`, address `/travel/`, menu entry Tools > Travel.

## Who uses it

| Who | How they get in | What they can do |
| --- | --- | --- |
| Everybody on the staff list | Shelter login, tied to their entry on the staff list | Ask for a trip, see the trips they are on, write down what they paid, confirm money from a team mate |
| Whoever has the advance (at first the one who asked) | the same | Also sends the expenses, changes the days, asks for one more person |
| Managers: everybody with somebody below them on the staff list | the same | See the trips of the people below them; answer requests, more days and one more person |
| Accounts (travel access "Accounts") | the same | See every trip; after the manager approved: pay, check, settle; rates and settings; reports |
| Management (travel access "Management") | the same | Read everything; answer where nobody above the traveller can |

- **One staff list.** People, teams and managers are those of the staff appraisal (`appraisal.models.Person`). Nobody has a second entry.
- **One login.** Only the Shelter username and password open travel. A link in a mail leads to the login page and then to the trip.
- **Somebody without a login** gets one under Staff appraisal > People > Make logins. It is in the group **Appraisal only** and opens the appraisal and
  travel, nothing else of the site (`appraisal/middleware.py`). The group keeps its name; never rename or delete it.
- **Somebody who leaves**: finish their trips first if possible. Then switch the login off and mark the entry on the staff list as not active. If they still hold an advance, accounts
  sends the expenses for them ("Send for them", only while the holder cannot sign in) or passes the advance on to somebody else of the trip. Old trips stay in the reports.

`travel/access.py` is the only place that decides who may see and do what. Every page and file asks there.

## Rights of accounts and management

- Access is a right of its own (`travel.models.Access`). Being a super user gives nothing: no menu entry, no trips, no settings.
- The first logins get it on the server with `manage.py travel_access`. After that accounts give and take it in admin under **Travel access**. Nobody
  else sees that page.
- **Admin opens only for a login with Staff status.** At least one login of accounts needs it: an administrator ticks "Staff status" in the user's
  admin page before access is given, because afterwards these logins are closed to administrators. No other permission is needed. Logins of accounts without it do all of their work under Travel; only giving access is out of reach.
- The last login of accounts that can open admin cannot be taken off, because nobody could give access any more.
- A super user without access cannot change the login, the password or the email of somebody who has it, and the appraisal office makes no new password
  for them. If everybody with access is lost, mark their entries on the staff list as not active and use the command again.
- Tie every login of accounts to its entry on the staff list. Without one it only reads, because the site cannot tell which trips are its own.
- Nobody answers, pays, checks or settles a trip they are on. So at least two people of accounts need access.
- Whoever gave the approval that stands for a trip does not pay, check or settle it either, as long as somebody else of accounts with a login can. Where nobody else can, it is allowed and the
  history says so.

## A trip, step by step

| Step | Who | What happens | Shown as |
| --- | --- | --- | --- |
| Ask | Team | City, days, people, work. The advance is counted from the rates and can be changed with a reason | Waiting for manager |
| Answer | Manager | Approves, asks for a change or does not approve, with a reason | Approved, Change needed, Not approved |
| Pay | Accounts | Notes amount, day and payment number. Less than approved needs a reason; the rest can follow | On trip |
| Spend | Team | Each person writes down what they paid, during or after the trip | On trip |
| Send | Holder of the advance | From the last day on. Missing photos are shown first | Accounts is checking |
| Check | Accounts | Accepts or rejects each expense, or asks for a change | Accounts is checking, Change needed |
| Settle | Accounts | Notes what was given back, paid, or kept for the next trip | Money to settle |
| Finished | by itself | Once nothing is open. After that only new entries (corrections) with a reason | Finished |

- **The manager always answers first.** Is the manager away (Settings > People), without a login or silent for 24 hours, the next level may answer too. Above
  the top, management answers. The history says who stood in.
- **Accounts can also** ask for a change, or not approve, before the first payment, and take an approval back later. Taken back after a payment: the whole
  advance has to come back or is kept for the next trip.
- **Without an answer** a request closes after 5 days, and so does one where a change was asked for and never came. An approved trip never closes by itself.
- **Without an advance**: ask for ₹0. After the approval the expenses are added, and what is accepted is paid.
- **The last line closes the trip**, so it is shown once more before it is saved. A closed trip only gets corrections.
- **Finished checking too early**: accounts opens the check again with a reason, as long as the trip is not closed, the approval stands and no money is noted after the check. Every expense keeps its mark.
- **Kept money** belongs to the person, not to one trip. It is used in parts: for the next advance, or when Shelter has to pay at the end of a trip; what is over stays kept. If it is given back after its trip
  was closed, accounts notes that on the closed trip. This is a line of its own (`later`) that changes no sum of the trip. `money.with_left` says what is left.
- **Two people at the same moment**: whoever presses second is asked to look again. Nothing is done twice.

### Teams

One trip, one advance, one person who settles with accounts. The holder gives the others their part and writes that down; the other person says yes with one
tap. Everybody's DA is counted with their own rate and their own days. A shared expense is written down once, by whoever paid it, with everybody it was for.
For the reports it is divided equally among them. One day gives DA on one trip only; the database refuses a second one. If the holder cannot finish, accounts
passes the advance on to somebody else of the trip, who has to say yes.

### More or fewer days

There is no second advance. **Change days**: fewer days are saved at once. More days wait for the manager. Expenses for these days can be added meanwhile, DA
counts after the yes, and accounts cannot finish before the answer. One more person goes the same way.

## Bills and paper sizes

The form asks for a photo first: of the bill or, without a bill, of the UPI screenshot or the signed cash voucher. After the photo it asks whether the original paper is attached
after printing; "No" is chosen already. This is not asked for a screenshot or where only a PDF was given. Under "I cannot take a photo now" the photo can come later (the expense
says "Photo is missing", and the trip is not sent without it), or only the original paper is given. When the language is changed while an expense is written, its photos stay. When a small phone closes the page while its camera is open, the answers of a new form are there again (the photo has to be taken once more). The same holds for somebody whose sign-in ended while they asked for an advance: after signing in again the form opens with their answers, and only for the same person.

- **Photo**: turned upright, made smaller and written anew, so the place and anything else the phone put beside the picture is gone. In the report it is never cut
  or stretched. Plus and minus make it bigger or smaller, with a warning where it gets hard to read.
- **PDF**: kept as it came, offered only as a download, and a marked line in the printed report.
- **Original paper**: the person writes the expense's number (B3) on it and picks its size from four pictures. It is attached behind the short report, or pasted in the full
  report, which has an empty box with the same number.

  | Size | Box in the full report |
  | --- | --- |
  | Small, like a bus ticket | 9 x 12 cm |
  | Half page | 15 x 21 cm |
  | Full page | a sheet of its own |
  | Bigger than a page | a marked line; the paper is folded and kept behind the report |

There are two printed reports of a trip, both made from `trip_report.data` and by one template:

- **Short report** (`trip/<key>/short.pdf`), for printing: every table, every expense and every photo on few pages. Photos are as small as they can still be read (a page of a
  bill book about 90 mm wide, a till receipt 46 mm or more); very long receipts stand in parts beside each other. A size that somebody chose with plus or minus counts here
  too. Instead of boxes there is a list of the original papers, with a box to tick by hand.
- **Full report** (`trip/<key>/report.pdf`): larger, with the boxes to paste papers in. The page "Bills in the report" shows this one.

Both can be printed in black and white too: nothing is said by a colour alone, lines are dark, and grounds behind text are light. A test looks at the colours of the
style sheets. After a change, look at a page as a copier shows it: `convert page.png -colorspace Gray -threshold 50% copy.png`.

- **No bill**: marked in yellow everywhere, in the reports also with a border and a thick line at the side. A UPI screenshot or a signed cash voucher can be given instead, or nothing; accounts decides.
- The team and accounts can change sizes until the trip is finished.
- Accounts notes when a paper has come. Setting "The original of every bill has to come": for all bills, not only those that the team wants to attach. The form then picks Yes for the original and says that No is only for a bill without paper.
- Accounts is warned about the same file, a photo that looks the same, the same day and amount, and a payment number used twice.

## Mails

Each trip has one mail thread with a subject that never changes ("Advance request TR-2027-0014, Nagpur, 11 to 15 Jan"), also when the days change later. Each mail says one
thing in English and Marathi, who has to act next, and what happened before, with one button to the trip. **A reply reaches nobody**: answers are given in Shelter.
Every mail leaves from the address that all notification mails of the site leave from (`DEFAULT_FROM_EMAIL`), never from a person's.
Managers and accounts are named by their role. No bill and no payment number is in a mail.

| What happened | To | CC |
| --- | --- | --- |
| Asked, asked again, more days, one more person, request taken back by the team | Who may answer now | Accounts, everybody on the trip |
| Approved, not approved, change asked, approval taken back, answers on days and people, paid, checked, check opened again, settled, finished, corrected, kept money given back, closed without an answer | Everybody on the trip, the holder first | Manager, accounts |
| Expenses sent, sent again, or sent by accounts for somebody who cannot sign in | Accounts | Manager, everybody on the trip |

So whoever asked, everybody on the trip, the manager and accounts are on every mail. The managers of the others on the trip and whoever did it are in CC too. Small things (an expense added, money inside the team) are only in the history.

- **Which address counts** (`services/addresses.py`): the email saved on the person's Shelter login. Only where that is empty or not valid, the personal email on the staff list. The data team adds it in
  admin under Users.
- **Who has no mail id** reads that at the top of every page under Travel until there is one, and can go on with everything. Settings > People shows where each one's mail id stands (never the address) and can list
  only those without one; the page of accounts says how many they are, and names a waiting request whose manager has none, because that manager learns of it only under Travel.
- **Private addresses stay private.** An address that ends with the domain under Settings (`shelter-associates.org`) is a work address. Somebody who has only another one gets a
  copy of their own in the same thread, and nobody else sees the address. Somebody without any address is left out and reads everything under Travel.
- **Accounts** is the one address under Settings or, where that is empty, every login of accounts.
- **Sending**: right after the act, beside the page. What could not go is tried again by the job after 15 minutes, 30 minutes, 1 hour and then every 2 hours, 8 times in all. A later mail of the
  same trip waits for one that nobody has got yet.
- **One address that is missing or refused stops nobody else.** A refused address is left out and the others get the mail. Only who did not get it is tried again, with a copy of their own, so nobody gets it twice. Where the
  server refuses the whole mail without naming an address, or after three failures, everybody gets a copy of their own.
- **Mails that did not go** stand on the page of accounts for 30 days: the trip, what the mail says, whom it did not reach, how often it was tried, and **Try again**. An address that the mail server takes and sends back later is not
  known to the site: the returned mail lies in the mailbox of the notification address.
- The log holds the trip's number and how many people got a mail, no addresses.
- With `DEBUG` on, every mail goes to the `dev_redirect` address only.

## The job for failed mails and old requests

A mail goes at once, when somebody asks, answers, pays or does anything else. Nobody is reminded of anything by mail.

`travel_reminders` (`travel/jobs.py`), every 30 minutes by day through `deploy/TRAVEL_REMINDERS.sh`:

| Step | What it does |
| --- | --- |
| `close_requests` | Closes requests after 5 days and frees their days |
| `mails` | Sends again the mails that failed. What went at once is not sent a second time |
| `empty_reports` | Writes over reports that a broken download left with the PDF service |
| `removed_files` | Deletes the files of photos and expenses that were removed more than 30 days ago. Files of bills that count are never deleted |

**How soon a failed mail goes again:** at the first run that is 15 minutes or more after the failure, so mostly within 45 minutes, and then with longer pauses. Also the next act of anybody under Travel
sends what is due. A mail that fails after the last run at 21:30 goes at 7:00, or with the next act. A later mail of the same trip waits for it, so that the thread stays in order. After 8 tries it is left
to accounts, who see it with **Try again**.

**The switch for scheduled emails** (Admin > Email purposes > "All scheduled emails", key `routine_emails`, off on a new server) holds back one travel mail only: "closed without an answer". The request closes all the
same, and the team sees it under Travel. Everything that a person did is mailed, and sent again after a failure, also while the switch is off. A single step can be switched off under Admin > Job definitions.

Two runs at the same time do nothing twice: each act locks the trip and looks again.

## Rates

Travel > Settings > Rates, one by one or from Excel (take the template from the page). DA for a city and for everybody, a team or one person; fares between two cities by train, bus or car; local
travel for a day in a city. The most exact DA rate wins: the person's, then the team's, then everybody's, each for the city first. Every rate has a first day, and a trip keeps the rate it was asked with.
Without a rate nobody is stopped: the form says so, and accounts types the DA before it finishes the trip (and types it again where it was wrong). Hotels have no rate and no limit.

## Settings

Travel > Settings, for accounts: hours until the next level may answer too, days until a request closes, working days for the expenses, Saturday as a working day, how much DA the first and the last day give, whether a new advance
may be asked for while an old one is open, whether every original has to come, how long before a trip money may have been spent, the address of accounts, the domain of work addresses, and where trips start.
Also there: cities, work with its project and donor, and days on which a manager is away.

## Reports

For accounts and management, on screen and as Excel: a person, a city, a project, a donor, months; each trip and expense; the eight types; team trips; advances not settled; money to give back or pay; no bill or rejected;
papers that have not come; money kept for a next trip; and rows for Tally, with debit and credit: what was
spent goes from the ledger "Travel advance" to its type, a payment from Bank or Cash to "Travel advance". All rows together leave there what is still open. Once a month accounts picks the month and "Only trips closed in these dates"; the reference of a row never changes, so a row that was entered before is found again.
"Advances not settled" and the kept money can be asked **as on** an earlier day, for example 31 March: every line of money counts on its own day; a trip whose check was finished by then counts with its open balance, any other with the whole advance. A person's total is their own DA and an equal part of what was spent for them, so nothing is counted twice. Each trip has a PDF with its bills and an Excel
in the layout of the old settlement sheet.

## Setting up a server

1. **Before the merge**, on the live site: tie the logins that people already use to their entries (Staff appraisal > People > the person, or the column Site username in Excel). Who reports to whom has to be right too,
   because it decides who answers.
2. `python manage.py makemigrations appraisal travel && python manage.py migrate appraisal && python manage.py migrate travel`
3. In the deploy menu: `travel-setup` (the rules and 12 cities with their Marathi names), `notification-config` (the job) and `menu-seed` (the menu entry). All are safe to run again.
4. Once: `python manage.py travel_access <login> <login> --management <login>`. It refuses while an active login works for accounts. **Before it**, tick
   "Staff status" for at least one of them and fill in their mail ids (admin > Users): afterwards only accounts can change these logins, also no super user.
5. **nginx**: `deploy/nginx/prod.conf` and `uat.conf` deny `/media/travel_...`. Install the site file (`deploy/nginx/install.sh prod`, then with `--apply`, then reload) **before the first bill is uploaded**. Without the rule anybody who
   has the address of a photo could open it without signing in.
6. **Cron**: `*/30 7-21 * * * bash /srv/Shelter/deploy/TRAVEL_REMINDERS.sh`
7. The switch for scheduled emails may stay as it is (see above). It also starts every other scheduled email of the site.
8. `BASE_APP_URL` must be the public address of the site, because the button in the mails uses it. `DEFAULT_FROM_EMAIL` in `local_settings.py` is the address the mails leave from.
   `EMAIL_TIMEOUT` is 30 seconds unless `local_settings.py` says otherwise, so a mail server that does not answer holds nothing for long. Look at Settings > People for who has no mail id yet.
9. The report needs the PDF service: `PDF_SERVICE_URL`, `PDF_FETCH_URL` and `PDF_SECRET_KEY`.
10. Advances that are open in the old sheet: whoever has the money asks for the trip with its true days (how far back is set under Settings > Rules), the manager approves, accounts notes the payment with its real date.
11. Accounts fills in the rates from Excel, the work with its projects and donors, and looks through the settings.
12. Make logins for those who have none. Try one trip of two people from the request to the end before everybody starts.

Bills lie under `media/travel_bills`, about 300 KB a photo: 50 trips a month with 10 bills each take about 2 GB a year. Check the free space, and put the folder into
the backup. On a full disk an expense with a photo is not saved, and the phone keeps it.

To try it on an empty test database with `DEBUG` on: `python manage.py seed_travel --example --password <password>` adds made-up people, rates and trips in every state. Nobody is mailed.

## Privacy

- Bill photos and PDFs open only through a page that asks whether the viewer may open that trip. Their names are random. A removed photo opens for nobody, and its file is deleted after 30 days.
- No bank account number is stored, and the site pays nobody: accounts pays as before and notes it.
- A trip that somebody may not open answers like one that does not exist.
- `shelter/middleware.py` masks every posted or asked value under `/travel/` in the request log.
- The history says who did something by role. Accounts also sees the login.
- The PDF service keeps what it makes, so each report is written over with an empty page straight after the download.

## Where things are

| File | What |
| --- | --- |
| `services/trips.py`, `expenses.py`, `settling.py` | Every change to a trip. They lock the trip first |
| `services/money.py` | Every sum |
| `services/history.py`, `words_events.py` | One line for every act, and its sentence |
| `services/mail.py`, `addresses.py` | Who gets a mail, whose address counts, and sending |
| `services/layout.py`, `trip_report.py` | The pages of the two reports |
| `words*.py` | All texts, English and Marathi |

Tests: `python manage.py test travel --settings=shelter.test_settings`. `tests/test_example.py` is the made-up trip of the plan with its sums; `tests/test_words.py` finds a text without Marathi, a refusal without words and an
event without a sentence.
