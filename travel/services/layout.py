"""Places the photos of bills, and the empty boxes in which papers are pasted, on the pages of the printed report.

Nothing is cropped or stretched: a photo keeps its shape and sits in a card, with a label above it. Papers get a box that is
at least as large as the real paper. All sizes are in mm. Cards stay in the order of the expenses, fill the width of the page,
and share the height that is left over. This module knows nothing about trips: trip_report.py makes the cards and draws them.

    pages([photo(bill, 3000, 4000), paste(bill, "small"), line(other, 11)])  ->  a list of pages, each a list of Placed

The short report uses the same ways with the sizes of SHORT: photos are as small as they can still be read, and strips() gives its
rows one by one, because they follow right after its tables.
"""

import math
from collections import namedtuple

from travel.constants import PAPER_MM, PHOTO_SIZES, SMALL

PAGE_WIDE, PAGE_HIGH = 210.0, 297.0
SIDE, TOP, BOTTOM = 8.0, 16.0, 11.0            # margins of a page
WIDE = PAGE_WIDE - 2 * SIDE
HIGH = PAGE_HIGH - TOP - BOTTOM - 2            # 2 mm spare, so that nothing ever runs over to an extra page
HEAD = 25.0                                    # heading and explanation above the first bills
LABEL, GAP = 17.0, 4.0                         # label of a card; between cards
AROUND, BORDER = 4.0, .9                       # white beside a photo, both sides together; lines of a paste box
SPARE = 2.0                                    # white above and below a photo, both together
PAPER_SPARE = 5.0                              # a paste box is so much larger than the paper, as many printers shrink a page a little
BIGGEST_WIDE, BIGGEST_HIGH = WIDE - AROUND, HIGH - HEAD - LABEL - SPARE   # the largest picture that fits on any page

NARROWEST = 44.0                               # of a card: its label has to fit
SMALLEST = 20.0                                # of a photo whose size was chosen
SHARP, READABLE = 95, 75                       # dots to an inch: a photo by itself never gets fewer; fewer are hard to read
FITTED_HIGH = 135.0                            # a photo by itself takes about half a page at most

MOST_IN_ROW, MOST_TOGETHER = 4, 5              # cards side by side; cards in two columns
WAYS_KEPT = 8                                  # ways to fill a page that are followed up: keeps the search short
NEW_PAGE, SPLIT_BILL = 10000, 25               # fewest pages first; then the cards of one bill on one page

PHOTO, PASTE, LINE = "photo", "paste", "line"

# What is different in the two reports. readable: the width at which a bill is easy to read, for photos up to this width / height.
# long: a photo narrower than this part of its height is a receipt that is printed in parts. fills: the cards share the height left over.
Look = namedtuple("Look", "high label gap around narrowest long fitted readable fills")
FULL = Look(HIGH, LABEL, GAP, AROUND, NARROWEST, .2, FITTED_HIGH, ((.5, 44.0), (1.05, 80.0), (2, 92.0), (None, 120.0)), True)
# A page of a bill book or a letter with 10 pt print stands four times on a page; a till receipt about as wide as it is.
SHORT = Look(PAGE_HIGH - 13 - 10 - 2, 6.0, 3.0, 2.0, 48.0, .32, 125.0, ((.6, 46.0), (.9, 90.0), (1.05, 80.0), (None, 92.0)), False)

Placed = namedtuple("Placed", "card x y wide high picture")    # picture: (wide, high) of the photo itself, or None


class Card:
    """One thing on the page. bill: what it belongs to; thing and part: whatever the caller wants back."""

    def __init__(self, kind, bill, thing=None, part=0, look=FULL):
        self.kind, self.bill, self.thing, self.part, self.look = kind, bill, thing, part, look
        self.need_wide = self.need_high = 0.0      # the least it has to get
        self.shape = self.most_wide = None         # photos: width / height, and the width at which they stop growing
        self.paper, self.split = "", False         # split: one of several parts
        self.label_wide = 0.0                      # what its label needs, where that can be more than the look gives

    @property
    def least_wide(self):
        return max(self.need_wide + (self.look.around if self.kind == PHOTO else 0), self.look.narrowest, self.label_wide)

    @property
    def least_high(self):
        return self.need_high + (SPARE if self.kind == PHOTO else 0)


