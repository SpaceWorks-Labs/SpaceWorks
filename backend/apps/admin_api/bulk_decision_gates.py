"""Decisions 787/790 (593/733): request-level gates for the bulk decisions.

The gate depends ONLY on the actor (and the path's makerspace when the route names one), never on which spaces the
batch's rows belong to, so the whole-call status cannot tell a foreign existing id from a missing one. The question
is: does the actor hold the base action, or a live grant of that resource kind, in some space of their OWN? If yes,
every row runs its own authority check and a foreign or missing id is the same per-item not_found in the 409 body,
with nothing written. If no: same-space STAFF standing (733) is a 403, everyone else a 404, identically for any batch
content; the module gate answers ahead of the 403.
"""

from django.db.models import Q
from django.http import Http404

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
