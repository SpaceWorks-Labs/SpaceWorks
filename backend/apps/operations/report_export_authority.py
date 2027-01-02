"""Live report admission and the disclosure boundary of a previously rendered file."""
from hashlib import sha256
import json

from django.apps import apps
from django.db.models import Q
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.accounts.platform_authority import is_platform_superadmin
from apps.machines import role_scope
from apps.machines.models import Machine, MachineServiceRequest
from apps.makerspaces import member_unit_scope
from apps.makerspaces.membership_features import membership_feature_on
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MembershipRequest
from apps.payments.payout_session import full_session

from . import reports
from .platform_scope import _platform_context_for_view
from .report_definitions_audit import AUDIT_VIEWER_REPORT_KEYS
from .report_definitions_repairs import REPAIRS_REPORT_KEYS
from .report_subjects import reject_aggregate
from .report_types import definition_actions


def require_job_session(request):
    if not full_session(request):
        raise PermissionDenied({
            "code": "report_export_job_scope",
            "detail": gettext("Background exports need an interactive staff session."),
        })


def aggregate_context(request, report_key):
    reject_aggregate(request.query_params)
    context = _platform_context_for_view(request)
    definition = reports.validate_report_key(
        report_key, for_export=True, deployment_aggregate=True, platform_context=context,
    )
    return definition, context


def _machine_reach(space_id, links):
    if links is role_scope.EXEMPT:
        return "all"
    types, machines = links
    reachable = Machine.objects.filter(makerspace_id=space_id).filter(
        Q(machine_type_id__in=types) | Q(pk__in=machines),
    ).order_by("pk").values_list("pk", "machine_type_id")
    return [sorted(types), sorted(machines), list(reachable)]


def _ids_digest(queryset):
    digest = sha256()
    for pk in queryset.order_by("pk").values_list("pk", flat=True).iterator(chunk_size=1000):
        digest.update(f"{pk}\n".encode())
    return digest.hexdigest()


def _machine_rows(actor, space_id, scope):
    from apps.machines.access import scope_machines_for_actor, scope_manageable_machines_for_actor

    machines = Machine.objects.filter(makerspace_id=space_id)
    requests = MachineServiceRequest.objects.filter(makerspace_id=space_id).filter(role_scope.service_request_scope_q(scope))
    return [
        _ids_digest(scope_machines_for_actor(actor, machines)),
        _ids_digest(scope_manageable_machines_for_actor(actor, machines)),
        _ids_digest(requests),
    ]


def _repair_reach(actor, space, definition, actions):
    from apps.audit.areas import REPAIR_SUBJECT_ACTIONS, TECHNICIAN_ACTIONS

    repair_reports = REPAIRS_REPORT_KEYS | AUDIT_VIEWER_REPORT_KEYS | {"audit-top-actors"}
    if (definition.key not in repair_reports or rbac.Action.MANAGE_MAKERSPACE in actions
            or not actions.intersection((*REPAIR_SUBJECT_ACTIONS.values(), *TECHNICIAN_ACTIONS))
            or not apps.is_installed("apps.maintenance")):
        return None
    from apps.maintenance.repairs.authority import contact_for
    from apps.maintenance.repairs.report_scope import visible_issues, visible_work_orders

    contact = contact_for(actor, space.pk)
    coverage = [] if contact is None else [
        (row.pk, row.kind, row.machine_type_id, row.room_id)
        for row in contact.coverage.order_by("pk")
    ]
    return [
        coverage, _ids_digest(visible_issues(actor, space)), _ids_digest(visible_work_orders(actor, space)),
    ]


def _member_reach(actor, space, definition):
    from apps.groupings.scope import rules_for

    if not any(membership_feature_on(space, key) for key in ("unit_scoped_staff", "grouping_scoped_staff")):
        return None
    actions = set(definition_actions(definition)) | {rbac.Action.MANAGE_MEMBERS, rbac.Action.VIEW_FINANCE, None}
    reaches = []
    for action in sorted(actions, key=lambda value: value or ""):
        if member_unit_scope.unit_paths_for(actor, space.pk, action) is None and rules_for(actor, space.pk, action) is None:
            continue
        members = member_unit_scope.narrow_memberships(
            MakerspaceMembership.objects.filter(makerspace=space), actor, space.pk, action,
        )
        join_requests = member_unit_scope.narrow_by_unit_lookup(
            MembershipRequest.objects.filter(makerspace=space), actor, space.pk, "unit_choice__unit__path", action,
        )
        reaches.append((action, _ids_digest(members), _ids_digest(join_requests)))
    return reaches


def _pii_scope(actor):
    if not is_platform_superadmin(actor):
        return None
    from apps.accounts.pii_access import active_grants

    rows = active_grants(actor).order_by("pk").values_list("pk", "makerspace_id", "subject_id")
    return [(str(pk), space_id, subject_id) for pk, space_id, subject_id in rows]  # the grant key is a UUID


def _space_configuration(space):
    return [
        space.pk, space.timezone, space.lifecycle_state, bool(space.archived_at),
        sorted(space.enabled_modules), sorted(space.enabled_features),
    ]


def disclosure_signature(actor, space, definition):
    """Recheck the scopes themselves, including the records reached by mutable type/unit links."""
    if space is None:
        # Platform-only definitions can see lifecycle rows; ordinary aggregates select live
        # sources from this same deployment. A space changing eligibility invalidates the file.
        scope = [_space_configuration(source) for source in Makerspace.objects.order_by("pk").only(
            "timezone", "lifecycle_state", "archived_at", "enabled_modules", "enabled_features",
        )]
    else:
        actions = rbac.effective_actions(actor, space.pk)
        machine_scope = role_scope.manage_scope_for(actor, space.pk)
        scope = [
            _space_configuration(space),
            sorted(actions),
            _machine_reach(space.pk, machine_scope),
            _machine_rows(actor, space.pk, machine_scope)
            if machine_scope is not role_scope.EXEMPT and rbac.Action.MANAGE_MACHINES in actions else None,
            _machine_reach(space.pk, role_scope.link_scope_for(actor, space.pk)),
            _repair_reach(actor, space, definition, actions),
            _member_reach(actor, space, definition),
        ]
    configuration = [2, actor.pk, definition.key, definition.version, scope, _pii_scope(actor)]
    return sha256(json.dumps(configuration, separators=(",", ":")).encode()).hexdigest()
