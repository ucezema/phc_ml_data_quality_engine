"""
XtraVal — Extract Images Management Command
File: apps/extraction/management/commands/extract_images.py

Orchestrates the full extraction pipeline for pending register images:
  1. Query RegisterImage records with status='pending'
  2. Download each image from S3 (or use local path for testing)
  3. Preprocess with CLAHE + resize
  4. Send to LLM (cloud or local) with register-specific prompt
  5. Parse and validate JSON response against Pydantic schemas
  6. Save ExtractionJob + ExtractedRecord rows to the database
  7. Update RegisterImage status to 'extracted'

USAGE:
  # Process all pending images using Claude (default):
  python manage.py extract_images

  # Process only ANC registers:
  python manage.py extract_images --register-type anc

  # Use local Ollama model instead of cloud:
  python manage.py extract_images --backend local

  # Process a specific image by ID:
  python manage.py extract_images --image-id 42

  # Limit to N images (useful for testing):
  python manage.py extract_images --limit 5

  # Dry run — preprocess and build prompts but don't call LLM:
  python manage.py extract_images --dry-run

DIRECTORY STRUCTURE:
  Create these directories before placing the file:
    apps/extraction/management/
    apps/extraction/management/__init__.py
    apps/extraction/management/commands/
    apps/extraction/management/commands/__init__.py

  Then place this file at:
    apps/extraction/management/commands/extract_images.py

DEPENDENCIES:
  pip install anthropic boto3 opencv-python pydantic
"""

