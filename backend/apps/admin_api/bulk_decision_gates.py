"""Decisions 787/790 (593/733): request-level gates for the bulk decisions.

The gate depends ONLY on the actor (and the path's makerspace when the route names one), never on which spaces the
batch's rows belong to, so the whole-call status cannot tell a foreign existing id from a missing one. The question
is: does the actor hold the base action, or a live grant of that resource kind, in some space of their OWN? If yes,
every row runs its own authority check and a foreign or missing id is the same per-item not_found in the 409 body,
with nothing written. If no: same-space STAFF standing (733) is a 403, everyone else a 404, identically for any batch
content; the module gate answers ahead of the 403.
"""

from contextlib import ExitStack

from django.db.models import Q
from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.accounts.tenant_refusal import has_staff_standing
from apps.admin_api.permissions import deny_local
from apps.makerspaces.guards import require_module


def _holds(actor, action):
    scope = rbac.makerspaces_for_action(actor, action)
    return scope is rbac.ALL or bool(scope)


def refuse_actor(actor, module):
    """403 with staff standing in any space of the actor's own (module gate first), else 404; batch-independent."""
    scope = rbac.resolve_scope(actor)
    standing = next((sid for sid in sorted(scope) if has_staff_standing(actor, sid)), None) if scope is not rbac.ALL else None
    if standing is None:
        raise Http404
    deny_local(actor, standing, before=lambda sid: require_module(sid, module))


def require_request_batch_authority(actor, action):
    if not _holds(actor, action):
        refuse_actor(actor, "request_workflow")


def require_booking_batch_authority(actor):
    from apps.bookings.booking_authority import active_grants

    if not (_holds(actor, rbac.Action.MANAGE_BOOKINGS) or active_grants(actor).exists()):
        refuse_actor(actor, "bookings")


def _organizes_events(actor):
    """An active organization membership that may manage events and organizes an event or a series."""
    from apps.organizations.models import OrganizationMembership

    rows = OrganizationMembership.objects.filter(
        Q(organization__organized_events__isnull=False) | Q(organization__organized_event_series__isnull=False),
        user=actor, status=OrganizationMembership.Status.ACTIVE, organization__is_active=True).distinct()
    for membership in rows:
        if rbac.Action.MANAGE_EVENTS in rbac.actions_for_organization_membership(membership):
            return True
    return False


def require_registration_batch_authority(actor):
    from apps.events import event_authority

    if not (_holds(actor, rbac.Action.MANAGE_EVENTS) or event_authority.active_grants(actor).exists()
            or _organizes_events(actor)):
        refuse_actor(actor, "events")


class BulkAdmission:
    @property
    def payload_class(self):
        from apps.admin_api.bulk_decisions import BulkIds
        return BulkIds

    def visible_rows(self, actor, ids, decision):
        from apps.admin_api.bulk_decisions import BulkFailed, _bulk_row

        rows, first_error, missing = {}, None, None
        for pk in ids:
            try:
                with _bulk_row(pk):
                    rows[pk] = self.row(actor, pk, decision)
            except BulkFailed as exc:
                first_error = first_error or exc
                if exc.detail["cause"] == "not_found":
                    missing = missing or exc
        if missing or first_error:
            raise missing or first_error
        return rows

    def _payload(self, request, decision):
        payload = self.payload_class(data=request.data)
        payload.is_valid(raise_exception=True)
        ids, reason = payload.validated_data["ids"], payload.validated_data["reason"]
        self.versions = payload.validated_data.get("versions", {})
        if decision in self.needs_reason and not reason.strip():
            raise ValidationError({"reason": gettext("A reason is required for this decision.")})
        return ids, reason


class TenantBulkAdmission:
    def decision_error(self):
        return gettext("Use approve or reject.")

    def dispatch(self, request, *args, **kwargs):
        with ExitStack() as locks:
            self.tenant_locks = locks
            return super().dispatch(request, *args, **kwargs)

    def initial(self, request, *args, **kwargs):
        from apps.admin_api.bulk_decisions import BulkFailed
        from apps.space_controls.superadmin_bypass import confirm
        from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
        from apps.tenant_migration.gate_runtime import has_tenant_lock_key, http_boundary_tenant_write

        super().initial(request, *args, **kwargs)
        if request.method != "POST":
            return
        self._gate(request)
        decision = self.kwargs["decision"]
        if decision not in self.decisions:
            raise ValidationError({"decision": self.decision_error()})
        ids, _ = self._payload(request, decision)
        owners = {}
        for pk, row in self.visible_rows(request.user, ids, decision).items():
            owners.setdefault(self.owner_id(row), pk)
        confirm(request.user)
        for owner, pk in sorted(owners.items()):
            try:
                if not has_tenant_lock_key(owner):
                    raise BulkFailed(pk, "not_found")
                self.tenant_locks.enter_context(http_boundary_tenant_write(owner))
            except SourceMigrationGateClosed as exc:
                raise BulkFailed(pk, "not_found") from exc
