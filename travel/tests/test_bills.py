"""Photos and PDFs of bills: what comes in, what is kept of it, the same bill twice, who sees it, and its size in the report."""

import io
import os
import random
import struct
import zlib

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image, ImageDraw

from travel import constants as c
from travel.models import BillFile
from travel.services import bills, expenses, layout
from travel.services.refused import Refused
from travel.tests.support import Case, photo

ORIENTATION, GPS = 0x0112, 0x8825


def sent(content, name="bill.jpg"):
    return SimpleUploadedFile(name, content)


def receipt(number, shop=1, size=(600, 1000), ground=252):
    """A white receipt with dark lines: two of one shop differ only in some lines, as real ones do."""
    picture, lines = Image.new("RGB", size, (ground,) * 3), random.Random(number)
    draw, head = ImageDraw.Draw(picture), random.Random(shop)
    for line in range(3):
        draw.rectangle([150, 40 + line * 40, 150 + head.randint(100, 300), 60 + line * 40], fill="#333333")
    for line in range(14):
        draw.rectangle([40, 220 + line * 48, 40 + lines.randint(60, 300), 236 + line * 48], fill="#444444")
        draw.rectangle([560 - lines.randint(40, 110), 220 + line * 48, 560, 236 + line * 48], fill="#444444")
    return picture


def jpeg(picture, **more):
    out = io.BytesIO()
    picture.save(out, "JPEG", **more)
    return out.getvalue()


