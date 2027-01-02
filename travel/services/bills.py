"""Photos and PDFs of bills: what may come in, how they are kept, and how two of them are found to be the same.

A photo is opened, turned upright and written anew as JPEG, so nothing that a phone put beside the picture (the place, a hidden
file) is kept. A PDF is kept as it came and is only ever offered as a download. Files lie under media/travel_bills with a random
name. Only travel/access.py opens them.
"""

import hashlib
import io
import os

from django.conf import settings
from django.db.models import Q
from django.http import FileResponse, Http404
from django.utils import timezone
from PIL import Image, ImageChops, ImageFilter, ImageOps

from travel.models import BillFile, new_file_name
from travel.services import layout
from travel.services.refused import Refused

FOLDER = "travel_bills"
MOST_BYTES = 20 * 1024 * 1024
MOST_PIXELS = 60 * 1000 * 1000          # a 50 megapixel phone; more than that is no photo of a bill
MOST_PIXELS_OTHER = 16 * 1000 * 1000    # PNG and WEBP have to be opened whole
REMOVED_DAYS = 30                       # so long the file of a removed photo stays on the disk
LONG_SIDE, VERY_LONG = 2000, 5000       # a long receipt keeps more, so that its print stays readable
FORMATS = ("JPEG", "PNG", "WEBP")       # a JPEG with a second picture inside, as some phones make, opens as MPO
SMALL_SIDE = 400                        # the copy for lists and the preview of the report
LOOKS_ALIKE = 5                         # of 64 signs: worth a closer look
CELL, SAME_PICTURE = 10, 5              # the closer look: no cell of so many dots differs by more than this, of 255


def full_path(path):
    return os.path.join(settings.MEDIA_ROOT, path)


def _small_path(row):
    return full_path(row.path[:-4] + "-small.jpg")


def forget(rows):
    """Takes files away again that were written for an expense that was then not saved."""
    for row in rows:
        _delete(row)


def _delete(row):
    """The file and its small copy."""
    return _remove(_small_path(row)) and _remove(full_path(row.path))


def _remove(path):
    """False where the disk refuses it. A file that is gone already is fine."""
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


def delete_removed():
    """Deletes the files of photos and expenses that were removed long ago; nobody can open them any more. Their rows stay, without
    a path. Returns (how many, how many the disk refused)."""
    before = timezone.now() - timezone.timedelta(days=REMOVED_DAYS)
    rows = list(BillFile.objects.filter(Q(removed_at__lt=before) | Q(expense__removed_at__lt=before)).exclude(path=""))
    gone = [row.pk for row in rows if _delete(row)]
    BillFile.objects.filter(pk__in=gone).update(path="")
    return len(gone), len(rows) - len(gone)


def _write(content, ending):
    folder = os.path.join(FOLDER, timezone.localdate().strftime("%Y-%m"))
    os.makedirs(full_path(folder), exist_ok=True)
    path = os.path.join(folder, new_file_name() + ending)
    try:
        with open(full_path(path), "wb") as handle:
            handle.write(content)
    except OSError:     # the disk is full: half a file must not stay there
        _remove(full_path(path))
        raise
    return path


def _longest(wide, high):
    return VERY_LONG if min(wide, high) * 2.6 < max(wide, high) else LONG_SIDE


def _opened(content):
    """The picture, upright, not larger than it is kept, and without anything beside it. Refused where it is none, or far too
    large. Measured with Pillow 8.4: a 48 megapixel JPEG takes 40 to 150 MB of memory, a PNG or WEBP of 16 megapixels up to 250 MB."""
    try:
        picture = Image.open(io.BytesIO(content), formats=FORMATS)
    except Image.DecompressionBombError:
        raise Refused("photo_large")
    except Exception:  # noqa: BLE001 - whatever is wrong inside the file, it is no photo we can keep
        raise Refused("photo_bad")
    wide, high = picture.size
    jpeg = picture.format in ("JPEG", "MPO")
    if wide * high > (MOST_PIXELS if jpeg else MOST_PIXELS_OTHER):
        raise Refused("photo_large")
    longest = _longest(wide, high)
    part = min(1, longest / max(wide, high))
    try:
        if jpeg:
            picture.draft("RGB", (max(1, int(wide * part)), max(1, int(high * part))))   # read smaller at once, which saves most of the memory
        elif part <= .5 and picture.mode in ("RGB", "RGBA", "L"):
            picture = _with_exif(picture.reduce(int(1 / part)), picture)   # before any other copy of it is made
        picture = ImageOps.exif_transpose(_plain(picture))
        if max(picture.size) > longest:
            part = longest / max(picture.size)
            picture = picture.resize([max(1, round(side * part)) for side in picture.size], Image.LANCZOS)
        return picture
    except Exception:  # noqa: BLE001 - as above: also a photo that broke off on the way
        raise Refused("photo_bad")


def _with_exif(picture, source):
    """Keeps the note which side is up through a change of the picture. It is not written into the file that is kept."""
    if source.info.get("exif"):
        picture.info["exif"] = source.info["exif"]
    return picture


def _plain(picture):
    """In ordinary colours, on white where it was see-through."""
    source = picture
    if picture.mode.startswith("I"):      # a scan with 16 bits of grey
        picture = picture.convert("I").point(lambda dot: dot * (1 / 256)).convert("L")
    if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
        picture = picture.convert("RGBA")
        ground = Image.new("RGB", picture.size, "white")
        ground.paste(picture, mask=picture.getchannel("A"))
        picture = ground
    return _with_exif(picture.convert("RGB"), source)


