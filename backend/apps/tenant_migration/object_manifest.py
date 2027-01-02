"""Read the list of files in a moved space's archive and refuse a line or a file that is not as listed."""

import hmac
import json
from pathlib import Path
import re

from apps.backup.digests import sha256_file

from .insertion_errors import ArchiveFormatError
from .object_export import WITHOUT_FILE


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _manifest_records(root):
    path = Path(root) / "objects" / "manifest.jsonl"
    if not path.exists():
        return []
    records = []
    seen = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ArchiveFormatError(
                    f"Invalid object manifest line {line_number}."
                ) from exc
            _validate_record(record, line_number)
            record["content_type"] = record.get("content_type") or ""
            if record["source_key"] in seen:
                raise ArchiveFormatError("Object manifest source keys must be unique.")
            seen.add(record["source_key"])
            records.append(record)
    return records


def _validate_record(record, line_number):
    required = {"bucket_kind", "source_key", "size", "sha256", "version_id"}
    tombstone_fields = {
        "retention_state", "object_expired_at", "expired_size_bytes"
    }
    allowed = required | {"content_type"} | tombstone_fields
    if (
        not isinstance(record, dict)
        or not required.issubset(record)
        or not set(record).issubset(allowed)
    ):
        raise ArchiveFormatError(f"Invalid object manifest shape at line {line_number}.")
    if record["bucket_kind"] not in {"private", "public_image"}:
        raise ArchiveFormatError(f"Invalid object bucket at line {line_number}.")
    if not isinstance(record["source_key"], str) or not record["source_key"]:
        raise ArchiveFormatError(f"Invalid object key at line {line_number}.")
    expired = record.get("retention_state") in WITHOUT_FILE
    if expired and not tombstone_fields.issubset(record):
        raise ArchiveFormatError(f"Incomplete expiry tombstone at line {line_number}.")
    if not expired and tombstone_fields & set(record):
        raise ArchiveFormatError(f"Unexpected expiry fields at line {line_number}.")
    if type(record["size"]) is not int or record["size"] < 0:
        raise ArchiveFormatError(f"Invalid object size at line {line_number}.")
    if expired and (record["size"] != 0 or record["sha256"] != ""):
        raise ArchiveFormatError(f"Invalid expiry tombstone at line {line_number}.")
    if not expired and (
        not isinstance(record["sha256"], str)
        or not SHA256_RE.fullmatch(record["sha256"])
    ):
        raise ArchiveFormatError(f"Invalid object checksum at line {line_number}.")
    if record["version_id"] is not None and not isinstance(record["version_id"], str):
        raise ArchiveFormatError(f"Invalid object version at line {line_number}.")
    content_type = record.get("content_type")
    if content_type is not None and (
        not isinstance(content_type, str) or len(content_type) > 255
    ):
        raise ArchiveFormatError(f"Invalid object content type at line {line_number}.")
    if expired:
        if not isinstance(record["object_expired_at"], str):
            raise ArchiveFormatError(f"Invalid expiry timestamp at line {line_number}.")
        expired_size = record["expired_size_bytes"]
        if expired_size is not None and (
            type(expired_size) is not int or expired_size < 0
        ):
            raise ArchiveFormatError(f"Invalid expired size at line {line_number}.")


def _verify_local_member(path, record):
    if not path.is_file() or path.stat().st_size != record["size"]:
        raise ArchiveFormatError(f"Archive object is missing or truncated: {record['source_key']!r}.")
    if not hmac.compare_digest(sha256_file(path), record["sha256"]):
        raise ArchiveFormatError(f"Archive object checksum failed: {record['source_key']!r}.")
