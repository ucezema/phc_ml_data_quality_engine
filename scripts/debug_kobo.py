"""
Quick debug script to see the raw JSON from KoboToolbox.
Run this to see the exact field names the API returns.

Usage: python scripts/debug_kobo.py
"""
import os
import sys
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")

import requests

token = os.getenv("KOBO_API_TOKEN")
form_uid = os.getenv("KOBO_FORM_UID")
api_url = os.getenv("KOBO_API_URL", "https://kf.kobotoolbox.org")

session = requests.Session()
session.headers.update({"Authorization": f"Token {token}"})

url = f"{api_url}/api/v2/assets/{form_uid}/data.json"
resp = session.get(url, params={"limit": 1})
resp.raise_for_status()

data = resp.json()
results = data.get("results", [])

if not results:
    print("No submissions found!")
else:
    # Pretty-print the first submission
    sub = results[0]
    print(json.dumps(sub, indent=2, default=str))

    # Also save to a file for review
    output_path = PROJECT_ROOT / "data" / "debug_kobo_submission.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(sub, f, indent=2, default=str)
    print(f"\nSaved to: {output_path}")
