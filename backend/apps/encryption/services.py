"""Atomic lifecycle operations for per-makerspace data-encryption keys."""

from dataclasses import dataclass
from hmac import compare_digest
from threading import Lock

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspace
from apps.audit.services import record
from apps.encryption.brokers.aws_kms import AwsKmsBroker
from apps.encryption.brokers.local import LocalMasterKeyBroker
from apps.encryption.cache import dek_cache, key_for
from apps.encryption.crypto import PiiKeyUnavailable, PiiUnavailable
from apps.encryption.key_references import next_version
from apps.encryption.models import MakerspaceEncryptionKey

from .preparation import (
    active_preparation, domain_locked, prepared_keys, require_prepared_for_programme, tenant_key_change,
)
from .events_admission import require_grant, strict_active

_locks = {}
_locks_guard = Lock()


@dataclass(frozen=True)
class ActiveDek:
    key: MakerspaceEncryptionKey
    dek: bytes

    def __iter__(self):
        yield self.key
        yield self.dek


def _lock_for(makerspace_id):
    with _locks_guard:
        return _locks.setdefault(makerspace_id, Lock())


def _require_enabled(*, allow_mandatory=False):
    from .mandatory_fields import mandatory_fields
    if not settings.PII_ENCRYPTION_ENABLED and not (allow_mandatory and mandatory_fields()):
        raise PiiUnavailable()


def broker_for_backend(backend):
    if backend == MakerspaceEncryptionKey.BrokerBackend.LOCAL:
        return LocalMasterKeyBroker()
    if backend == MakerspaceEncryptionKey.BrokerBackend.AWS_KMS:
        return AwsKmsBroker()
    raise PiiUnavailable()


def configured_broker():
    return broker_for_backend(settings.PII_KEY_BROKER)


def _audit(action, makerspace, versions, *, actor=None):
    record(
        actor,
        action,
        makerspace=makerspace,
        meta={"makerspace_id": makerspace.id, "versions": list(versions)},
    )


def unwrap_dek(key_row):
    """Return an active/rotated row's DEK without caching failures or disabled rows."""
    if strict_active():
        require_grant(tenant_id=key_row.makerspace_id)
    if key_row.status == MakerspaceEncryptionKey.Status.DISABLED:
        raise PiiKeyUnavailable()
    cache_key = key_for(key_row)
    cached = dek_cache.get(cache_key)
    if cached is not None:
        return cached
    try:
        dek = broker_for_backend(key_row.broker_backend).unwrap_dek(
            key_row.wrapped_dek, key_row.makerspace_id, key_row.version
        )
    except PiiUnavailable:
        raise
    except Exception as exc:
        raise PiiUnavailable() from exc
    dek_cache.set(cache_key, dek)
    return dek


def get_dek(makerspace_id, version, *, mandatory=False):
    # Events programme epoch first: a prepared key set is authoritative for the tenant.
    require_prepared_for_programme(makerspace_id)
    if active_preparation():
        _, keys = prepared_keys(makerspace_id)
        if version not in keys:
            raise PiiKeyUnavailable()
        return keys[version]
    try:
        key_row = MakerspaceEncryptionKey.objects.get(
            makerspace_id=makerspace_id, version=version
        )
    except MakerspaceEncryptionKey.DoesNotExist as exc:
        raise PiiKeyUnavailable() from exc
    if key_row.status == MakerspaceEncryptionKey.Status.DISABLED:
        raise PiiKeyUnavailable()
    from .tenant_preparation import prepared_tenant_read_key
    prepared = prepared_tenant_read_key(makerspace_id, version)
    if prepared is not None:
        return prepared
    if (mandatory or domain_locked()) and connection.in_atomic_block:
        # Mandatory envelopes and locked programme domains never refill the cache.
        raise PiiKeyUnavailable()  # prepare the tenant key before starting the command
    return unwrap_dek(key_row)


