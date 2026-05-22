"""
XtraVal — ODK Bridge Script (Fixed for actual KoboToolbox JSON)
File: scripts/odk_bridge.py

Field mapping from your debug_kobo_submission.json:
  ANC group "register_type":   reporting_month,     page_number,     register_image
  RI group "ri_grp":           reporting_month_001, page_number_001, register_image_001
  Delivery group "delivery_grp": reporting_month_002, page_number_002, register_image_002
  MSF group "msf_grp":         3 sets per repeat: _003, _004, _005
"""

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

import boto3
import requests
from botocore.exceptions import ClientError
from django.conf import settings
from django.utils import timezone

from apps.capture.models import DataSourceLog, FacilityCrosswalk, RegisterImage


# ════════════════════════════════════════════════════════════════
# FIELD MAPPING — matches your actual XLSForm/KoboToolbox output
# ════════════════════════════════════════════════════════════════
REGISTER_GROUPS = [
    {
        "group_key": "register_type",
        "register_label": "anc",
        "fields": [{
            "month": "register_type/reporting_month",
            "page": "register_type/page_number",
            "image": "register_type/register_image",
        }],
    },
    {
        "group_key": "ri_grp",
        "register_label": "ri",
        "fields": [{
            "month": "ri_grp/reporting_month_001",
            "page": "ri_grp/page_number_001",
            "image": "ri_grp/register_image_001",
        }],
    },
    {
        "group_key": "delivery_grp",
        "register_label": "delivery",
        "fields": [{
            "month": "delivery_grp/reporting_month_002",
            "page": "delivery_grp/page_number_002",
            "image": "delivery_grp/register_image_002",
        }],
    },
    {
        "group_key": "msf_grp",
        "register_label": "msf",
        "fields": [
            {
                "month": "msf_grp/reporting_month_003",
                "page": "msf_grp/page_number_003",
                "image": "msf_grp/register_image_003",
                "sub_label": "mortality_anc",
            },
            {
                "month": "msf_grp/reporting_month_004",
                "page": "msf_grp/page_number_004",
                "image": "msf_grp/register_image_004",
                "sub_label": "delivery_imz",
            },
            {
                "month": "msf_grp/reporting_month_005",
                "page": "msf_grp/page_number_005",
                "image": "msf_grp/register_image_005",
                "sub_label": "fp_nutrition",
            },
        ],
    },
]


def get_kobo_session():
    session = requests.Session()
    session.headers.update({"Authorization": f"Token {settings.KOBO_API_TOKEN}"})
    return session


def get_s3_client():
    return boto3.client(
        "s3",
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_S3_REGION,
    )


def fetch_submissions(session):
    url = f"{settings.KOBO_API_URL}/api/v2/assets/{settings.KOBO_FORM_UID}/data.json"
    resp = session.get(url, params={"limit": 10000})
    resp.raise_for_status()
    subs = resp.json().get("results", [])
    print(f"Fetched {len(subs)} total submissions")
    return subs


def get_last_processed_id():
    log = (
        DataSourceLog.objects
        .filter(source="kobotoolbox", status__in=["success", "partial"])
        .order_by("-pull_date").first()
    )
    if log and log.notes:
        try:
            return int(log.notes.split("last_id=")[1].split(",")[0])
        except (IndexError, ValueError):
            pass
    return 0


def resolve_facility(code):
    try:
        return FacilityCrosswalk.objects.get(ephc_id=int(code))
    except (ValueError, FacilityCrosswalk.DoesNotExist):
        print(f"  WARNING: Facility '{code}' not in crosswalk")
        return None


def build_attachment_lookup(submission):
    """Map media_file_basename -> download_url for all attachments."""
    lookup = {}
    for att in submission.get("_attachments", []):
        basename = att.get("media_file_basename", "")
        url = att.get("download_url", "")
        if basename and url:
            lookup[basename] = url
    return lookup


def find_download_url(photo_ref, lookup):
    """Find the download URL for a photo reference."""
    # Exact match first
    if photo_ref in lookup:
        return lookup[photo_ref]
    # Partial match (photo_ref might be a substring of the basename)
    for basename, url in lookup.items():
        if photo_ref and photo_ref in basename:
            return url
    return None


def download_image(session, url, temp_dir):
    try:
        resp = session.get(url, stream=True, timeout=120)
        resp.raise_for_status()
        path = os.path.join(temp_dir, f"img_{datetime.now().timestamp()}.jpg")
        with open(path, "wb") as f:
            for chunk in resp.iter_content(8192):
                f.write(chunk)
        return path
    except Exception as e:
        print(f"  ERROR download: {e}")
        return None


