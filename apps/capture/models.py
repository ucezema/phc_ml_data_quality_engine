"""
XtraVal — Capture App Models
File: apps/capture/models.py

These models define the database tables for the image capture system.
Django auto-creates tables with the prefix 'capture_' so they sit
alongside your ePHC tables without collision:
    capture_facilitycrosswalk
    capture_registerimage
    capture_datasourcelog

CRITICAL PYTHON NOTE:
    Do NOT put trailing commas after field definitions.
    This:  phc_id = models.IntegerField(unique=True),   ← WRONG (creates a tuple)
    This:  phc_id = models.IntegerField(unique=True)    ← CORRECT (creates a field)
"""

from django.db import models


# ════════════════════════════════════════════════════════════════
# MODEL 1: FacilityCrosswalk
# ════════════════════════════════════════════════════════════════
# This is the master lookup table that links each PHC facility's
# identity across three systems:
#   - ePHC (your system) → uses integer IDs from the "PHC" table
#   - DHIS2 (national HIS) → uses 11-char alphanumeric UIDs
#   - ODK/physical → uses the facility name + LGA
#
# Why two ID fields (phc_id and ephc_id)?
#   phc_id  = the 'id' column from your ePHC "PHC" table (primary key)
#   ephc_id = SAME as phc_id in your case. I'm keeping one field (ephc_id)
#             since your ePHC "PHC" table's 'id' IS the canonical ID.
#             If you ever need a separate internal XtraVal ID, Django
#             auto-creates one as 'id' on every model.
# ════════════════════════════════════════════════════════════════


class FacilityCrosswalk(models.Model):
    """
    Maps each PHC facility across ePHC, DHIS2, and physical identity.
    One row per facility. This table is built from the reconciliation
    notebook (notebooks/01_facility_crosswalk.ipynb).
    """

    # ── Choices ─────────────────────────────────────────────────
    # Django choices are lists of (stored_value, display_label) tuples.
    # The stored_value goes into the database; the display_label
    # appears in Django admin and forms.

    PHC_TYPE_CHOICES = [
        ("type2_bhcpf", "Type 2 - BHCPF"),
        ("type2_non_bhcpf", "Type 2 - nonBHCPF"),
        ("type3", "Type 3"),
    ]

    MATCH_METHOD_CHOICES = [
        ("auto_exact", "Auto Exact"),
        ("auto_fuzzy", "Auto Fuzzy"),
        ("manual", "Manual"),
    ]

    # ── ePHC identity ───────────────────────────────────────────
    # This is the 'id' from your ePHC "PHC" table.
    # unique=True ensures no duplicate facility entries.
    ephc_id = models.IntegerField(
        unique=True, help_text="The 'id' column from the ePHC PHC table"
    )

    ephc_name = models.CharField(
        max_length=255, help_text="Facility name as stored in ePHC"
    )

    # ── DHIS2 identity ──────────────────────────────────────────
    # DHIS2 uses alphanumeric UIDs like 'Abc12XyZ90k'.
    # null=True, blank=True because some ePHC facilities may not
    # exist in DHIS2 yet — we still want them in the crosswalk.
    dhis2_uid = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        help_text="DHIS2 organisation unit UID (e.g., 'Abc12XyZ90k')",
    )

    dhis2_name = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Facility name as stored in DHIS2 (may differ from ePHC name)",
    )

    # ── Geographic and classification ───────────────────────────
    lga = models.CharField(max_length=100, help_text="Local Government Area")

    phc_type = models.CharField(
        max_length=50,
        choices=PHC_TYPE_CHOICES,
        help_text="Facility classification from ePHC",
    )

    latitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True,
        help_text="GPS latitude from ePHC",
    )

    longitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True,
        help_text="GPS longitude from ePHC",
    )

    enrollees = models.IntegerField(
        null=True, blank=True, help_text="Number of enrollees from ePHC"
    )

    is_pilot = models.BooleanField(
        default=False, help_text="Whether this is a pilot facility in ePHC"
    )

    # ── Matching metadata ───────────────────────────────────────
    # These fields record HOW the ePHC↔DHIS2 match was made,
    # so you can audit and improve the crosswalk over time.
    match_method = models.CharField(
        max_length=20,
        choices=MATCH_METHOD_CHOICES,
        blank=True,
        default="",
        help_text="How the ePHC-DHIS2 match was established",
    )

    match_confidence = models.FloatField(
        null=True, blank=True, help_text="Fuzzy match confidence score (0.0 to 1.0)"
    )

    is_verified = models.BooleanField(
        default=False, help_text="Whether a human has confirmed this match is correct"
    )

    # ── Timestamps ──────────────────────────────────────────────
    # auto_now_add=True: set once when the record is first created
    # auto_now=True: updated every time the record is saved
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)  # NOT auto_now_add!

    class Meta:
        # How the table is named in the database
        db_table = "capture_facilitycrosswalk"
        # Default ordering when you query this model
        ordering = ["lga", "ephc_name"]
        # Human-readable names for Django admin
        verbose_name = "Facility Crosswalk"
        verbose_name_plural = "Facility Crosswalk"

    def __str__(self):
        """
        What Django shows in admin and shell when displaying this object.
        Example: "Uwani PHC (Enugu South) — ePHC:214 / DHIS2:Abc12XyZ90k"
        """
        dhis2_part = f"DHIS2:{self.dhis2_uid}" if self.dhis2_uid else "DHIS2:unmatched"
        return f"{self.ephc_name} ({self.lga}) — ePHC:{self.ephc_id} / {dhis2_part}"


