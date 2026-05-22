"""
============================================================================
XtraVal — Download DHIS2 Facility List + Find Enugu State UID
File: scripts/download_dhis2_phcs.py
Location: ml-phc-data-quality-engine/scripts/download_dhis2_phcs.py
============================================================================

PURPOSE:
    1. Find your Enugu State organisation unit UID in DHIS2
    2. Discover the facility level number
    3. Download all PHC facilities under Enugu State
    4. Save to data/reference/dhis2_facilities.csv

HOW TO RUN:
    cd XtraVal/ml-phc-data-quality-engine
    venv\\Scripts\\activate      (Windows)
    source venv/bin/activate    (Linux/EC2)
    python scripts/download_dhis2_phcs.py

    This script calls the DHIS2 API over the internet, so it works
    from your local machine — no need to SSH into EC2.

PREREQUISITES:
    - .env file with DHIS2_BASE_URL, DHIS2_USERNAME, DHIS2_PASSWORD
    - pip install requests pandas python-dotenv
============================================================================
"""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import requests
from dotenv import load_dotenv

load_dotenv(PROJECT_ROOT / ".env")


def find_enugu_uid(session, base_url):
    """
    Step 1: Find the Enugu State organisation unit UID.

    DHIS2 uses alphanumeric UIDs (like 'ImspTQPwCqd') for everything.
    We need Enugu State's UID to query "all facilities UNDER Enugu."

    The API call searches for an org unit named exactly "Enugu" or
    "Enugu State". You may need to adjust the search term based on
    how your DHIS2 instance names it.
    """
    print("=" * 60)
    print("STEP 1: Finding Enugu State UID in DHIS2")
    print("=" * 60)

    # Try searching for "Enugu" — this finds any org unit with Enugu in the name
    url = f"{base_url}/api/organisationUnits"
    params = {
        "filter": "name:ilike:Enugu",  # ilike = case-insensitive search
        "fields": "id,name,level",     # What fields to return
        "paging": "false",             # Return all results, don't paginate
    }

    response = session.get(url, params=params)
    response.raise_for_status()  # Raises an error if HTTP status is 4xx/5xx

    org_units = response.json().get("organisationUnits", [])

    print(f"\nFound {len(org_units)} org units matching 'Enugu':")
    for ou in org_units:
        print(f"  Level {ou['level']}: {ou['name']} → UID: {ou['id']}")

    # The STATE level is typically level 2 in Nigeria's DHIS2
    # Look for the one at the lowest level number (broadest scope)
    state_units = [ou for ou in org_units if ou["level"] <= 2]

    if state_units:
        enugu = state_units[0]
        print(f"\n✓ Enugu State UID: {enugu['id']} (Level {enugu['level']})")
        return enugu["id"], enugu["level"]
    else:
        print("\n✗ Could not auto-detect Enugu State. Review the list above")
        print("  and manually set DHIS2_ENUGU_UID in your .env file.")
        return None, None


def find_facility_level(session, base_url):
    """
    Step 2: Discover which level number represents facilities.

    Nigeria's DHIS2 hierarchy is typically:
        Level 1 = National
        Level 2 = State
        Level 3 = LGA
        Level 4 = Ward
        Level 5 = Facility (Health Facility)

    But this varies by DHIS2 instance. This function checks.
    """
    print("\n" + "=" * 60)
    print("STEP 2: Discovering organisation unit levels")
    print("=" * 60)

    url = f"{base_url}/api/organisationUnitLevels"
    params = {
        "fields": "id,level,name",
        "paging": "false",
    }

    response = session.get(url, params=params)
    response.raise_for_status()

    levels = response.json().get("organisationUnitLevels", [])

    print("\nDHIS2 hierarchy levels:")
    facility_level = None
    for level in sorted(levels, key=lambda x: x["level"]):
        marker = ""
        # Try to auto-detect the facility level by name
        if "facility" in level["name"].lower() or "health" in level["name"].lower():
            facility_level = level["level"]
            marker = " ← FACILITY LEVEL"
        print(f"  Level {level['level']}: {level['name']}{marker}")

    if facility_level:
        print(f"\n✓ Facility level detected: {facility_level}")
    else:
        print("\n✗ Could not auto-detect facility level.")
        print("  Look at the list above and identify which level is 'Facility'.")
        facility_level = int(input("  Enter the facility level number: "))

    return facility_level


