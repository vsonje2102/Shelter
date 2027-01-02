"""The trip report as a PDF: made, fetched and wiped as the appraisal reports are (appraisal/services/pdf.py), because bills are as
private. The ids stand in travel's own table until the service's copy is written over. Both kinds of report go to the service
under the same type, so nothing has to be set up there for this one."""

from django.http import HttpResponse

from appraisal.services import pdf
from travel.models import PdfToEmpty
from travel.services import trip_report

NotMade = pdf.NotMade


def file_name(trip):
    return "Trip report {}.pdf".format(trip.number)


def download(trip):
    """The answer with the PDF, or NotMade. Nothing is kept here either: every download makes the report afresh."""
    response = HttpResponse(pdf.made(trip_report.html(trip), PdfToEmpty), content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="{}"'.format(file_name(trip))
    response["X-Content-Type-Options"] = "nosniff"
    return response
