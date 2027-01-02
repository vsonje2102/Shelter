"""The printed report: the same sums as everywhere, a clear mark while it is not checked, roles instead of names, and no copy left
with the PDF service."""

import re
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from appraisal.tests.test_report import MADE, Service
from travel import constants as c
from travel import words
from travel.models import Money, PdfToEmpty, Rate, Setup
from travel.services import expenses, layout, pdf, settling, trip_report, trips
from travel.services.money import totals
from travel.tests.support import ONE, Case, photo


def text_of(html):
    """What a reader sees, in one line."""
    body = re.sub(r"<[^>]*>", " ", html.partition("</style>")[2])
    return " ".join(body.replace("&nbsp;", " ").replace("&#39;", "'").replace("&amp;", "&").split())


class ReportCase(Case):
    def service(self, **more):
        service = Service(**more)
        for name in ("post", "get"):
            patch = mock.patch("appraisal.services.pdf.requests." + name, getattr(service, name))
            patch.start()
            self.addCleanup(patch.stop)
        return service

    def read(self, trip):
        """The facts and the text of the full report. Whatever it says of them, the short one has to say as well."""
        trip = self.fresh(trip)
        text, short = [text_of(trip_report.html(trip, short)) for short in (False, True)]
        tables = text.partition(" Bills A box with")[0].partition(" Full page for the original")[0]
        tables, short = [{word.strip(",.") for word in part.split()} for part in (tables, short)]
        self.assertEqual(tables - short, set(), "nothing is left out of the short report")
        return trip_report.data(trip), text


