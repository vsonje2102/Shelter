"""Places the photos of bills, and the empty boxes in which papers are pasted, on the pages of the printed report.

Nothing is cropped or stretched: a photo keeps its shape and sits in a card, with a label above it. Papers get a box that is
at least as large as the real paper. All sizes are in mm. Cards stay in the order of the expenses, fill the width of the page,
and share the height that is left over. This module knows nothing about trips: trip_report.py makes the cards and draws them.

    pages([photo(bill, 3000, 4000), paste(bill, "small"), line(other, 11)])  ->  a list of pages, each a list of Placed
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
AROUND, BORDER = 4.0, .6                       # white beside a photo, both sides together; line of a paste box
SPARE = 2.0                                    # white above and below a photo, both together
PAPER_SPARE = 5.0                              # a paste box is so much larger than the paper, as many printers shrink a page a little
BIGGEST_WIDE, BIGGEST_HIGH = WIDE - AROUND, HIGH - HEAD - LABEL - SPARE   # the largest picture that fits on any page

NARROWEST = 44.0                               # of a card: its label has to fit
SMALLEST = 20.0                                # of a photo whose size was chosen
SHARP, READABLE = 95, 75                       # dots to an inch: a photo by itself never gets fewer; fewer are hard to read
FITTED_HIGH = 135.0                            # a photo by itself takes about half a page at most
LONG = .2                                      # narrower than this part of its height: a receipt printed in parts

MOST_IN_ROW, MOST_TOGETHER = 4, 5              # cards side by side; cards in two columns
WAYS_KEPT = 8                                  # ways to fill a page that are followed up: keeps the search short
NEW_PAGE, SPLIT_BILL = 10000, 25               # fewest pages first; then the cards of one bill on one page

PHOTO, PASTE, LINE = "photo", "paste", "line"

Placed = namedtuple("Placed", "card x y wide high picture")    # picture: (wide, high) of the photo itself, or None


class Card:
    """One thing on the page. bill: what it belongs to; thing and part: whatever the caller wants back."""

    def __init__(self, kind, bill, thing=None, part=0):
        self.kind, self.bill, self.thing, self.part = kind, bill, thing, part
        self.need_wide = self.need_high = 0.0      # the least it has to get
        self.shape = self.most_wide = None         # photos: width / height, and the width at which they stop growing
        self.paper = ""

    @property
    def least_wide(self):
        return max(self.need_wide + (AROUND if self.kind == PHOTO else 0), NARROWEST)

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
                    most = WIDE - AROUND if len(self.columns) == 1 else wide * 1.15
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


def _needed(shape):
    """At this width a photo of a bill is easy to read."""
    return 44.0 if shape < .5 else 80.0 if shape < 1.05 else 92.0 if shape < 2 else 120.0


def is_tiny(shape, wide):
    """True where a bill that was made so small can hardly be read any more."""
    return wide < .6 * _needed(shape) and wide < biggest(shape) * .99


def parts(wide, high):
    """[(top, bottom)] in dots: one part, or two and more for a very long receipt. Parts overlap a little, so no line is lost."""
    count = min(6, int(math.ceil(LONG * high / wide))) if wide < LONG * high else 1
    if count == 1:
        return [(0, high)]
    each = int(high / count * 1.04)
    return [(round(place * (high - each) / (count - 1)), round(place * (high - each) / (count - 1)) + each) for place in range(count)]


def photo(bill, wide, high, size=None, thing=None, part=0):
    """wide, high: of the picture, in dots. size: a place in PHOTO_SIZES, or None when it is fitted by itself."""
    card = Card(PHOTO, bill, thing, part)
    card.shape = shape = wide / high
    if size is None:
        most = min(biggest(shape), max(wide / SHARP * 25.4, SMALLEST))
        card.most_wide = min(most, FITTED_HIGH * shape) if shape >= .5 else most
        card.need_wide = min(_needed(shape), card.most_wide)
    else:
        card.most_wide = card.need_wide = chosen_wide(shape, size)
    card.need_high = card.need_wide / shape
    return card


def paste(bill, paper, thing=None):
    """Empty space for a paper that is small or half a page. A full page is a sheet of its own, which needs no placing."""
    card = Card(PASTE, bill, thing)
    card.paper = paper
    card.need_wide, card.need_high = (side + PAPER_SPARE for side in PAPER_MM[paper if paper in PAPER_MM else SMALL])
    return card


def line(bill, high, thing=None):
    """A marked line across the page."""
    card = Card(LINE, bill, thing)
    card.need_wide, card.need_high = WIDE, high
    return card


def free_inside(placed):
    """Width and height in which a paper can be pasted: without the label and the lines of the box."""
    return placed.wide - 2 * BORDER, placed.high - LABEL - 2 * BORDER


# ---------------------------------------------------------------- rows

def picture(card, wide, high):
    """Size of the photo in a card whose space below the label is so wide and so high."""
    found = min(wide - AROUND, card.shape * (high - SPARE), card.most_wide)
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
    space = WIDE - GAP * (len(cards) - 1)
    least = [card.least_wide for card in cards]
    if sum(least) > space + .01:
        return None
    high = high or max(card.least_high for card in cards)
    wides = [max(own, picture(card, WIDE, high)[0] + AROUND) if card.kind == PHOTO else own for card, own in zip(cards, least)]
    over = sum(wides) - space
    if over > 0:
        slack = sum(wides) - sum(least)
        wides = [wide - over * (wide - own) / slack for wide, own in zip(wides, least)]
    else:
        parts_of = [3 if card.kind == PASTE else 1 for card in cards]
        wides = [wide - over * own / sum(parts_of) for wide, own in zip(wides, parts_of)]
    return Row(high + LABEL, [(wide, [(card, high)]) for card, wide in zip(cards, wides)],
               sum(_waste(card, wide, high) for card, wide in zip(cards, wides)))


def _column(cards, wide, high):
    """Heights of cards under each other that fill this height: photos grow first, then paste boxes, then everything."""
    heights = [card.least_high for card in cards]
    left = high - sum(heights) - LABEL * len(cards) - GAP * (len(cards) - 1)
    left = _share(heights, [min(card.most_wide, wide - AROUND) / card.shape + SPARE if card.kind == PHOTO else 0 for card in cards], left)
    left = _share(heights, [HIGH * 9 if card.kind == PASTE else 0 for card in cards], left)
    _share(heights, [HIGH * 9] * len(cards), left)
    return heights


def two_columns(cards, high=None, limit=HIGH, tries=4):
    """Two columns of which at least one holds more than one card, so a long receipt has small ones beside it. Or None."""
    if any(card.kind == LINE for card in cards):
        return None
    found = None
    for cut in range(1, len(cards)):
        sides = cards[:cut], cards[cut:]
        least = [max(card.least_wide for card in side) for side in sides]
        slack = WIDE - GAP - sum(least)
        lowest = max(sum(card.least_high + LABEL + GAP for card in side) - GAP for side in sides)
        if slack < -.01 or lowest > (high or limit) + .01:
            continue
        full = high or lowest
        for step in range(tries + 1):
            first = least[0] + max(slack, 0) * step / tries
            columns = [(wide, list(zip(side, _column(side, wide, full)))) for side, wide in zip(sides, (first, WIDE - GAP - first))]
            cost = sum(_waste(card, wide, own) for wide, column in columns for card, own in column)
            if found is None or full / 40 + cost < found[0]:
                found = full / 40 + cost, columns, cost, full
            if slack <= 0:
                break
    return Row(found[3], found[1], found[2]) if found else None


# ---------------------------------------------------------------- pages

def _rows_from(cards, start):
    """Every row that can begin with this card: [(place after its last card, Row)]."""
    found = []
    for end in range(start + 1, min(len(cards), start + MOST_TOGETHER) + 1):
        some = cards[start:end]
        if len(some) <= MOST_IN_ROW:
            found.append((end, side_by_side(some)))
        if len(some) > 2:
            found.append((end, two_columns(some)))
    return [(end, row) for end, row in found if row and row.high <= HIGH]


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
    for place in range(start, count + 1):
        for used, cost, more, taken in _fewest(ways.pop(place, ())):
            if taken:
                total = NEW_PAGE + cost + rest[place][0]
                if place < count:
                    total += (max(0, limit - used + GAP - more) / 10) ** 1.5
                    total += SPLIT_BILL if cards[place].bill is cards[place - 1].bill else 0
                if found is None or total < found[0]:
                    found = total, taken, place
            if place < count:
                for end, row in rows[place]:
                    if used + row.high <= limit + .01:
                        ways.setdefault(end, []).append((used + row.high + GAP, cost + row.cost, more + row.more, taken + (row,)))
    return found


def _grown(rows, limit):
    """Shares the height that is left on a page among its rows."""
    heights = [row.high for row in rows]
    _share(heights, [row.high + row.more for row in rows], limit - sum(heights) - GAP * (len(rows) - 1))
    found = []
    for row, high in zip(rows, heights):
        if high > row.high + 1:
            flat = all(len(column) == 1 for _, column in row.columns)
            row = (side_by_side(row.cards, high - LABEL) if flat else two_columns(row.cards, high, tries=12)) or row
        found.append(row)
    return found


def pages(cards, first=HEAD):
    """Fewest pages first, then the least empty paper. first: height that is taken on the first page already.
    Every card fits on an empty page (biggest() and PAPER_MM see to that), so none is ever left out."""
    count = len(cards)
    if not count:
        return []
    rows = [_rows_from(cards, place) for place in range(count)]
    rest = [None] * count + [(0.0, (), count)]
    for place in range(count - 1, 0, -1):
        rest[place] = _best_page(cards, rows, place, HIGH, rest)
    rest[0] = _best_page(cards, rows, 0, HIGH - first, rest)
    found, place, top = [], 0, first
    while place < count:
        _, taken, place = rest[place]
        found.append(_placed(_grown(taken, HIGH - top), top))
        top = 0
    return found


def _placed(rows, top):
    found = []
    for row in rows:
        left = 0
        for wide, column in row.columns:
            y = top
            for card, high in column:
                own = high if card.kind == LINE else high + LABEL
                found.append(Placed(card, left, y, wide, own, picture(card, wide, high) if card.kind == PHOTO else None))
                y += own + GAP
            left += wide + GAP
        top += row.high + GAP
    return found
