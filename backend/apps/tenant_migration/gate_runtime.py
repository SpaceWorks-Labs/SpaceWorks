import logging
from contextlib import ExitStack, contextmanager, nullcontext
from contextvars import ContextVar

from django.db import DatabaseError, transaction
from django.utils import timezone
from django.utils.translation import gettext, ngettext

from apps.tenant_migration.gate_errors import (
    SourceMigrationGateClosed,
    SourceMigrationGateUnavailable,
    SourceMigrationOwnershipError,
)
from apps.tenant_migration.gate_locks import acquire_shared, holds_shared, is_tenant_lock_key, shared_boundary
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.transaction_guards import in_domain_transaction


_archive_authority = ContextVar("source_migration_archive_authority", default=None)
_boundary_shared_locks = ContextVar("source_gate_boundary_shared_locks", default=())
_body_gate_refusal = ContextVar("source_gate_body_refusal", default=None)
logger = logging.getLogger(__name__)


def assert_write_allowed(makerspace_id):
    """Lock and validate in either a service transaction or a gate boundary."""
    makerspace_id = int(makerspace_id)
    # A boundary already protects all application transactions through commit.
    # Reacquiring on another connection can queue behind an exclusive waiter that
    # is itself waiting for our boundary, so consult boundary ownership FIRST.
    if makerspace_id in _boundary_shared_locks.get() or holds_shared(makerspace_id):  # plain boundaries too
        _assert_gate_state(makerspace_id)
        return
    if transaction.get_connection().in_atomic_block:
        acquire_shared(makerspace_id)
        _assert_gate_state(makerspace_id)
        return
    # A direct non-transactional assertion is supported for boundary-style callers.
    # Request/task boundaries use ``boundary_tenant_write`` so this same lock remains
    # held after validation and through their entire dispatch.
    with shared_boundary(makerspace_id):
        _assert_gate_state(makerspace_id)


def _assert_gate_state(makerspace_id):
    _assert_source_gate_state(makerspace_id)
    # #185: the same single check refuses writes to a paused or read-only space.
    from apps.space_controls.write_policy import assert_space_writable
    assert_space_writable(makerspace_id)


def _assert_source_gate_state(makerspace_id):
    gate = SourceMigrationGate.objects.only(
        "state", "purpose", "owner_id", "fencing_token", "lease_expires_at", "presign_drain_until"
    ).filter(makerspace_id=makerspace_id).first()
    if gate is None or gate.state == SourceMigrationGate.State.OPEN:
        return
    authority = _archive_authority.get()
    if (
        authority == (int(makerspace_id), gate.owner_id, gate.fencing_token)
        and gate.lease_expires_at is not None
        and gate.lease_expires_at > timezone.now()
    ):
        return
    from apps.space_controls.write_policy import machine_stop_permitted
    if gate.purpose == SourceMigrationGate.Purpose.BACKUP and machine_stop_permitted():
        return  # a backup only needs still files; the database is copied from one snapshot
    raise SourceMigrationGateClosed(
        _closed_text(gate),
        purpose=gate.purpose,
        source_state=gate.state,
    )


def _closed_text(gate):
    if gate.purpose != SourceMigrationGate.Purpose.BACKUP:
        return "This makerspace is temporarily frozen for tenant migration."
    from apps.backup.pause_answer import minutes_left

    minutes = minutes_left(gate.presign_drain_until or timezone.now())
    return ngettext(
        "A backup of this space is being made. You can save changes again in about %(minutes)s minute.",
        "A backup of this space is being made. You can save changes again in about %(minutes)s minutes.", minutes,
    ) % {"minutes": minutes}


