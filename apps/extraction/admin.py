"""
XtraVal — Extraction App Admin
File: apps/extraction/admin.py

Registers ExtractionJob and ExtractedRecord in Django admin so you
can inspect, filter, and manage extraction results through the web UI.

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/admin.py
"""

from django.contrib import admin
from apps.extraction.models import ExtractionJob, ExtractedRecord


# ════════════════════════════════════════════════════════════════
# ExtractionJob Admin
# ════════════════════════════════════════════════════════════════

@admin.register(ExtractionJob)
class ExtractionJobAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "facility_name",
        "register_type_display",
        "model_name",
        "status",
        "records_extracted",
        "records_flagged",
        "page_quality",
        "processing_time_display",
        "created_at",
    ]

    list_filter = [
        "status",
        "model_type",
        "model_name",
        "register_image__register_type",
        "page_quality",
        "created_at",
    ]

    search_fields = [
        "register_image__facility__ephc_name",
        "model_name",
    ]

    readonly_fields = [
        "register_image",
        "model_type",
        "model_name",
        "status",
        "processing_time_seconds",
        "input_tokens",
        "output_tokens",
        "estimated_cost_usd",
        "records_extracted",
        "records_flagged",
        "total_rows_detected",
        "unreadable_rows",
        "page_quality",
        "raw_response",
        "error_message",
        "created_at",
        "updated_at",
    ]

    ordering = ["-created_at"]

    def facility_name(self, obj):
        return obj.register_image.facility.ephc_name
    facility_name.short_description = "Facility"

    def register_type_display(self, obj):
        return obj.register_image.get_register_type_display()
    register_type_display.short_description = "Register"

    def processing_time_display(self, obj):
        if obj.processing_time_seconds:
            return f"{obj.processing_time_seconds:.1f}s"
        return "—"
    processing_time_display.short_description = "Time"


# ════════════════════════════════════════════════════════════════
# ExtractedRecord Admin
# ════════════════════════════════════════════════════════════════

@admin.register(ExtractedRecord)
class ExtractedRecordAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "facility_name",
        "register_type",
        "serial_number_display",
        "confidence_display",
        "is_valid",
        "verification_status",
        "was_corrected_display",
        "created_at",
    ]

    list_filter = [
        "register_type",
        "is_valid",
        "verification_status",
        "extraction_job__model_name",
        "created_at",
    ]

    search_fields = [
        "extraction_job__register_image__facility__ephc_name",
    ]

    readonly_fields = [
        "extraction_job",
        "record_index",
        "register_type",
        "extracted_data",
        "is_valid",
        "validation_errors",
        "confidence",
        "created_at",
        "updated_at",
    ]

    # Fields that reviewers CAN edit (the verification workflow)
    fields = [
        "extraction_job",
        "record_index",
        "register_type",
        "extracted_data",
        "is_valid",
        "validation_errors",
        "confidence",
        "verification_status",
        "verified_by",
        "verified_at",
        "corrected_data",
        "created_at",
        "updated_at",
    ]

    ordering = ["-created_at"]

    def facility_name(self, obj):
        return obj.extraction_job.register_image.facility.ephc_name
    facility_name.short_description = "Facility"

    def serial_number_display(self, obj):
        return obj.extracted_data.get(
            "serial_number",
            obj.extracted_data.get("child_id", f"idx:{obj.record_index}")
        )
    serial_number_display.short_description = "S/N"

    def confidence_display(self, obj):
        if obj.confidence >= 0.9:
            return f"🟢 {obj.confidence:.0%}"
        elif obj.confidence >= 0.7:
            return f"🟡 {obj.confidence:.0%}"
        else:
            return f"🔴 {obj.confidence:.0%}"
    confidence_display.short_description = "Confidence"

    def was_corrected_display(self, obj):
        if obj.corrected_data:
            count = len(obj.corrected_data)
            return f"Yes ({count} field{'s' if count > 1 else ''})"
        return "—"
    was_corrected_display.short_description = "Corrected"
