"""Prepare tenant key custody before domain locks; never refill a locked cache."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

from django.conf import settings
from django.db import connection, transaction

from .crypto import PiiKeyUnavailable, PiiUnavailable
from .models import MakerspaceEncryptionKey
from apps.transaction_guards import in_domain_transaction
from .events_admission import require_grant

_prepared = ContextVar("prepared_tenant_pii_keys", default=None)
_domain_locked = ContextVar("prepared_tenant_domain_locked", default=False)


def _identity(row):
    return (row.pk, row.version, row.status, row.wrapped_dek, row.broker_backend, row.broker_key_id)


@contextmanager
def prepare_tenants(tenant_ids, *, defer_creation=False, provision_tenants=None):
    tenants = tuple(sorted(set(tenant_ids)))
    require_grant()
    for tenant_id in tenants:
        require_grant(tenant_id=tenant_id)
    if not settings.PII_ENCRYPTION_ENABLED:
        yield
        return
    held = _prepared.get()
    if held is not None:
        missing = set(tenants) - held.keys()
        if missing:
            exc = PiiKeyUnavailable()
            exc.preparation_tenant_id = min(missing)
            raise exc
        yield
        return
    if in_domain_transaction():
        raise RuntimeError("Prepare tenant keys before domain transactions.")
    if defer_creation:
        from .events_tenant_preparation import deferred_tenants
        with deferred_tenants(tenants, provision_tenants=provision_tenants) as publish:
            yield publish
        return
    from .services import get_or_create_active_dek, unwrap_dek
    prepared = {}
    for tenant_id in tenants:
        try:
            get_or_create_active_dek(tenant_id)
            rows = list(MakerspaceEncryptionKey.objects.filter(makerspace_id=tenant_id).exclude(status="disabled"))
            active = [row for row in rows if row.status == "active"]
            if len(active) != 1:
                raise PiiKeyUnavailable()
            prepared[tenant_id] = (active[0], {row.version: unwrap_dek(row) for row in rows},
                                   tuple(_identity(row) for row in rows))
        except PiiUnavailable as exc:
            # Internal scope attribution only: never include broker/key material.
            exc.preparation_tenant_id = tenant_id
            raise
    token = _prepared.set(prepared)
    try:
        yield
    finally:
        _prepared.reset(token)


def prepared_keys(tenant_id):
    require_grant(tenant_id=tenant_id)
    held = _prepared.get()
    if held is None or tenant_id not in held:
        raise PiiKeyUnavailable()
    active, keys, identities = held[tenant_id]
    live = MakerspaceEncryptionKey.objects.filter(makerspace_id=tenant_id).exclude(status="disabled")
    if {_identity(row) for row in live} != set(identities):
        raise PiiKeyUnavailable()
    return active, keys


def active_preparation():
    return _prepared.get() is not None


@contextmanager
def fresh_preparation():
    """A commit callback must use its own key scope, even on the request thread."""
    token = _prepared.set(None)
    try:
        yield
    finally:
        _prepared.reset(token)


def tenant_key_change(function):
    """Serialize key rotation/disable/rewrap against shared programme tenant fences."""
    @wraps(function)
    def wrapped(makerspace_id, *args, **kwargs):
        from .write_fence import GLOBAL_LOCK_NAMESPACE, TENANT_LOCK_NAMESPACE
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock_shared(%s, %s)", [GLOBAL_LOCK_NAMESPACE, 0])
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [TENANT_LOCK_NAMESPACE, makerspace_id])
            return function(makerspace_id, *args, **kwargs)
    return wrapped


def require_prepared_for_programme(tenant_id):
    """Cache hits never bypass a prepared epoch; no locked cache refill exists.

    A tenant key prepared through ``tenant_preparation`` (the staged-form and
    reimbursement boundaries) also satisfies the locked-domain rule: it was
    resolved before the domain transaction, exactly like a programme epoch.
    """
    require_grant(tenant_id=tenant_id)
    if active_preparation():
        return prepared_keys(tenant_id)
    if connection.in_atomic_block and domain_locked():
        from .tenant_preparation import holds_tenant_key
        if not holds_tenant_key(tenant_id):
            raise PiiKeyUnavailable()
    return None


def domain_locked():
    # Preparation is a no-op with optional PII off, so the lock rule is too;
    # mandatory finance envelopes enforce their own preparation rule.
    return settings.PII_ENCRYPTION_ENABLED and _domain_locked.get()


@contextmanager
def locked_domain():
    token = _domain_locked.set(True)
    try:
        yield
    finally:
        _domain_locked.reset(token)