# ════════════════════════════════════════════════════════════════
# MODEL 2: RegisterImage
# ════════════════════════════════════════════════════════════════
# Stores metadata about each uploaded register/MSF photograph.
# The actual image file lives in S3 — this table stores the S3
# key (path) and URL, plus metadata about what the image contains.
#
# One row = one page photographed from one register at one facility.
# ════════════════════════════════════════════════════════════════


class RegisterImage(models.Model):
    """
    Metadata for a single register page photograph stored in S3.
    """

    REGISTER_TYPE_CHOICES = [
        ("anc", "ANC Register"),
        ("ri", "Routine Immunization Register"),
        ("delivery", "Delivery Register"),
        ("msf", "Monthly Summary Form"),
    ]

    PROCESSING_STATUS_CHOICES = [
        ("pending", "Pending"),  # Uploaded, waiting for LLM extraction
        ("processing", "Processing"),  # LLM extraction in progress
        ("extracted", "Extracted"),  # LLM extraction complete, awaiting review
        ("verified", "Verified"),  # Human reviewed and approved
        ("failed", "Failed"),  # Extraction failed (unreadable, etc.)
    ]

    SOURCE_CHOICES = [
        ("web_upload", "Web Upload"),  # From ephc.online capture UI
        ("odk_bridge", "ODK Bridge"),  # From KoboToolbox via bridge script
        ("mobile_app", "Mobile App"),  # Future: dedicated mobile app
    ]

    # ── Which facility and register ─────────────────────────────
    # ForeignKey creates a link to the FacilityCrosswalk table.
    # on_delete=models.CASCADE means: if a facility is deleted from
    # the crosswalk, all its images are deleted too.
    # related_name lets you do: facility.register_images.all()
    facility = models.ForeignKey(
        FacilityCrosswalk,
        on_delete=models.CASCADE,
        related_name="register_images",
        help_text="Which facility this image belongs to",
    )

    register_type = models.CharField(
        max_length=20,
        choices=REGISTER_TYPE_CHOICES,
        help_text="Which register or form was photographed",
    )

    # ── Time period ─────────────────────────────────────────────
    # Store as the first day of the month (e.g., 2026-01-01 for Jan 2026).
    # This makes date comparisons and grouping easy.
    month = models.DateField(
        help_text="Reporting month (stored as first day, e.g., 2026-01-01)"
    )

    page_number = models.PositiveIntegerField(
        help_text="Which page of the register (1, 2, 3, ...)"
    )

    # ── S3 storage ──────────────────────────────────────────────
    # The image file itself lives in Amazon S3. We store two references:
    #   s3_key = the path within the bucket (used for programmatic access)
    #   s3_url = the full URL (used for display in the verification UI)
    s3_key = models.CharField(
        max_length=500,
        help_text="S3 object key, e.g., 'registers/2026/01/214_anc_2026-01_p03_20260412.jpg'",
    )

    #s3_url = models.URLField(max_length=600, help_text="Full S3 URL for direct access")

    original_filename = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Original filename as uploaded by the user or ODK",
    )

    file_size_bytes = models.PositiveIntegerField(
        null=True, blank=True, help_text="Image file size in bytes"
    )

    # ── Processing state ────────────────────────────────────────
    processing_status = models.CharField(
        max_length=20,
        choices=PROCESSING_STATUS_CHOICES,
        default="pending",
        help_text="Current stage in the extraction pipeline",
    )

    # ── Source tracking ─────────────────────────────────────────
    source = models.CharField(
        max_length=20,
        choices=SOURCE_CHOICES,
        default="web_upload",
        help_text="How this image entered the system",
    )

    uploaded_by = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Name of the supervisor or 'odk_bridge' for automated imports",
    )

    # ── Timestamps ──────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)  # auto_now updates on every save

    class Meta:
        db_table = "capture_registerimage"
        ordering = ["-created_at"]

        # Prevent duplicate uploads: same facility + register + month + page
        # Django enforces this at the database level.
        unique_together = ["facility", "register_type", "month", "page_number"]

        verbose_name = "Register Image"
        verbose_name_plural = "Register Images"

    def __str__(self):
        """
        Example: "Uwani PHC — ANC — 2026-01 — Page 3 (pending)"
        """
        month_str = self.month.strftime("%Y-%m") if self.month else "unknown"
        return (
            f"{self.facility.ephc_name} — "
            f"{self.get_register_type_display()} — "
            f"{month_str} — Page {self.page_number} "
            f"({self.processing_status})"
        )
    

    @property
    def s3_url(self):
        """Generate a presigned S3 URL that expires in 1 hour."""
        import os
        import boto3
        from botocore.exceptions import ClientError
        
        if not self.s3_key:
            return None
        
        try:
            s3_client = boto3.client(
                's3',
                aws_access_key_id=os.environ.get('AWS_ACCESS_KEY_ID'),
                aws_secret_access_key=os.environ.get('AWS_SECRET_ACCESS_KEY'),
                region_name=os.environ.get('AWS_S3_REGION', 'us-east-1'),
            )
            url = s3_client.generate_presigned_url(
                'get_object',
                Params={
                    'Bucket': os.environ.get('AWS_S3_BUCKET_NAME', 'xtraval'),
                    'Key': self.s3_key,
                },
                ExpiresIn=3600,  # 1 hour
            )
            return url
        except ClientError:
            return None


