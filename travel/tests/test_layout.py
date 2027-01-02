"""Bills on the pages of the report: none is lost, cut or stretched, every paper fits into its box, and it is quick."""

import random
import time

from django.test import SimpleTestCase

from travel import constants as c
from travel.services import layout

SHAPES = ((3000, 4000), (4000, 3000), (720, 1600), (560, 2000), (500, 3400), (1600, 400), (260, 340), (1200, 1200), (180, 220), (2480, 3508), (3508, 2480),
          (400, 1500), (10, 10), (1, 1), (250, 5000), (120, 5000), (5000, 100), (5000, 20), (20, 5000), (8000, 6000))


def photos(bill, wide, high, size=None, look=layout.FULL):
    top, bottom = layout.parts(wide, high)[0]
    whole = wide / (bottom - top)
    return [layout.photo(bill, wide, bottom - top, size, part=part, look=look, whole=whole) for part, (top, bottom) in enumerate(layout.parts(wide, high, look))]


def mixed(chance, count, most=3, look=layout.FULL):
    """Cards of so many bills, as an expense can have them. The short report has no boxes for papers."""
    found = []
    for number in range(count):
        bill = ["B{}".format(number + 1)]
        for _ in range(chance.randint(0, most)):
            found += photos(bill, *chance.choice(SHAPES), size=chance.choice([None] * 4 + list(range(len(c.PHOTO_SIZES)))), look=look)
        if look is layout.SHORT:
            found += [layout.line(bill, 6.5, look=look)] * chance.choice((0, 0, 0, 1))
            continue
        paper = chance.choice([None, None] + [code for code, _ in c.PAPERS])
        if paper in c.PAPER_MM:
            found.append(layout.paste(bill, paper))
        elif paper:
            found.append(layout.line(bill, chance.choice((11, 17, 24)), paper))
    return found


