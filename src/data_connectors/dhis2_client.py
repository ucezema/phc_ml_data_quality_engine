"""
XtraVal — DHIS2 Client (5 indicators: BCG, Penta3, ANC1, ANC4, Deliveries)
File: src/data_connectors/dhis2_client.py

Pulls monthly aggregate data from DHIS2 API → saves to MonthlyFacilitySummary.
"""

import os
from datetime import datetime

import pandas as pd
import requests
from dotenv import load_dotenv

load_dotenv()


class DHIS2Client:

    def __init__(self):
        self.base_url = os.getenv("DHIS2_BASE_URL")
        self.enugu_uid = os.getenv("DHIS2_ENUGU_UID")
        username = os.getenv("DHIS2_USERNAME")
        password = os.getenv("DHIS2_PASSWORD")

        if not all([self.base_url, username, password]):
            raise ValueError("Missing DHIS2 credentials in .env")

        self.session = requests.Session()
        self.session.auth = (username, password)
        self.facility_level = 5

    def test_connection(self):
        resp = self.session.get(f"{self.base_url}/api/me", timeout=10)
        resp.raise_for_status()
        return resp.json().get("displayName", "unknown")

    def search_data_elements(self, search_term):
        """
        Search DHIS2 for data element UIDs by name.

        Usage in a notebook:
            client = DHIS2Client()
            client.search_data_elements("BCG")
            client.search_data_elements("Penta")
            client.search_data_elements("ANC")
            client.search_data_elements("delivery")

        Find the correct UID for each of your 5 indicators and put them
        in the data_element_map in pull_data.py management command.
        """
        resp = self.session.get(
            f"{self.base_url}/api/dataElements",
            params={
                "filter": f"name:ilike:{search_term}",
                "fields": "id,name,shortName",
                "paging": "false",
            },
        )
        resp.raise_for_status()
        return pd.DataFrame(resp.json().get("dataElements", []))

    def pull_monthly_data(self, months, data_element_map, save_to_db=True):
        """
        Pull DHIS2 analytics for the 5 indicators.

        Args:
            months: ["202601", "202602", "202603"]
            data_element_map: {
                "bcg": "DHIS2_UID_FOR_BCG",
                "penta3": "DHIS2_UID_FOR_PENTA3",
                "anc1": "DHIS2_UID_FOR_ANC1",
                "anc4": "DHIS2_UID_FOR_ANC4",
                "deliveries": "DHIS2_UID_FOR_DELIVERIES",
            }
        """
        print(f"Pulling DHIS2: months={months}")

        uids = list(data_element_map.values())
        dx_str = ";".join(uids)
        pe_str = ";".join(months)
        ou_str = f"LEVEL-{self.facility_level};{self.enugu_uid}"

        resp = self.session.get(
            f"{self.base_url}/api/analytics.json",
            params={"dimension": [f"dx:{dx_str}", f"ou:{ou_str}", f"pe:{pe_str}"]},
        )
        resp.raise_for_status()

        data = resp.json()
        headers = [h["name"] for h in data.get("headers", [])]
        rows = data.get("rows", [])

        if not rows:
            print("  DHIS2 returned 0 rows")
            return pd.DataFrame()

        raw_df = pd.DataFrame(rows, columns=headers)
        raw_df["value"] = pd.to_numeric(raw_df["value"], errors="coerce")

        # Map UIDs to our indicator names
        uid_to_name = {v: k for k, v in data_element_map.items()}
        raw_df["indicator"] = raw_df["dx"].map(uid_to_name)

        # Pivot: one row per facility-month, columns = indicator names
        wide_df = raw_df.pivot_table(
            index=["ou", "pe"], columns="indicator", values="value", aggfunc="sum",
        ).reset_index()
        wide_df.columns.name = None
        wide_df = wide_df.rename(columns={"ou": "dhis2_uid", "pe": "period"})

        print(f"  Pivoted: {len(wide_df)} facility-month rows")

        if save_to_db:
            self._save_to_db(wide_df, data_element_map)

        return wide_df

    def _save_to_db(self, wide_df, data_element_map):
        from apps.capture.models import FacilityCrosswalk
        from apps.validation.models import MonthlyFacilitySummary
        from django.utils import timezone

        crosswalk = {
            fc.dhis2_uid: fc
            for fc in FacilityCrosswalk.objects.filter(dhis2_uid__isnull=False)
        }

        created = updated = skipped = 0

        for _, row in wide_df.iterrows():
            facility = crosswalk.get(row["dhis2_uid"])
            if not facility:
                skipped += 1
                continue

            try:
                month_date = datetime.strptime(str(row["period"]), "%Y%m").date()
            except ValueError:
                skipped += 1
                continue

            data = {"pull_date": timezone.now()}
            for indicator in data_element_map.keys():
                if indicator in row.index and pd.notna(row[indicator]):
                    data[indicator] = int(row[indicator])

            _, was_created = MonthlyFacilitySummary.objects.update_or_create(
                facility=facility, month=month_date, source="dhis2",
                defaults=data,
            )
            if was_created:
                created += 1
            else:
                updated += 1

        print(f"  DB: {created} created, {updated} updated, {skipped} skipped")
