"""
XtraVal — Extraction App Views
File: apps/extraction/views.py

API endpoints for the extraction pipeline and verification interface:

  GET  /api/extraction/jobs/           → List all extraction jobs (queue)
  GET  /api/extraction/jobs/<id>/      → Get job detail with all records
  GET  /api/extraction/records/        → List records (filterable)
  PATCH /api/extraction/records/<id>/verify/  → Verify/correct/reject a record

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/views.py
"""

from django.utils import timezone
from rest_framework import generics, status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.extraction.models import ExtractionJob, ExtractedRecord
from apps.extraction.serializers import (
    ExtractionJobSerializer,
    ExtractionJobListSerializer,
    ExtractedRecordSerializer,
    RecordVerificationSerializer,
)


# ════════════════════════════════════════════════════════════════
# ExtractionJob Views
# ════════════════════════════════════════════════════════════════

class ExtractionJobListView(generics.ListAPIView):
    """
    GET /api/extraction/jobs/

    List all extraction jobs, most recent first.
    Filterable by status, register_type, and facility.

    Query params:
      ?status=completed
      ?register_type=anc
      ?pending_only=true  (only jobs with unreviewed records)
    """
    serializer_class = ExtractionJobListSerializer

    def get_queryset(self):
        qs = ExtractionJob.objects.select_related(
            "register_image",
            "register_image__facility",
        ).order_by("-created_at")

        # Filter by status
        job_status = self.request.query_params.get("status")
        if job_status:
            qs = qs.filter(status=job_status)

        # Filter by register type
        reg_type = self.request.query_params.get("register_type")
        if reg_type:
            qs = qs.filter(register_image__register_type=reg_type)

        # Only jobs with pending records
        pending_only = self.request.query_params.get("pending_only")
        if pending_only and pending_only.lower() in ("true", "1"):
            qs = qs.filter(
                records__verification_status="pending"
            ).distinct()

        return qs


class ExtractionJobDetailView(generics.RetrieveAPIView):
    """
    GET /api/extraction/jobs/<id>/

    Get a single extraction job with ALL its extracted records.
    This is what the verification interface loads — the job context
    (facility, register type, image URL) plus every record.
    """
    serializer_class = ExtractionJobSerializer
    queryset = ExtractionJob.objects.select_related(
        "register_image",
        "register_image__facility",
    ).prefetch_related("records")


# ════════════════════════════════════════════════════════════════
# ExtractedRecord Views
# ════════════════════════════════════════════════════════════════

class ExtractedRecordListView(generics.ListAPIView):
    """
    GET /api/extraction/records/

    List extracted records with filtering.

    Query params:
      ?verification_status=pending
      ?register_type=anc
      ?is_valid=true
      ?low_confidence=true  (confidence < 0.7)
      ?job_id=42
    """
    serializer_class = ExtractedRecordSerializer

    def get_queryset(self):
        qs = ExtractedRecord.objects.select_related(
            "extraction_job",
            "extraction_job__register_image",
            "extraction_job__register_image__facility",
        ).order_by("-created_at")

        # Filter by verification status
        v_status = self.request.query_params.get("verification_status")
        if v_status:
            qs = qs.filter(verification_status=v_status)

        # Filter by register type
        reg_type = self.request.query_params.get("register_type")
        if reg_type:
            qs = qs.filter(register_type=reg_type)

        # Filter by validity
        is_valid = self.request.query_params.get("is_valid")
        if is_valid is not None:
            qs = qs.filter(is_valid=is_valid.lower() in ("true", "1"))

        # Filter by low confidence
        low_conf = self.request.query_params.get("low_confidence")
        if low_conf and low_conf.lower() in ("true", "1"):
            qs = qs.filter(confidence__lt=0.7)

        # Filter by job
        job_id = self.request.query_params.get("job_id")
        if job_id:
            qs = qs.filter(extraction_job_id=job_id)

        return qs


class RecordVerifyView(APIView):
    """
    PATCH /api/extraction/records/<id>/verify/

    Verify, correct, or reject a single extracted record.
    This is the core human-in-the-loop endpoint.

    Request body:
    {
      "verification_status": "verified" | "corrected" | "rejected",
      "verified_by": "Uche Ezema",
      "corrected_data": {"age": 24}  // only if status is "corrected"
    }
    """

    def patch(self, request, pk):
        try:
            record = ExtractedRecord.objects.get(pk=pk)
        except ExtractedRecord.DoesNotExist:
            return Response(
                {"error": f"Record {pk} not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = RecordVerificationSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data

        record.verification_status = data["verification_status"]
        record.verified_by = data["verified_by"]
        record.verified_at = timezone.now()

        if data.get("corrected_data"):
            record.corrected_data = data["corrected_data"]

        record.save()

        # Check if all records in this job are now reviewed
        job = record.extraction_job
        pending_count = job.records.filter(
            verification_status="pending"
        ).count()

        if pending_count == 0:
            # All records reviewed — update the RegisterImage status
            job.register_image.processing_status = "verified"
            job.register_image.save(
                update_fields=["processing_status", "updated_at"]
            )

        return Response(
            ExtractedRecordSerializer(record).data,
            status=status.HTTP_200_OK,
        )


# ════════════════════════════════════════════════════════════════
# Summary / Stats endpoint
# ════════════════════════════════════════════════════════════════

@api_view(["GET"])
def extraction_stats(request):
    """
    GET /api/extraction/stats/

    Summary statistics for the extraction pipeline dashboard.
    """
    from django.db.models import Avg, Count, Sum, Q

    total_jobs = ExtractionJob.objects.count()
    completed_jobs = ExtractionJob.objects.filter(status="completed").count()
    failed_jobs = ExtractionJob.objects.filter(status="failed").count()

    total_records = ExtractedRecord.objects.count()
    pending_review = ExtractedRecord.objects.filter(
        verification_status="pending"
    ).count()
    verified = ExtractedRecord.objects.filter(
        verification_status="verified"
    ).count()
    corrected = ExtractedRecord.objects.filter(
        verification_status="corrected"
    ).count()
    rejected = ExtractedRecord.objects.filter(
        verification_status="rejected"
    ).count()

    avg_confidence = ExtractedRecord.objects.aggregate(
        avg=Avg("confidence")
    )["avg"]

    avg_time = ExtractionJob.objects.filter(
        status="completed"
    ).aggregate(
        avg=Avg("processing_time_seconds")
    )["avg"]

    # Per register type breakdown
    by_type = ExtractedRecord.objects.values("register_type").annotate(
        count=Count("id"),
        avg_confidence=Avg("confidence"),
        pending=Count("id", filter=Q(verification_status="pending")),
    )

    return Response({
        "jobs": {
            "total": total_jobs,
            "completed": completed_jobs,
            "failed": failed_jobs,
        },
        "records": {
            "total": total_records,
            "pending_review": pending_review,
            "verified": verified,
            "corrected": corrected,
            "rejected": rejected,
        },
        "quality": {
            "avg_confidence": round(avg_confidence or 0, 3),
            "avg_extraction_time_seconds": round(avg_time or 0, 1),
            "correction_rate": (
                round(corrected / max(verified + corrected, 1), 3)
                if (verified + corrected) > 0 else 0
            ),
        },
        "by_register_type": list(by_type),
    })
