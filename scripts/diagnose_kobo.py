"""
XtraVal — KoboToolbox Submission Diagnostic
Run this ONCE to see exactly what KoboToolbox is sending.

Usage:
    python scripts/diagnose_kobo.py
"""

import os
import sys
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

import requests
from django.conf import settings


def main():
    # Fetch submissions
    session = requests.Session()
    session.headers.update({"Authorization": f"Token {settings.KOBO_API_TOKEN}"})

    url = f"{settings.KOBO_API_URL}/api/v2/assets/{settings.KOBO_FORM_UID}/data.json"
    response = session.get(url, params={"limit": 1})
    response.raise_for_status()

    submissions = response.json().get("results", [])
    if not submissions:
        print("No submissions found.")
        return

    sub = submissions[-1]  # most recent

    print("=" * 70)
    print(f"Submission ID: {sub.get('_id')}")
    print("=" * 70)

    # ── Top-level keys ───────────────────────────────────────────
    print("\n--- TOP-LEVEL KEYS ---")
    for k, v in sub.items():
        if isinstance(v, list):
            print(f"  {k!r:40s} → list ({len(v)} items)")
        else:
            print(f"  {k!r:40s} → {str(v)[:60]!r}")

    # ── Attachments ──────────────────────────────────────────────
    print("\n--- _attachments ---")
    for i, att in enumerate(sub.get("_attachments", [])):
        print(f"  [{i}] filename: {att.get('filename', '')!r}")
        print(f"       download_url: {str(att.get('download_url',''))[:80]!r}")

    # ── Each repeat group ────────────────────────────────────────
    REPEAT_GROUPS = ["register_type", "ri_grp", "delivery_grp", "msf_grp"]
    for grp in REPEAT_GROUPS:
        entries = sub.get(grp, [])
        if not entries:
            print(f"\n--- {grp!r}: EMPTY or NOT PRESENT ---")
            continue
        print(f"\n--- {grp!r} ({len(entries)} entries) ---")
        for j, entry in enumerate(entries):
            print(f"  Entry [{j}]:")
            for k, v in entry.items():
                print(f"    {k!r:50s} → {str(v)[:60]!r}")

    # ── Full raw JSON (last resort) ──────────────────────────────
    print("\n\n--- FULL RAW JSON (save to file for inspection) ---")
    with open("kobo_submission_raw.json", "w") as f:
        json.dump(sub, f, indent=2, default=str)
    print("  Written to: kobo_submission_raw.json")
    print("  Open that file to see everything.")


if __name__ == "__main__":
    main()