class KeepTest(Case):
    def setUp(self):
        super().setUp()
        self.one = self.spend(self.paid(), give=c.PASTE, paper=c.SMALL)

    def kept(self, upload):
        row = bills.keep(self.one, upload)
        with Image.open(bills.full_path(row.path)) as picture:
            picture.load()
            return row, picture

    def refuse(self, content, code="photo_bad", name="bill.jpg"):
        before = BillFile.objects.count()
        with self.assertRaises(Refused) as caught:
            bills.keep(self.one, sent(content, name))
        self.assertEqual((caught.exception.code, BillFile.objects.count()), (code, before))

    def test_a_photo_is_turned_upright_and_the_place_is_gone(self):
        picture = Image.new("RGB", (400, 200), "white")
        picture.paste("black", (0, 0, 100, 200))          # dark on the left; turned upright it is on top
        exif = Image.Exif()
        exif[ORIENTATION], exif[0x010F] = 6, "Secret Phone"
        exif[GPS] = {1: "N", 2: (18.0, 31.0, 13.0), 3: "E", 4: (73.0, 51.0, 24.0)}
        content = jpeg(picture, exif=exif.tobytes(), quality=95)
        self.assertIn(b"Secret Phone", content)
        row, found = self.kept(sent(content))
        self.assertEqual((found.size, row.width, row.height), ((200, 400), 200, 400))
        self.assertLess(max(found.getpixel((100, 30))), 40)
        self.assertGreater(min(found.getpixel((100, 300))), 220)
        with open(bills.full_path(row.path), "rb") as handle:
            raw = handle.read()
        self.assertFalse(found.getexif())
        for hidden in (b"Secret Phone", b"Exif", b"GPS"):
            self.assertNotIn(hidden, raw)

    def test_a_large_turned_photo_keeps_its_side(self):
        exif = Image.Exif()
        exif[ORIENTATION] = 8
        row, _ = self.kept(sent(jpeg(Image.new("RGB", (4032, 3024), "#dddddd"), exif=exif.tobytes())))
        self.assertEqual((row.width, row.height), (1500, 2000))
        row, _ = self.kept(sent(jpeg(Image.new("RGB", (500, 9000), "#dddddd"))))
        self.assertEqual(row.height, bills.VERY_LONG, "a long receipt keeps more, or its print cannot be read")

    def test_screenshots_and_other_kinds_of_pictures(self):
        for kind, mode in (("PNG", "RGB"), ("PNG", "RGBA"), ("PNG", "P"), ("PNG", "L"), ("PNG", "1"), ("PNG", "LA"), ("WEBP", "RGB"), ("WEBP", "RGBA"), ("JPEG", "CMYK"), ("JPEG", "L")):
            out = io.BytesIO()
            Image.new("RGB", (300, 500), "#cccccc").convert(mode).save(out, kind)
            _, found = self.kept(sent(out.getvalue(), "a." + kind.lower()))
            self.assertEqual((found.format, found.mode, found.size), ("JPEG", "RGB", (300, 500)), (kind, mode))

    def test_what_is_see_through_becomes_white(self):
        for size in ((300, 300), (4200, 3000)):
            out = io.BytesIO()
            Image.new("RGBA", size, (0, 0, 0, 0)).save(out, "PNG")
            _, found = self.kept(sent(out.getvalue()))
            self.assertGreater(min(found.getpixel((50, 50))), 250)

    def test_sixteen_bits_of_grey_do_not_turn_white(self):
        out = io.BytesIO()
        Image.new("I", (60, 60), 20000).convert("I;16").save(out, "PNG")
        _, found = self.kept(sent(out.getvalue()))
        self.assertAlmostEqual(found.getpixel((30, 30))[0], 78, delta=3)

    def test_what_is_no_photo_is_refused_in_words(self):
        good = jpeg(receipt(1))
        heic = struct.pack(">I", 24) + b"ftypheic" + b"\0\0\0\0mif1heic" + b"\0" * 200
        for content, name in ((b"Just some text", "note.jpg"), (b"", "empty.jpg"), (heic, "IMG_1.HEIC"), (good[:200], "broken.jpg"), (good[:len(good) // 2], "half.jpg"),
                              (b"<html><script>alert(1)</script></html>", "bill.pdf"), (b"GIF89a" + b"\0" * 50, "a.gif"), (b"PK\3\4" + b"\0" * 90, "bill.docx")):
            self.refuse(content, name=name)

    def test_bombs_are_refused_before_they_are_opened(self):
        def claims(wide, high):
            """A PNG of a few bytes that says it is this large."""
            head = struct.pack(">IIBBBBB", wide, high, 8, 0, 0, 0, 0)
            chunk = lambda name, data: struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))  # noqa: E731
            return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(b"\0" * 100)) + chunk(b"IEND", b"")
        for wide, high in ((5000, 5000), (12000, 9000), (60000, 60000)):
            self.refuse(claims(wide, high), "photo_large")
        upload = sent(b"x")
        upload.size = bills.MOST_BYTES + 1
        with self.assertRaises(Refused) as caught:
            bills.keep(self.one, upload)
        self.assertEqual(caught.exception.code, "photo_large")

    def test_a_pdf_is_kept_as_it_is_and_only_offered_as_a_download(self):
        content = b"%PDF-1.4\n/JS (app.alert(1))"
        row = bills.keep(self.one, sent(content, "../../etc/Hotel & Lodge.pdf"))
        self.assertEqual((row.is_pdf, row.name, row.look_mark), (True, "Hotel & Lodge.pdf", ""))
        answer = bills.response(row, small=True)
        self.assertEqual(b"".join(answer.streaming_content), content)
        self.assertTrue(answer["Content-Disposition"].startswith("attachment"))
        self.assertEqual((answer["Content-Type"], answer["X-Content-Type-Options"]), ("application/pdf", "nosniff"))
        self.assertIn("sandbox", answer["Content-Security-Policy"])

    def test_the_small_copy_is_made_once_and_beside_the_photo(self):
        row, _ = self.kept(sent(jpeg(receipt(1, size=(1200, 1800)))))
        for _ in range(2):
            with Image.open(io.BytesIO(b"".join(bills.response(row, small=True).streaming_content))) as small:
                self.assertEqual(small.size, (267, 400))
        folder = os.path.dirname(bills.full_path(row.path))
        self.assertEqual(len([name for name in os.listdir(folder) if name.startswith(os.path.basename(row.path)[:-4])]), 2)
        tiny, _ = self.kept(photo(200, 300))
        with Image.open(io.BytesIO(b"".join(bills.response(tiny, small=True).streaming_content))) as small:
            self.assertEqual(small.size, (200, 300))

    def test_parts_for_the_print_have_the_asked_dots_and_a_gone_file_is_no_error(self):
        row, _ = self.kept(sent(jpeg(Image.new("RGB", (400, 4000), "#dddddd"))))
        for top, bottom in layout.parts(row.width, row.height):
            with Image.open(io.BytesIO(bills.printed(row, 200, top, bottom))) as found:
                self.assertEqual(found.size, (200, round(200 * (bottom - top) / 400)))
        with Image.open(io.BytesIO(bills.printed(row, 9000, 0, 4000))) as found:
            self.assertEqual(found.size, (400, 4000), "never blown up")
        os.remove(bills.full_path(row.path))
        self.assertIsNone(bills.printed(row, 200, 0, 4000))