class Row:
    """Cards beside each other. columns: [(width, [(card, height without its label)])]."""

    def __init__(self, high, columns, cost=0.0, fixed=False):
        self.high, self.columns, self.cost, self.fixed = high, columns, cost, fixed
        self.more = 0 if fixed else self._more()

    @property
    def cards(self):
        return [card for _, column in self.columns for card, _ in column]

    def _more(self):
        """How much taller the row can usefully get."""
        found, only_papers = 0, all(card.kind == PASTE for card in self.cards)
        for wide, column in self.columns:
            for card, high in column:
                if card.kind == PHOTO:
                    most = WIDE - card.look.around if len(self.columns) == 1 else wide * 1.15
                    found = max(found, min(card.most_wide, most) / card.shape + SPARE - high)
                elif only_papers:
                    found = max(found, card.need_high + 45 - high)
        return found


# ---------------------------------------------------------------- making cards

def biggest(shape):
    """Width of a photo of this shape at the largest size that fits on a page."""
    return min(BIGGEST_WIDE, BIGGEST_HIGH * shape)


def chosen_wide(shape, size):
    """Width of a photo at one of the sizes that plus and minus step through."""
    return min(max(SMALLEST, biggest(shape) * PHOTO_SIZES[size]), biggest(shape))


def _needed(shape, look=FULL):
    """At this width a photo of a bill is easy to read."""
    return next(wide for most, wide in look.readable if most is None or shape < most)


def is_tiny(shape, wide):
    """True where a bill that was made so small can hardly be read any more."""
    return wide < .6 * _needed(shape) and wide < biggest(shape) * .99


def parts(wide, high, look=FULL):
    """[(top, bottom)] in dots: one part, or two and more for a very long receipt. Parts overlap a little, so no line is lost."""
    count = min(6, int(math.ceil(look.long * high / wide))) if wide < look.long * high else 1
    if count == 1:
        return [(0, high)]
    each = int(high / count * 1.04)
    return [(round(place * (high - each) / (count - 1)), round(place * (high - each) / (count - 1)) + each) for place in range(count)]


def photo(bill, wide, high, size=None, thing=None, part=0, look=FULL, whole=None):
    """wide, high: of the picture, in dots. size: a place in PHOTO_SIZES, or None when it is fitted by itself. whole: width / height of
    the picture in the full report, where it may stand in fewer parts: a size that somebody chose is the same in both reports."""
    card = Card(PHOTO, bill, thing, part, look)
    card.shape = shape = wide / high
    if size is None:
        most = min(biggest(shape), max(wide / SHARP * 25.4, SMALLEST))
        card.most_wide = min(most, look.fitted * shape) if shape >= .5 else most
        card.need_wide = min(_needed(shape, look), card.most_wide)
    else:
        card.most_wide = card.need_wide = min(chosen_wide(whole or shape, size), biggest(shape))
    card.need_high = card.need_wide / shape
    return card


def paste(bill, paper, thing=None):
    """Empty space for a paper that is small or half a page. A full page is a sheet of its own, which needs no placing."""
    card = Card(PASTE, bill, thing)
    card.paper = paper
    card.need_wide, card.need_high = (side + PAPER_SPARE for side in PAPER_MM[paper if paper in PAPER_MM else SMALL])
    return card


def line(bill, high, thing=None, look=FULL):
    """A marked line across the page."""
    card = Card(LINE, bill, thing, look=look)
    card.need_wide, card.need_high = WIDE, high
    return card


# ---------------------------------------------------------------- rows

def picture(card, wide, high):
    """Size of the photo in a card whose space below the label is so wide and so high."""
    found = min(wide - card.look.around, card.shape * (high - SPARE), card.most_wide)
    return found, found / card.shape


def _waste(card, wide, high):
    """Empty paper in a card, as a cost."""
    if card.kind != PHOTO:
        return max(0, wide * high - card.need_wide * card.need_high * 1.6) / 4000
    one, other = picture(card, wide, high)
    return max(0, wide * high - one * other) / 2000


