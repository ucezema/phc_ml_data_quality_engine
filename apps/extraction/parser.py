"""
XtraVal — LLM Output Parser & Validator
File: apps/extraction/parser.py

Takes the raw text response from the LLM (either cloud or local),
extracts the JSON, validates each record against the appropriate
Pydantic schema, and returns structured results.

THE PROBLEM THIS SOLVES:
  LLMs don't always return clean JSON.  Common issues:
  - Markdown code fences: ```json ... ```
  - Commentary before/after the JSON
  - Trailing commas in arrays/objects
  - String values where integers are expected ("28" instead of 28)
  - Dates in inconsistent formats ("15/01/2026" vs "2026-01-15")

  This parser handles all of these gracefully.

PIPELINE POSITION:
  Image → Preprocessor → LLM Client → **Parser** → Django models
                                        ↑ YOU ARE HERE

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/parser.py

DEPENDENCIES:
  pip install pydantic>=2.0
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, ValidationError

from apps.extraction.schemas import (
    SCHEMA_REGISTRY,
    PageExtractionResult,
)

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════
# PARSED RESULT CONTAINERS
# ════════════════════════════════════════════════════════════════

class RecordResult:
    """
    Result of validating a single extracted record.

    Attributes:
        record: The validated Pydantic model instance (if valid).
        raw_data: The original dict from the LLM output.
        is_valid: Whether the record passed schema validation.
        errors: List of validation error messages (empty if valid).
        record_index: Position in the LLM's output array (0-based).
    """

    def __init__(
        self,
        record: Optional[BaseModel],
        raw_data: dict,
        is_valid: bool,
        errors: list[str],
        record_index: int,
    ):
        self.record = record
        self.raw_data = raw_data
        self.is_valid = is_valid
        self.errors = errors
        self.record_index = record_index

    def __repr__(self) -> str:
        status = "valid" if self.is_valid else f"invalid ({len(self.errors)} errors)"
        sn = self.raw_data.get("serial_number", "?")
        return f"RecordResult(S/N={sn}, {status})"


class ParseResult:
    """
    Complete result of parsing one LLM response for one register page.

    Attributes:
        valid_records: List of RecordResult where validation passed.
        flagged_records: List of RecordResult where validation failed
                         (these go to human review with error details).
        page_metadata: Page-level info (total rows, quality, etc.).
        raw_json: The raw parsed JSON (for debugging).
        parse_errors: Any errors during JSON extraction itself
                      (before record-level validation).
    """

    def __init__(self):
        self.valid_records: list[RecordResult] = []
        self.flagged_records: list[RecordResult] = []
        self.page_metadata: dict = {}
        self.raw_json: Optional[dict] = None
        self.parse_errors: list[str] = []

    @property
    def total_records(self) -> int:
        return len(self.valid_records) + len(self.flagged_records)

    @property
    def valid_count(self) -> int:
        return len(self.valid_records)

    @property
    def flagged_count(self) -> int:
        return len(self.flagged_records)

    @property
    def all_records(self) -> list[RecordResult]:
        """All records in original order (valid + flagged, sorted by index)."""
        combined = self.valid_records + self.flagged_records
        return sorted(combined, key=lambda r: r.record_index)

    def __repr__(self) -> str:
        return (
            f"ParseResult({self.valid_count} valid, "
            f"{self.flagged_count} flagged, "
            f"{len(self.parse_errors)} parse errors)"
        )


# ════════════════════════════════════════════════════════════════
# MAIN PARSER
# ════════════════════════════════════════════════════════════════

def parse_extraction_response(
    response_text: str,
    register_type: str,
    model_used: str = "",
) -> ParseResult:
    """
    Parse and validate the LLM's extraction response.

    This is the main entry point. It:
      1. Extracts JSON from the raw LLM text
      2. Pulls out the records array
      3. Validates each record against the Pydantic schema
      4. Separates valid from flagged records
      5. Returns a ParseResult with everything organized

    Args:
        response_text: Raw text from the LLM (ExtractionResponse.text).
        register_type: "anc", "ri", "delivery", or "msf".
        model_used: Name of the model for metadata tracking.

    Returns:
        ParseResult with valid_records, flagged_records, and metadata.
    """
    result = ParseResult()

    # ── Step 1: Extract JSON from response text ─────────────────
    parsed_json = _extract_json(response_text)

    # Check for register type mismatch error
    if parsed_json and parsed_json.get("error") == "wrong_register_type":
        result.parse_errors.append(
            f"Register type mismatch: expected '{parsed_json.get('expected')}' "
            f"but image shows '{parsed_json.get('detected')}'"
        )
        result.page_metadata = parsed_json
        logger.warning(
            "Register type mismatch: expected %s, detected %s",
            parsed_json.get("expected"), parsed_json.get("detected")
        )
        return result

    if parsed_json is None:
        result.parse_errors.append(
            "Could not extract valid JSON from LLM response. "
            f"Response starts with: {response_text[:200]}..."
        )
        logger.error("JSON extraction failed for %s response", register_type)
        return result

    result.raw_json = parsed_json

    # ── Step 2: Extract page-level metadata ─────────────────────
    result.page_metadata = {
        "register_type": parsed_json.get("register_type", register_type),
        "total_rows_detected": parsed_json.get("total_rows_detected", 0),
        "unreadable_rows": parsed_json.get("unreadable_rows", 0),
        "page_quality": parsed_json.get("page_quality"),
        "model_used": model_used,
    }

    # ── Step 3: Get the records array ───────────────────────────
    records_data = parsed_json.get("records", [])

    if not isinstance(records_data, list):
        result.parse_errors.append(
            f"'records' field is not a list: {type(records_data)}"
        )
        return result

    if not records_data:
        logger.warning("LLM returned empty records array for %s", register_type)
        return result

    # ── Step 4: Get the schema class for this register type ─────
    schema_class = SCHEMA_REGISTRY.get(register_type)
    if schema_class is None:
        result.parse_errors.append(
            f"No schema registered for register type: '{register_type}'"
        )
        return result

    # ── Step 5: Validate each record ────────────────────────────
    for idx, raw_record in enumerate(records_data):
        if not isinstance(raw_record, dict):
            result.flagged_records.append(
                RecordResult(
                    record=None,
                    raw_data={"_raw": raw_record},
                    is_valid=False,
                    errors=[f"Record {idx} is not a dict: {type(raw_record)}"],
                    record_index=idx,
                )
            )
            continue

        # Pre-process the record data (normalize dates, clean types)
        cleaned = _preprocess_record(raw_record, register_type)

        try:
            validated = schema_class(**cleaned)
            result.valid_records.append(
                RecordResult(
                    record=validated,
                    raw_data=raw_record,
                    is_valid=True,
                    errors=[],
                    record_index=idx,
                )
            )
        except ValidationError as e:
            # Collect human-readable error messages
            error_messages = []
            for err in e.errors():
                field = " → ".join(str(loc) for loc in err["loc"])
                msg = err["msg"]
                error_messages.append(f"{field}: {msg}")

            result.flagged_records.append(
                RecordResult(
                    record=None,
                    raw_data=raw_record,
                    is_valid=False,
                    errors=error_messages,
                    record_index=idx,
                )
            )

    logger.info(
        "Parsed %s response: %d valid, %d flagged out of %d records",
        register_type,
        result.valid_count,
        result.flagged_count,
        result.total_records,
    )

    return result


# ════════════════════════════════════════════════════════════════
# JSON EXTRACTION
# ════════════════════════════════════════════════════════════════

def _extract_json(text: str) -> Optional[dict]:
    """
    Extract a JSON object from LLM response text.

    Handles common LLM output patterns:
      1. Clean JSON (no wrapper)
      2. JSON inside markdown code fences: ```json ... ```
      3. JSON preceded/followed by commentary text
      4. JSON with trailing commas (common LLM mistake)
    """
    text = text.strip()

    # Attempt 1: Try parsing the entire text as JSON
    parsed = _try_parse_json(text)
    if parsed is not None:
        return parsed

    # Attempt 2: Look for JSON inside markdown code fences
    # Pattern: ```json\n{...}\n``` or ```\n{...}\n```
    fence_pattern = r"```(?:json)?\s*\n?(.*?)\n?\s*```"
    matches = re.findall(fence_pattern, text, re.DOTALL)
    for match in matches:
        parsed = _try_parse_json(match.strip())
        if parsed is not None:
            return parsed

    # Attempt 3: Find the outermost { ... } block
    # This handles cases where the LLM adds commentary before/after
    brace_start = text.find("{")
    brace_end = text.rfind("}")
    if brace_start != -1 and brace_end != -1 and brace_end > brace_start:
        candidate = text[brace_start : brace_end + 1]
        parsed = _try_parse_json(candidate)
        if parsed is not None:
            return parsed

    # Attempt 4: Try removing trailing commas and re-parsing
    cleaned = _fix_trailing_commas(text)
    parsed = _try_parse_json(cleaned)
    if parsed is not None:
        return parsed

    return None


def _try_parse_json(text: str) -> Optional[dict]:
    """Try to parse a string as JSON. Returns dict or None."""
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except (json.JSONDecodeError, ValueError):
        pass
    return None


def _fix_trailing_commas(text: str) -> str:
    """
    Remove trailing commas before } or ] in JSON.
    LLMs sometimes produce: {"a": 1, "b": 2,}
    """
    # Remove comma followed by whitespace then } or ]
    fixed = re.sub(r",\s*([}\]])", r"\1", text)
    return fixed


# ════════════════════════════════════════════════════════════════
# RECORD PRE-PROCESSING
# ════════════════════════════════════════════════════════════════

def _preprocess_record(record: dict, register_type: str) -> dict:
    """
    Clean and normalize a single record dict before Pydantic validation.

    Handles common LLM output issues:
      - Date format normalization ("15/01/2026" → "2026-01-15")
      - String-to-number conversion ("28" → 28)
      - Boolean normalization ("yes" → True)
      - Empty string to None conversion
    """
    cleaned = {}

    for key, value in record.items():
        # Skip None values
        if value is None:
            cleaned[key] = None
            continue

        # Convert empty strings to None
        if isinstance(value, str) and value.strip() == "":
            cleaned[key] = None
            continue

        # Normalize date fields
        if _is_date_field(key) and isinstance(value, str):
            cleaned[key] = _parse_date(value)
            continue

        # Normalize boolean fields
        if _is_boolean_field(key) and isinstance(value, str):
            cleaned[key] = _parse_boolean(value)
            continue

        # Keep everything else as-is (Pydantic handles type coercion)
        cleaned[key] = value

    return cleaned


def _is_date_field(field_name: str) -> bool:
    """Check if a field name suggests it contains a date."""
    date_keywords = [
        "date", "_date", "date_of", "dob",
    ]
    return any(kw in field_name.lower() for kw in date_keywords)


def _is_boolean_field(field_name: str) -> bool:
    """Check if a field name suggests it contains a boolean."""
    bool_keywords = [
        "given", "referred", "is_",
    ]
    return any(kw in field_name.lower() for kw in bool_keywords)


def _parse_date(value: str) -> Optional[str]:
    """
    Try to parse various date formats into YYYY-MM-DD.

    Common formats in Nigerian registers:
      - 15/01/2026 (DD/MM/YYYY — most common)
      - 15-01-2026 (DD-MM-YYYY)
      - 2026-01-15 (YYYY-MM-DD — ISO, what we want)
      - 15/1/26 (DD/M/YY)
      - Jan 15, 2026
    """
    value = value.strip()

    # Already ISO format?
    if re.match(r"^\d{4}-\d{2}-\d{2}$", value):
        return value

    # Try common formats
    formats_to_try = [
        "%d/%m/%Y",       # 15/01/2026
        "%d-%m-%Y",       # 15-01-2026
        "%d/%m/%y",       # 15/01/26
        "%d-%m-%y",       # 15-01-26
        "%Y/%m/%d",       # 2026/01/15
        "%d %b %Y",       # 15 Jan 2026
        "%d %B %Y",       # 15 January 2026
        "%b %d, %Y",      # Jan 15, 2026
    ]

    for fmt in formats_to_try:
        try:
            parsed = datetime.strptime(value, fmt)
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            continue

    # Couldn't parse — return as-is and let Pydantic handle the error
    logger.warning("Could not parse date: '%s'", value)
    return value


def _parse_boolean(value: str) -> Optional[bool]:
    """Convert string boolean representations to Python bool."""
    truthy = {"yes", "y", "true", "1", "given", "done", "✓", "✔", "√"}
    falsy = {"no", "n", "false", "0", "not", "nil", "none", "-", "—"}

    lower = value.strip().lower()
    if lower in truthy:
        return True
    if lower in falsy:
        return False
    return None  # Ambiguous — let human review decide
