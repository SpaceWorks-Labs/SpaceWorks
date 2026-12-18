"""Resolve each client/bucket against the saved, recently verified contract."""

from functools import lru_cache
from pathlib import Path

from django.conf import settings

from .configuration import read_configuration
from .contracts import CapabilityError, StorageIdentity


@lru_cache(maxsize=4)
def _parsed_configuration(path, mtime_ns, size, ctime_ns, inode):
    return read_configuration(path)


def configured_contracts():
    path = getattr(settings, "STORAGE_CAPABILITIES_FILE", "")
    if not path and (
        getattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "host") == "managed"
        or getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free"
    ):
        raise CapabilityError("storage_capability_file_required")
    if not path:
        return {}
    try:
        path = Path(path).absolute()
        metadata = path.stat()
    except (OSError, ValueError):
        raise CapabilityError("storage_configuration_unreadable") from None
    return dict(_parsed_configuration(path, metadata.st_mtime_ns, metadata.st_size,
                                      metadata.st_ctime_ns, metadata.st_ino))


def client_identity(client, bucket):
    return StorageIdentity.build(
        client.meta.endpoint_url, client.meta.region_name, bucket,
    )


def capabilities_for(client, bucket, *, required=False, role=None):
    contract, _ = capabilities_and_state(client, bucket, required=required, role=role)
    return contract


def capabilities_and_state(client, bucket, *, required=False, role=None):
    contracts = configured_contracts()
    if not contracts:
        # Existing full-server configuration: retain its explicit presign setting.
        # Unknown history still requires strict version enumeration in deletion.
        return None, None
    identity = client_identity(client, bucket)
    if role is not None:
        expected = contracts.get(role)
        if expected is None or expected.identity != identity:
            raise CapabilityError("storage_bucket_role_mismatch")
    matches = [item for item in contracts.values() if item.identity == identity]
    if not matches:
        if required:
            raise CapabilityError("storage_client_identity_mismatch")
        return None, None  # independent offsite clients must use strict history handling
    from .verification import verified_state

    contract = matches[0]
    return contract, verified_state(contract)


def require_capability(client, bucket, name, *, role=None):
    if name not in {"conditional_create", "copy", "multipart", "object_lock", "cors_management"}:
        raise CapabilityError("storage_feature_invalid")
    contract, state = capabilities_and_state(client, bucket, required=True, role=role)
    if contract is not None:
        assert_capability(contract, state, name)
    return contract


def assert_capability(contract, state, name):
    if getattr(contract, name) is not True:
        raise CapabilityError(f"storage_{name}_unavailable")
    if state.facts.get(name) is not True:
        raise CapabilityError(f"storage_{name}_unproven")


def require_object_lock(client, bucket, *, mode, retention_days):
    """Anchor sinks must prove their actual selected mode and retention window."""
    if mode not in {"COMPLIANCE", "GOVERNANCE"} or type(retention_days) is not int or retention_days < 1:
        raise CapabilityError("storage_object_lock_policy_invalid")
    contract, state = capabilities_and_state(client, bucket, required=True)
    if contract is not None:
        assert_capability(contract, state, "object_lock")
        facts = state.facts
        if (facts.get("lock_probe_mode") != mode
            or facts.get("lock_probe_retention_seconds", 0) < retention_days * 86400):
            raise CapabilityError("storage_object_lock_policy_unproven")
    return contract