class ContentTest(ReportCase):
    def test_a_closed_trip_has_the_sums_of_the_trip(self):
        trip = self.paid()
        self.spend(trip, amount=2200, head=c.FARE, what="going", mode="train")
        self.spend(trip, by="rohit", amount=700, pay=c.CASH, has_bill=False, proof=c.VOUCHER, give=c.PASTE, paper=c.HALF, note="The auto had no meter")
        self.spend(trip, amount=150, head=c.OTHER, what="", what_text="Snacks", people=["kavya"])
        row = trips.hand_over(self.as_("kavya"), trip, self.people["kavya"], self.people["rohit"], 2700)
        trips.answer_handover(self.as_("rohit"), trip, row.pk, True)
        trip = self.checked(self.sent(trip), refuse=(3,))
        found = totals(trip)
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, found.balance, self.today, c.UPI, "U7")
        report, text = self.read(trip)
        self.assertEqual((report["paid"], report["spent"], report["balance"], report["mark"]), (found.paid, found.spent, found.balance, ""))
        self.assertEqual(sum(amount for _, amount in report["types"]), found.spent)
        self.assertEqual(report["claimed"] - report["refused"] + report["da"], found.spent)
        self.assertEqual([(line["name"], line["hand"], line["due"]) for line in report["team"]], [("Kavya Example", 13300, 4400), ("Rohit Example", 2700, 2700)])
        for part in ("Pune to Nagpur, train", "B3, Snacks. Not for this trip.", "No bill 1 of 3 expenses: B2", "The auto had no meter", "was given back by UPI", "Checked by", "Authorised signatory",
                     "Kavya Example gave ₹2,700 to Rohit Example, and both confirmed it", "Paste the original voucher here", words.rupees(found.spent)):
            self.assertIn(part, text)
        self.assertNotIn("Not checked yet", text)
        self.assertNotIn("Money between Shelter", text, "one payment and one that settles are told in a sentence")

    def test_half_days_are_explained(self):
        """Three days of DA on a trip of four: the report says which ones gave less."""
        Setup.objects.create(edge_day=50)
        trip = self.paid(others=())
        report, text = self.read(trip)
        self.assertEqual(report["travellers"][0]["days"], "3")
        self.assertIn("{} and {} at 50%".format(words.day_short(trip.start), words.day_short(trip.end)), text)

    def test_while_it_is_checked_every_page_says_so_and_only_the_staff_signs(self):
        trip = self.paid()
        self.spend(trip, give=c.BOTH, paper=c.FULL)
        trip = self.sent(trip)
        html = trip_report.html(trip)
        self.assertIn('@top-center { content: "Not checked yet"', html)
        text = text_of(html)
        self.assertEqual(text.count("Not checked yet"), 2, "on the first page and on the sheet for the paper, which have no head")
        self.assertIn("Signature of staff", text)
        for part in ("Checked by", "Authorised signatory Every", "Spent and accepted", "Accepted in total"):
            self.assertNotIn(part, text)
        trip = self.checked(trip)
        self.assertNotIn("Not checked yet", trip_report.html(trip))

    def test_an_approval_that_was_taken_back(self):
        trip = self.paid()
        self.spend(trip, amount=800)
        trip = trips.take_back(self.as_("deepak"), self.fresh(trip), self.fresh(trip).version, "cancelled")
        self.assertIsNone(trip.sent_at)
        self.assertTrue(trip_report.ready(trip))
        report, text = self.read(trip)
        self.assertEqual((report["spent"], report["balance"], report["mark"]), (0, 16000, "Approval taken back"))
        self.assertIn("The whole advance comes back", text)
        self.assertIn("₹16,000 still has to be given back.", text)
        self.assertNotIn("Accepted in total", text)

    def test_no_advance_no_rate_and_nothing_spent(self):
        Rate.objects.all().delete()
        trip = self.approved(amount=0, others=())
        trip = expenses.send(self.as_("kavya"), trip, trip.version)
        report, text = self.read(trip)
        self.assertEqual((report["paid"], report["expenses"], report["pages"] if "pages" in report else []), (0, [], []))
        for part in ("No advance", "No rate yet", "Accounts has no daily allowance rate for Kavya Example yet", "Settled by", "Nothing to give or pay", "Nobody"):
            self.assertIn(part, text)

    def test_payments_that_were_struck_out_and_money_from_and_for_other_trips(self):
        old = self.checked(days=2, start=self.today - ONE * 30, others=(), amount=3000)
        settling.settle(self.as_("gauri"), old, old.version, c.KEPT, totals(old).open, self.today)
        kept = Money.objects.get(kind=c.KEPT)
        trip = self.approved()
        trip = trips.pay(self.as_("gauri"), trip, trip.version, 5000, self.today, c.BANK, "N1", "part_now", use=[kept.pk])
        trip = trips.pay(self.as_("gauri"), trip, trip.version, 999, self.today, c.UPI, "WRONG", "part_now")
        trip = trips.strike(self.as_("gauri"), trip, trip.version, trip.money.get(amount=999).pk, "Typed twice")
        trip = trips.pay(self.as_("gauri"), trip, trip.version, 4000, self.today, c.UPI, "U2", "less_needed")
        trip = self.checked(self.sent(trip))
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.KEPT, 500, self.today, person=self.people["rohit"])
        report, text = self.read(trip)
        self.assertEqual([row["amount"] for row in report["money"]], [kept.amount, 5000, 4000, 500])
        for part in ("Kept by Kavya Example from " + old.number, "Kept by Rohit Example for the next trip, waits for a yes of Rohit Example", "3 parts"):
            self.assertIn(part, text)
        self.assertNotIn("WRONG", text)
        self.assertIn("Typed twice", " ".join(what for what, _, _ in report["history"]))
        self.assertIn("used on " + trip.number, self.read(old)[1])

    def test_days_and_people_that_changed(self):
        trip = self.paid(days=4, start=self.today - ONE * 6)
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, trip.end + ONE, "not_finished")
        trip = trips.answer_extra(self.as_("deepak"), trip, trip.version, extra.pk, True)
        trip = trips.set_day(self.as_("rohit"), trip, self.people["rohit"], trip.end, False)
        self.assertIn("5 days, 1 added and approved", self.read(trip)[1])
        self.assertEqual(self.read(trip)[0]["changes"], [], "one that was approved is said beside the days")
        trip, extra = trips.change_days(self.as_("kavya"), trip, trip.version, trip.start, trip.end + ONE, "other", "ट्रेन रद्द झाली")
        trip = trips.answer_extra(self.as_("deepak"), trip, trip.version, extra.pk, False, "too_high")
        self.spend(trip, amount=90, day=trip.end + ONE, people=["kavya"])
        self.spend(trip, amount=60, day=trip.start - ONE * 3, head=c.PRINT)
        trip = trips.add_person(self.as_("kavya"), self.fresh(trip), self.fresh(trip).version, self.people["meena"])
        report, text = self.read(trip)
        notes = {line["name"]: line["note"] for line in report["travellers"]}
        late = words.day_short(trip.end + ONE)
        self.assertEqual(notes["Kavya Example"], late + " not approved")
        self.assertEqual(notes["Rohit Example"], "{}, {} not approved".format(words.span(trip.start, trip.end - ONE), late))
        self.assertEqual([row["answer"] for row in report["changes"]], ["Approved", "Not approved", "Not answered yet"])
        for part in ("ट्रेन रद्द झाली", "Amount is too high", "Before the trip B2 on", "Day not approved B1 on", "One more person, Meena Example"):
            self.assertIn(part, text)

    def test_corrections_have_their_own_table(self):
        trip = self.checked()
        left = totals(trip).open
        trip = settling.settle(self.as_("gauri"), trip, trip.version, c.BACK, left, self.today, c.CASH)
        settling.correct(self.as_("gauri"), trip, self.people["rohit"], c.HOTEL, "-250.50", self.today, "The hotel gave money back", c.UPI, "R1")
        report, text = self.read(trip)
        self.assertEqual(float(report["corrected"]), float(report["spent"]) - 250.5)
        self.assertIn("-₹250.50", text)
        self.assertIn("The hotel gave money back", text)

    def test_roles_not_names_and_nothing_for_accounts_only(self):
        text = self.read(self.checked())[1]
        for name in ("Deepak Example", "Gauri Example", "gauri", "deepak", "N1"):
            self.assertNotIn(name, text.replace("N1 ", "") if name == "N1" else text)
        self.assertIn("Manager", text)

    def test_what_people_typed_is_text_and_nothing_else(self):
        self.people["rohit"].name = "रोहित <b>उदाहरण</b>"
        self.people["rohit"].save()
        trip = self.paid(purpose='<img src=x onerror="alert(1)"> वस्ती सर्वेक्षण')
        self.spend(trip, head=c.OTHER, what="", what_text="<script>alert(1)</script>", note="A & B < C")
        html = trip_report.html(self.sent(trip))
        for part in ("<script", "<img src=x", "<b>उदाहरण"):
            self.assertNotIn(part, html)
        self.assertIn("रोहित &lt;b&gt;उदाहरण", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)

    def test_two_people_with_one_first_name_are_told_apart(self):
        self.people["rohit"].name = "Kavya Sample"
        self.people["rohit"].save()
        trip = self.paid()
        self.spend(trip, by="rohit", people=["rohit"])
        row = self.read(trip)[0]["expenses"][0]
        self.assertEqual((row["payer"], row["whom"]), ("Kavya Sample", "Kavya Sample"))


