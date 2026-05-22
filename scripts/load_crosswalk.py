"""
============================================================================
XtraVal — Load Facility Crosswalk CSV into Django Database
File: scripts/load_crosswalk.py
Location: ml-phc-data-quality-engine/scripts/load_crosswalk.py
============================================================================

PURPOSE:
    After you build facility_crosswalk.csv in the Jupyter notebook,
    this script pushes it into the Django FacilityCrosswalk database table.

    The flow is:
        1. download_ephc_phcs.py   → creates ephc_facilities.csv
        2. download_dhis2_phcs.py  → creates dhis2_facilities.csv
        3. 01_facility_crosswalk.ipynb → merges them → creates facility_crosswalk.csv
        4. THIS SCRIPT             → loads facility_crosswalk.csv into Django DB

HOW TO RUN:
    cd XtraVal/ml-phc-data-quality-engine
    venv\\Scripts\\activate
    python scripts/load_crosswalk.py

    Or from EC2:
    source venv/bin/activate
    python scripts/load_crosswalk.py

    Re-running this script is SAFE — it uses update_or_create(),
    which updates existing records and creates new ones.

PREREQUISITES:
    - Django must be configured (settings.py with DATABASE)
    - Migrations must be run: python manage.py migrate
    - data/reference/facility_crosswalk.csv must exist
============================================================================
"""

import os
import sys
from pathlib import Path

# ── Django setup ────────────────────────────────────────────────
# These lines tell Python how to find and configure Django.
# Without them, you can't import Django models outside of manage.py.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# DJANGO_SETTINGS_MODULE tells Django which settings file to use
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()  # This initializes Django — now we can import models
# ────────────────────────────────────────────────────────────────

import pandas as pd
from apps.capture.models import FacilityCrosswalk


def load_crosswalk():
    """
    Read facility_crosswalk.csv and create/update FacilityCrosswalk records.
    """
    csv_path = PROJECT_ROOT / "data" / "reference" / "facility_crosswalk.csv"

    if not csv_path.exists():
        print(f"ERROR: File not found: {csv_path}")
        print("Run the crosswalk notebook first to create this file.")
        sys.exit(1)

    # Read the CSV
    df = pd.read_csv(csv_path)
    print(f"Read {len(df)} facilities from {csv_path}")

    # ── Validate required columns ───────────────────────────────
    required_columns = ["ephc_id", "ephc_name", "lga"]
    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        print(f"ERROR: Missing required columns: {missing}")
        print(f"Available columns: {list(df.columns)}")
        sys.exit(1)

    # ── Load into Django ────────────────────────────────────────
    created_count = 0
    updated_count = 0
    error_count = 0

    for _, row in df.iterrows():
        try:
            # update_or_create() does:
            #   - If a record with this ephc_id exists → UPDATE its fields
            #   - If no record with this ephc_id exists → CREATE a new one
            # The first argument is the lookup field(s)
            # 'defaults' contains the fields to set/update
            obj, created = FacilityCrosswalk.objects.update_or_create(
                ephc_id=int(row["ephc_id"]),
                defaults={
                    "ephc_name": str(row.get("ephc_name", "")),
                    "dhis2_uid": str(row["dhis2_uid"]) if pd.notna(row.get("dhis2_uid")) else None,
                    "dhis2_name": str(row["dhis2_name"]) if pd.notna(row.get("dhis2_name")) else None,
                    "lga": str(row.get("lga", "")),
                    "phc_type": str(row.get("phc_type", "")),
                    "latitude": float(row["latitude"]) if pd.notna(row.get("latitude")) else None,
                    "longitude": float(row["longitude"]) if pd.notna(row.get("longitude")) else None,
                    "enrollees": int(row["enrollees"]) if pd.notna(row.get("enrollees")) else None,
                    "is_pilot": bool(row.get("is_pilot", False)),
                    "match_method": str(row.get("match_method", "")),
                    "match_confidence": float(row["match_confidence"]) if pd.notna(row.get("match_confidence")) else None,
                    "is_verified": bool(row.get("is_verified", False)),
                },
            )

            if created:
                created_count += 1
            else:
                updated_count += 1

        except Exception as e:
            error_count += 1
            print(f"  ERROR on row {row.get('ephc_id', '?')}: {e}")

    # ── Summary ─────────────────────────────────────────────────
    print(f"\nDone!")
    print(f"  Created: {created_count} new records")
    print(f"  Updated: {updated_count} existing records")
    print(f"  Errors:  {error_count}")
    print(f"  Total in DB: {FacilityCrosswalk.objects.count()}")


if __name__ == "__main__":
    load_crosswalk()
