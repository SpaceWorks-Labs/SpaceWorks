"""Certification coverage report: per machine type, how many active members are trained."""
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.accounts import rbac
from apps.machines import role_scope
from apps.machines.models import CertificationType
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.operations.report_types import ReportResult
from apps.operations.reports_common import limited, report_spaces

FIELDS = (
    "machine_type", "certification_type", "gating_enabled", "required_for_service",
    "required_for_booking", "active_members", "certified_members", "expiring_30d",
    "revoked_grants", "coverage_percent",
)


def _visible_type_ids(actor, space):
    """None = every type. A viewer whose machine role is scoped sees only the types it covers.

    The report runner admits the viewer. A machine grant with no type links
    yields an empty report.
    """
    if actor is None or not rbac.can(actor, rbac.Action.MANAGE_MACHINES, space.pk):
        return None
    scope = role_scope.manage_scope_for(actor, space.pk)
    if scope is role_scope.EXEMPT:
        return None
    return set(scope[0])


def build_certification_coverage(makerspace_id, *, limit=None, date_range=None, grain="day", actor=None):
    aggregate = makerspace_id is None
    now = timezone.now()
    records = []
    for space in report_spaces(makerspace_id):
        if not module_enabled(space, "machines"):
            continue
        gating = feature_enabled(space, "machines.certifications")
        active_members = MakerspaceMembership.objects.filter(makerspace=space, status="active").count()
        live = Q(grants__revoked_at__isnull=True, grants__membership__makerspace=space,
                 grants__membership__status="active") & (
            Q(grants__expires_at__isnull=True) | Q(grants__expires_at__gt=now)
        )
        types = CertificationType.objects.filter(makerspace=space, is_active=True).select_related(
            "machine_type",
        ).annotate(
            certified=Count("grants__membership_id", distinct=True, filter=live),
            expiring=Count("grants__membership_id", distinct=True, filter=live & Q(
                grants__expires_at__lte=now + timedelta(days=30),
            )),
            revoked=Count("grants", filter=Q(grants__revoked_at__isnull=False, grants__membership__makerspace=space)),
        ).order_by("machine_type__name", "name", "id")
        visible = _visible_type_ids(actor, space)
        if visible is not None:
            types = types.filter(machine_type_id__in=visible)
        for row in types:
            record = {
                "machine_type": row.machine_type.name,
                "certification_type": row.name,
                "gating_enabled": gating,
                "required_for_service": row.is_required_for_service,
                "required_for_booking": row.is_required_for_booking,
                "active_members": active_members,
                "certified_members": row.certified,
                "expiring_30d": row.expiring,
                "revoked_grants": row.revoked,
                "coverage_percent": round(100 * row.certified / active_members, 1) if active_members else 0,
            }
            if aggregate:
                record["makerspace_id"] = space.id
            records.append(record)
    fields = ("makerspace_id", *FIELDS) if aggregate else FIELDS
    return ReportResult(fields, limited(records, limit))