class ShortReportTest(ReportCase):
    def trip_with_every_kind(self):
        trip = self.paid()
        self.spend(trip, amount=1, photos=[photo(1600, 600), photo(300, 2600)], give=c.BOTH, paper=c.SMALL)
        self.spend(trip, amount=2, give=c.PASTE, paper=c.FULL, has_bill=False, proof=c.VOUCHER)
        self.spend(trip, amount=3, give=c.PASTE, paper=c.BIGGER)
        self.spend(trip, amount=4, give=c.NOTHING, has_bill=False)
        self.spend(trip, amount=5, photos=[SimpleUploadedFile("Hotel bill.pdf", b"%PDF-1.4 x"), photo(900, 1200)])
        self.spend(trip, amount=6, head=c.HOTEL, give=c.BOTH, paper=c.HALF)
        return trip

    def test_every_file_is_in_both_reports_and_every_paper_in_the_list(self):
        trip = self.fresh(self.trip_with_every_kind())
        full, short = trip_report.html(trip), trip_report.html(trip, True)
        self.assertEqual(full.count('src="data:image/jpeg'), 5, "the long one stands there in two parts")
        self.assertEqual(short.count('src="data:image/jpeg'), 6, "and here in three, beside each other")
        for html in (full, short):
            self.assertIn("PDF kept in Shelter: Hotel bill.pdf", text_of(html))
        text = text_of(short)
        papers = text.partition("Originals attached behind this report")[2].partition("Write the number on each paper")[0]
        for part in ("B1", "Small", "B2", "Voucher: ", "No bill", "Full page", "B3", "Bigger than a page", "B6", "Half page", "Attached"):
            self.assertIn(part, papers)
        for label in ("B4", "B5"):
            self.assertNotIn(label, papers)
        self.assertEqual(short.count('<td class="tick">'), 4)
        self.assertIn("No photo and no paper: B4.", text)
        for part in ("Paste the", 'class="c paste', 'class="sheet"'):
            self.assertNotIn(part, short)

    def test_a_trip_without_papers_has_no_list(self):
        trip = self.sent()
        text = text_of(trip_report.html(trip, True))
        self.assertNotIn("Originals attached", text)
        self.assertIn("Not checked yet", text)

    def test_many_people_and_expenses(self):
        """More rows than a page holds: the tables beside each other become tables of their own."""
        from appraisal.models import Person

        trip = self.paid()
        for number in range(13):
            person = Person.objects.create(name="Person{} Example".format(number), team=self.people["kavya"].team, boss=self.people["deepak"])
            trip.travellers.create(person=person, state=c.IN)
        for number in range(40):
            self.spend(trip, amount=number + 1, people=["kavya"], photos=[photo(600, 800 + number)])
        _, text = self.read(trip)
        self.assertNotIn('<table class="beside">', trip_report.html(self.fresh(trip), True))
        self.assertIn("B40", text)


