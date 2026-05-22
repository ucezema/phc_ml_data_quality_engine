"""
============================================================================
XtraVal — Download ePHC Facility List
File: scripts/download_ephc_phcs.py
Location: ml-phc-data-quality-engine/scripts/download_ephc_phcs.py
============================================================================

PURPOSE:
    Connect to your ePHC PostgreSQL on your production EC2 instance
    and export all PHC facilities to a CSV file.

HOW TO RUN:
    You have two options:

    OPTION A — Run from your local Windows machine (if your RDS accepts
    external connections, which it likely doesn't for security):
        cd XtraVal/ml-phc-data-quality-engine
        venv\\Scripts\\activate
        python scripts/download_ephc_phcs.py

    OPTION B — Run from your EC2 instance via SSH (RECOMMENDED):
        1. SSH into your EC2:
           ssh -i your-key.pem ubuntu@your-ec2-ip

        2. Navigate to your project (clone it there if not already):
           cd XtraVal/ml-phc-data-quality-engine

        3. Activate venv and run:
           source venv/bin/activate
           python scripts/download_ephc_phcs.py

        4. This creates: data/reference/ephc_facilities.csv
           Copy it to your local machine:
           scp -i your-key.pem ubuntu@your-ec2-ip:~/XtraVal/ml-phc-data-quality-engine/data/reference/ephc_facilities.csv ./data/reference/

    ALTERNATIVELY — Quick one-liner via SSH + psql:
        If you just want to see the list without running Python:

        ssh -i your-key.pem ubuntu@your-ec2-ip

        # Connect to PostgreSQL (psql is already on EC2)
        psql -h your-rds-endpoint -U your_db_user -d your_db_name

        # Once connected, list ALL facilities:
        SELECT id, name, lga, phc_type, is_pilot FROM "PHC" ORDER BY lga, name;

        # This will print all 566 rows. To copy them out:
        \\copy (SELECT id, name, lga, phc_type, latitude, longitude, enrollees, is_pilot FROM "PHC" ORDER BY lga, name) TO '/tmp/ephc_facilities.csv' WITH CSV HEADER;

        # Exit psql
        \\q

        # Now copy the CSV to your local machine
        exit  # exit SSH
        scp -i your-key.pem ubuntu@your-ec2-ip:/tmp/ephc_facilities.csv ./data/reference/

ABOUT THE 260 vs 566 FACILITIES:
    Your ePHC has 566 PHCs, but you want to restrict this project to
    ~260 selected facilities. You have several ways to filter:

    1. By is_pilot: SELECT ... FROM "PHC" WHERE is_pilot = true;
    2. By phc_type: SELECT ... FROM "PHC" WHERE phc_type = 'Type 2 - BHCPF';
    3. By LGA: SELECT ... FROM "PHC" WHERE lga IN ('Enugu East', 'Enugu South', ...);
    4. By a custom list of IDs you define.

    The FacilityCrosswalk table will ONLY contain the facilities you include.
    Facilities not in the crosswalk simply won't be part of the project —
    they can't receive image uploads or be analyzed.
============================================================================
"""

import os
import sys
from pathlib import Path

# Add the project root to Python's path so we can import our modules
# This line says: "go up one directory from scripts/ to the project root"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Load environment variables from .env file
load_dotenv(PROJECT_ROOT / ".env")


def download_ephc_facilities():
    """
    Connect to the ePHC PostgreSQL database and download the facility list.

    Returns a DataFrame and saves it to data/reference/ephc_facilities.csv
    """

    # ── Step 1: Build the database connection string ────────────
    # Format: postgresql://username:password@host:port/database_name
    db_user = os.getenv("DB_USER")
    db_password = os.getenv("DB_PASSWORD")
    db_host = os.getenv("DB_HOST")
    db_port = os.getenv("DB_PORT", "5432")
    db_name = os.getenv("DB_NAME")

    connection_string = (
        f"postgresql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"
    )

    # create_engine() does NOT connect yet — it creates a connection pool
    # that connects lazily when you first run a query.
    engine = create_engine(connection_string)

    # ── Step 2: Run the SQL query ───────────────────────────────
    # Note the double quotes around "PHC" — required because your
    # table name is uppercase. PostgreSQL lowercases unquoted names.
    #
    # MODIFY THIS QUERY to filter to your ~260 target facilities.
    # Examples:
    #   WHERE is_pilot = true
    #   WHERE phc_type IN ('Type 2 - BHCPF', 'Type 2 -nonBHCPF')
    #   WHERE lga IN ('Enugu East', 'Enugu South', ...)
    #   WHERE id IN (1, 5, 12, 87, 214, ...)  ← explicit list

    query = text("""
        SELECT
            id,
            name,
            lga,
            phc_type,
            latitude,
            longitude,
            enrollees,
            is_pilot
        FROM "PHC"
        ORDER BY lga, name
    """)

    # pd.read_sql() executes the query and loads results into a DataFrame
    print("Connecting to ePHC database...")
    with engine.connect() as connection:
        df = pd.read_sql(query, connection)

    print(f"Downloaded {len(df)} facilities from ePHC")

    # ── Step 3: Print summary ───────────────────────────────────
    print(f"\nFacilities per LGA:")
    print(df.groupby("lga").size().to_string())
    print(f"\nFacilities per type:")
    print(df.groupby("phc_type").size().to_string())
    print(f"\nPilot facilities: {df['is_pilot'].sum()}")

    # ── Step 4: Save to CSV ─────────────────────────────────────
    output_dir = PROJECT_ROOT / "data" / "reference"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "ephc_facilities.csv"

    df.to_csv(output_path, index=False)
    print(f"\nSaved to: {output_path}")

    return df


# This block runs only when you execute this file directly
# (not when you import it from another file)
if __name__ == "__main__":
    download_ephc_facilities()