class LayoutTest(SimpleTestCase):
    def check(self, cards, pages):
        self.assertEqual([id(one.card) for page in pages for one in page], [id(card) for card in cards], "every card, once, in order")
        for number, page in enumerate(pages):
            top = layout.HEAD if number == 0 else 0
            for one in page:
                self.assertGreaterEqual(one.x, -.01)
                self.assertLessEqual(one.x + one.wide, layout.WIDE + .01)
                self.assertGreaterEqual(one.y, top - .01)
                self.assertLessEqual(one.y + one.high, layout.HIGH + .01)
                self.inside(one)
            for place, one in enumerate(page):
                for other in page[:place]:
                    apart = (one.x >= other.x + other.wide - .01 or other.x >= one.x + one.wide - .01
                             or one.y >= other.y + other.high - .01 or other.y >= one.y + one.high - .01)
                    self.assertTrue(apart, "two cards lie on each other")

    def inside(self, one):
        card = one.card
        if card.kind == layout.PHOTO:
            wide, high = one.picture
            self.assertAlmostEqual(wide / high / card.shape, 1, places=6)
            self.assertLessEqual(wide, one.wide - layout.AROUND + .01)
            self.assertLessEqual(high, one.high - layout.LABEL - layout.SPARE + .01)
            self.assertGreaterEqual(wide, card.need_wide - .01)
        elif card.kind == layout.PASTE:
            lines = 2 * layout.BORDER
            for free, paper in zip((one.wide - lines, one.high - layout.LABEL - lines), c.PAPER_MM[card.paper]):
                self.assertGreaterEqual(free, paper, card.paper)

    def test_random_mixes_lose_nothing_and_every_paper_fits(self):
        chance = random.Random(27)
        for _ in range(250):
            cards = mixed(chance, chance.randint(1, 33))
            self.check(cards, layout.pages(cards))

    def strips(self, cards, first=0):
        """The rows of the short report, with every rule that they have to keep."""
        found, look = layout.strips(cards, first), layout.SHORT
        self.assertEqual([id(one.card) for _, row in found for one in row], [id(card) for card in cards], "every card, once, in order")
        for high, row in found:
            self.assertLessEqual(high, look.high + .01, "every row fits on a page, wherever the text before it ends")
            for place, one in enumerate(row):
                self.assertGreaterEqual(min(one.x, one.y), -.01)
                self.assertLessEqual(one.x + one.wide, layout.WIDE + .01)
                self.assertLessEqual(one.y + one.high, high + .01)
                for other in row[:place]:
                    self.assertTrue(one.x >= other.x + other.wide + look.gap - .01 or one.y >= other.y + other.high + look.gap - .01)
                    if one.card.part and one.card.bill is other.card.bill and other.card is cards[cards.index(one.card) - 1]:
                        self.assertEqual(one.y, other.y, "parts of a receipt stand beside each other")
                if one.picture:
                    self.assertAlmostEqual(one.picture[0] / one.picture[1] / one.card.shape, 1, places=6)
                    self.assertGreaterEqual(one.picture[0], one.card.need_wide - .01)
                    self.assertLessEqual(one.picture[0], one.wide - look.around + .01)
                    self.assertLessEqual(one.picture[1], one.high - look.label - layout.SPARE + .01)
        return found

    def test_the_short_report_loses_nothing_either(self):
        chance = random.Random(28)
        for _ in range(200):
            self.strips(mixed(chance, chance.randint(1, 33), look=layout.SHORT), chance.choice((0, 90, 200, 255, layout.SHORT.high)))
        for wide, high in SHAPES:
            for size in [None] + list(range(len(c.PHOTO_SIZES))):
                self.strips(photos([1], wide, high, size, layout.SHORT))

    def test_bills_of_the_short_report_can_be_read(self):
        """A page of a bill book: four on a page. A till receipt: as wide as it is. A wide ticket: half the page."""
        for (wide, high), least, most in (((3000, 4000), 85, 95), ((2480, 3508), 85, 95), ((720, 1600), 45, 62), ((560, 2000), 45, 62), ((1600, 620), 90, 95),
                                          ((4032, 3024), 90, 95), ((1200, 1200), 80, 95)):
            for card in photos([1], wide, high, look=layout.SHORT):
                self.assertTrue(least <= card.need_wide <= most, (wide, high, card.need_wide))
        letters = [layout.photo([n], 3000, 4000, look=layout.SHORT) for n in range(8)]
        self.strips(letters)
        self.assertEqual([len(page) for page in layout.pages(letters, 0)], [4, 4])
        self.assertEqual(len(layout.parts(560, 2000, layout.SHORT)), 2)

    def test_a_size_chosen_by_hand_counts_in_the_short_report_too(self):
        for wide, high in ((3000, 4000), (4000, 3000), (1000, 2200)):
            by_itself, = photos([1], wide, high, look=layout.SHORT)
            small, big = [photos([1], wide, high, size, layout.SHORT)[0] for size in (1, 4)]
            self.assertLess(small.need_wide, by_itself.need_wide * .9)
            self.assertGreater(big.need_wide, by_itself.need_wide * 1.15)
            self.assertAlmostEqual(big.need_wide, photos([1], wide, high, 4)[0].need_wide, places=6)

    def test_every_single_photo_in_every_size_and_every_paper_alone(self):
        for wide, high in SHAPES:
            for size in [None] + list(range(len(c.PHOTO_SIZES))):
                cards = photos([1], wide, high, size)
                self.check(cards, layout.pages(cards))
        for paper in c.PAPER_MM:
            cards = [layout.paste([1], paper)]
            self.check(cards, layout.pages(cards))

    def test_nothing_gives_no_page(self):
        self.assertEqual(layout.pages([]), [])

    def test_sixty_bills_with_a_hundred_files_are_quick(self):
        chance = random.Random(5)
        kinds = {"mixed": mixed(chance, 60, 3), "all small": [layout.photo([n], 800, 1000, 0) for n in range(160)], "tiny": [layout.photo([n], 200, 240) for n in range(160)],
                 "lines": [layout.line([n], 11) for n in range(160)], "tall": [layout.photo([n], 720, 1600) for n in range(160)]}
        kinds["short"] = mixed(chance, 60, 3, layout.SHORT)
        for name, cards in kinds.items():
            start = time.time()
            found = layout.strips(cards) if name == "short" else layout.pages(cards)
            self.assertLess(time.time() - start, 2, name)
            if name != "short":
                self.check(cards, found)

    def test_a_chosen_size_is_the_printed_size(self):
        for size, part in enumerate(c.PHOTO_SIZES):
            card = layout.photo([1], 3000, 4000, size)
            one, = layout.pages([card])[0]
            self.assertAlmostEqual(one.picture[0], layout.biggest(.75) * part, places=2)
        small = layout.photo([1], 300, 400, 5)
        self.assertGreater(layout.pages([small])[0][0].picture[0], 160, "also larger than its dots allow")

    def test_a_photo_by_itself_stays_sharp_and_leaves_room(self):
        one, = layout.pages([layout.photo([1], 260, 340)])[0]
        self.assertGreaterEqual(260 / one.picture[0] * 25.4, layout.SHARP - .1)
        one, = layout.pages([layout.photo([1], 3000, 4000)])[0]
        self.assertLessEqual(one.picture[1], layout.FITTED_HIGH + .1)

    def test_a_very_long_receipt_is_printed_in_parts_that_overlap(self):
        self.assertEqual(layout.parts(560, 2000), [(0, 2000)])
        self.assertEqual(len(layout.parts(300, 2400)), 2)
        for wide, high in ((300, 2400), (100, 1900), (120, 5000), (5, 5000)):
            found = layout.parts(wide, high)
            self.assertEqual((found[0][0], found[-1][1]), (0, high))
            for (_, bottom), (top, _) in zip(found, found[1:]):
                self.assertGreater(bottom, top)
        one, other = layout.pages(photos([1], 300, 2400))[0]
        self.assertEqual(one.y, other.y, "beside each other")