def get_or_create_active_dek(makerspace_id):
    """Get or atomically create the active version for one makerspace."""
    require_grant(tenant_id=makerspace_id)
    _require_enabled()
    require_prepared_for_programme(makerspace_id)
    if active_preparation():
        active, keys = prepared_keys(makerspace_id)
        if active is None:
            raise PiiKeyUnavailable()
        return ActiveDek(active, keys[active.version])

    active_rows = MakerspaceEncryptionKey.objects.filter(
        makerspace_id=makerspace_id, status=MakerspaceEncryptionKey.Status.ACTIVE,
    )
    # Reading an existing key is a private dependency. Provisioning a missing
    # key writes durable rows and needs source admission before tenant locks.
    if active_rows.exists():
        with transaction.atomic():
            lock_makerspace(makerspace_id, role="pii_write", no_key=True)
            if (active := active_rows.select_for_update().first()) is not None:
                return ActiveDek(key=active, dek=unwrap_dek(active))
    # The broker call (KMS) runs before the space lock; the version is checked again under it.
    broker = configured_broker()
    for _ in range(3):
        if (created := _provision_dek(makerspace_id, broker, active_rows)) is not None:
            return created
    raise PiiKeyUnavailable()


def _latest_version(makerspace_id):
    row = MakerspaceEncryptionKey.objects.filter(makerspace_id=makerspace_id).order_by("-version").first()
    return 0 if row is None else row.version


def _provision_dek(makerspace_id, broker, active_rows):
    """One attempt; None means another writer moved the version and the caller tries again."""
    seen = _latest_version(makerspace_id)
    version = next_version(makerspace_id, seen)
    wrapped = broker.create_dek(makerspace_id, version)
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace_id, role="write", no_key=True)
        key_row = active_rows.select_for_update().first()
        if key_row is not None:
            return ActiveDek(key=key_row, dek=unwrap_dek(key_row))
        if _latest_version(makerspace_id) != seen:
            return None
        key_row = MakerspaceEncryptionKey.objects.create(
            makerspace=makerspace,
            version=version,
            wrapped_dek=wrapped.wrapped_dek,
            broker_backend=broker.backend,
            broker_key_id=wrapped.broker_key_id,
        )
        _audit("encryption.dek_created", makerspace, [key_row.version])
        dek_cache.set(key_for(key_row), wrapped.dek)
        return ActiveDek(key=key_row, dek=wrapped.dek)


@tenant_key_change
def rotate_dek(makerspace_id):
    _require_enabled(allow_mandatory=True)

    with _lock_for(makerspace_id):
        # The broker call runs before the space lock; rotations are serialised by `_lock_for`.
        seen = MakerspaceEncryptionKey.objects.get(
            makerspace_id=makerspace_id, status=MakerspaceEncryptionKey.Status.ACTIVE).version
        new_version = next_version(makerspace_id, seen)
        broker = configured_broker()
        wrapped = broker.create_dek(makerspace_id, new_version)
        return _publish_rotation(makerspace_id, seen, new_version, broker, wrapped)


def _publish_rotation(makerspace_id, seen, new_version, broker, wrapped):
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace_id, role="pii_write")  # also in a closed space (rotation_gate)
        current = MakerspaceEncryptionKey.objects.select_for_update().get(
            makerspace=makerspace, status=MakerspaceEncryptionKey.Status.ACTIVE
        )
        if current.version != seen:
            raise PiiKeyUnavailable()
        current.status = MakerspaceEncryptionKey.Status.ROTATED
        current.rotated_at = timezone.now()
        current.save(update_fields=["status", "rotated_at"])
        key_row = MakerspaceEncryptionKey.objects.create(
            makerspace=makerspace,
            version=new_version,
            wrapped_dek=wrapped.wrapped_dek,
            broker_backend=broker.backend,
            broker_key_id=wrapped.broker_key_id,
        )
        _audit("encryption.dek_rotated", makerspace, [current.version, key_row.version])
        dek_cache.invalidate(makerspace.id)
        dek_cache.set(key_for(key_row), wrapped.dek)
        return ActiveDek(key=key_row, dek=wrapped.dek)


