"""
XtraVal — Extraction App Models
File: apps/extraction/models.py

Database models for the LLM extraction pipeline.  These tables sit
alongside the capture app tables in the shared ePHC PostgreSQL
database, auto-prefixed with 'extraction_'.

TWO MODELS:

  ExtractionJob — One row per extraction run.  When the pipeline
      processes a RegisterImage, it creates an ExtractionJob that
      tracks which model was used, how long it took, whether it
      succeeded, and the raw LLM response.

  ExtractedRecord — One row per patient record extracted by the LLM.
      Linked to the ExtractionJob and the source RegisterImage.
      Has a verification_status field that drives the human-in-the-loop
      review workflow:
        pending → verified (human approved)
        pending → corrected (human fixed errors)
        pending → rejected (unreadable / wrong data)

DATA FLOW:
  RegisterImage (capture app)
    → ExtractionJob (this file) — one job per image
      → ExtractedRecord (this file) — many records per job

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/models.py

CRITICAL:
  Do NOT put trailing commas after field definitions.
"""

from django.db import models


# ════════════════════════════════════════════════════════════════
# MODEL 1: ExtractionJob
# ════════════════════════════════════════════════════════════════


class ExtractionJob(models.Model):
    """
    Tracks a single extraction run: one image processed by one model.

    When the pipeline calls llm_client.extract() or local_model.extract(),
    it creates an ExtractionJob before the call and updates it after.
    This gives you a complete audit trail of every extraction attempt.
    """

    STATUS_CHOICES = [
        ("pending", "Pending"),  # Job created, not started
        ("processing", "Processing"),  # LLM call in progress
        ("completed", "Completed"),  # Extraction finished successfully
        ("failed", "Failed"),  # LLM call or parsing failed
    ]

    MODEL_TYPE_CHOICES = [
        ("cloud", "Cloud LLM"),  # Claude, GPT-4V, etc.
        ("local", "Local SLM"),  # Ollama local model
    ]

    # ── Link to the source image ────────────────────────────────
    # This points to the RegisterImage in the capture app.
    # When you run extraction on an image, this is the image being read.
    register_image = models.ForeignKey(
        "capture.RegisterImage",
        on_delete=models.CASCADE,
        related_name="extraction_jobs",
        help_text="The register image being extracted",
    )

    # ── Model details ───────────────────────────────────────────
    model_type = models.CharField(
        max_length=10,
        choices=MODEL_TYPE_CHOICES,
        help_text="Whether cloud API or local model was used",
    )

    model_name = models.CharField(
        max_length=100,
        help_text="Specific model identifier (e.g., 'claude-sonnet-4-20250514', 'ollama/llama3.2-vision')",
    )

    # ── Processing state ────────────────────────────────────────
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
        help_text="Current status of this extraction job",
    )

    # ── Timing ──────────────────────────────────────────────────
    processing_time_seconds = models.FloatField(
        null=True, blank=True, help_text="How long the LLM call took in seconds"
    )

    # ── Token usage (for cost tracking) ─────────────────────────
    input_tokens = models.PositiveIntegerField(
        default=0, help_text="API input token count"
    )

    output_tokens = models.PositiveIntegerField(
        default=0, help_text="API output token count"
    )

    estimated_cost_usd = models.FloatField(
        null=True, blank=True, help_text="Estimated API cost in USD"
    )

    # ── Results summary ─────────────────────────────────────────
    records_extracted = models.PositiveIntegerField(
        default=0, help_text="Number of valid records extracted"
    )

    records_flagged = models.PositiveIntegerField(
        default=0, help_text="Number of records that failed validation"
    )

    total_rows_detected = models.PositiveIntegerField(
        default=0, help_text="Total rows the LLM detected on the page"
    )

    unreadable_rows = models.PositiveIntegerField(
        default=0, help_text="Rows the LLM could not read at all"
    )

    page_quality = models.CharField(
        max_length=10,
        blank=True,
        default="",
        help_text="LLM's assessment: good, fair, poor",
    )

    # ── Raw response ────────────────────────────────────────────
    # Store the complete LLM response for debugging, reprocessing,
    # and accuracy evaluation.
    raw_response = models.TextField(
        blank=True, default="", help_text="Complete raw text response from the LLM"
    )

    # ── Error info ──────────────────────────────────────────────
    error_message = models.TextField(
        blank=True, default="", help_text="Error details if the job failed"
    )

    # ── Timestamps ──────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "extraction_extractionjob"
        ordering = ["-created_at"]
        verbose_name = "Extraction Job"
        verbose_name_plural = "Extraction Jobs"

    def __str__(self):
        img = self.register_image
        return (
            f"Job #{self.pk} — {img.facility.ephc_name} "
            f"{img.get_register_type_display()} "
            f"({self.model_name}) [{self.status}]"
        )


