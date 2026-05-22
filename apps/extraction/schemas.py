"""
XtraVal — Extraction Schemas
File: apps/extraction/schemas.py

Pydantic models that define EXACTLY what structured data the LLM should
extract from each register type.  These schemas serve three purposes:

  1. PROMPT GENERATION — the field names and descriptions are injected
     into the LLM prompt so it knows what to extract.
  2. OUTPUT VALIDATION — after the LLM returns JSON, each record is
     validated against these schemas.  Pydantic catches type errors,
     out-of-range values, and missing required fields automatically.
  3. AGGREGATION — individual records validated here are later counted
     per facility × month to produce the 5 target indicators
     (BCG, Penta3, ANC1, ANC4, Deliveries) stored in
     MonthlyFacilitySummary.

Privacy-by-design:  Patient names are NEVER extracted.  The LLM prompt
explicitly instructs: "Do NOT extract patient names."  Only serial
numbers, patient IDs, and clinical/administrative data are captured.

REGISTER TYPES COVERED:
  - ANCRecord        → ANC register (individual patient visits)
  - RIRecord         → Routine Immunization register (individual children)
  - DeliveryRecord   → Delivery register (individual deliveries)
  - MSFRecord        → Monthly Summary Form (already aggregated totals)

HOW PYDANTIC WORKS (quick reference for Uche):
  - You define a class that inherits from BaseModel
  - Each attribute has a type annotation (str, int, float, date, etc.)
  - Optional[X] means the field can be None (null)
  - Field(...) lets you add constraints: ge=0 (≥0), le=55 (≤55), etc.
  - When you do ANCRecord(**data_dict), Pydantic automatically:
      • Converts types where possible (string "28" → int 28)
      • Raises ValidationError if a value fails constraints
      • Returns a clean, typed Python object

PLACEMENT:
  Copy this file to:  XtraVal/ml-phc-data-quality-engine/apps/extraction/schemas.py

DEPENDENCIES:
  pip install pydantic>=2.0
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ════════════════════════════════════════════════════════════════
# SHARED ENUMS AND BASE CLASS
# ════════════════════════════════════════════════════════════════

class Sex(str, Enum):
    """Biological sex as recorded in Nigerian PHC registers."""
    male = "male"
    female = "female"
    unknown = "unknown"


class DeliveryMode(str, Enum):
    """Mode of delivery."""
    svd = "svd"          # Spontaneous vaginal delivery
    cs = "cs"            # Caesarean section
    assisted = "assisted"  # Vacuum/forceps
    unknown = "unknown"


class BirthOutcome(str, Enum):
    """Birth outcome."""
    live_birth = "live_birth"
    stillbirth = "stillbirth"
    unknown = "unknown"


class ExtractedRecordBase(BaseModel):
    """
    Fields common to ALL register types.

    confidence: The LLM self-reports how sure it is about this record
    (0.0 = guessing, 1.0 = completely clear).  This drives the
    color-coding in the verification interface (green/amber/red).
    """

    serial_number: Optional[str] = Field(
        None,
        description="Serial number or row number in the register"
    )

    confidence: float = Field(
        1.0,
        ge=0.0,
        le=1.0,
        description="LLM confidence in this extraction (0.0–1.0)"
    )

    notes: Optional[str] = Field(
        None,
        description="Any notes from the LLM about illegible or ambiguous entries"
    )


# ════════════════════════════════════════════════════════════════
# SCHEMA 1: ANC REGISTER RECORD
# ════════════════════════════════════════════════════════════════
# One row = one patient visit in the ANC register.
#
# Nigerian ANC registers follow the NPHCDA standard format.
# Columns vary slightly across states, but the core fields below
# are consistent.  The LLM extracts one ANCRecord per row it
# reads from the photographed register page.
#
# AGGREGATION LINK:
#   - Count of ANCRecords with visit_number == 1 → ANC1 indicator
#   - Count of ANCRecords with visit_number == 4 → ANC4 indicator
#   - Total count of ANCRecords → total ANC visits
# ════════════════════════════════════════════════════════════════

class ANCRecord(ExtractedRecordBase):
    """One patient visit extracted from an ANC register page."""

    # ── Patient identifiers (NO NAMES) ──────────────────────────
    patient_id: Optional[str] = Field(
        None,
        description="Patient registration number / ANC number (e.g., 'ANC/045')"
    )

    # ── Demographics ────────────────────────────────────────────
    age: Optional[int] = Field(
        None,
        ge=10,
        le=55,
        description="Patient age in years (valid: 10–55)"
    )

    parity: Optional[int] = Field(
        None,
        ge=0,
        le=20,
        description="Number of previous deliveries (valid: 0–20)"
    )

    gravidity: Optional[int] = Field(
        None,
        ge=1,
        le=25,
        description="Number of pregnancies including current (valid: 1–25)"
    )

    # ── Visit details ───────────────────────────────────────────
    date_of_visit: Optional[date] = Field(
        None,
        description="Date of this ANC visit (YYYY-MM-DD)"
    )

    visit_number: Optional[int] = Field(
        None,
        ge=1,
        le=12,
        description="Which ANC visit this is (1st, 2nd, 3rd, 4th, etc.)"
    )

    gestational_age_weeks: Optional[int] = Field(
        None,
        ge=4,
        le=44,
        description="Gestational age at this visit in weeks (valid: 4–44)"
    )

    # ── Clinical measurements ───────────────────────────────────
    # Blood pressure stored as string because it's written as "120/80"
    blood_pressure: Optional[str] = Field(
        None,
        description="Blood pressure reading (e.g., '120/80')"
    )

    weight_kg: Optional[float] = Field(
        None,
        ge=30.0,
        le=200.0,
        description="Weight in kilograms (valid: 30–200)"
    )

    # ── Tests and interventions ─────────────────────────────────
    hiv_status: Optional[str] = Field(
        None,
        description="HIV status: positive, negative, not tested, or known positive"
    )

    tt_dose: Optional[int] = Field(
        None,
        ge=0,
        le=5,
        description="Tetanus toxoid dose number given at this visit (0–5)"
    )

    ipt_dose: Optional[int] = Field(
        None,
        ge=0,
        le=5,
        description="IPT (malaria prevention) dose number (0–5)"
    )

    iron_folate_given: Optional[bool] = Field(
        None,
        description="Whether iron/folate was dispensed at this visit"
    )

    # ── Validators ──────────────────────────────────────────────

    @field_validator("blood_pressure")
    @classmethod
    def validate_bp_format(cls, v: Optional[str]) -> Optional[str]:
        """
        Check that BP looks like 'systolic/diastolic'.
        Accept common formats: '120/80', '120 / 80', '120\\80'.
        Return normalized format or None.
        """
        if v is None:
            return None
        # Strip and normalize separators
        cleaned = v.strip().replace("\\", "/").replace(" ", "")
        if "/" not in cleaned:
            return v  # Keep original — LLM may have read something unusual
        parts = cleaned.split("/")
        if len(parts) == 2:
            try:
                systolic = int(parts[0])
                diastolic = int(parts[1])
                if 50 <= systolic <= 250 and 30 <= diastolic <= 150:
                    return f"{systolic}/{diastolic}"
            except ValueError:
                pass
        return v  # Return as-is if we can't parse — flag in review

    @model_validator(mode="after")
    def check_gravidity_parity(self) -> "ANCRecord":
        """Gravidity should be >= parity + 1 (current pregnancy counts)."""
        if self.gravidity is not None and self.parity is not None:
            if self.gravidity < self.parity:
                # Don't reject — just add a note for human review
                existing_notes = self.notes or ""
                self.notes = (
                    f"{existing_notes} "
                    f"[WARNING: gravidity ({self.gravidity}) < parity ({self.parity})]"
                ).strip()
        return self


# ════════════════════════════════════════════════════════════════
# SCHEMA 2: ROUTINE IMMUNIZATION REGISTER RECORD
# ════════════════════════════════════════════════════════════════
# One row = one child in the RI register.
#
# Nigerian RI registers have a row per child with columns for
# each antigen.  The cell contains the DATE the dose was given
# (or is empty if not yet given).
#
# For the 5 target indicators, we only need BCG and Penta3, but
# we extract all antigens because:
#   - Cross-register validation needs them (e.g., BCG count vs.
#     delivery count)
#   - The full data is more publishable
#   - Dropout analysis (Penta1→Penta3) requires Penta1 too
#
# AGGREGATION LINK:
#   - Count of non-null bcg_date values → BCG indicator
#   - Count of non-null penta3_date values → Penta3 indicator
# ════════════════════════════════════════════════════════════════

class RIRecord(ExtractedRecordBase):
    """One child extracted from a Routine Immunization register page."""

    # ── Child identifiers (NO NAMES) ───────────────────────────
    child_id: Optional[str] = Field(
        None,
        description="Child registration number or RI number"
    )

    # ── Demographics ────────────────────────────────────────────
    date_of_birth: Optional[date] = Field(
        None,
        description="Child's date of birth (YYYY-MM-DD)"
    )

    sex: Optional[Sex] = Field(
        None,
        description="Child's sex (male/female/unknown)"
    )

    # ── Vaccination dates ───────────────────────────────────────
    # Each field stores the DATE the dose was administered.
    # None means not yet given (or not readable in the register).
    #
    # Birth doses (given at birth or within 14 days):
    bcg_date: Optional[date] = Field(
        None,
        description="Date BCG was given"
    )

    opv0_date: Optional[date] = Field(
        None,
        description="Date OPV birth dose (OPV0) was given"
    )

    hepb0_date: Optional[date] = Field(
        None,
        description="Date Hepatitis B birth dose was given"
    )

    # 6 weeks:
    opv1_date: Optional[date] = Field(None, description="Date OPV1 was given")
    penta1_date: Optional[date] = Field(None, description="Date Penta1 was given")
    pcv1_date: Optional[date] = Field(None, description="Date PCV1 was given")

    # 10 weeks:
    opv2_date: Optional[date] = Field(None, description="Date OPV2 was given")
    penta2_date: Optional[date] = Field(None, description="Date Penta2 was given")
    pcv2_date: Optional[date] = Field(None, description="Date PCV2 was given")

    # 14 weeks:
    opv3_date: Optional[date] = Field(None, description="Date OPV3 was given")
    penta3_date: Optional[date] = Field(None, description="Date Penta3 was given")
    pcv3_date: Optional[date] = Field(None, description="Date PCV3 was given")
    ipv1_date: Optional[date] = Field(None, description="Date IPV1 was given")

    # 6 months:
    vita1_date: Optional[date] = Field(None, description="Date Vitamin A 1st dose was given")

    # 9 months:
    measles1_date: Optional[date] = Field(None, description="Date Measles 1 was given")
    yellow_fever_date: Optional[date] = Field(None, description="Date Yellow Fever was given")

    # 15 months:
    measles2_date: Optional[date] = Field(None, description="Date Measles 2 was given")

    @model_validator(mode="after")
    def check_vaccine_sequence(self) -> "RIRecord":
        """
        Flag if Penta3 is given but Penta1 is missing — this is
        biologically impossible in a single child's record and likely
        means the LLM misread a column.
        """
        if self.penta3_date is not None and self.penta1_date is None:
            existing_notes = self.notes or ""
            self.notes = (
                f"{existing_notes} "
                "[WARNING: Penta3 date present but Penta1 missing — check columns]"
            ).strip()
        return self


# ════════════════════════════════════════════════════════════════
# SCHEMA 3: DELIVERY REGISTER RECORD
# ════════════════════════════════════════════════════════════════
# One row = one delivery event at the facility.
#
# The delivery register is the bridge between ANC and RI:
#   - ANC registration number links back to the ANC register
#   - Baby's DOB links forward to the RI register (BCG within 14 days)
#
# AGGREGATION LINK:
#   - Total count → Deliveries indicator
#   - Count where outcome == "live_birth" → Live births
# ════════════════════════════════════════════════════════════════

class DeliveryRecord(ExtractedRecordBase):
    """One delivery event extracted from a delivery register page."""

    # ── Mother identifiers (NO NAMES) ──────────────────────────
    mother_id: Optional[str] = Field(
        None,
        description="Mother's registration number or patient ID"
    )

    anc_reg_number: Optional[str] = Field(
        None,
        description="ANC registration number (links to ANC register for cross-validation)"
    )

    # ── Mother demographics ─────────────────────────────────────
    age: Optional[int] = Field(
        None,
        ge=10,
        le=55,
        description="Mother's age in years (valid: 10–55)"
    )

    parity: Optional[int] = Field(
        None,
        ge=0,
        le=20,
        description="Number of previous deliveries before this one (valid: 0–20)"
    )

    # ── Delivery details ────────────────────────────────────────
    date_of_delivery: Optional[date] = Field(
        None,
        description="Date of delivery (YYYY-MM-DD)"
    )

    time_of_delivery: Optional[str] = Field(
        None,
        description="Time of delivery if recorded (e.g., '14:30' or '2:30pm')"
    )

    mode_of_delivery: Optional[DeliveryMode] = Field(
        None,
        description="Mode of delivery: svd, cs, assisted, unknown"
    )

    # ── Outcome ─────────────────────────────────────────────────
    outcome: Optional[BirthOutcome] = Field(
        None,
        description="Birth outcome: live_birth, stillbirth, unknown"
    )

    baby_sex: Optional[Sex] = Field(
        None,
        description="Baby's sex: male, female, unknown"
    )

    birth_weight_kg: Optional[float] = Field(
        None,
        ge=0.3,
        le=7.0,
        description="Birth weight in kilograms (valid: 0.3–7.0)"
    )

    apgar_score_1min: Optional[int] = Field(
        None,
        ge=0,
        le=10,
        description="APGAR score at 1 minute (valid: 0–10)"
    )

    apgar_score_5min: Optional[int] = Field(
        None,
        ge=0,
        le=10,
        description="APGAR score at 5 minutes (valid: 0–10)"
    )

    # ── Complications and referral ──────────────────────────────
    complications: Optional[str] = Field(
        None,
        description="Any complications noted (free text)"
    )

    referred: Optional[bool] = Field(
        None,
        description="Whether the patient was referred to another facility"
    )

    @model_validator(mode="after")
    def check_stillbirth_consistency(self) -> "DeliveryRecord":
        """
        If outcome is stillbirth, APGAR should be 0 or null.
        If birth weight is recorded for a stillbirth, that's valid.
        """
        if self.outcome == BirthOutcome.stillbirth:
            if self.apgar_score_1min is not None and self.apgar_score_1min > 0:
                existing_notes = self.notes or ""
                self.notes = (
                    f"{existing_notes} "
                    f"[WARNING: Stillbirth but APGAR 1min = {self.apgar_score_1min}]"
                ).strip()
        return self


# ════════════════════════════════════════════════════════════════
# SCHEMA 4: MONTHLY SUMMARY FORM (MSF) RECORD
# ════════════════════════════════════════════════════════════════
# The MSF is DIFFERENT from the other three schemas.
#
# Registers contain individual patient rows → we extract row-level
# data and aggregate later.
#
# The MSF already contains aggregated monthly totals → we extract
# the totals directly.  This is simpler extraction (just reading
# numbers from a form) but equally important for cross-validation.
#
# The MSF has multiple sections. We extract only the sections
# relevant to our 5 target indicators.
#
# AGGREGATION LINK:
#   - MSFRecord values are ALREADY the monthly aggregates
#   - They map directly to MonthlyFacilitySummary with source="msf_extract"
# ════════════════════════════════════════════════════════════════

class MSFRecord(BaseModel):
    """
    Monthly Summary Form — aggregated totals for one facility × one month.

    Unlike register schemas (which have one record per patient row),
    this schema has ONE record per MSF page/section.  The LLM reads
    the tally totals and returns them as a single MSFRecord.
    """

    # ── Metadata ────────────────────────────────────────────────
    confidence: float = Field(
        1.0,
        ge=0.0,
        le=1.0,
        description="LLM confidence in this extraction (0.0–1.0)"
    )

    notes: Optional[str] = Field(
        None,
        description="Any notes from the LLM about illegible or ambiguous entries"
    )

    # ── ANC indicators ──────────────────────────────────────────
    anc1: Optional[int] = Field(
        None,
        ge=0,
        le=2000,
        description="ANC 1st visits (new registrations) this month"
    )

    anc4: Optional[int] = Field(
        None,
        ge=0,
        le=2000,
        description="ANC 4th visits this month"
    )

    # ── Delivery indicators ─────────────────────────────────────
    deliveries_total: Optional[int] = Field(
        None,
        ge=0,
        le=1000,
        description="Total deliveries this month"
    )

    live_births: Optional[int] = Field(
        None,
        ge=0,
        le=1000,
        description="Live births this month"
    )

    stillbirths: Optional[int] = Field(
        None,
        ge=0,
        le=200,
        description="Stillbirths this month"
    )

    # ── Immunization indicators ─────────────────────────────────
    bcg: Optional[int] = Field(
        None,
        ge=0,
        le=2000,
        description="BCG doses given this month"
    )

    penta1: Optional[int] = Field(
        None,
        ge=0,
        le=2000,
        description="Penta1 doses given this month"
    )

    penta3: Optional[int] = Field(
        None,
        ge=0,
        le=2000,
        description="Penta3 doses given this month"
    )

    opv0: Optional[int] = Field(
        None,
        ge=0,
        le=2000,
        description="OPV0 (birth dose) given this month"
    )

    opv3: Optional[int] = Field(
        None,
        ge=0,
        le=2000,
        description="OPV3 doses given this month"
    )

    measles1: Optional[int] = Field(
        None,
        ge=0,
        le=2000,
        description="Measles 1 doses given this month"
    )

    @model_validator(mode="after")
    def check_delivery_totals(self) -> "MSFRecord":
        """Live births + stillbirths should equal total deliveries."""
        if (
            self.deliveries_total is not None
            and self.live_births is not None
            and self.stillbirths is not None
        ):
            computed_total = self.live_births + self.stillbirths
            if computed_total != self.deliveries_total:
                existing_notes = self.notes or ""
                self.notes = (
                    f"{existing_notes} "
                    f"[WARNING: live_births ({self.live_births}) + "
                    f"stillbirths ({self.stillbirths}) = {computed_total}, "
                    f"but total_deliveries = {self.deliveries_total}]"
                ).strip()
        return self

    @model_validator(mode="after")
    def check_penta_dropout(self) -> "MSFRecord":
        """Penta1 should be >= Penta3 (dropout can't be negative)."""
        if self.penta1 is not None and self.penta3 is not None:
            if self.penta3 > self.penta1:
                existing_notes = self.notes or ""
                self.notes = (
                    f"{existing_notes} "
                    f"[WARNING: Penta3 ({self.penta3}) > Penta1 ({self.penta1}) "
                    f"— negative dropout is impossible in a single facility-month]"
                ).strip()
        return self


# ════════════════════════════════════════════════════════════════
# SCHEMA REGISTRY
# ════════════════════════════════════════════════════════════════
# Maps register_type strings (matching RegisterImage.register_type
# choices from capture/models.py) to their Pydantic schema class.
#
# Usage:
#   from apps.extraction.schemas import SCHEMA_REGISTRY
#   schema_class = SCHEMA_REGISTRY["anc"]
#   record = schema_class(**llm_output_dict)  # validates automatically
# ════════════════════════════════════════════════════════════════

SCHEMA_REGISTRY: dict[str, type[BaseModel]] = {
    "anc": ANCRecord,
    "ri": RIRecord,
    "delivery": DeliveryRecord,
    "msf": MSFRecord,
}


# ════════════════════════════════════════════════════════════════
# PAGE-LEVEL WRAPPER
# ════════════════════════════════════════════════════════════════
# The LLM extracts MULTIPLE records from a single page image.
# This wrapper holds the full extraction result for one page.
# ════════════════════════════════════════════════════════════════

class PageExtractionResult(BaseModel):
    """
    Complete extraction result for one register page image.

    The LLM returns a list of records (one per row it read from the
    register page).  This wrapper adds page-level metadata.
    """

    register_type: str = Field(
        ...,
        description="Register type: anc, ri, delivery, or msf"
    )

    records: list[dict] = Field(
        default_factory=list,
        description="List of extracted records (each validated against the appropriate schema)"
    )

    total_rows_detected: int = Field(
        0,
        ge=0,
        description="How many rows the LLM detected on the page (may differ from len(records) if some were unreadable)"
    )

    unreadable_rows: int = Field(
        0,
        ge=0,
        description="How many rows the LLM could not read at all"
    )

    page_quality: Optional[str] = Field(
        None,
        description="LLM assessment of image quality: good, fair, poor"
    )

    model_used: str = Field(
        "",
        description="Which model produced this extraction (e.g., 'claude-sonnet-4-20250514', 'llama-3.2-vision')"
    )

    processing_time_seconds: Optional[float] = Field(
        None,
        ge=0.0,
        description="How long the extraction took in seconds"
    )