def _share(values, limits, left):
    """Adds `left` to the values in equal parts, each one up to its limit. Gives back what is still left."""
    while left > .05:
        open_ones = [place for place, limit in enumerate(limits) if limit > values[place] + .01]
        if not open_ones:
            break
        each = min([left / len(open_ones)] + [limits[place] - values[place] for place in open_ones])
        for place in open_ones:
            values[place] += each
        left -= each * len(open_ones)
    return left


def side_by_side(cards, high=None):
    """One row with every card beside the next, or None where they do not fit."""
    if any(card.kind == LINE for card in cards):
        only = cards[0]
        return Row(only.need_high, [(WIDE, [(only, only.need_high)])], fixed=True) if len(cards) == 1 else None
    look = cards[0].look
    space = WIDE - look.gap * (len(cards) - 1)
    least = [card.least_wide for card in cards]
    if sum(least) > space + .01:
        return None
    high = high or max(card.least_high for card in cards)
    wides = [max(own, picture(card, WIDE, high)[0] + look.around) if card.kind == PHOTO else own for card, own in zip(cards, least)]
    over = sum(wides) - space
    if over > 0:
        slack = sum(wides) - sum(least)
        wides = [wide - over * (wide - own) / slack for wide, own in zip(wides, least)]
    else:
        parts_of = [3 if card.kind == PASTE else 1 for card in cards]
        wides = [wide - over * own / sum(parts_of) for wide, own in zip(wides, parts_of)]
    return Row(high + look.label, [(wide, [(card, high)]) for card, wide in zip(cards, wides)],
               sum(_waste(card, wide, high) for card, wide in zip(cards, wides)))


def _column(cards, wide, high):
    """Heights of cards under each other that fill this height: photos grow first, then paste boxes, then everything."""
    look, heights = cards[0].look, [card.least_high for card in cards]
    left = high - sum(heights) - look.label * len(cards) - look.gap * (len(cards) - 1)
    left = _share(heights, [min(card.most_wide, wide - look.around) / card.shape + SPARE if card.kind == PHOTO else 0 for card in cards], left)
    left = _share(heights, [HIGH * 9 if card.kind == PASTE else 0 for card in cards], left)
    _share(heights, [HIGH * 9] * len(cards), left)
    return heights


def two_columns(cards, high=None, tries=4):
    """Two columns of which at least one holds more than one card, so a long receipt has small ones beside it. Or None. Parts of
    one receipt are not among them: they stand in a row, equally large."""
    if any(card.kind == LINE or card.split for card in cards):
        return None
    found, look = None, cards[0].look
    for cut in range(1, len(cards)):
        sides = cards[:cut], cards[cut:]
        least = [max(card.least_wide for card in side) for side in sides]
        slack = WIDE - look.gap - sum(least)
        lowest = max(sum(card.least_high + look.label + look.gap for card in side) - look.gap for side in sides)
        if slack < -.01 or lowest > (high or look.high) + .01:
            continue
        full = high or lowest
        for step in range(tries + 1):
            first = least[0] + max(slack, 0) * step / tries
            columns = [(wide, list(zip(side, _column(side, wide, full)))) for side, wide in zip(sides, (first, WIDE - look.gap - first))]
            cost = sum(_waste(card, wide, own) for wide, column in columns for card, own in column)
            if found is None or full / 40 + cost < found[0]:
                found = full / 40 + cost, columns, cost, full
            if slack <= 0:
                break
    return Row(found[3], found[1], found[2]) if found else None


# ---------------------------------------------------------------- pages
#
# How pages are filled: _filled goes from the last card back to the first. For each card it asks _best_page for the best page that
# begins with this card; rest[place] then holds the cost of that page and of all after it, its rows, and the card of the next page.
# Within a page _best_page goes forward from card to card. ways[place] are the ways in which the rows so far end just before that
# card: (height used, cost, height these rows could still grow, the rows).

