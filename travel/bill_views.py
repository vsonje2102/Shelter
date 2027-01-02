"""Bill photos, how the bills will stand in the printed report, and the two reports.

The page with the bills draws every page of the report in small: of the full one, from the same numbers as the PDF (trip_report.placed). Team and
accounts make a photo bigger or smaller there, or pick another size for a pasted paper, until the trip is closed.
"""

from django.http import HttpResponseRedirect
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from travel import access
from travel import constants as c
from travel.pages import act, page, refused_json
from travel.services import bills, expenses, layout, pdf, trip_report
from travel.services.refused import Refused

A_LITTLE = 1.04     # plus and minus make a difference that can be seen


@require_safe
@access.trip_page
def file(request, viewer, key):
    return bills.response(access.file_for(viewer, key), small=bool(request.GET.get("small")))


def _report(request, viewer, key, short):
    trip = access.trip_for(viewer, key)
    if not trip_report.ready(trip):
        return page(request, viewer, "bills/not_made.html", {"trip": trip, "text": "bl_not_sent"}, status=409)
    try:
        return pdf.download(trip, short)
    except pdf.NotMade:
        return page(request, viewer, "bills/not_made.html", {"trip": trip, "text": "bl_not_made", "again": "travel:report_short" if short else "travel:report"}, status=503)


@require_safe
@access.trip_page
def report(request, viewer, key):
    return _report(request, viewer, key, False)


@require_safe
@access.trip_page
def report_short(request, viewer, key):
    return _report(request, viewer, key, True)


# ---------------------------------------------------------------- the bills as they will stand in the report

def _part(**sides):
    """Places in percent, so that the page is drawn in any width."""
    return ";".join("{}:{:.3f}%".format(name, 100 * size) for name, size in sides.items())


def _on_page(left, top, wide, high):
    return _part(left=left / layout.PAGE_WIDE, top=top / layout.PAGE_HIGH, width=wide / layout.PAGE_WIDE, height=high / layout.PAGE_HIGH)


def _drawn(one):
    """One card of the small page."""
    card = one.card
    found = {"kind": card.kind, "expense": card.bill, "box": _on_page(one.x + layout.SIDE, one.y + layout.TOP, one.wide, one.high),
             "label": _part(height=layout.LABEL / one.high) if card.kind != layout.LINE else ""}
    if card.kind == layout.PHOTO:
        wide, high = one.picture
        top, bottom = layout.parts(card.thing.width, card.thing.height)[card.part]
        free = one.high - layout.LABEL
        found.update(file=card.thing,
                     frame=_part(left=(one.wide - wide) / 2 / one.wide, top=(layout.LABEL + (free - high) / 2) / one.high, width=wide / one.wide, height=high / one.high),
                     # A part of a very long receipt: the whole photo, moved up behind its frame.
                     image=_part(top=-top / (bottom - top), height=card.thing.height / (bottom - top)))
    elif card.kind == layout.LINE:
        found["says"] = {"bigger": "bl_folded", "pdf": "bl_pdf", "photo": "bl_photo_missing", "nothing": "bl_nothing"}[trip_report.line_kind(card)]
    return found


def _photo(one):
    """Plus, minus and the warning for one photo. one: where layout.py put it."""
    row, wide = one.card.thing, one.picture[0]
    shape = one.card.shape
    wides = [layout.chosen_wide(shape, size) for size in range(len(c.PHOTO_SIZES))]
    bigger = [size for size, other in enumerate(wides) if other > wide * A_LITTLE]
    smaller = [size for size, other in enumerate(wides) if other * A_LITTLE < wide]
    warning = ""
    if row.size is not None:
        warning = "bl_blurred" if bills.hard_to_read(row, wide) else "bl_tiny" if layout.is_tiny(shape, wide) else ""
    return {"kind": "photo", "id": "f-" + row.key, "file": row, "expense": one.card.bill, "own": row.size is None, "warning": warning,
            "bigger": bigger[0] if bigger else None, "smaller": smaller[-1] if smaller else None, "act": reverse("travel:file_size", args=[row.key])}


def _paper(expense):
    return {"kind": "paper", "id": "p-" + expense.key, "expense": expense, "paper": expense.paper or c.SMALL,
            "act": reverse("travel:paper_size", args=[expense.key])}


def _context(viewer, trip):
    """Every page with what stands on it, and what can be changed there."""
    placed, sheets = trip_report.placed(trip)
    pages, seen = [], set()
    for cards in placed:
        changes = []
        for one in cards:
            card, more = one.card, None
            if card.kind == layout.PHOTO:
                more = _photo(one)
            elif card.kind == layout.PASTE or card.thing == c.BIGGER:
                more = _paper(card.bill)
            if more and more["id"] not in seen:
                seen.add(more["id"])
                changes.append(more)
        pages.append({"cards": [_drawn(one) for one in cards], "changes": changes, "sheet": None})
    pages += [{"cards": [], "changes": [_paper(one)], "sheet": one} for one in sheets]
    return {"trip": trip, "pages": pages, "may": expenses.may_size(viewer, trip), "papers": [code for code, _ in c.PAPERS],
            "ready": trip_report.ready(trip), "empty_top": _on_page(layout.SIDE, layout.TOP, layout.WIDE, layout.HEAD)}


@require_safe
@access.trip_page
def bills_page(request, viewer, key):
    return page(request, viewer, "bills/bills.html", _context(viewer, access.trip_for(viewer, key)))


def _changed(request, viewer, trip, work, place):
    """Saves a size. bills.js gets the new pages alone; without it the page opens again at the same bill."""
    if request.META.get("HTTP_X_REQUESTED_WITH") == "XMLHttpRequest":
        try:
            work()
        except Refused as refused:
            return refused_json(request, viewer, refused)
        return page(request, viewer, "bills/pages.html", _context(viewer, trip))
    act(request, viewer, work)
    return HttpResponseRedirect("{}#{}".format(reverse("travel:bills", args=[trip.key]), place))


@require_POST
@access.trip_page
def file_size(request, viewer, key):
    """size: a place in PHOTO_SIZES, or nothing when the photo is to be fitted by itself."""
    row, size = access.file_for(viewer, key), request.POST.get("size", "")
    return _changed(request, viewer, row.expense.trip, lambda: expenses.set_size(viewer, row, size or None), "f-" + row.key)


@require_POST
@access.trip_page
def paper_size(request, viewer, key):
    one = access.expense_for(viewer, key)
    return _changed(request, viewer, one.trip, lambda: expenses.set_paper(viewer, one, request.POST.get("paper", "")), "p-" + one.key)