class SameTest(Case):
    def setUp(self):
        super().setUp()
        self.trip = self.paid()

    def add(self, content):
        return self.spend(self.trip, photos=[sent(content)]).files.get()

    def test_the_same_file_and_the_same_picture_sent_again(self):
        first = self.add(jpeg(receipt(1)))
        same = self.add(jpeg(receipt(1)))
        smaller = self.add(jpeg(receipt(1).resize((360, 600)), quality=40))
        self.assertEqual(set(bills.same_as(first)), {same, smaller})
        self.assertIn(first, bills.same_as(smaller))

    def test_two_receipts_on_white_paper_are_not_the_same(self):
        rows = [self.add(jpeg(receipt(number, shop=1))) for number in range(8)] + [self.add(jpeg(receipt(number, shop=number))) for number in range(20, 28)]
        rows += [self.add(jpeg(Image.new("RGB", (600, 1000), "white"))), self.add(jpeg(receipt(50, size=(1000, 1000))))]
        for row in rows:
            self.assertEqual(bills.same_as(row), [], row.expense.label)

    def test_removed_ones_do_not_count_and_a_gone_file_is_no_error(self):
        first, same = self.add(jpeg(receipt(1))), self.add(jpeg(receipt(1), quality=60))
        self.assertEqual(bills.same_as(first), [same])
        os.remove(bills.full_path(same.path))
        self.assertEqual(bills.same_as(first), [])
        other = self.add(jpeg(receipt(1)))
        other.expense.removed_at = self.trip.created_on
        other.expense.save()
        self.assertEqual(bills.same_as(first), [])