# ════════════════════════════════════════════════════════════════
# MODEL 2: ExtractedRecord
# ════════════════════════════════════════════════════════════════


class ExtractedRecord(models.Model):
    """
    A single patient/event record extracted by the LLM.

    One ExtractionJob produces many ExtractedRecords (one per row
    the LLM read from the register page).

    The extracted_data JSONField stores the complete record — all
    fields the LLM returned, validated against the Pydantic schema.
    This is flexible: ANC records have different fields than RI or
    Delivery records, but they all live in the same table.

    The verification_status drives the human-in-the-loop workflow:
      pending   → appears in the review queue
      verified  → human approved, no corrections needed
      corrected → human fixed errors (corrections stored in corrected_data)
      rejected  → human determined record is wrong/unreadable
    """

    VERIFICATION_CHOICES = [
        ("pending", "Pending Review"),
        ("verified", "Verified"),
        ("corrected", "Corrected"),
        ("rejected", "Rejected"),
    ]

    # ── Links ───────────────────────────────────────────────────
    extraction_job = models.ForeignKey(
        ExtractionJob,
        on_delete=models.CASCADE,
        related_name="records",
        help_text="The extraction job that produced this record",
    )

    # ── Record position ─────────────────────────────────────────
    record_index = models.PositiveIntegerField(
        help_text="Position of this record in the LLM output (0-based)"
    )

    # ── Register type (denormalized for easier querying) ────────
    register_type = models.CharField(
        max_length=20, help_text="Register type: anc, ri, delivery, msf"
    )

    # ── Extracted data ──────────────────────────────────────────
    # JSONField stores the complete extracted record as a dict.
    # For ANC: {"serial_number": "001", "age": 28, "visit_number": 1, ...}
    # For RI:  {"serial_number": "001", "bcg_date": "2026-01-10", ...}
    # Using JSON rather than separate columns keeps the model flexible
    # across register types.
    extracted_data = models.JSONField(
        help_text="Complete extracted record data as JSON"
    )

    # ── Validation status ───────────────────────────────────────
    is_valid = models.BooleanField(
        default=True, help_text="Whether the record passed Pydantic schema validation"
    )

    validation_errors = models.JSONField(
        default=list,
        blank=True,
        help_text="List of validation error messages (empty if valid)",
    )

    # ── LLM confidence ──────────────────────────────────────────
    confidence = models.FloatField(
        default=1.0, help_text="LLM's self-reported confidence (0.0–1.0)"
    )

    # ── Human verification ──────────────────────────────────────
    verification_status = models.CharField(
        max_length=20,
        choices=VERIFICATION_CHOICES,
        default="pending",
        help_text="Current stage in the human review workflow",
    )

    verified_by = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Name of the person who verified/corrected this record",
    )

    verified_at = models.DateTimeField(
        null=True, blank=True, help_text="When human verification was completed"
    )

    # ── Corrections ─────────────────────────────────────────────
    # If a human corrects the LLM's output, the corrections go here.
    # The original extracted_data is NEVER modified — this preserves
    # the ground truth for accuracy evaluation.
    #
    # corrected_data contains ONLY the fields that were changed:
    #   {"age": 24}  means the human changed age from whatever
    #   the LLM extracted to 24; all other fields were correct.
    corrected_data = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Fields corrected by human reviewer. Contains only changed "
            "fields — original extracted_data is preserved for evaluation."
        ),
    )

    # ── Timestamps ──────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "extraction_extractedrecord"
        ordering = ["extraction_job", "record_index"]
        verbose_name = "Extracted Record"
        verbose_name_plural = "Extracted Records"

        # One record per position per job
        unique_together = ["extraction_job", "record_index"]

    def __str__(self):
        sn = self.extracted_data.get("serial_number", f"idx:{self.record_index}")
        return (
            f"Record {sn} — {self.register_type} "
            f"(conf={self.confidence:.2f}, {self.verification_status})"
        )

    @property
    def final_data(self) -> dict:
        """
        Returns the best available data for this record.

        If the record was corrected, merge corrections over the
        original extraction.  If verified as-is, return the original.

        This is what gets aggregated into MonthlyFacilitySummary.
        """
        if self.corrected_data:
            merged = {**self.extracted_data, **self.corrected_data}
            return merged
        return self.extracted_data

    @property
    def was_corrected(self) -> bool:
        """Whether a human made corrections to this record."""
        return bool(self.corrected_data)

    @property
    def correction_count(self) -> int:
        """Number of fields that were corrected."""
        return len(self.corrected_data) if self.corrected_data else 0