@contextmanager
def boundary_tenant_write(makerspace_id):
    """Hold admission through the outer write transaction or untransacted dispatch."""
    makerspace_id = int(makerspace_id)
    if makerspace_id in _boundary_shared_locks.get():
        assert_write_allowed(makerspace_id)
        yield
        return
    in_atomic, held = in_domain_transaction(), holds_shared(makerspace_id)  # a second request can deadlock
    if in_atomic and not held:
        acquire_shared(makerspace_id)
    with nullcontext() if in_atomic or held else shared_boundary(makerspace_id):
        token = _boundary_shared_locks.set(
            _boundary_shared_locks.get() + (makerspace_id,)
        )
        try:
            assert_write_allowed(makerspace_id)
            yield
        finally:
            _boundary_shared_locks.reset(token)


def has_held_tenant_boundary(makerspace_id):
    """Whether this context already holds admission through the outer operation."""
    return int(makerspace_id) in _boundary_shared_locks.get()


def require_held_tenant_boundary(makerspace_id):
    """Require the caller's tenant boundary to remain held through the write."""
    if not has_held_tenant_boundary(makerspace_id):
        raise SourceMigrationGateUnavailable(gettext("The source migration write gate is unavailable."))


@contextmanager
def http_boundary_tenant_write(makerspace_id):
    # A published freeze can be refused immediately while capture holds the exclusive
    # lock. Admission to an open gate still requires the locked check below.
    _refuse_published_freeze(makerspace_id)
    with boundary_tenant_write(makerspace_id):
        yield


def _refuse_published_freeze(makerspace_id):
    try:
        _assert_source_gate_state(makerspace_id)
    except DatabaseError as exc:
        raise SourceMigrationGateUnavailable(gettext("The source migration write gate is unavailable.")) from exc


def has_tenant_lock_key(makerspace_id):
    """Skip unaddressable IDs only when they cannot name an existing space."""
    if is_tenant_lock_key(makerspace_id):
        return True
    if not isinstance(makerspace_id, int) or not -(2**63) <= makerspace_id < 2**63:
        return False
    from apps.makerspaces.models import Makerspace

    message = gettext("The source migration write gate is unavailable.")
    try:
        exists = Makerspace.objects.filter(pk=makerspace_id).exists()
    except DatabaseError as exc:
        raise SourceMigrationGateUnavailable(message) from exc
    if exists:
        raise SourceMigrationGateUnavailable(message)
    return False


@contextmanager
def late_http_admission(request):
    """Acquire a body route's advisory lock before opening the auth transaction."""
    from rest_framework.exceptions import APIException
    from apps.makerspaces.origin_scope_routes import (
        BODY_SCOPED_ROUTES, QR_PAYLOAD_ROUTES, authoritative_route_resolution,
    )

    name = getattr(getattr(request, "resolver_match", None), "url_name", None)
    if request.method in {"GET", "HEAD", "OPTIONS", "TRACE"} or name not in BODY_SCOPED_ROUTES | QR_PAYLOAD_ROUTES:
        yield
        return
    # Let DRF render parser failures before the non-raising resolver can consume them.
    _ = request.data
    targets, _recognized = authoritative_route_resolution(request)
    failure = None
    with ExitStack() as locks:
        if len(targets) == 1:
            makerspace_id, = targets
            try:
                if makerspace_id not in _boundary_shared_locks.get() and has_tenant_lock_key(makerspace_id):
                    _refuse_published_freeze(makerspace_id)
                    locks.enter_context(shared_boundary(makerspace_id))
                    token = _boundary_shared_locks.set(_boundary_shared_locks.get() + (makerspace_id,))
                    locks.callback(_boundary_shared_locks.reset, token)
            except (SourceMigrationGateClosed, SourceMigrationGateUnavailable) as exc:
                # Keep the normal credential refusal ahead of a gate refusal. The
                # authenticated check below raises this inside the auth transaction.
                token = _body_gate_refusal.set(exc)
                locks.callback(_body_gate_refusal.reset, token)
        with transaction.atomic():
            try:
                yield
            except APIException as exc:
                # Ordinary account refusals still commit any auth-only writes.
                failure = exc
    if failure is not None:
        raise failure


