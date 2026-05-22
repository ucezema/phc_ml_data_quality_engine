"""
XtraVal — Data Pull Command (5 indicators)
File: apps/validation/management/commands/pull_data.py

Usage:
    python manage.py pull_data --months 202601 202602 202603
    python manage.py pull_data --start 2026-01 --end 2026-03
    python manage.py pull_data --start 2026-01 --end 2026-03 --source dhis2
    python manage.py pull_data --start 2026-01 --end 2026-03 --source ephc

Setup required:
    1. Create empty __init__.py files:
       apps/validation/management/__init__.py
       apps/validation/management/commands/__init__.py
    2. Run SQL views on ePHC database (sql/create_ephc_views.sql)
    3. Find DHIS2 data element UIDs and fill in data_element_map below
"""

from datetime import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.capture.models import DataSourceLog


class Command(BaseCommand):
    help = "Pull monthly data from DHIS2 and/or ePHC"

    def add_arguments(self, parser):
        parser.add_argument("--months", nargs="+", help="YYYYMM format")
        parser.add_argument("--start", help="YYYY-MM start")
        parser.add_argument("--end", help="YYYY-MM end")
        parser.add_argument("--source", choices=["dhis2", "ephc", "all"], default="all")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        self.stdout.write("=" * 50)
        self.stdout.write("XtraVal Data Pull (BCG, Penta3, ANC1, ANC4, Deliveries)")
        self.stdout.write("=" * 50)

        months = self._parse_months(options)
        if not months:
            self.stderr.write("No months specified. Use --months or --start/--end")
            return

        source = options["source"]
        save = not options["dry_run"]

        if options["dry_run"]:
            self.stdout.write("DRY RUN — not saving to DB")

        if source in ("dhis2", "all"):
            self._pull_dhis2(months, save)

        if source in ("ephc", "all"):
            start_ym = f"{min(months)[:4]}-{min(months)[4:]}"
            end_ym = f"{max(months)[:4]}-{max(months)[4:]}"
            self._pull_ephc(start_ym, end_ym, save)

        self.stdout.write(self.style.SUCCESS("Done!"))

    def _parse_months(self, options):
        if options["months"]:
            return options["months"]
        if options["start"] and options["end"]:
            start = datetime.strptime(options["start"], "%Y-%m")
            end = datetime.strptime(options["end"], "%Y-%m")
            months = []
            current = start
            while current <= end:
                months.append(current.strftime("%Y%m"))
                if current.month == 12:
                    current = current.replace(year=current.year + 1, month=1)
                else:
                    current = current.replace(month=current.month + 1)
            return months
        return []

    def _pull_dhis2(self, months, save):
        self.stdout.write("\n--- DHIS2 Pull ---")
        try:
            from src.data_connectors.dhis2_client import DHIS2Client

            client = DHIS2Client()
            self.stdout.write(f"Connected as: {client.test_connection()}")

            # ══════════════════════════════════════════════════════
            # EDIT THIS: Replace with your actual DHIS2 UIDs
            # ══════════════════════════════════════════════════════
            # Find UIDs by running in a notebook:
            #   from src.data_connectors.dhis2_client import DHIS2Client
            #   client = DHIS2Client()
            #   client.search_data_elements("BCG")
            #   client.search_data_elements("Penta")
            #   client.search_data_elements("ANC 1")
            #   client.search_data_elements("ANC 4")
            #   client.search_data_elements("delivery")
            data_element_map = {
                "bcg": "UVw96W1kcja",
                "penta3": "BFeSKtHhPKi",
                "anc1": "p6aVCk9aN6S",
                "anc4": "ZS5cAlmGjIE",
                "deliveries": "g3EHcLqhauw",
            }

            if not data_element_map:
                self.stderr.write(
                    "DHIS2 data_element_map is empty! "
                    "Find UIDs with search_data_elements() and edit pull_data.py"
                )
                return

            df = client.pull_monthly_data(months, data_element_map, save_to_db=save)

            if save and not df.empty:
                DataSourceLog.objects.create(
                    source="dhis2", pull_date=timezone.now(),
                    period_start=datetime.strptime(min(months), "%Y%m").date(),
                    period_end=datetime.strptime(max(months), "%Y%m").date(),
                    records_fetched=len(df), status="success",
                )

        except Exception as e:
            self.stderr.write(f"DHIS2 failed: {e}")

    def _pull_ephc(self, start_month, end_month, save):
        self.stdout.write("\n--- ePHC Pull ---")
        try:
            from src.data_connectors.ephc_connector import EPHCConnector

            connector = EPHCConnector()
            self.stdout.write("Connected to ePHC")

            df = connector.pull_monthly_data(start_month, end_month, save_to_db=save)

            if save and not df.empty:
                DataSourceLog.objects.create(
                    source="ephc", pull_date=timezone.now(),
                    period_start=datetime.strptime(start_month, "%Y-%m").date(),
                    period_end=datetime.strptime(end_month, "%Y-%m").date(),
                    records_fetched=len(df), status="success",
                )

        except Exception as e:
            self.stderr.write(f"ePHC failed: {e}")