class SizeTest(Case):
    """Who sees a photo and who changes its size."""

    def setUp(self):
        super().setUp()
        self.trip = self.paid()
        self.one = self.spend(self.trip, give=c.BOTH, paper=c.SMALL, photos=[photo(1200, 1600)])
        self.file = self.one.files.get()

    def go(self, name, key, **data):
        address = reverse("travel:" + name, args=[key])
        return self.client.post(address, data) if data or name.endswith("_size") else self.client.get(address)

    def test_a_photo_opens_for_whoever_may_open_the_trip(self):
        for key, code in (("kavya", 200), ("rohit", 200), ("deepak", 200), ("bharat", 200), ("gauri", 200), ("asha", 200), ("meena", 404)):
            self.sign_in(key)
            answer = self.go("file", self.file.key)
            self.assertEqual(answer.status_code, code, key)
            self.assertIn("no-store", answer.get("Cache-Control", "") if code == 200 else "no-store")
            self.assertEqual(self.client.get(reverse("travel:file", args=[self.file.key]) + "?small=1").status_code, code)
        self.client.logout()
        self.assertEqual(self.go("file", self.file.key).status_code, 302)

    def test_a_removed_photo_is_gone(self):
        self.sign_in("kavya")
        expenses.remove(self.as_("kavya"), self.one, self.one.version)
        self.assertEqual(self.go("file", self.file.key).status_code, 404)
        self.assertEqual(self.go("paper_size", self.one.key, paper=c.HALF).status_code, 404)

    def test_team_and_accounts_change_sizes_others_do_not(self):
        for key, works in (("kavya", True), ("rohit", True), ("gauri", True), ("deepak", False), ("asha", False)):
            BillFile.objects.update(size=None)
            self.one.paper = c.SMALL
            self.one.save()
            self.sign_in(key)
            self.assertRedirects(self.go("file_size", self.file.key, size="4"), reverse("travel:bills", args=[self.trip.key]) + "#f-" + self.file.key, fetch_redirect_response=False)
            self.go("paper_size", self.one.key, paper=c.FULL)
            self.file.refresh_from_db()
            self.one.refresh_from_db()
            self.assertEqual((self.file.size, self.one.paper), (4, c.FULL) if works else (None, c.SMALL), key)
        self.sign_in("meena")
        for answer in (self.go("file_size", self.file.key, size="1"), self.go("paper_size", self.one.key, paper=c.HALF), self.go("bills", self.trip.key)):
            self.assertEqual(answer.status_code, 404)
        self.client.logout()
        self.assertEqual(self.go("file_size", self.file.key, size="1").status_code, 302)
        self.file.refresh_from_db()
        self.assertIsNone(self.file.size)

    def test_only_sizes_that_exist_and_only_by_post(self):
        self.sign_in("kavya")
        for size in ("6", "-1", "x", "1.5", "99999999999999999999"):
            self.go("file_size", self.file.key, size=size)
            self.file.refresh_from_db()
            self.assertIsNone(self.file.size, size)
        self.go("paper_size", self.one.key, paper="wall")
        self.one.refresh_from_db()
        self.assertEqual(self.one.paper, c.SMALL)
        self.assertEqual(self.client.get(reverse("travel:file_size", args=[self.file.key])).status_code, 405)
        self.go("file_size", self.file.key, size="2")
        self.go("file_size", self.file.key, size="")
        self.file.refresh_from_db()
        self.assertIsNone(self.file.size, "fitted by itself again")

    def test_the_script_gets_the_new_pages_or_words(self):
        self.sign_in("kavya")
        address = reverse("travel:file_size", args=[self.file.key])
        answer = self.client.post(address, {"size": "5"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertContains(answer, 'id="f-{}"'.format(self.file.key))
        self.assertNotContains(answer, "<html")
        answer = self.client.post(address, {"size": "77"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual((answer.status_code, answer.json()["text"]), (409, "This size is not there."))

    def test_once_closed_it_only_shows(self):
        self.spend(self.trip, give=c.NOTHING, has_bill=False, amount=70)
        trip = self.checked(self.sent(self.trip))
        self.sign_in("kavya")
        self.assertContains(self.go("bills", trip.key), "data-failed")
        self.assertContains(self.go("bills", trip.key), "/size/")
        type(trip).objects.filter(pk=trip.pk).update(state=c.CLOSED)
        page = self.go("bills", trip.key)
        self.assertContains(page, "You can only look")
        self.assertNotContains(page, "/size/")
        self.go("file_size", self.file.key, size="3")
        self.file.refresh_from_db()
        self.assertIsNone(self.file.size)

    def test_plus_and_minus_go_one_step_from_what_is_printed(self):
        self.sign_in("kavya")
        seen = [layout.chosen_wide(.75, size) for size in range(len(c.PHOTO_SIZES))]
        start = self.change("bigger")
        self.assertGreater(seen[start], layout.photo([1], 1200, 1600).need_wide)
        for _ in range(8):
            step = self.change("bigger")
            if step is None:
                break
            self.go("file_size", self.file.key, size=str(step))
        self.file.refresh_from_db()
        self.assertEqual(self.file.size, len(c.PHOTO_SIZES) - 1)
        for _ in range(8):
            step = self.change("smaller")
            if step is None:
                break
            self.go("file_size", self.file.key, size=str(step))
        self.file.refresh_from_db()
        self.assertEqual(self.file.size, 0)
        self.assertContains(self.go("bills", self.trip.key), "letters get very small")

    def change(self, name):
        page = self.go("bills", self.trip.key)
        return next(one[name] for part in page.context["pages"] for one in part["changes"] if one["kind"] == "photo")

    def test_a_small_photo_made_large_gets_a_warning(self):
        small = self.spend(self.trip, amount=33, photos=[photo(260, 340)]).files.get()
        self.assertFalse(bills.is_blurred(small, None))
        self.assertTrue(bills.is_blurred(small, 5))
        self.assertFalse(bills.is_blurred(self.file, 2))
        self.sign_in("rohit")
        self.assertNotContains(self.go("bills", self.trip.key), "not sharp enough")
        self.go("file_size", small.key, size="5")
        self.assertContains(self.go("bills", self.trip.key), "not sharp enough")

    def test_the_page_shows_every_kind_of_bill_in_both_languages(self):
        self.spend(self.trip, amount=1, give=c.PASTE, paper=c.FULL)
        self.spend(self.trip, amount=2, give=c.PASTE, paper=c.BIGGER)
        self.spend(self.trip, amount=3, give=c.NOTHING, has_bill=False)
        self.spend(self.trip, amount=4, photos=[sent(b"%PDF-1.4", "a.pdf"), photo(200, 2400)])
        for language, text in (("en", "Folded, behind this page"), ("mr", "घडी घालून या पानाच्या मागे")):
            self.people["kavya"].language = language
            self.people["kavya"].save()
            self.sign_in("kavya")
            page = self.go("bills", self.trip.key)
            self.assertContains(page, text)
            for label in ("B1", "B2", "B3", "B4", "B5"):
                self.assertContains(page, ">{}<".format(label))

    def test_a_trip_without_bills_opens(self):
        trip = self.paid(by="meena", others=())
        self.sign_in("meena")
        self.assertContains(self.go("bills", trip.key), "There are no bills yet")
