from django.conf.urls import url

from travel import report_views as views

KEY = r"(?P<key>[A-Za-z0-9_-]{8,24})"

urlpatterns = [
    url(r"^reports/$", views.reports, name="reports"),
    url(r"^reports/(?P<kind>[a-z]+)\.xlsx$", views.report_excel, name="report_excel"),
    url(r"^reports/(?P<kind>[a-z]+)/$", views.report_page, name="report_page"),
    url(r"^trip/" + KEY + r"/trip\.xlsx$", views.trip_excel, name="trip_excel"),
]
