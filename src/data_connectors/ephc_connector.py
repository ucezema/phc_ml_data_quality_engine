"""
XtraVal — ePHC Connector (5 indicators: BCG, Penta3, ANC1, ANC4, Deliveries)
File: src/data_connectors/ephc_connector.py

Reads from ml_monthly_summary SQL view → saves to MonthlyFacilitySummary.
"""

import os
from datetime import datetime

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()


class EPHCConnector:

    def __init__(self):
        db_user = os.getenv("DB_USER")
        db_password = os.getenv("DB_PASSWORD")
        db_host = os.getenv("DB_HOST")
        db_port = os.getenv("DB_PORT", "5432")
        db_name = os.getenv("DB_NAME")
        self.engine = create_engine(
            f"postgresql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"
        )

    def test_connection(self):
        with self.engine.connect() as conn:
            return conn.execute(text("SELECT 1")).scalar() == 1

    def pull_monthly_data(self, start_month, end_month, save_to_db=True):
        """
        Pull from ml_monthly_summary view and save to Django DB.

        Args:
            start_month: "YYYY-MM" (e.g., "2026-01")
            end_month: "YYYY-MM" (e.g., "2026-03")
        """
        query = text("""
            SELECT facility_id, facility_name, lga, month,
                   bcg, penta3, anc1, anc4, deliveries, weeks_reported
            FROM ml_monthly_summary
            WHERE month >= :start AND month <= :end
            ORDER BY month, facility_id
        """)

        print(f"Querying ePHC: {start_month} to {end_month}")
        with self.engine.connect() as conn:
            df = pd.read_sql(query, conn, params={
                "start": f"{start_month}-01",
                "end": f"{end_month}-01",
            })
        print(f"  Rows: {len(df)}")

        if save_to_db and not df.empty:
            self._save_to_db(df)

        return df

    def _save_to_db(self, df):
        from apps.capture.models import FacilityCrosswalk
        from apps.validation.models import MonthlyFacilitySummary
        from django.utils import timezone

        crosswalk = {fc.ephc_id: fc for fc in FacilityCrosswalk.objects.all()}

        created = updated = skipped = 0

        for _, row in df.iterrows():
            facility = crosswalk.get(row["facility_id"])
            if not facility:
                skipped += 1
                continue

            month_val = row["month"]
            if isinstance(month_val, str):
                month_date = datetime.strptime(month_val[:10], "%Y-%m-%d").date()
            else:
                month_date = pd.Timestamp(month_val).date()

            data = {"pull_date": timezone.now(), "weeks_reported": None}

            # Map SQL view columns to model fields (same names for our 5 indicators)
            for col in ["bcg", "penta3", "anc1", "anc4", "deliveries", "weeks_reported"]:
                if col in row.index and pd.notna(row[col]):
                    data[col] = int(row[col])

            _, was_created = MonthlyFacilitySummary.objects.update_or_create(
                facility=facility, month=month_date, source="ephc",
                defaults=data,
            )
            if was_created:
                created += 1
            else:
                updated += 1

        print(f"  DB: {created} created, {updated} updated, {skipped} skipped")
