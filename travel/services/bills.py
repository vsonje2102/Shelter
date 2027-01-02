"""Photos and PDFs of bills: what may come in, how they are kept, and how two of them are found to be the same.

A photo is opened, turned upright and written anew as JPEG, so nothing that a phone put beside the picture (the place, a hidden
file) is kept. A PDF is kept as it came and is only ever offered as a download. Files lie under media/travel_bills with a random
name. Only travel/access.py opens them.
"""

import hashlib
import io
import os
import warnings

from django.conf import settings
from django.http import FileResponse, Http404
from django.utils import timezone
from PIL import Image, ImageOps

from travel import constants as c
from travel.models import BillFile, new_file_name
from travel.services.refused import Refused

FOLDER = "travel_bills"
MOST_BYTES = 20 * 1024 * 1024
MOST_PIXELS = 60 * 1000 * 1000          # a 50 megapixel phone; more than that is no photo of a bill
MOST_PIXELS_OTHER = 25 * 1000 * 1000    # PNG and WEBP have to be opened whole
LONG_SIDE, VERY_LONG = 2000, 5000       # a long receipt keeps more, so that its print stays readable
FORMATS = ("JPEG", "PNG", "WEBP")
LOOKS_ALIKE = 5                         # of 64 signs


def full_path(path):
    return os.path.join(settings.MEDIA_ROOT, path)


def forget(rows):
    """Takes files away again that were written for an expense that was then not saved."""
    for row in rows:
        try:
            os.remove(full_path(row.path))
        except OSError:
            pass


def _write(content, ending):
    folder = os.path.join(FOLDER, timezone.localdate().strftime("%Y-%m"))
    os.makedirs(full_path(folder), exist_ok=True)
    path = os.path.join(folder, new_file_name() + ending)
    with open(full_path(path), "wb") as handle:
        handle.write(content)
    return path


def _opened(content):
    """The picture, upright and without anything beside it. Refused where it is none, or far too large."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            picture = Image.open(io.BytesIO(content), formats=FORMATS)
            if picture.size[0] * picture.size[1] > (MOST_PIXELS if picture.format == "JPEG" else MOST_PIXELS_OTHER):
                raise Refused("photo_large")
            picture.draft("RGB", (LONG_SIDE * 2, LONG_SIDE * 2))   # JPEG: read smaller at once, which saves memory
            picture = ImageOps.exif_transpose(picture)
            if picture.mode in ("RGBA", "LA", "P"):
                picture = picture.convert("RGBA")
                ground = Image.new("RGB", picture.size, "white")
                ground.paste(picture, mask=picture.split()[-1])
                picture = ground
            return picture.convert("RGB")
    except Refused:
        raise
    except Exception:  # noqa: BLE001 - whatever is wrong inside the file, it is no photo we can keep
        raise Refused("photo_bad")


def look_of(picture):
    """64 signs of how light falls over the picture. Two photos of one bill differ in a few of them."""
    small = picture.convert("L").resize((9, 8), Image.LANCZOS)
    dots = list(small.getdata())
    bits = 0
    for row in range(8):
        for place in range(8):
            bits = bits << 1 | (dots[row * 9 + place] > dots[row * 9 + place + 1])
    return "{:016x}".format(bits)


def keep(expense, upload):
    """Stores one uploaded file for an expense. The caller holds the trip's lock."""
    if upload.size > MOST_BYTES:
        raise Refused("photo_large")
    content = upload.read()
    row = BillFile(expense=expense, print_mark=hashlib.sha256(content).hexdigest())
    if content[:1024].lstrip().startswith(b"%PDF-"):
        row.is_pdf, row.name = True, os.path.basename(upload.name or "")[:120]
        row.path, row.weight = _write(content, ".pdf"), len(content)
        row.save()
        return row
    picture = _opened(content)
    wide, high = picture.size
    longest = VERY_LONG if min(wide, high) * 2.6 < max(wide, high) else LONG_SIDE
    if max(wide, high) > longest:
        part = longest / max(wide, high)
        picture = picture.resize((max(1, round(wide * part)), max(1, round(high * part))), Image.LANCZOS)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=80, optimize=True)
    row.width, row.height = picture.size
    row.look_mark = look_of(picture)
    row.path, row.weight = _write(out.getvalue(), ".jpg"), out.tell()
    row.save()
    return row


def response(row):
    """The file itself, for somebody who may open the trip."""
    try:
        handle = open(full_path(row.path), "rb")
    except OSError:
        raise Http404
    answer = FileResponse(handle, content_type="application/pdf" if row.is_pdf else "image/jpeg")
    name = "bill-{}-{}.{}".format(row.expense.label, row.pk, "pdf" if row.is_pdf else "jpg")
    answer["Content-Disposition"] = '{}; filename="{}"'.format("attachment" if row.is_pdf else "inline", name)
    answer["X-Content-Type-Options"] = "nosniff"
    answer["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return answer


def _differs(one, other):
    return bin(int(one, 16) ^ int(other, 16)).count("1")


def same_as(row):
    """Other bills that are the same file, or a photo that looks the same, on any trip."""
    others = BillFile.objects.filter(removed_at__isnull=True, expense__removed_at__isnull=True).exclude(pk=row.pk).select_related("expense__trip")
    found = list(others.filter(print_mark=row.print_mark))
    if row.look_mark:
        known = {one.pk for one in found}
        marks = others.filter(is_pdf=False, created_on__gte=timezone.now() - timezone.timedelta(days=400)).exclude(look_mark="").values_list("pk", "look_mark")
        alike = [pk for pk, mark in marks if pk not in known and _differs(mark, row.look_mark) <= LOOKS_ALIKE]
        found += list(others.filter(pk__in=alike[:5]))
    return found


def biggest(row):
    """Width in mm of this photo at the largest size that fits on a page of the report."""
    from travel.services import layout

    return min(layout.FULLW, layout.FULLH * row.width / row.height)


def is_blurred(row, size):
    """At this size fewer than 75 dots to an inch are left: hard to read."""
    return bool(row.width and size is not None and row.width / (biggest(row) * c.PHOTO_SIZES[size] / 25.4) < 75)
