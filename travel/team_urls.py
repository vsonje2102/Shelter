"""Addresses of the pages for the team. Included by travel/urls.py."""

from django.conf.urls import url

from travel import expense_views, team_views

KEY = r"(?P<key>[A-Za-z0-9_-]{8,24})"

urlpatterns = [
    url(r"^$", team_views.home, name="home"),
    url(r"^language/$", team_views.language, name="language"),
    url(r"^token\.json$", team_views.token, name="token"),
    url(r"^ask/$", team_views.ask, name="ask"),
    url(r"^ask/count\.json$", team_views.ask_count, name="ask_count"),
    url(r"^mine/$", team_views.mine, name="mine"),
    url(r"^guide/$", team_views.guide, name="guide"),
    url(r"^trip/" + KEY + r"/$", team_views.trip, name="trip"),
    url(r"^trip/" + KEY + r"/change/$", team_views.trip_edit, name="trip_edit"),
    url(r"^trip/" + KEY + r"/act/$", team_views.trip_act, name="trip_act"),
    url(r"^trip/" + KEY + r"/days/$", team_views.days, name="days"),
    url(r"^trip/" + KEY + r"/people/$", team_views.people, name="people"),
    url(r"^trip/" + KEY + r"/team/$", team_views.team_money, name="team_money"),
    url(r"^trip/" + KEY + r"/send/$", team_views.send, name="send"),
    url(r"^trip/" + KEY + r"/expense/$", expense_views.expense_add, name="expense_add"),
    url(r"^expense/" + KEY + r"/$", expense_views.expense, name="expense"),
    url(r"^expense/" + KEY + r"/act/$", expense_views.expense_act, name="expense_act"),
]
