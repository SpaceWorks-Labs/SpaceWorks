"""Prepare mandatory finance keys before entering domain transactions."""

from apps.core.lock_order import lock_makerspace
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from django.db import connection, transaction
from django.db.models import Max

from .crypto import PiiKeyUnavailable
from .key_references import next_version
from .models import MakerspaceEncryptionKey
from .events_admission import require_grant, strict_active

_contexts = ContextVar("prepared_tenant_keys", default={})


@dataclass(frozen=True)
class TenantKeyContext:
    makerspace_id: int
    version: int
    dek: bytes = field(repr=False)
    retained_deks: tuple = field(default=(), repr=False)


@contextmanager
def tenant_key_context(context):
    if strict_active():
        require_grant(tenant_id=context.makerspace_id)
    token = _contexts.set({**_contexts.get(), context.makerspace_id: context})
    try:
        yield context
    finally:
        _contexts.reset(token)


def prepared_tenant_key(makerspace_id):
    require_grant(tenant_id=makerspace_id)
    context = _contexts.get().get(makerspace_id)
    if context is None:
        raise PiiKeyUnavailable()
    # No broker/key row locks within the domain transaction. The shared tenant
    # fence prevents disable_dek from racing this metadata validation and INSERT.
    if not MakerspaceEncryptionKey.objects.filter(
        makerspace_id=makerspace_id, version=context.version, status="active",
    ).exists():
        raise PiiKeyUnavailable()
    return context


def holds_tenant_key(makerspace_id):
    return makerspace_id in _contexts.get()


def prepared_tenant_read_key(makerspace_id, version):
    require_grant(tenant_id=makerspace_id)
    context = _contexts.get().get(makerspace_id)
    if context is None:
        return None
    if context.version == version:
        return context.dek
    return dict(context.retained_deks).get(version)


def prepare_tenant_key(makerspace_id, *, create=True):
    """Reuse the broker/AAD protocol; publish a wrapped candidate after I/O."""
    require_grant(tenant_id=makerspace_id)
    if connection.in_atomic_block:
        raise PiiKeyUnavailable()  # prepare the tenant key before starting the command
    from .services import configured_broker, unwrap_dek, _audit
    from .write_fence import assert_mapped_write_allowed

    keys = MakerspaceEncryptionKey.objects.filter(makerspace_id=makerspace_id)
    def context_for(key, dek):
        retained = tuple((row.version, unwrap_dek(row)) for row in keys.exclude(
            status="disabled",
        ).exclude(version=key.version))
        return TenantKeyContext(makerspace_id, key.version, dek, retained)
    for _ in range(3):
        active = keys.filter(status="active").first()
        if active is not None:
            return context_for(active, unwrap_dek(active))
        if not create:
            raise PiiKeyUnavailable()
        latest = keys.aggregate(version=Max("version"))["version"] or 0
        broker = configured_broker()
        version = next_version(makerspace_id, latest)
        wrapped = broker.create_dek(makerspace_id, version)
        with transaction.atomic():
            assert_mapped_write_allowed(makerspace_id)
            space = lock_makerspace(makerspace_id, role="write")
            if keys.filter(status="active").exists():
                continue
            if (keys.aggregate(version=Max("version"))["version"] or 0) != latest:
                continue
            key = keys.create(
                makerspace=space, version=version, wrapped_dek=wrapped.wrapped_dek,
                broker_backend=broker.backend, broker_key_id=wrapped.broker_key_id,
            )
            _audit("encryption.dek_created", space, [key.version])
        return context_for(key, wrapped.dek)
    raise PiiKeyUnavailable()


@contextmanager
def deferred_tenant_key(makerspace_id):
    """Prepare broker material now; publish only in the admitted command transaction."""
    require_grant(tenant_id=makerspace_id)
    if connection.in_atomic_block:
        raise PiiKeyUnavailable()
    from .preparation import _domain_locked, _identity, _prepared
    from .services import configured_broker, unwrap_dek, _audit
    from .write_fence import assert_mapped_write_allowed

    rows = list(MakerspaceEncryptionKey.objects.filter(makerspace_id=makerspace_id))
    snapshot = {_identity(row) for row in rows}
    retained = {row.version: unwrap_dek(row) for row in rows if row.status != "disabled"}
    active = [row for row in rows if row.status == "active"]
    if len(active) > 1:
        raise PiiKeyUnavailable()
    candidate = None
    if active:
        key = active[0]
    else:
        version = next_version(makerspace_id, max((row.version for row in rows), default=0))
        broker = configured_broker()
        wrapped = broker.create_dek(makerspace_id, version)
        key = candidate = MakerspaceEncryptionKey(makerspace_id=makerspace_id, version=version,
            wrapped_dek=wrapped.wrapped_dek, broker_backend=broker.backend, broker_key_id=wrapped.broker_key_id)
        retained[version] = wrapped.dek
    context = TenantKeyContext(makerspace_id, key.version, retained[key.version],
        tuple((version, dek) for version, dek in retained.items() if version != key.version))
    published = False

    @contextmanager
    def publish():
        nonlocal published
        require_grant(tenant_id=makerspace_id)
        if not connection.in_atomic_block or not _domain_locked.get() or published:
            raise RuntimeError("Publish prepared tenant keys once inside the command transaction.")
        assert_mapped_write_allowed(makerspace_id)
        space = lock_makerspace(makerspace_id, role="pii_write", no_key=True)
        current = MakerspaceEncryptionKey.objects.filter(makerspace_id=makerspace_id)
        if {_identity(row) for row in current} != snapshot:
            from apps.payments.event_payouts.errors import require
            require(False, "scope_changed")
        if candidate is not None:
            candidate.save(force_insert=True)
            _audit("encryption.dek_created", space, [candidate.version])
        published = True
        identities = tuple(_identity(row) for row in current.exclude(status="disabled"))
        token = _prepared.set({**(_prepared.get() or {}), makerspace_id: (key, retained, identities)})
        try:
            with tenant_key_context(context):
                yield context
        finally:
            _prepared.reset(token)

    yield publish


@contextmanager
def mandatory_write_context(instance, fields):
    mandatory = [item for item in fields if item.encryption_required]
    if not mandatory:
        yield
        return
    from .registry import makerspace_id_for
    tenant_id = makerspace_id_for(instance, mandatory[0])
    context = _contexts.get().get(tenant_id)
    if context is None:
        context = prepare_tenant_key(tenant_id)
    with tenant_key_context(context):
        yield