def _rows_from(cards, start):
    """Every row that can begin with this card: [(place after its last card, Row)]."""
    found = []
    for end in range(start + 1, min(len(cards), start + MOST_TOGETHER) + 1):
        some = cards[start:end]
        if len(some) <= MOST_IN_ROW:
            found.append((end, side_by_side(some)))
        if len(some) > 2:
            found.append((end, two_columns(some)))
    return [(end, row) for end, row in found if row and row.high <= cards[start].look.high]


def _fewest(ways):
    """Of several ways to reach the same card: those that are not higher and dearer than another, and only a few."""
    kept = []
    for way in sorted(ways, key=lambda one: (one[0], one[1])):
        if not kept or way[1] < kept[-1][1]:
            kept.append(way)
    return kept[-WAYS_KEPT:]


def _best_page(cards, rows, start, limit, rest):
    """The best way to fill one page from this card on: (cost with all later pages, rows, place of the next page)."""
    ways, found, count = {start: [(0.0, 0.0, 0.0, ())]}, None, len(cards)
    gap = cards[start].look.gap
    for place in range(start, count + 1):
        for used, cost, more, taken in _fewest(ways.pop(place, ())):
            if taken:
                total = NEW_PAGE + cost + rest[place][0]
                if place < count:
                    total += (max(0, limit - used + gap - more) / 10) ** 1.5
                    total += SPLIT_BILL if cards[place].bill is cards[place - 1].bill else 0
                if found is None or total < found[0]:
                    found = total, taken, place
            if place < count:
                for end, row in rows[place]:
                    if used + row.high <= limit + .01:
                        ways.setdefault(end, []).append((used + row.high + gap, cost + row.cost, more + row.more, taken + (row,)))
    return found


def _grown(rows, limit, look):
    """Shares the height that is left on a page among its rows."""
    heights = [row.high for row in rows]
    _share(heights, [row.high + row.more for row in rows], limit - sum(heights) - look.gap * (len(rows) - 1))
    found = []
    for row, high in zip(rows, heights):
        if high > row.high + 1:
            flat = all(len(column) == 1 for _, column in row.columns)
            row = (side_by_side(row.cards, high - look.label) if flat else two_columns(row.cards, high, tries=12)) or row
        found.append(row)
    return found


def _filled(cards, first):
    """The rows of every page: fewest pages first, then the least empty paper. first: height that is taken on the first page already.
    Every card fits on an empty page (biggest() and PAPER_MM see to that), so none is ever left out."""
    count = len(cards)
    if not count:
        return []
    high = cards[0].look.high
    for place, card in enumerate(cards):
        if card.part:
            cards[place - 1].split = card.split = True
    rows = [_rows_from(cards, place) for place in range(count)]
    rest = [None] * count + [(0.0, (), count)]
    for place in range(count - 1, 0, -1):
        rest[place] = _best_page(cards, rows, place, high, rest)
    rest[0] = _best_page(cards, rows, 0, high - first, rest) or _best_page(cards, rows, 0, high, rest)
    found, place = [], 0
    while place < count:
        _, taken, place = rest[place]
        found.append(taken)
    return found


def pages(cards, first=HEAD):
    """Every page with the place of each card on it."""
    found, top = [], first
    for rows in _filled(cards, first):
        look = cards[0].look
        found.append(_placed(_grown(rows, look.high - top, look) if look.fills else rows, top, look))
        top = 0
    return found


def strips(cards, first=0):
    """[(height, its cards)]: the rows alone, measured from their own top, for a report in which they follow the text. Each one
    fits on a page, so they can be printed one after another wherever the text ends. first: about how much of the page is taken."""
    return [(row.high, _placed([row], 0, cards[0].look)) for rows in _filled(cards, first) for row in rows]


def _placed(rows, top, look):
    found = []
    for row in rows:
        left = 0
        for wide, column in row.columns:
            y = top
            for card, high in column:
                own = high if card.kind == LINE else high + look.label
                found.append(Placed(card, left, y, wide, own, picture(card, wide, high) if card.kind == PHOTO else None))
                y += own + look.gap
            left += wide + look.gap
        top += row.high + look.gap
    return found
