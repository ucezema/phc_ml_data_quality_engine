"""
XtraVal — Capture App URL Configuration
File: apps/capture/urls.py

This file defines the API endpoints for the capture app.
Each URL pattern maps a web address to a view function/class
that handles the request.

These URLs are included in the root config/urls.py under
the prefix 'api/capture/', so the full paths become:
    POST   /api/capture/upload/          → upload a register image
    GET    /api/capture/images/          → list uploaded images
    GET    /api/capture/images/{id}/     → detail for one image
    GET    /api/capture/facilities/      → list all facilities in crosswalk
"""

from django.urls import path
from . import views

# app_name is used for reverse URL lookups:
#   reverse('capture:image-upload') → '/api/capture/upload/'
app_name = "capture"

urlpatterns = [
    # Image upload endpoint — receives POST with image + metadata
    path("upload/", views.ImageUploadView.as_view(), name="image-upload"),
    # List all uploaded images (with filters)
    path("images/", views.ImageListView.as_view(), name="image-list"),
    # Detail view for a single image
    path("images/<int:pk>/", views.ImageDetailView.as_view(), name="image-detail"),
    # List all facilities from the crosswalk
    path("facilities/", views.FacilityListView.as_view(), name="facility-list"),
]
