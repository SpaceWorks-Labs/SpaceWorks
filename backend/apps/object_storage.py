"""Shared capability-aware deletion, preserving the existing import surface."""

from apps.provider_errors import error_code
from apps.storage_capabilities import CapabilityError, capabilities_for
from apps.storage_capabilities.deletion import (
    DeletionEvidence, assert_exact_absent, delete_exact_key, delete_owned_prefix,
)

# Kept for consumers importing the historical constant. It is never a fallback.
UNSUPPORTED_LIST_OBJECT_VERSIONS_ERROR_CODES = frozenset({
    "InvalidRequest", "MethodNotAllowed", "NotImplemented", "UnsupportedOperation",
    "XNotImplemented",
})


def bucket_answers(client, bucket):
    """The store answers for this bucket with our login, so "no such object" from it can be believed."""
    try:
        client.list_objects_v2(Bucket=bucket, MaxKeys=1)
    except Exception:
        return False
    return True


def is_missing(exc, client, bucket):
    """Definitely missing: the store says this object (or upload) is not there AND its bucket answers (2460).

    A wrong bucket name gives the same 404 to a HEAD request, so the code alone is never enough.
    """
    code = error_code(exc)
    return code in {"404", "NoSuchKey", "NoSuchUpload", "NotFound"} and bucket_answers(client, bucket)


def deletion_contract(client, bucket):
    contract = capabilities_for(client, bucket)
    if contract is not None and contract.versioning == "never_versioned":
        return True
    if contract is not None and contract.list_delete_versions is not True:
        raise CapabilityError("storage_history_listing_required")
    return False


def delete_all_versions(client, *, bucket, key, require_version_listing=False, operation_key=None):
    """Confirm absence before callers free quota or mark expiry terminal.

    ``require_version_listing`` remains accepted for old callers. The verified
    never-versioned contract is equivalent proof of no history; every other
    bucket always requires enumeration, including suspended/unknown buckets.
    """
    from django.utils import timezone
    started_at = timezone.now() if operation_key is not None else None
    result = delete_exact_key(
        client, bucket=bucket, key=key,
        never_versioned=deletion_contract(client, bucket),
    )
    # The domain's permanent receipt supplies the idempotency identity. A generic
    # re-delete has no authority to credit the same historical bytes twice.
    if operation_key is not None:
        from apps.operations.cloud_quotas.storage import confirmed_delete
        confirmed_delete(client, bucket=bucket, key=key, result=result, operation_key=operation_key, started_at=started_at)
    return result


__all__ = [
    "CapabilityError", "DeletionEvidence", "assert_exact_absent", "delete_all_versions",
    "delete_owned_prefix", "deletion_contract",
]
