"""Events-only key preparation: broker I/O first, provisioning after locked admission.

Candidate keys are ephemeral until publication. No key row or audit survives a
refused command, and no broker or key-row lock is acquired below event locks.
Ordinary prepare_tenants callers retain their existing lifecycle.
"""
from contextlib import contextmanager

from django.db import connection

from .crypto import PiiKeyUnavailable, PiiUnavailable
from .events_admission import require_admitted
from .key_references import next_version
from .models import MakerspaceEncryptionKey


@contextmanager
def deferred_tenants(tenants, *, provision_tenants=None):
    from .preparation import _identity, _prepared, domain_locked
    from .services import configured_broker, unwrap_dek, _audit

    require_admitted()
    prepared, candidates, snapshots = {}, {}, {}
    for tenant_id in tenants:
        require_admitted(tenant_id=tenant_id)
        try:
            rows = list(MakerspaceEncryptionKey.objects.filter(makerspace_id=tenant_id))
            snapshots[tenant_id] = {_identity(row) for row in rows}
            retained = [row for row in rows if row.status != "disabled"]
            active = [row for row in retained if row.status == "active"]
            keys = {row.version: unwrap_dek(row) for row in retained}
            if len(active) > 1:
                raise PiiKeyUnavailable()
            if active or (provision_tenants is not None and tenant_id not in provision_tenants):
                prepared[tenant_id] = (next(iter(active), None), keys, tuple(_identity(row) for row in retained))
            else:
                version = next_version(tenant_id, max((row.version for row in rows), default=0))
                broker = configured_broker()
                wrapped = broker.create_dek(tenant_id, version)
                candidate = MakerspaceEncryptionKey(makerspace_id=tenant_id, version=version,
                    wrapped_dek=wrapped.wrapped_dek, broker_backend=broker.backend,
                    broker_key_id=wrapped.broker_key_id)
                candidates[tenant_id] = candidate
                prepared[tenant_id] = (candidate, {**keys, version: wrapped.dek}, ())
        except PiiUnavailable as exc:
            exc.preparation_tenant_id = tenant_id
            raise

    token = None

    def publish():
        nonlocal token
        require_admitted()
        if not connection.in_atomic_block or not domain_locked() or token is not None:
            raise RuntimeError("Publish prepared events keys once under domain fences.")
        # Existing tenant locks serialize creators; shared fences stabilize key
        # rotation. A change since preparation needs a whole-command retry.
        for tenant_id in tenants:
            require_admitted(tenant_id=tenant_id)
            rows = list(MakerspaceEncryptionKey.objects.filter(makerspace_id=tenant_id))
            if {_identity(row) for row in rows} != snapshots[tenant_id]:
                from apps.events.programme.commands import ProgrammeConflict
                from django.utils.translation import gettext
                raise ProgrammeConflict("scope_changed", gettext("Write scope changed. Retry the whole command."))
        for tenant_id, candidate in candidates.items():
            candidate.save(force_insert=True)
            _audit("encryption.dek_created", candidate.makerspace, [candidate.version])
            active, keys, _ = prepared[tenant_id]
            retained = MakerspaceEncryptionKey.objects.filter(makerspace_id=tenant_id).exclude(status="disabled")
            prepared[tenant_id] = (active, keys, tuple(_identity(row) for row in retained))
        token = _prepared.set(prepared)

    try:
        yield publish
    finally:
        if token is not None:
            _prepared.reset(token)
