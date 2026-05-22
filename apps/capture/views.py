"""
XtraVal — Capture App Views
File: apps/capture/views.py

Views handle incoming HTTP requests and return responses.
In Django REST Framework, views are Python classes that define
what happens when someone hits an API endpoint.

Each view here corresponds to a URL defined in apps/capture/urls.py.
"""

from datetime import datetime

from django.conf import settings
from rest_framework import generics, status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import FacilityCrosswalk, RegisterImage
from .serializers import (
    FacilityCrosswalkSerializer,
    ImageUploadSerializer,
    RegisterImageSerializer,
)

# Import the S3 handler — you'll build this in src/data_connectors/
# For now, we import boto3 directly. Replace with S3Handler later.
import boto3
from botocore.exceptions import ClientError


# ════════════════════════════════════════════════════════════════
# VIEW 1: ImageUploadView
# ════════════════════════════════════════════════════════════════
# This is the main endpoint that receives register photos.
# It's called from the ephc.online capture UI and from the
# ODK bridge script.
#
# POST /api/capture/upload/
# Content-Type: multipart/form-data
# Authorization: Bearer <jwt_token>
# Body: image file + facility_id + register_type + month + page_number
# ════════════════════════════════════════════════════════════════


class ImageUploadView(APIView):
    """
    Receives a register page photograph, uploads it to S3,
    and creates a database record.

    APIView gives you full control over the request handling.
    We use it instead of a generic view because the upload
    involves S3 operations + DB creation in a specific order.
    """

    # These parsers tell DRF to accept file uploads (multipart/form-data)
    # instead of just JSON. Without these, file uploads would fail.
    parser_classes = [MultiPartParser, FormParser]

    # Require JWT authentication — only logged-in users can upload
    permission_classes = [IsAuthenticated]

    def post(self, request):
        """
        Handle POST request with image upload.

        request.data contains both the file and form fields.
        request.FILES contains uploaded files.
        request.user is the authenticated user (from JWT token).
        """

        # ── Step 1: Validate the incoming data ──────────────────
        # The serializer checks: all required fields present,
        # facility exists, register_type is valid, etc.
        serializer = ImageUploadSerializer(data=request.data)

        if not serializer.is_valid():
            # Return 400 Bad Request with details of what's wrong
            return Response(
                {"error": "Validation failed", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Extract validated data
        validated = serializer.validated_data
        image_file = validated["image"]
        facility_id = validated["facility_id"]
        register_type = validated["register_type"]
        month = validated["month"]
        page_number = validated["page_number"]

        # ── Step 2: Get the facility from the crosswalk ─────────
        try:
            facility = FacilityCrosswalk.objects.get(ephc_id=facility_id)
        except FacilityCrosswalk.DoesNotExist:
            return Response(
                {"error": f"Facility with ephc_id={facility_id} not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        # ── Step 3: Check for duplicate uploads ─────────────────
        # Same facility + register + month + page = duplicate
        if RegisterImage.objects.filter(
            facility=facility,
            register_type=register_type,
            month=month,
            page_number=page_number,
        ).exists():
            return Response(
                {
                    "error": "Duplicate",
                    "detail": (
                        f"An image already exists for {facility.ephc_name} — "
                        f"{register_type} — {month} — page {page_number}"
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )

        # ── Step 4: Generate standardized filename and S3 key ───
        # Format: {ephc_id}_{register_type}_{YYYY-MM}_p{page}_{timestamp}.jpg
        timestamp = datetime.now().strftime("%Y%m%dT%H%M%S")
        month_str = month.strftime("%Y-%m")
        filename = (
            f"{facility.ephc_id}_{register_type}_{month_str}"
            f"_p{page_number:02d}_{timestamp}.jpg"
        )

        # S3 key = the path within the bucket
        # Organized by year/month for easy browsing in S3 console
        year = month.strftime("%Y")
        month_num = month.strftime("%m")
        s3_key = f"registers/{year}/{month_num}/{filename}"

        # ── Step 5: Upload to S3 ────────────────────────────────
        try:
            # Create an S3 client using credentials from settings
            s3_client = boto3.client(
                "s3",
                aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                region_name=settings.AWS_S3_REGION,
            )

            # upload_fileobj reads the file and sends it to S3
            # image_file is a Django UploadedFile object — it behaves
            # like a Python file object that boto3 can read from.
            s3_client.upload_fileobj(
                image_file,
                settings.AWS_S3_BUCKET_NAME,
                s3_key,
                ExtraArgs={
                    "ContentType": image_file.content_type or "image/jpeg",
                },
            )

            # Construct the full S3 URL
            s3_url = (
                f"https://{settings.AWS_S3_BUCKET_NAME}"
                f".s3.{settings.AWS_S3_REGION}.amazonaws.com/{s3_key}"
            )

        except ClientError as e:
            # If S3 upload fails, return an error — do NOT create a DB record
            return Response(
                {"error": "S3 upload failed", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # ── Step 6: Create the database record ──────────────────
        try:
            register_image = RegisterImage.objects.create(
                facility=facility,
                register_type=register_type,
                month=month,
                page_number=page_number,
                s3_key=s3_key,
                s3_url=s3_url,
                original_filename=image_file.name or "",
                file_size_bytes=image_file.size,
                processing_status="pending",
                source="web_upload",
                uploaded_by=request.user.username,
            )
        except Exception as e:
            # If DB save fails, try to clean up the S3 object
            try:
                s3_client.delete_object(
                    Bucket=settings.AWS_S3_BUCKET_NAME,
                    Key=s3_key,
                )
            except ClientError:
                pass  # S3 cleanup failed — log this in production
            return Response(
                {"error": "Database save failed", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # ── Step 7: Return success response ─────────────────────
        return Response(
            {
                "message": "Image uploaded successfully",
                "id": register_image.id,
                "facility": facility.ephc_name,
                "register_type": register_image.get_register_type_display(),
                "month": month_str,
                "page": page_number,
                "s3_url": s3_url,
                "processing_status": register_image.processing_status,
            },
            status=status.HTTP_201_CREATED,
        )


# ════════════════════════════════════════════════════════════════
# VIEW 2: ImageListView
# ════════════════════════════════════════════════════════════════
# GET /api/capture/images/?facility_id=214&register_type=anc&month=2026-01
#
# generics.ListAPIView is a DRF shortcut that gives you a
# read-only list endpoint with pagination, filtering, and
# serialization — all handled automatically.
# ════════════════════════════════════════════════════════════════


class ImageListView(generics.ListAPIView):
    """
    List uploaded register images with optional filtering.
    """

    serializer_class = RegisterImageSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """
        Override the default queryset to add optional filters
        from query parameters.

        Example: GET /api/capture/images/?register_type=anc&processing_status=pending
        """
        # Start with all images
        queryset = RegisterImage.objects.select_related("facility").all()

        # Apply filters if provided in query parameters
        # request.query_params is a dict-like object of URL parameters
        facility_id = self.request.query_params.get("facility_id")
        if facility_id:
            queryset = queryset.filter(facility__ephc_id=facility_id)

        register_type = self.request.query_params.get("register_type")
        if register_type:
            queryset = queryset.filter(register_type=register_type)

        month = self.request.query_params.get("month")
        if month:
            queryset = queryset.filter(month=month)

        processing_status = self.request.query_params.get("processing_status")
        if processing_status:
            queryset = queryset.filter(processing_status=processing_status)

        source = self.request.query_params.get("source")
        if source:
            queryset = queryset.filter(source=source)

        return queryset


# ════════════════════════════════════════════════════════════════
# VIEW 3: ImageDetailView
# ════════════════════════════════════════════════════════════════
# GET /api/capture/images/42/
#
# generics.RetrieveAPIView gives you a read-only detail endpoint.
# It automatically looks up the object by the 'pk' URL parameter.
# ════════════════════════════════════════════════════════════════


class ImageDetailView(generics.RetrieveAPIView):
    """
    Retrieve details for a single register image.
    """

    queryset = RegisterImage.objects.select_related("facility").all()
    serializer_class = RegisterImageSerializer
    permission_classes = [IsAuthenticated]


# ════════════════════════════════════════════════════════════════
# VIEW 4: FacilityListView
# ════════════════════════════════════════════════════════════════
# GET /api/capture/facilities/?lga=Enugu+South
#
# Lists all facilities in the crosswalk. Used by the capture UI
# to populate the facility dropdown.
# ════════════════════════════════════════════════════════════════


class FacilityListView(generics.ListAPIView):
    """
    List all facilities in the crosswalk with optional LGA filter.
    """

    serializer_class = FacilityCrosswalkSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = FacilityCrosswalk.objects.all()

        lga = self.request.query_params.get("lga")
        if lga:
            queryset = queryset.filter(lga__icontains=lga)

        return queryset
