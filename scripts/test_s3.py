import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import boto3
from dotenv import load_dotenv

load_dotenv()

s3 = boto3.client(
    "s3",
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
    aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
    region_name=os.getenv("AWS_S3_REGION"),
)

bucket = os.getenv("AWS_S3_BUCKET_NAME")

# Test 1: List bucket (verifies credentials + permissions)
try:
    s3.head_bucket(Bucket=bucket)
    print(f"Can access bucket: {bucket}")
except Exception as e:
    print(f"Cannot access bucket: {e}")
    exit(1)

# Test 2: Upload a test file
test_content = b"XtraVal S3 test file"
test_key = "test/xtraval_connection_test.txt"
s3.put_object(Bucket=bucket, Key=test_key, Body=test_content)
print(f"Uploaded test file: s3://{bucket}/{test_key}")

# Test 3: Download the test file
response = s3.get_object(Bucket=bucket, Key=test_key)
downloaded = response["Body"].read()
assert downloaded == test_content
print(f"Downloaded and verified")

# Test 4: Delete the test file
s3.delete_object(Bucket=bucket, Key=test_key)
print(f"Deleted test file")

print("\nAll S3 tests passed!")