def download_facilities(session, base_url, enugu_uid, facility_level):
    """
    Step 3: Download all facilities under Enugu State.

    The API call uses two filters:
        - level:eq:{facility_level} → only facilities (not LGAs or wards)
        - ancestors.id:eq:{enugu_uid} → only under Enugu State

    This returns ALL facilities at once — no need to loop PHC by PHC.
    """
    print("\n" + "=" * 60)
    print("STEP 3: Downloading all facilities under Enugu State")
    print("=" * 60)

    url = f"{base_url}/api/organisationUnits"
    params = {
        "filter": [
            f"level:eq:{facility_level}",
            f"ancestors.id:eq:{enugu_uid}",
        ],
        "fields": "id,name,shortName,parent[id,name],ancestors[id,name,level],level",
        "paging": "false",
    }

    response = session.get(url, params=params)
    response.raise_for_status()

    org_units = response.json().get("organisationUnits", [])

    # Parse the nested JSON into a flat list
    # Each org unit has: id, name, shortName, parent:{id, name}
    rows = []
    for ou in org_units:
        # Extract LGA from ancestors (level 3 in Nigeria's DHIS2)
        ancestors = ou.get("ancestors", [])
        lga = next((a for a in ancestors if a.get("level") == 3), {})

        rows.append(
            {
                "dhis2_uid": ou["id"],
                "dhis2_name": ou["name"],
                "dhis2_short_name": ou.get("shortName", ""),
                "lga_name": lga.get("name", ""),
                "lga_id": lga.get("id", ""),
                "parent_name": ou.get("parent", {}).get("name", ""),
                "parent_id": ou.get("parent", {}).get("id", ""),
            }
        )

    df = pd.DataFrame(rows)
    print(f"\nDownloaded {len(df)} facilities from DHIS2")

    # Print summary by parent (LGA or ward)
    print(f"\nFacilities per parent org unit:")
    print(df.groupby("parent_name").size().to_string())

    # Save to CSV
    output_dir = PROJECT_ROOT / "data" / "reference"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "dhis2_facilities.csv"

    df.to_csv(output_path, index=False)
    print(f"\nSaved to: {output_path}")

    return df


def main():
    """
    Main entry point — runs all three steps in sequence.
    """
    # Load credentials
    base_url = os.getenv("DHIS2_BASE_URL")
    username = os.getenv("DHIS2_USERNAME")
    password = os.getenv("DHIS2_PASSWORD")

    if not all([base_url, username, password]):
        print("ERROR: Missing DHIS2 credentials in .env file.")
        print("Required: DHIS2_BASE_URL, DHIS2_USERNAME, DHIS2_PASSWORD")
        sys.exit(1)

    # Create a session with authentication
    # A session reuses the TCP connection and auth across all requests
    session = requests.Session()
    session.auth = (username, password)  # HTTP Basic Auth

    # Test the connection
    print(f"Connecting to DHIS2 at: {base_url}")
    try:
        test = session.get(f"{base_url}/api/me", timeout=10)
        test.raise_for_status()
        print(f"✓ Connected as: {test.json().get('displayName', 'unknown')}")
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        sys.exit(1)

    # Step 1: Find Enugu UID
    enugu_uid = os.getenv("DHIS2_ENUGU_UID")
    if enugu_uid:
        print(f"\nUsing DHIS2_ENUGU_UID from .env: {enugu_uid}")
    else:
        enugu_uid, _ = find_enugu_uid(session, base_url)
        if enugu_uid:
            print(f"\n→ Add this to your .env file: DHIS2_ENUGU_UID={enugu_uid}")

    if not enugu_uid:
        print("Cannot proceed without Enugu State UID. Exiting.")
        sys.exit(1)

    # Step 2: Find facility level
    facility_level = find_facility_level(session, base_url)

    # Step 3: Download all facilities
    df = download_facilities(session, base_url, enugu_uid, facility_level)

    print("\n" + "=" * 60)
    print("DONE! Next steps:")
    print("  1. Update .env with DHIS2_ENUGU_UID if not already set")
    print("  2. Review data/reference/dhis2_facilities.csv")
    print("  3. Run the crosswalk notebook to match with ePHC facilities")
    print("=" * 60)


if __name__ == "__main__":
    main()
