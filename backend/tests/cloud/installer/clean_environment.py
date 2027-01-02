"""The environment of an installer test: the test runner's own keys must never reach the script under test."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
KEYS = json.loads((ROOT / "deploy/contracts/continuity.json").read_text(encoding="utf-8"))["keys"]
FILE_ONLY = ("BACKUP_AGE_RECIPIENT", "TENANT_MIGRATION_AGE_RECIPIENT", "BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY",
             "BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY", "PII_KEY_BROKER", "PII_AWS_KMS_KEY_ID", "PII_AWS_KMS_REGION",
             "PII_AWS_KMS_ENDPOINT_URL", "ACCOUNT_PII_KEY_BROKER", "ACCOUNT_PII_AWS_KMS_KEY_ID")
# These two count only on a server that uses AWS KMS, so a test of one of them needs a key id in the file.
KMS_PLACE = dict.fromkeys(("PII_AWS_KMS_REGION", "PII_AWS_KMS_ENDPOINT_URL"), "PII_AWS_KMS_KEY_ID=alias/a\n")


def without_keys(**extra):
    return {**{name: value for name, value in os.environ.items() if name not in {*KEYS, *FILE_ONLY}}, **extra}
