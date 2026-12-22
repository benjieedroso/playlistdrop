from django.urls import include, path, re_path

from downloader.frontend import spa_view
from downloader.views import api_not_found

urlpatterns = [
    path("api/", include("downloader.urls")),
    re_path(r"^api(?:/.*)?$", api_not_found),
    re_path(r"^(?P<path>.*)$", spa_view),
]
