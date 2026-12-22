from django.urls import path

from downloader.views import (
    ApiIndexView,
    HealthView,
    JobCancelView,
    JobDetailView,
    JobDownloadView,
    JobListCreateView,
    JobRetryView,
    ResolvePlaylistView,
    TrackDownloadView,
    TrackRetryView,
)

app_name = "downloader"

urlpatterns = [
    path("", ApiIndexView.as_view(), name="api-index"),
    path("health/", HealthView.as_view(), name="health"),
    path("resolve/", ResolvePlaylistView.as_view(), name="resolve-playlist"),
    path("jobs/", JobListCreateView.as_view(), name="job-list"),
    path("jobs/<uuid:job_id>/", JobDetailView.as_view(), name="job-detail"),
    path("jobs/<uuid:job_id>/download/", JobDownloadView.as_view(), name="job-download"),
    path("jobs/<uuid:job_id>/cancel/", JobCancelView.as_view(), name="job-cancel"),
    path("jobs/<uuid:job_id>/retry/", JobRetryView.as_view(), name="job-retry"),
    path("tracks/<uuid:track_id>/download/", TrackDownloadView.as_view(), name="track-download"),
    path("tracks/<uuid:track_id>/retry/", TrackRetryView.as_view(), name="track-retry"),
]
