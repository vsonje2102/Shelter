"""Addresses of the pages for managers and accounts. Included by travel/urls.py."""

from django.conf.urls import url

from travel import office_views, settings_views

KEY = r"(?P<key>[A-Za-z0-9_-]{8,24})"

urlpatterns = [
    url(r"^manager/$", office_views.manager, name="manager"),
    url(r"^manager/away/$", office_views.away, name="away"),
    url(r"^accounts/$", office_views.accounts, name="accounts"),
    url(r"^accounts/mail/(?P<pk>[0-9]{1,9})/again/$", office_views.mail_again, name="mail_again"),
    url(r"^trip/" + KEY + r"/office/$", office_views.office_act, name="office_act"),
    url(r"^settings/$", settings_views.rules, name="settings"),
    url(r"^settings/rates/$", settings_views.rates_page, name="rates"),
    url(r"^settings/rates/excel/$", settings_views.rates_upload, name="rates_excel"),
    url(r"^settings/rates/template\.xlsx$", settings_views.rates_template, name="rates_template"),
    url(r"^settings/places/$", settings_views.places, name="places"),
    url(r"^settings/work/$", settings_views.works, name="works"),
    url(r"^settings/work/excel/$", settings_views.works_upload, name="works_excel"),
    url(r"^settings/work/template\.xlsx$", settings_views.works_template, name="works_template"),
    url(r"^settings/people/$", settings_views.people, name="office_people"),
    url(r"^settings/guide/$", settings_views.guide, name="office_guide"),
]
