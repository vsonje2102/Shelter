from django.conf.urls import include, url

app_name = "travel"

urlpatterns = [
    url(r"^", include("travel.team_urls")),
    url(r"^", include("travel.office_urls")),
]
