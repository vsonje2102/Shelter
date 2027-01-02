"""Bills on the pages of the report: none is lost, cut or stretched, every paper fits into its box, and it is quick."""

import random
import time

from django.test import SimpleTestCase

from travel import constants as c
from travel.services import layout

SHAPES = ((3000, 4000), (4000, 3000), (720, 1600), (560, 2000), (500, 3400), (1600, 400), (260, 340), (1200, 1200), (180, 220), (2480, 3508), (3508, 2480),
          (400, 1500), (10, 10), (1, 1), (250, 5000), (120, 5000), (5000, 100), (5000, 20), (20, 5000), (8000, 6000))


def photos(bill, wide, high, size=None):
    return [layout.photo(bill, wide, bottom - top, size, part=part) for part, (top, bottom) in enumerate(layout.parts(wide, high))]


def mixed(chance, count, most=3):
    """Cards of so many bills, as an expense can have them."""
    found = []
    for number in range(count):
        bill = ["B{}".format(number + 1)]
        for _ in range(chance.randint(0, most)):
            found += photos(bill, *chance.choice(SHAPES), size=chance.choice([None] * 4 + list(range(len(c.PHOTO_SIZES)))))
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
            for free, paper in zip(layout.free_inside(one), c.PAPER_MM[card.paper]):
                self.assertGreaterEqual(free, paper, card.paper)

    def test_random_mixes_lose_nothing_and_every_paper_fits(self):
        chance = random.Random(27)
        for _ in range(250):
            cards = mixed(chance, chance.randint(1, 33))
            self.check(cards, layout.pages(cards))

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
        for name, cards in kinds.items():
            start = time.time()
            found = layout.pages(cards)
            self.assertLess(time.time() - start, 2, name)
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
