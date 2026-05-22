"""
XtraVal — Extraction App URLs
File: apps/extraction/urls.py

Wire up the extraction API endpoints.

INCLUDE IN config/urls.py:
  from django.urls import path, include

  urlpatterns = [
      ...
      path("api/extraction/", include("apps.extraction.urls")),
  ]

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/urls.py
"""

from django.urls import path
from apps.extraction.views import (
    ExtractionJobListView,
    ExtractionJobDetailView,
    ExtractedRecordListView,
    RecordVerifyView,
    extraction_stats,
)

app_name = "extraction"

urlpatterns = [
    # ── Jobs ────────────────────────────────────────────────────
    # GET /api/extraction/jobs/         → list all jobs
    # GET /api/extraction/jobs/<id>/    → job detail with records
    path("jobs/", ExtractionJobListView.as_view(), name="job-list"),
    path("jobs/<int:pk>/", ExtractionJobDetailView.as_view(), name="job-detail"),

    # ── Records ─────────────────────────────────────────────────
    # GET   /api/extraction/records/              → list records
    # PATCH /api/extraction/records/<id>/verify/   → verify/correct/reject
    path("records/", ExtractedRecordListView.as_view(), name="record-list"),
    path("records/<int:pk>/verify/", RecordVerifyView.as_view(), name="record-verify"),

    # ── Stats ───────────────────────────────────────────────────
    # GET /api/extraction/stats/        → pipeline summary
    path("stats/", extraction_stats, name="stats"),
]
