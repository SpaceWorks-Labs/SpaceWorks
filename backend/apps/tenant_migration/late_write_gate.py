"""The self-concealing writes take the tenant write gate themselves, after their handler has decided that the
caller may be told about the space. A stranger then costs the same for a missing, a hidden and a paused space."""
from django.db.models import Exists, OuterRef

from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import http_boundary_tenant_write
from apps.tenant_migration.http_tenant_registry import SAFE_METHODS, SELF_CONCEALING_ROUTES


def takes_late(match, method):
    return match.url_name in SELF_CONCEALING_ROUTES and method not in SAFE_METHODS


def defer(request, makerspace_ids):
    request.source_gate_pending = tuple(makerspace_ids)


def pending(request):
    return getattr(request, "source_gate_pending", ())


def enter(request):
    """Hold the deferred gate for the rest of the request; a paused space refuses here, before any write."""
    try:
        for makerspace_id in pending(request):
            request._source_gate_locks.enter_context(http_boundary_tenant_write(makerspace_id))
    except SourceMigrationGateClosed as exc:
        exc.admission_request = request  # the refusal is rendered for this signed-in caller
        # The handler's throttles have counted this request; the replay must not count it again.
        getattr(request, "_request", request).source_gate_throttled = True
        raise


def enter_for_a_tied_platform_account(request, makerspace_id):
    """Their account is refused before a member's gate, so a tied one is told of the pause here."""
    from apps.makerspaces.space_relation import has_to_do_with

    user = request.user
    if pending(request) and getattr(user, "account_kind", None) != "member" and has_to_do_with(user, makerspace_id):
        enter(request)


def takes_writes(makerspace_id):
    """One question by number, so that a missing space costs what a paused one does."""
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.models import SourceMigrationGate

    gates = SourceMigrationGate.objects.filter(makerspace_id=OuterRef("pk")).exclude(
        state=SourceMigrationGate.State.OPEN)
    return Makerspace.objects.filter(
        pk=makerspace_id, lifecycle_state=Makerspace.LifecycleState.ACTIVE,
        control_state__read_only_at__isnull=True,
    ).exclude(Exists(gates)).exists()
