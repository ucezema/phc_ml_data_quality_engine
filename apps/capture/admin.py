"""
XtraVal — Capture App Admin Configuration
File: apps/capture/admin.py

This file registers your models with Django's admin interface,
so you can view, search, filter, and edit records at:
    https://your-domain.com/admin/

Django admin is a built-in web interface for managing your database.
You don't need to build a separate admin UI — this gives you one
for free. It's especially useful for:
    - Verifying the crosswalk data
    - Checking uploaded images and their processing status
    - Reviewing data pull logs
"""

from django.contrib import admin
from .models import FacilityCrosswalk, RegisterImage, DataSourceLog


# ════════════════════════════════════════════════════════════════
# FacilityCrosswalk Admin
# ════════════════════════════════════════════════════════════════
@admin.register(FacilityCrosswalk)
class FacilityCrosswalkAdmin(admin.ModelAdmin):
    """
    @admin.register() is a decorator — it tells Django:
    "Use this class to configure how FacilityCrosswalk appears in admin."
    """

    # Columns shown in the list view (the table of all facilities)
    list_display = [
        "ephc_id",
        "ephc_name",
        "dhis2_uid",
        "lga",
        "phc_type",
        "match_method",
        "match_confidence",
        "is_verified",
    ]

    # Filters in the right sidebar — click to filter the list
    list_filter = [
        "lga",
        "phc_type",
        "match_method",
        "is_verified",
        "is_pilot",
    ]

    # Fields you can search by (search bar at top of list)
    search_fields = [
        "ephc_name",
        "dhis2_name",
        "lga",
    ]

    # Fields that can be edited directly in the list view
    # (click the field to edit without opening the detail page)
    list_editable = [
        "is_verified",
    ]

    # How many records per page
    list_per_page = 50


# ════════════════════════════════════════════════════════════════
# RegisterImage Admin
# ════════════════════════════════════════════════════════════════
@admin.register(RegisterImage)
class RegisterImageAdmin(admin.ModelAdmin):
    list_display = [
        "facility",
        "register_type",
        "month",
        "page_number",
        "processing_status",
        "source",
        "uploaded_by",
        "created_at",
    ]

    list_filter = [
        "register_type",
        "processing_status",
        "source",
        "month",
    ]

    search_fields = [
        "facility__ephc_name",  # Double underscore = search across the FK relationship
        "uploaded_by",
    ]

    # Fields that are read-only in the detail view (can't be edited)
    readonly_fields = [
        "s3_key",
        "s3_url",
        "file_size_bytes",
        "created_at",
        "updated_at",
    ]

    list_per_page = 50


# ════════════════════════════════════════════════════════════════
# DataSourceLog Admin
# ════════════════════════════════════════════════════════════════
@admin.register(DataSourceLog)
class DataSourceLogAdmin(admin.ModelAdmin):
    list_display = [
        "source",
        "pull_date",
        "period_start",
        "period_end",
        "records_fetched",
        "status",
    ]

    list_filter = [
        "source",
        "status",
    ]

    # Logs should not be editable — they're an audit trail
    readonly_fields = [
        "source",
        "pull_date",
        "period_start",
        "period_end",
        "records_fetched",
        "status",
        "notes",
        "created_at",
    ]

    list_per_page = 50