# ════════════════════════════════════════════════════════════════
# MODEL 3: DataSourceLog
# ════════════════════════════════════════════════════════════════
# Audit trail for every data pull from external sources.
# Tracks when you last pulled from DHIS2, ePHC, or KoboToolbox,
# how many records were fetched, and whether it succeeded.
#
# This is essential for:
#   - Knowing when data was last refreshed
#   - Debugging failed pulls
#   - Reproducibility (your paper can cite exact pull dates)
# ════════════════════════════════════════════════════════════════


class DataSourceLog(models.Model):
    """
    Audit log for data pulls from external sources.
    """

    PULL_SOURCE_CHOICES = [
        ("dhis2", "DHIS2"),
        ("ephc", "ePHC"),
        ("kobotoolbox", "KoboToolbox"),
    ]

    PULL_STATUS_CHOICES = [
        ("success", "Success"),
        ("partial", "Partial"),  # Some data fetched, some failed
        ("failed", "Failed"),
    ]

    source = models.CharField(
        max_length=20,
        choices=PULL_SOURCE_CHOICES,
        help_text="Which external system was queried",
    )

    pull_date = models.DateTimeField(help_text="When this pull was executed")

    period_start = models.DateField(
        help_text="Start of the data period pulled (e.g., 2026-01-01)"
    )

    period_end = models.DateField(
        help_text="End of the data period pulled (e.g., 2026-03-31)"
    )

    records_fetched = models.PositiveIntegerField(
        default=0, help_text="How many records were retrieved"
    )

    status = models.CharField(
        max_length=20,
        choices=PULL_STATUS_CHOICES,
        default="success",
        help_text="Whether the pull succeeded",
    )

    notes = models.TextField(
        blank=True,
        default="",
        help_text="Any notes about the pull (error messages, etc.)",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "capture_datasourcelog"
        ordering = ["-pull_date"]
        verbose_name = "Data Source Log"
        verbose_name_plural = "Data Source Logs"

    def __str__(self):
        """
        Example: "DHIS2 pull — 2026-04-12 — 7800 records (success)"
        """
        return (
            f"{self.get_source_display()} pull — "
            f"{self.pull_date.strftime('%Y-%m-%d') if self.pull_date else 'unknown'} — "
            f"{self.records_fetched} records ({self.status})"
        )