class BlackAndWhiteTest(SimpleTestCase):
    """Reports are often printed or copied in black and white: a line has to stay a line there, and text has to stay on its ground."""

    def light(self, color):
        red, green, blue = [int(color[place:place + 2], 16) if len(color) == 7 else int(color[place // 2 + 1] * 2, 16) for place in (1, 3, 5)]
        return (.299 * red + .587 * green + .114 * blue) / 255

    def test_lines_are_dark_and_grounds_are_light_or_dark(self):
        css = re.sub(r"/\*.*?\*/", "", "".join(render_to_string("travel/report/" + name, {"mark": "x"}) for name in ("style.css", "short.css")), flags=re.S)
        seen = 0
        for rule in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            for name, value in re.findall(r"([\w-]+):\s*([^;]+)", rule[1]):
                for color in re.findall(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", value):
                    seen += 1
                    if color in ("#F5C518", "#8FB8EE"):       # only for decoration: beside each of them is a dark line, or a word
                        self.assertTrue(name.startswith("border") or "gradient" in value or ".number" in rule[0], (rule[0], name))
                    elif name.startswith("border"):
                        self.assertLess(self.light(color), .46, rule)
                    elif name.startswith("background"):
                        self.assertFalse(.35 < self.light(color) < .85, rule)
                    elif name == "color":
                        self.assertFalse(.35 < self.light(color) < .9, rule)
        self.assertGreater(seen, 40)

    def test_what_counts_is_said_in_words_and_with_a_border(self):
        css = render_to_string("travel/report/style.css", {})
        for name in (r"\.tag", r"\.no-tag", r"\.figure\.blue"):
            self.assertRegex(css, name + r" \{[^}]*border: [\d.]+mm solid #2f2f2f")
        self.assertRegex(css, r"\.cut \{[^}]*border: [\d.]+mm dashed #3d3d3d")
        self.assertRegex(css, r"\.struck \{ text-decoration: line-through")


class BillsTest(ReportCase):
    def test_every_bill_stands_in_the_report(self):
        trip = self.paid()
        self.spend(trip, amount=1, photos=[photo(1600, 600), photo(300, 2600)])
        self.spend(trip, amount=2, give=c.BOTH, paper=c.SMALL)
        self.spend(trip, amount=3, give=c.PASTE, paper=c.FULL)
        self.spend(trip, amount=4, give=c.PASTE, paper=c.BIGGER)
        self.spend(trip, amount=5, give=c.NOTHING, has_bill=False)
        self.spend(trip, amount=6, give=c.BOTH, paper=c.HALF, photos=[self.a_pdf()])
        trip = self.fresh(trip)
        html = trip_report.html(trip)
        self.assertEqual(html.count('src="data:image/jpeg'), 4, "a wide one, a long one in two halves, and one more")
        text = text_of(html)
        for part in ("Top half", "Bottom half", "Full page for the original of B3", "bigger than a page. It is folded and attached behind this page. Write B4 on it", "Nothing to show or paste",
                     "PDF kept in Shelter: Hotel bill.pdf", "Paste the original bill here"):
            self.assertIn(part, text)
        pages, sheets = trip_report.placed(trip)
        self.assertEqual({one.card.bill.number for page in pages for one in page} | {one.number for one in sheets}, {1, 2, 3, 4, 5, 6})

    def a_pdf(self):
        return SimpleUploadedFile("Hotel bill.pdf", b"%PDF-1.4 x")

    def test_a_photo_that_is_gone_from_the_server_leaves_a_note(self):
        import os

        from travel.services import bills

        trip = self.paid()
        os.remove(bills.full_path(self.spend(trip).files.get().path))
        self.assertIn("This photo is not on the server any more.", self.read(trip)[1])

    def test_papers_fit_as_drawn(self):
        """The numbers that go into the HTML, not only those of the layout."""
        trip = self.paid()
        self.spend(trip, amount=1, give=c.PASTE, paper=c.SMALL)
        self.spend(trip, amount=2, give=c.PASTE, paper=c.SMALL)
        self.spend(trip, amount=3, give=c.PASTE, paper=c.HALF)
        html = trip_report.html(self.fresh(trip))
        boxes = re.findall(r'class="c paste[^"]*" style="left:[\d.]+mm;top:[\d.]+mm;width:([\d.]+)mm;height:([\d.]+)mm"', html)
        self.assertEqual(len(boxes), 3)
        for (wide, high), paper in zip(boxes, (c.SMALL, c.SMALL, c.HALF)):
            self.assertGreaterEqual(float(wide) - 2 * layout.BORDER, c.PAPER_MM[paper][0])
            self.assertGreaterEqual(float(high) - layout.LABEL - 2 * layout.BORDER, c.PAPER_MM[paper][1])

    def test_many_photos_do_not_make_a_huge_request(self):
        pages = [[mock.Mock(picture=(150, 130))] for _ in range(120)]
        dots = trip_report._dots(pages)
        self.assertLess(dots, trip_report.DOTS)
        self.assertLessEqual(120 * 150 * 130 * (dots / 25.4) ** 2, trip_report.MOST_DOTS * 1.001)
        self.assertEqual(trip_report._dots(pages[:10]), trip_report.DOTS)


    def test_more_expenses_ask_the_database_no_more_often(self):
        trip, counts = self.paid(), []
        for _ in range(2):
            self.spend(trip)
            with CaptureQueriesContext(connection) as asked:
                trip_report.html(self.fresh(trip), True)
            counts.append(len(asked))
            for number in range(4):
                self.spend(trip, by="rohit", amount=number + 1)
        self.assertEqual(counts[0], counts[1])


class DownloadTest(ReportCase):
    def setUp(self):
        super().setUp()
        self.trip = self.sent()
        self.address = reverse("travel:report", args=[self.trip.key])

    def get(self, key):
        self.sign_in(key)
        return self.client.get(self.address)

    def test_whoever_may_open_the_trip_gets_it_and_no_copy_stays(self):
        service = self.service()
        for key, code in (("kavya", 200), ("rohit", 200), ("deepak", 200), ("gauri", 200), ("asha", 200), ("meena", 404)):
            self.assertEqual(self.get(key).status_code, code, key)
        answer = self.get("kavya")
        self.assertEqual((answer.content, answer["Content-Type"]), (MADE, "application/pdf"))
        self.assertEqual(answer["Content-Disposition"], 'attachment; filename="Trip report {}.pdf"'.format(self.trip.number))
        self.assertIn("no-store", answer["Cache-Control"])
        self.assertEqual(set(service.kept.values()), {pdf.pdf.EMPTY})
        self.assertEqual(len(service.kept), 6, "another id every time")
        self.assertFalse(PdfToEmpty.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(self.address).status_code, 302)

    def test_the_short_one_is_for_the_same_people_and_is_offered_first(self):
        service = self.service()
        self.address = reverse("travel:report_short", args=[self.trip.key])
        for key, code in (("kavya", 200), ("rohit", 200), ("deepak", 200), ("gauri", 200), ("asha", 200), ("meena", 404)):
            answer = self.get(key)
            self.assertEqual(answer.status_code, code, key)
            if code == 200:
                self.assertEqual(answer["Content-Disposition"], 'attachment; filename="Trip report {}, short.pdf"'.format(self.trip.number))
        self.assertEqual(set(service.kept.values()), {pdf.pdf.EMPTY})
        for key in ("kavya", "deepak", "gauri"):
            self.sign_in(key)
            for name in ("trip", "bills"):
                page = self.client.get(reverse("travel:" + name, args=[self.trip.key])).content.decode()
                self.assertLess(0, page.find(self.address), name)
                self.assertLess(page.find(self.address), page.find(reverse("travel:report", args=[self.trip.key])), name)
        self.client.logout()
        self.assertEqual(self.client.get(self.address).status_code, 302)

    def test_without_the_pdf_service_a_friendly_page(self):
        import requests

        self.service(post=requests.exceptions.ConnectionError())
        answer = self.get("kavya")
        self.assertEqual(answer.status_code, 503)
        self.assertContains(answer, "Nothing is lost", status_code=503)
        self.assertContains(answer, self.address, status_code=503)
        self.assertEqual(PdfToEmpty.objects.count(), 1)
        PdfToEmpty.objects.update(made_at=timezone.now() - ONE)
        self.service()
        self.assertEqual(self.get("kavya").status_code, 200)
        self.assertFalse(PdfToEmpty.objects.exists(), "the next download empties what was left")

    def test_before_the_expenses_are_sent_there_is_none(self):
        trip = self.paid(by="meena", others=())
        self.sign_in("meena")
        for name in ("travel:report", "travel:report_short"):
            self.assertContains(self.client.get(reverse(name, args=[trip.key])), "after the expenses are sent", status_code=409)