def look_of(picture):
    """64 signs of how light falls over the picture, which quickly finds the pictures that may be the same."""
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
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=80, optimize=True)
    row.width, row.height = picture.size
    row.look_mark = look_of(picture)
    row.path, row.weight = _write(out.getvalue(), ".jpg"), out.tell()
    row.save()
    return row


# ---------------------------------------------------------------- showing them

def _read(row, wide, high, top=0, bottom=None):
    """A part of a kept photo in about this size, or None where the file is gone."""
    try:
        picture = Image.open(full_path(row.path), formats=("JPEG",))
        if bottom is None or (top, bottom) == (0, picture.size[1]):
            picture.draft("RGB", (wide, high))
            return picture.resize((wide, high), Image.LANCZOS)
        return picture.resize((wide, high), Image.LANCZOS, box=(0, top, picture.size[0], bottom))
    except (OSError, ValueError, SyntaxError):
        return None


def printed(row, wide, top, bottom):
    """JPEG of a part of a photo for the report: so many dots wide, and never more than it has. None where the file is gone."""
    wide = max(1, min(row.width, int(round(wide))))
    picture = _read(row, wide, max(1, int(round(wide * (bottom - top) / row.width))), top, bottom)
    if picture is None:
        return None
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=72, optimize=True)
    return out.getvalue()


def _small(row):
    """Path of the small copy, made when it is first asked for and kept beside the photo."""
    path = _small_path(row)
    if os.path.exists(path):
        return path
    part = SMALL_SIDE / max(row.width, row.height, 1)
    if part >= 1:
        return full_path(row.path)
    picture = _read(row, max(1, round(row.width * part)), max(1, round(row.height * part)))
    if picture is None:
        raise Http404
    unfinished = "{}.{}".format(path, new_file_name())     # two pages may ask at the same moment
    try:
        picture.save(unfinished, "JPEG", quality=75, optimize=True)
        os.replace(unfinished, path)
    except OSError:                                         # the disk is full: the photo itself does as well
        return full_path(row.path)
    return path


def response(row, small=False):
    """The file itself, or a small copy of a photo, for somebody who may open the trip."""
    try:
        handle = open(_small(row) if small and not row.is_pdf else full_path(row.path), "rb")
    except OSError:
        raise Http404
    answer = FileResponse(handle, content_type="application/pdf" if row.is_pdf else "image/jpeg")
    name = "bill-{}-{}.{}".format(row.expense.label, row.pk, "pdf" if row.is_pdf else "jpg")
    answer["Content-Disposition"] = '{}; filename="{}"'.format("attachment" if row.is_pdf else "inline", name)
    answer["X-Content-Type-Options"] = "nosniff"
    answer["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return answer


# ---------------------------------------------------------------- the same bill again

def _same_picture(row, other):
    """A closer look at two photos. The same picture, sent again or made smaller by a messenger, is the same in every spot; two
    receipts of one shop, or two screenshots of payments, differ where the numbers stand."""
    if not row.height or not other.height or abs(row.width / row.height / (other.width / other.height) - 1) > .02:
        return False
    part = SMALL_SIDE / max(row.width, row.height)
    size = max(1, round(row.width * part)), max(1, round(row.height * part))
    both = [_read(one, *size) for one in (row, other)]
    if None in both:
        return False
    apart = ImageChops.difference(*[one.convert("L").filter(ImageFilter.GaussianBlur(1)) for one in both])
    cells = apart.resize([max(1, side // CELL) for side in size], Image.BOX)
    return cells.getextrema()[1] <= SAME_PICTURE


def looks():
    """[(id of a photo, its look_mark as a number)] of the last 400 days. Read once where many photos are compared."""
    since = timezone.now() - timezone.timedelta(days=400)
    rows = BillFile.objects.filter(removed_at__isnull=True, expense__removed_at__isnull=True, is_pdf=False, created_on__gte=since).exclude(look_mark="")
    return [(pk, int(mark, 16)) for pk, mark in rows.values_list("pk", "look_mark")]


def same_as(row, marks=None):
    """Other bills that are the same file or the same picture, on any trip. A bill that was photographed a second time looks too
    different to be found here; the same day and amount show that one."""
    others = BillFile.objects.filter(removed_at__isnull=True, expense__removed_at__isnull=True).exclude(pk=row.pk).select_related("expense__trip")
    found = list(others.filter(print_mark=row.print_mark))
    if row.look_mark:
        known, own = {one.pk for one in found} | {row.pk}, int(row.look_mark, 16)
        alike = sorted((bin(own ^ mark).count("1"), pk) for pk, mark in (looks() if marks is None else marks) if pk not in known)
        near = [pk for apart, pk in alike[:12] if apart <= LOOKS_ALIKE]
        found += [one for one in others.filter(pk__in=near) if _same_picture(row, one)]
    return found


# ---------------------------------------------------------------- their size in the report

def shape(row):
    """Width by height of a photo as it is printed: a very long receipt stands there in parts beside each other."""
    top, bottom = layout.parts(row.width, row.height)[0]
    return row.width / (bottom - top)


def hard_to_read(row, wide):
    """True where a photo that is printed so many mm wide has too few dots for its letters."""
    return bool(row.width and row.width / wide * 25.4 < layout.READABLE)


def is_blurred(row, size):
    """The same for one of the sizes that plus and minus step through. By itself a photo never gets so large."""
    return bool(row.width and size is not None and hard_to_read(row, layout.chosen_wide(shape(row), size)))