def upload_to_s3(s3, path, key):
    try:
        s3.upload_file(path, settings.AWS_S3_BUCKET_NAME, key,
                       ExtraArgs={"ContentType": "image/jpeg"})
        return (f"https://{settings.AWS_S3_BUCKET_NAME}"
                f".s3.{settings.AWS_S3_REGION}.amazonaws.com/{key}")
    except ClientError as e:
        print(f"  ERROR S3: {e}")
        return None


def process_submission(session, s3, submission, temp_dir):
    facility = resolve_facility(submission.get("facility", ""))
    if not facility:
        return 0

    lookup = build_attachment_lookup(submission)
    total = 0

    for group in REGISTER_GROUPS:
        pages = submission.get(group["group_key"], [])
        if not pages or not isinstance(pages, list):
            continue

        for page_entry in pages:
            for field_set in group["fields"]:
                month_str = page_entry.get(field_set["month"], "")
                page_num_str = page_entry.get(field_set["page"], "1")
                photo_ref = page_entry.get(field_set["image"], "")
                sub_label = field_set.get("sub_label", "")

                if not photo_ref or not month_str:
                    continue

                # Parse month
                try:
                    month_date = datetime.strptime(month_str[:7], "%Y-%m").date()
                except ValueError:
                    print(f"  SKIP: Bad month '{month_str}'")
                    continue

                # Parse page
                try:
                    page_num = int(page_num_str)
                except (ValueError, TypeError):
                    page_num = 1

                reg_label = group["register_label"]

                # Find download URL
                dl_url = find_download_url(photo_ref, lookup)
                if not dl_url:
                    print(f"  SKIP: No URL for '{photo_ref[:60]}'")
                    continue

                # Duplicate check
                if RegisterImage.objects.filter(
                    facility=facility, register_type=reg_label,
                    month=month_date, page_number=page_num,
                ).exists():
                    print(f"  SKIP: Dup {reg_label} {month_date} p{page_num}")
                    continue

                # Download
                local = download_image(session, dl_url, temp_dir)
                if not local:
                    continue

                # S3 key
                ts = datetime.now().strftime("%Y%m%dT%H%M%S")
                m_fmt = month_date.strftime("%Y-%m")
                tag = f"{reg_label}_{sub_label}" if sub_label else reg_label
                fname = f"{facility.ephc_id}_{tag}_{m_fmt}_p{page_num:02d}_{ts}.jpg"
                s3_key = f"registers/{month_date.year}/{month_date.month:02d}/{fname}"

                # Upload
                s3_url = upload_to_s3(s3, local, s3_key)
                if not s3_url:
                    os.remove(local)
                    continue

                fsize = os.path.getsize(local)

                # DB record
                try:
                    RegisterImage.objects.create(
                        facility=facility, register_type=reg_label,
                        month=month_date, page_number=page_num,
                        s3_key=s3_key,
                        original_filename=photo_ref,
                        file_size_bytes=fsize,
                        processing_status="pending",
                        source="odk_bridge", uploaded_by="odk_bridge",
                    )
                    print(f"  OK: {facility.ephc_name} — {tag} — {m_fmt} p{page_num}")
                    total += 1
                except Exception as e:
                    print(f"  ERROR DB: {e}")

                os.remove(local)

    return total


def main():
    print("=" * 60)
    print("XtraVal ODK Bridge — KoboToolbox -> S3 -> Django")
    print("=" * 60)

    if not settings.KOBO_API_TOKEN or not settings.KOBO_FORM_UID:
        print("ERROR: Set KOBO_API_TOKEN and KOBO_FORM_UID in .env")
        sys.exit(1)

    session = get_kobo_session()
    s3 = get_s3_client()
    subs = fetch_submissions(session)

    last_id = get_last_processed_id()
    new_subs = [s for s in subs if s.get("_id", 0) > last_id]
    print(f"New: {len(new_subs)}")

    if not new_subs:
        print("Nothing new.")
        return

    total = 0
    with tempfile.TemporaryDirectory() as td:
        for i, sub in enumerate(new_subs, 1):
            print(f"\nSubmission {i}/{len(new_subs)} (ID: {sub.get('_id', '?')})")
            total += process_submission(session, s3, sub, td)

    max_id = max(s.get("_id", 0) for s in new_subs)
    DataSourceLog.objects.create(
        source="kobotoolbox", pull_date=timezone.now(),
        period_start=datetime.now().date(), period_end=datetime.now().date(),
        records_fetched=total,
        status="success" if total > 0 else "partial",
        notes=f"last_id={max_id}, submissions={len(new_subs)}, images={total}",
    )

    print(f"\n{'=' * 60}")
    print(f"DONE! Submissions: {len(new_subs)}, Images: {total}, Total in DB: {RegisterImage.objects.count()}")
    print("=" * 60)


if __name__ == "__main__":
    main()
