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
- **Somebody who leaves**: switch the login off and mark the entry on the staff list as not active. Old trips stay in the reports.

`travel/access.py` is the only place that decides who may see and do what. Every page and file asks there.

## Rights of accounts and management

- Access is a right of its own (`travel.models.Access`). Being a super user gives nothing: no menu entry, no trips, no settings.
- The first logins get it on the server with `manage.py travel_access`. After that accounts give and take it in admin under **Travel access**. Nobody
  else sees that page.
- **Admin opens only for a login with Staff status.** At least one login of accounts needs it: an administrator ticks "Staff status" in the user's
  admin page. No other permission is needed. Logins of accounts without it do all of their work under Travel; only giving access is out of reach.
- The last login of accounts that can open admin cannot be taken off, because nobody could give access any more.
- A super user without access cannot change the login, the password or the email of somebody who has it, and the appraisal office makes no new password
  for them. If everybody with access is lost, switch those logins off and use the command again.
- Tie every login of accounts to its entry on the staff list. Without one it only reads, because the site cannot tell which trips are its own.
- Nobody answers, pays, checks or settles a trip they are on. So at least two people of accounts need access.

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

- **Photo**: turned upright, made smaller and written anew, so the place and anything else the phone put beside the picture is gone. In the report it is never cut
  or stretched. Plus and minus make it bigger or smaller, with a warning where it gets hard to read.
- **PDF**: kept as it came, offered only as a download, and a marked line in the printed report.
- **Paper to paste**: the person writes the expense's number (B3) on it and picks its size from four pictures. The report then has an empty box with the same number.

  | Size | Box in the report |
  | --- | --- |
  | Small, like a bus ticket | 9 x 12 cm |
  | Half page | 15 x 21 cm |
  | Full page | a sheet of its own |
  | Bigger than a page | a marked line; the paper is folded and kept behind the report |

- **No bill**: marked in yellow everywhere. A UPI screenshot or a signed cash voucher can be given instead, or nothing; accounts decides.
- The team and accounts can change sizes until the trip is finished.
- Accounts notes when a paper has come. Setting "The original of every bill has to come": for all bills, not only the pasted ones.
- Accounts is warned about the same file, a photo that looks the same, the same day and amount, and a payment number used twice.

## Mails

Each trip has one mail thread with a subject that never changes ("Advance request TR-2027-0014, Nagpur, 11 to 15 Jan"), also when the days change later. Each mail says one
thing in English and Marathi, who has to act next, and what happened before, with one button to the trip. **A reply changes nothing**: answering is done in Shelter.
Managers and accounts are named by their role. No bill and no payment number is in a mail.

| What happened | To | CC |
| --- | --- | --- |
| Asked, asked again, more days, one more person, request taken back by the team | Who may answer now | Accounts, everybody on the trip |
| Approved, not approved, change asked, approval taken back, answers on days and people, paid, checked, settled, finished, corrected, closed without an answer | Everybody on the trip, the holder first | Manager, accounts |
| Expenses sent, or sent again | Accounts | Manager, everybody on the trip |
| Reminder to answer | Who may answer now, the next level too | Everybody on the trip |
| Reminder about the expenses | Holder | Manager |

The managers of the others on the trip and whoever did it are in CC too, except on reminders. Small things (an expense added, money inside the team) are only in the history.

- **Private addresses stay private.** An address that ends with the domain under Settings (`shelter-associates.org`) is a work address. Somebody who has only another one gets a
  copy of their own in the same thread, and nobody else sees the address. Somebody without any address is left out and reads everything under Travel.
- **Accounts** is the one address under Settings or, where that is empty, every login of accounts with a work address.
- **Sending**: right after the act, beside the page. What could not go is tried again by the job after 15 minutes, 30 minutes, 1 hour and then every 2 hours, 8 times in all. A later mail of the
  same trip waits for the earlier one. Accounts sees what did not go. If one private copy fails after the others have left, it is only noted, so that nobody gets the rest twice.
- The log holds the trip's number and how many people got a mail, no addresses.
- With `DEBUG` on, every mail goes to the `dev_redirect` address only.

## Reminders and the job

`travel_reminders` (`travel/jobs.py`), every 30 minutes by day through `deploy/TRAVEL_REMINDERS.sh`:

| Step | What it does |
| --- | --- |
| `close_requests` | Closes requests after 5 days and frees their days |
| `remind_to_answer` | Once for each request, question about more days or one more person: after 24 hours |
| `remind_expenses` | The holder, on the day of return and on the last day (3 working days later), from 9 o'clock. Overdue trips are listed on the pages; nobody is mailed daily |
| `mails` | Sends what still waits |
| `empty_reports` | Writes over reports that a broken download left with the PDF service |

**The switch for scheduled emails** (Admin > Email purposes > "All scheduled emails", key `routine_emails`) also holds these reminders and the mail "closed without an answer". It is **off** on a
new server. While it is off nobody is reminded, requests still close, and the next level may still answer after 24 hours. Mails about what a person did always go. A single step can be switched off under Admin > Job
definitions.

Two runs at the same time do nothing twice: each act locks the trip and looks again.

## Rates

Travel > Settings > Rates, one by one or from Excel (take the template from the page). DA for a city and for everybody, a team or one person; fares between two cities by train, bus or car; local
travel for a day in a city. The most exact DA rate wins: the person's, then the team's, then everybody's, each for the city first. Every rate has a first day, and a trip keeps the rate it was asked with.
Without a rate nobody is stopped: the form says so, and accounts types the DA before it finishes the trip. Hotels have no rate and no limit.

## Settings

Travel > Settings, for accounts: hours until the reminder, days until a request closes, working days for the expenses, Saturday as a working day, how much DA the first and the last day give, whether a new advance
may be asked for while an old one is open, whether every original has to come, how long before a trip money may have been spent, the address of accounts, the domain of work addresses, and where trips start.
Also there: cities, work with its project and donor, and days on which a manager is away.

## Reports

For accounts and management, on screen and as Excel: a person, a city, a project, a donor, months; each trip and expense; the eight types; team trips; advances not settled; money to give back or pay; no bill or rejected;
papers that have not come; money kept for a next trip; and rows for Tally. A person's total is their own DA and an equal part of what was spent for them, so nothing is counted twice. Each trip has a PDF with its bills and an Excel
in the layout of the old settlement sheet.

## Setting up a server

1. **Before the merge**, on the live site: tie the logins that people already use to their entries (Staff appraisal > People > the person, or the column Site username in Excel). Who reports to whom has to be right too,
   because it decides who answers.
2. `python manage.py makemigrations appraisal travel && python manage.py migrate appraisal && python manage.py migrate travel`
3. In the deploy menu: `travel-setup` (the rules and 12 cities with their Marathi names), `notification-config` (the job) and `menu-seed` (the menu entry). All are safe to run again.
4. Once: `python manage.py travel_access <login> <login> --management <login>`. It refuses while an active login works for accounts. Give one of accounts Staff status.
5. **nginx**: `deploy/nginx/prod.conf` and `uat.conf` deny `/media/travel_...`. Install the site file (`deploy/nginx/install.sh prod`, then with `--apply`, then reload) **before the first bill is uploaded**. Without the rule anybody who
   has the address of a photo could open it without signing in.
6. **Cron**: `*/30 7-21 * * * bash /srv/Shelter/deploy/TRAVEL_REMINDERS.sh`
7. Switch on the scheduled emails if reminders should go out (see above).
8. `BASE_APP_URL` must be the public address of the site, because the button in the mails uses it. `EMAIL_TIMEOUT` (for example 30) keeps a mail server that does not answer from holding a mail for long.
9. The report needs the PDF service: `PDF_SERVICE_URL`, `PDF_FETCH_URL` and `PDF_SECRET_KEY`.
10. Accounts fills in the rates from Excel, the work with its projects and donors, and looks through the settings.
11. Make logins for those who have none. Try one trip of two people from the request to the end before everybody starts.

Bills lie under `media/travel_bills`, about 300 KB a photo. Check the free space, and put the folder into the backup.

To try it on an empty test database with `DEBUG` on: `python manage.py seed_travel --example --password <password>` adds made-up people, rates and trips in every state. Nobody is mailed.

## Privacy

- Bill photos and PDFs open only through a page that asks whether the viewer may open that trip. Their names are random. A removed photo opens for nobody.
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
| `services/mail.py` | Who gets a mail, and sending |
| `services/layout.py`, `trip_report.py` | The pages of the report |
| `words*.py` | All texts, English and Marathi |

Tests: `python manage.py test travel --settings=shelter.test_settings`. `tests/test_example.py` is the made-up trip of the plan with its sums; `tests/test_words.py` finds a text without Marathi, a refusal without words and an
event without a sentence.