@contextmanager
def fanout_tenant_write(makerspace_id, *, operation, counts):
    """Hold one tenant boundary, or report a frozen item and let the scan continue."""
    makerspace_id = int(makerspace_id)
    from apps.space_controls.write_policy import fanout_context
    with ExitStack() as stack:
        # #185: paused spaces skip every sweep; read-only spaces skip sweeps that create.
        stack.enter_context(fanout_context(operation))
        try:
            stack.enter_context(boundary_tenant_write(makerspace_id))
        except SourceMigrationGateClosed:
            counts["skipped"] = counts.get("skipped", 0) + 1
            logger.info(
                "tenant_fanout_skipped_closed_source_gate",
                extra={"makerspace_id": makerspace_id, "operation": operation},
            )
            yield False
            return
        # --- lane L8: one tenant of a scheduled sweep runs under that tenant's RLS scope.
        from apps.tenant_rls.context import tenant_context
        stack.enter_context(tenant_context(makerspace_id, label=operation))
        yield True


def assert_request_write_allowed(request, user=None):
    """Late DRF guard for tenants resolved only after parsing/authentication."""
    if request.method in {"GET", "HEAD", "OPTIONS", "TRACE"}:
        return
    # #195: the authenticated actor confirms (superadmin) or revokes a pending bypass.
    from apps.space_controls.superadmin_bypass import confirm
    confirm(user)
    from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
    from apps.makerspaces.origin_scope_routes import authoritative_route_resolution
    from apps.tenant_migration.gate_policy import HTTP_EXEMPTIONS

    match = getattr(request, "resolver_match", None)
    if getattr(match, "view_name", None) in HTTP_EXEMPTIONS:
        return
    if (refusal := _body_gate_refusal.get()) is not None:
        raise refusal
    targets = getattr(request, "source_gate_tenant_targets", None)
    if targets is None:
        targets, route_recognized = authoritative_route_resolution(request)
    else:
        route_recognized = True
    if targets:
        # URL/model ownership is authoritative. Client hints are intentionally not
        # consulted here: a conflicting hint remains the view's validation error, but
        # cannot select a different tenant lock or bypass a closed source gate.
        lockable = [makerspace_id for makerspace_id in sorted(targets) if has_tenant_lock_key(makerspace_id)]
        for makerspace_id in lockable:
            if makerspace_id not in _boundary_shared_locks.get():
                _refuse_published_freeze(makerspace_id)
        # The unscoped HTTP lock covers dispatch. Body routes already hold their
        # dedicated tenant lock for the duration of the authentication transaction.
        with ExitStack() as stack:
            for makerspace_id in lockable:
                stack.enter_context(boundary_tenant_write(makerspace_id))
        return
    if route_recognized:
        # Known-but-unresolvable routes are not tenant writes yet. Preserve the
        # eventual view error and rely on the unscoped request-boundary lock.
        return
    try:
        makerspace_id = origin_scoped_makerspace_id(request)
    except Exception:
        return
    if has_tenant_lock_key(makerspace_id):
        if makerspace_id not in _boundary_shared_locks.get():
            _refuse_published_freeze(makerspace_id)
        with boundary_tenant_write(makerspace_id):
            pass


@contextmanager
def tenant_write(makerspace_id):
    """Hold the shared advisory lock from validation through transaction commit."""
    with transaction.atomic():
        assert_write_allowed(makerspace_id)
        yield


@contextmanager
def source_archive_write(makerspace_id, owner_id, fencing_token):
    token = _archive_authority.set(
        (int(makerspace_id), owner_id, int(fencing_token))
    )
    try:
        with tenant_write(makerspace_id):
            # An open gate admits anybody: the run's freeze must still be there (review G2-8).
            frozen = SourceMigrationGate.objects.filter(
                makerspace_id=makerspace_id, owner_id=owner_id, fencing_token=fencing_token,
            ).exclude(state=SourceMigrationGate.State.OPEN)
            if not frozen.exists():
                raise SourceMigrationOwnershipError("The freeze of this export has ended.")
            yield
    finally:
        _archive_authority.reset(token)
