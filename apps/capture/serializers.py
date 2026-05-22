"""
XtraVal — Capture App Serializers
File: apps/capture/serializers.py

Serializers convert Django model instances to/from JSON.
When someone sends a POST request with JSON data, the serializer
validates the data and converts it into a model instance.
When someone GETs data, the serializer converts model instances
into JSON for the response.

Think of them as the "translators" between your API and database.
"""

from rest_framework import serializers
from .models import FacilityCrosswalk, RegisterImage, DataSourceLog


class FacilityCrosswalkSerializer(serializers.ModelSerializer):
    """
    Serializer for the FacilityCrosswalk model.

    ModelSerializer automatically creates fields for all model fields.
    'fields = "__all__"' includes every field. You can also list
    specific fields: fields = ["ephc_id", "ephc_name", "lga"]
    """

    class Meta:
        model = FacilityCrosswalk
        fields = "__all__"
        # These fields should not be editable via the API
        read_only_fields = ["created_at", "updated_at"]


class RegisterImageSerializer(serializers.ModelSerializer):
    """
    Serializer for RegisterImage — used for listing/reading images.

    The 'facility_name' and 'facility_lga' fields are computed from
    the related FacilityCrosswalk object (read-only, for display).
    """

    # source="facility.ephc_name" means:
    # "Get the 'ephc_name' field from the related 'facility' object"
    facility_name = serializers.CharField(source="facility.ephc_name", read_only=True)
    facility_lga = serializers.CharField(source="facility.lga", read_only=True)

    class Meta:
        model = RegisterImage
        fields = "__all__"
        read_only_fields = [
            "s3_key",
            "s3_url",
            "file_size_bytes",
            "processing_status",
            "created_at",
            "updated_at",
        ]


class ImageUploadSerializer(serializers.Serializer):
    """
    Serializer for the image upload endpoint.

    This is NOT a ModelSerializer — it's a plain Serializer because
    the upload endpoint receives raw form data (image file + metadata)
    that needs custom processing before creating a RegisterImage.
    """

    # The image file itself — sent as multipart/form-data
    image = serializers.ImageField(help_text="The register page photograph")

    # Metadata fields — sent alongside the image
    facility_id = serializers.IntegerField(
        help_text="The ephc_id from the FacilityCrosswalk"
    )

    register_type = serializers.ChoiceField(
        choices=["anc", "ri", "delivery", "msf"],
        help_text="Which register or form type",
    )

    month = serializers.DateField(
        input_formats=["%Y-%m", "%Y-%m-%d"],
        help_text="Reporting month in YYYY-MM format",
    )

    page_number = serializers.IntegerField(
        min_value=1, max_value=100, help_text="Page number (1-100)"
    )

    def validate_facility_id(self, value):
        """
        Custom validation: check that the facility exists in our crosswalk.
        This method is auto-called by DRF because it's named
        validate_{field_name}.
        """
        if not FacilityCrosswalk.objects.filter(ephc_id=value).exists():
            raise serializers.ValidationError(
                f"No facility with ephc_id={value} in the crosswalk."
            )
        return value


class DataSourceLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataSourceLog
        fields = "__all__"
        read_only_fields = ["created_at"]