import logging
import time
from io import BytesIO

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Process pending register images through the LLM extraction pipeline"

    def add_arguments(self, parser):
        parser.add_argument(
            "--backend",
            type=str,
            choices=["cloud", "local"],
            default="cloud",
            help="Which LLM backend to use: 'cloud' (Claude API) or 'local' (Ollama)",
        )
        parser.add_argument(
            "--model",
            type=str,
            default=None,
            help=(
                "Specific model name. Defaults: "
                "cloud='claude-sonnet-4-20250514', "
                "local='llama3.2-vision'"
            ),
        )
        parser.add_argument(
            "--register-type",
            type=str,
            choices=["anc", "ri", "delivery", "msf"],
            default=None,
            help="Only process images of this register type",
        )
        parser.add_argument(
            "--image-id",
            type=int,
            default=None,
            help="Process a single RegisterImage by its database ID",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Maximum number of images to process",
        )
        parser.add_argument(
            "--reprocess",
            action="store_true",
            help="Re-extract images that already have status='extracted' or 'failed'",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preprocess images and build prompts but don't call the LLM",
        )
        parser.add_argument(
            "--no-clahe",
            action="store_true",
            help="Skip CLAHE contrast enhancement",
        )
        parser.add_argument(
            "--grayscale",
            action="store_true",
            help="Convert images to grayscale before sending to LLM",
        )

    def handle(self, *args, **options):
        from apps.capture.models import RegisterImage
        from apps.extraction.models import ExtractionJob, ExtractedRecord
        from apps.extraction.image_preprocessor import ImagePreprocessor
        from apps.extraction.parser import parse_extraction_response

        backend = options["backend"]
        model_name = options["model"]
        register_type = options["register_type"]
        image_id = options["image_id"]
        limit = options["limit"]
        reprocess = options["reprocess"]
        dry_run = options["dry_run"]

        # ── Build the query ─────────────────────────────────────
        queryset = RegisterImage.objects.all()

        if image_id:
            queryset = queryset.filter(pk=image_id)
        elif reprocess:
            queryset = queryset.filter(
                processing_status__in=["pending", "extracted", "failed"]
            )
        else:
            queryset = queryset.filter(processing_status="pending")

        if register_type:
            queryset = queryset.filter(register_type=register_type)

        queryset = queryset.select_related("facility").order_by("created_at")

        if limit:
            queryset = queryset[:limit]

        images = list(queryset)
        total = len(images)

        if total == 0:
            self.stdout.write(self.style.WARNING("No images to process."))
            return

        self.stdout.write(
            f"Found {total} image(s) to process using {backend} backend"
        )

        # ── Initialize the preprocessor ─────────────────────────
        preprocessor = ImagePreprocessor(
            apply_clahe=not options["no_clahe"],
            convert_grayscale=options["grayscale"],
        )

        # ── Initialize the LLM client ──────────────────────────
        client = None
        if not dry_run:
            client = self._build_client(backend, model_name)
            actual_model = model_name or (
                "claude-sonnet-4-20250514" if backend == "cloud"
                else "llama3.2-vision"
            )
        else:
            actual_model = "dry-run"

        # ── Process each image ──────────────────────────────────
        success_count = 0
        fail_count = 0
        total_records = 0
        total_time = 0.0

        for idx, image in enumerate(images, 1):
            self.stdout.write(
                f"\n[{idx}/{total}] {image.facility.ephc_name} — "
                f"{image.get_register_type_display()} — "
                f"{image.month.strftime('%Y-%m')} p{image.page_number}"
            )

            try:
                records_count, elapsed = self._process_one_image(
                    image=image,
                    preprocessor=preprocessor,
                    client=client,
                    backend=backend,
                    model_name=actual_model,
                    dry_run=dry_run,
                )
                success_count += 1
                total_records += records_count
                total_time += elapsed
                self.stdout.write(
                    self.style.SUCCESS(
                        f"  → {records_count} records extracted in {elapsed:.1f}s"
                    )
                )
            except Exception as e:
                fail_count += 1
                self.stdout.write(
                    self.style.ERROR(f"  → FAILED: {str(e)}")
                )
                # Update image status to failed
                image.processing_status = "failed"
                image.save(update_fields=["processing_status", "updated_at"])

        # ── Summary ─────────────────────────────────────────────
        self.stdout.write("\n" + "=" * 60)
        self.stdout.write(
            f"Extraction complete: {success_count} succeeded, "
            f"{fail_count} failed"
        )
        self.stdout.write(f"Total records extracted: {total_records}")
        if total_time > 0:
            self.stdout.write(
                f"Total LLM time: {total_time:.1f}s "
                f"(avg {total_time / max(success_count, 1):.1f}s per page)"
            )

    def _build_client(self, backend: str, model_name: str | None):
        """Instantiate the appropriate LLM client."""
        if backend == "cloud":
            from apps.extraction.llm_client import CloudLLMClient
            kwargs = {}
            if model_name:
                kwargs["model"] = model_name
            return CloudLLMClient(**kwargs)
        else:
            from apps.extraction.local_model import LocalLLMClient
            kwargs = {}
            if model_name:
                kwargs["model"] = model_name
            return LocalLLMClient(**kwargs)

    def _process_one_image(
        self,
        image,
        preprocessor,
        client,
        backend: str,
        model_name: str,
        dry_run: bool,
    ) -> tuple[int, float]:
        """
        Process a single RegisterImage through the full pipeline.
        Returns (records_extracted, elapsed_seconds).
        """
        from apps.extraction.models import ExtractionJob, ExtractedRecord
        from apps.extraction.parser import parse_extraction_response

        # ── Step 1: Get image bytes ─────────────────────────────
        image_bytes = self._download_image(image)

        # ── Step 2: Preprocess ──────────────────────────────────
        preprocessed = preprocessor.preprocess_bytes(
            image_bytes,
            source_name=f"{image.facility.ephc_name}_{image.register_type}",
        )
        self.stdout.write(
            f"  Preprocessed: {preprocessed.width}x{preprocessed.height}, "
            f"{preprocessed.size_kb:.0f}KB"
        )

        if dry_run:
            self.stdout.write("  [DRY RUN] Would send to LLM — skipping")
            return 0, 0.0

        # ── Step 3: Update image status ─────────────────────────
        image.processing_status = "processing"
        image.save(update_fields=["processing_status", "updated_at"])

        # ── Step 4: Create ExtractionJob ────────────────────────
        job = ExtractionJob.objects.create(
            register_image=image,
            model_type="cloud" if backend == "cloud" else "local",
            model_name=model_name,
            status="processing",
        )

        # ── Step 5: Send to LLM ────────────────────────────────
        try:
            response = client.extract(
                preprocessed,
                register_type=image.register_type,
            )
        except Exception as e:
            job.status = "failed"
            job.error_message = str(e)
            job.save()
            image.processing_status = "failed"
            image.save(update_fields=["processing_status", "updated_at"])
            raise

        # ── Step 6: Parse and validate ──────────────────────────
        parse_result = parse_extraction_response(
            response_text=response.text,
            register_type=image.register_type,
            model_used=response.model,
        )

        # ── Step 7: Update ExtractionJob ────────────────────────
        job.status = "completed"
        job.processing_time_seconds = response.processing_time
        job.input_tokens = response.input_tokens
        job.output_tokens = response.output_tokens
        job.estimated_cost_usd = getattr(response, "estimated_cost_usd", None)
        job.records_extracted = parse_result.valid_count
        job.records_flagged = parse_result.flagged_count
        job.total_rows_detected = parse_result.page_metadata.get(
            "total_rows_detected", 0
        )
        job.unreadable_rows = parse_result.page_metadata.get(
            "unreadable_rows", 0
        )
        job.page_quality = parse_result.page_metadata.get(
            "page_quality", ""
        ) or ""
        job.raw_response = response.text
        if parse_result.parse_errors:
            job.error_message = "; ".join(parse_result.parse_errors)
        job.save()

        # ── Step 8: Save ExtractedRecords ───────────────────────
        records_to_create = []

        for record_result in parse_result.all_records:
            # Get the data dict — either from validated model or raw
            if record_result.record is not None:
                data = record_result.record.model_dump(mode="json")
            else:
                data = record_result.raw_data

            records_to_create.append(
                ExtractedRecord(
                    extraction_job=job,
                    record_index=record_result.record_index,
                    register_type=image.register_type,
                    extracted_data=data,
                    is_valid=record_result.is_valid,
                    validation_errors=record_result.errors,
                    confidence=data.get("confidence", 0.0),
                    verification_status="pending",
                )
            )

        if records_to_create:
            ExtractedRecord.objects.bulk_create(records_to_create)

        # ── Step 9: Update RegisterImage status ─────────────────
        image.processing_status = "extracted"
        image.save(update_fields=["processing_status", "updated_at"])

        return parse_result.total_records, response.processing_time

    def _download_image(self, image) -> bytes:
        """
        Get the image bytes — either from S3 or local file.

        If the s3_key starts with '/' or looks like a local path,
        read from disk (useful for testing without S3).
        Otherwise, download from S3.
        """
        s3_key = image.s3_key

        # Local file path (for testing)
        if s3_key.startswith("/") or s3_key.startswith("C:"):
            from pathlib import Path
            path = Path(s3_key)
            if not path.exists():
                raise FileNotFoundError(f"Local image not found: {path}")
            return path.read_bytes()

        # S3 download
        import os
        import boto3

        s3_client = boto3.client(
            "s3",
            aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY"),
            region_name=os.environ.get("AWS_S3_REGION", "us-east-1"),
        )

        bucket = os.environ.get("AWS_S3_BUCKET_NAME", "xtraval")

        response = s3_client.get_object(Bucket=bucket, Key=s3_key)
        return response["Body"].read()