@tenant_key_change
def disable_dek(makerspace_id, version=None):

    with _lock_for(makerspace_id), transaction.atomic():
        from apps.encryption.write_fence import exclusive_tenant_key_fence
        from apps.encryption.mandatory_fields import assert_key_unreferenced

        exclusive_tenant_key_fence(makerspace_id)
        makerspace = lock_makerspace(makerspace_id, role="pii_write")
        filters = {"makerspace": makerspace}
        if version is None:
            filters["status"] = MakerspaceEncryptionKey.Status.ACTIVE
        else:
            filters["version"] = version
        key_row = MakerspaceEncryptionKey.objects.select_for_update().get(**filters)
        assert_key_unreferenced(makerspace_id, key_row.version)
        if key_row.status != MakerspaceEncryptionKey.Status.DISABLED:
            key_row.status = MakerspaceEncryptionKey.Status.DISABLED
            key_row.disabled_at = timezone.now()
            key_row.save(update_fields=["status", "disabled_at"])
            _audit("encryption.dek_disabled", makerspace, [key_row.version])
        dek_cache.invalidate(makerspace.id, key_row.version)
        return key_row


@tenant_key_change
def rewrap_dek(makerspace_id, version, *, actor=None):
    """Rewrap a local key from PII_MASTER_KEY_PREVIOUS to PII_MASTER_KEY.

    Only the wrapping changes: the data key, its status and every envelope stay as they are, so a
    disabled key is moved too (retained backups may still need it) and stays disabled. A key already
    under the current master key is returned untouched, which makes the rotation resumable. The new
    wrapping is opened with the current master key alone before it is saved.
    """
    _require_enabled(allow_mandatory=True)
    with _lock_for(makerspace_id), transaction.atomic():
        from apps.core.lock_order import lock_makerspaces
        lock_makerspaces((makerspace_id,), role="pii_write")
        key_row = MakerspaceEncryptionKey.objects.select_for_update().get(
            makerspace_id=makerspace_id, version=version
        )
        if key_row.broker_backend != MakerspaceEncryptionKey.BrokerBackend.LOCAL:
            raise PiiUnavailable()
        broker = LocalMasterKeyBroker()
        if wrapping_state(key_row, broker) == CURRENT:
            return key_row
        try:
            dek = broker.unwrap_dek(
                key_row.wrapped_dek, makerspace_id, version, use_previous=True
            )
            replacement = broker.wrap_dek(dek, makerspace_id, version)
            opened = broker.unwrap_with_current(replacement.wrapped_dek, makerspace_id, version)
            if not compare_digest(opened, dek):
                raise PiiUnavailable()
            key_row.wrapped_dek = replacement.wrapped_dek
            key_row.broker_key_id = replacement.broker_key_id
            key_row.save(update_fields=["wrapped_dek", "broker_key_id"])
        except PiiUnavailable:
            raise
        except Exception as exc:
            raise PiiUnavailable() from exc
        _audit("encryption.dek_rewrapped", key_row.makerspace, [version], actor=actor)
        dek_cache.invalidate(makerspace_id, version)
        return key_row


CURRENT, PREVIOUS, UNREADABLE = "current", "previous", "unreadable"


def wrapping_state(key_row, broker=None):
    """Which configured master key opens this local key: current, previous or neither."""
    broker = broker or LocalMasterKeyBroker()
    args = (key_row.wrapped_dek, key_row.makerspace_id, key_row.version)
    try:
        broker.unwrap_with_current(*args)
        return CURRENT
    except Exception:
        pass
    try:
        broker.unwrap_dek(*args, use_previous=True)
        return PREVIOUS
    except Exception:
        return UNREADABLE
