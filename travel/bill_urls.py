"""Addresses of bill photos, of the page on which their size is set, and of the two printed reports. Included by travel/urls.py."""

from django.conf.urls import url

from travel import bill_views

KEY = r"(?P<key>[A-Za-z0-9_-]{8,24})"

urlpatterns = [
    url(r"^bill/" + KEY + r"/$", bill_views.file, name="file"),
    url(r"^bill/" + KEY + r"/size/$", bill_views.file_size, name="file_size"),
    url(r"^expense/" + KEY + r"/paper/$", bill_views.paper_size, name="paper_size"),
    url(r"^trip/" + KEY + r"/bills/$", bill_views.bills_page, name="bills"),
    url(r"^trip/" + KEY + r"/report\.pdf$", bill_views.report, name="report"),
    url(r"^trip/" + KEY + r"/short\.pdf$", bill_views.report_short, name="report_short"),
]
