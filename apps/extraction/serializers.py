"""
XtraVal — Extraction App Serializers
File: apps/extraction/serializers.py

Django REST Framework serializers for the extraction models.
These power the API endpoints that the verification interface
(React frontend) uses to display and update extracted records.

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/serializers.py
"""

from rest_framework import serializers
from apps.extraction.models import ExtractionJob, ExtractedRecord


# ════════════════════════════════════════════════════════════════
# ExtractedRecord Serializers
# ════════════════════════════════════════════════════════════════

class ExtractedRecordSerializer(serializers.ModelSerializer):
    """
    Full serializer for displaying extracted records in the
    verification interface.
    """
    facility_name = serializers.CharField(
        source="extraction_job.register_image.facility.ephc_name",
        read_only=True,
    )
    register_type_display = serializers.CharField(
        source="extraction_job.register_image.get_register_type_display",
        read_only=True,
    )
    image_url = serializers.URLField(
        source="extraction_job.register_image.s3_url",
        read_only=True,
    )
    final_data = serializers.DictField(read_only=True)
    was_corrected = serializers.BooleanField(read_only=True)
    correction_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ExtractedRecord
        fields = [
            "id",
            "extraction_job",
            "record_index",
            "register_type",
            "register_type_display",
            "facility_name",
            "image_url",
            "extracted_data",
            "final_data",
            "is_valid",
            "validation_errors",
            "confidence",
            "verification_status",
            "verified_by",
            "verified_at",
            "corrected_data",
            "was_corrected",
            "correction_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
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


class RecordVerificationSerializer(serializers.Serializer):
    """
    Serializer for the verification action — when a reviewer
    approves, corrects, or rejects a record.

    Used by the PATCH endpoint in the verification interface.
    """
    verification_status = serializers.ChoiceField(
        choices=["verified", "corrected", "rejected"],
        help_text="New verification status",
    )
    verified_by = serializers.CharField(
        max_length=100,
        help_text="Name of the reviewer",
    )
    corrected_data = serializers.DictField(
        required=False,
        default=dict,
        help_text=(
            "Dict of corrected fields (only include fields that changed). "
            "Required if verification_status is 'corrected'."
        ),
    )

    def validate(self, data):
        if data["verification_status"] == "corrected" and not data.get("corrected_data"):
            raise serializers.ValidationError(
                "corrected_data is required when status is 'corrected'"
            )
        return data


# ════════════════════════════════════════════════════════════════
# ExtractionJob Serializers
# ════════════════════════════════════════════════════════════════

class ExtractionJobSerializer(serializers.ModelSerializer):
    """
    Serializer for ExtractionJob — includes summary info and
    nested records.
    """
    facility_name = serializers.CharField(
        source="register_image.facility.ephc_name",
        read_only=True,
    )
    register_type = serializers.CharField(
        source="register_image.register_type",
        read_only=True,
    )
    register_type_display = serializers.CharField(
        source="register_image.get_register_type_display",
        read_only=True,
    )
    month = serializers.DateField(
        source="register_image.month",
        read_only=True,
    )
    page_number = serializers.IntegerField(
        source="register_image.page_number",
        read_only=True,
    )
    image_url = serializers.SerializerMethodField()
    records = ExtractedRecordSerializer(many=True, read_only=True)

    # Computed fields
    pending_review_count = serializers.SerializerMethodField()
    verified_count = serializers.SerializerMethodField()

    class Meta:
        model = ExtractionJob
        fields = [
            "id",
            "facility_name",
            "register_type",
            "register_type_display",
            "month",
            "page_number",
            "image_url",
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
            "pending_review_count",
            "verified_count",
            "records",
            "created_at",
        ]

    def get_pending_review_count(self, obj):
        return obj.records.filter(verification_status="pending").count()

    def get_verified_count(self, obj):
        return obj.records.exclude(verification_status="pending").count()
    
    def get_image_url(self, obj):
        if obj.register_image:
            return obj.register_image.s3_url
        return None


class ExtractionJobListSerializer(serializers.ModelSerializer):
    """
    Lightweight serializer for listing jobs (without nested records).
    Used in the job queue / dashboard view.
    """
    facility_name = serializers.CharField(
        source="register_image.facility.ephc_name",
        read_only=True,
    )
    register_type = serializers.CharField(
        source="register_image.register_type",
        read_only=True,
    )
    month = serializers.DateField(
        source="register_image.month",
        read_only=True,
    )
    pending_review_count = serializers.SerializerMethodField()

    class Meta:
        model = ExtractionJob
        fields = [
            "id",
            "facility_name",
            "register_type",
            "month",
            "model_name",
            "status",
            "records_extracted",
            "records_flagged",
            "page_quality",
            "pending_review_count",
            "created_at",
        ]

    def get_pending_review_count(self, obj):
        return obj.records.filter(verification_status="pending").count()
