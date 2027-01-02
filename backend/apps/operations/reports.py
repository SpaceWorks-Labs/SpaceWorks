from django.utils.translation import gettext
from decimal import Decimal

from apps.tenant_migration.gate_runtime import tenant_write

from apps.operations.report_registry import (
    DEPLOYMENT_AGGREGATE_REPORT_KEYS,
    REPORT_KEYS,
    ReportNotFound,
    ReportResult,
    report_definition,
)
from apps.operations.reports_inventory import (
    _most_lent,
    _taken_items,
    _top_borrowers,
)
from apps.operations.reports_typed import typed_report_rows, typed_result_rows
from apps.operations.report_output import iter_export_rows, project_report_output
from apps.operations.report_definitions_audit import AUDIT_SESSION_REPORT_KEYS
from apps.operations.report_request_contract import validate_report_window
from apps.operations.reports_j_common import space_window
from apps.operations.report_unit_scope import require_report_unit_scope
from apps.payments.money import money_text


DEFAULT_REPORT_LIMIT = 100
MAX_REPORT_LIMIT = 500


def report_data(
    report_key="summary", makerspace_id=None, *, limit=None, date_range=None,
    report_filters=None, grain="day", actor=None, platform_context=None, session=None,
):
    definition = report_definition(report_key, platform_context=platform_context)
    if makerspace_id is None and not definition.deployment_aggregate:
        raise ReportNotFound()
    require_report_unit_scope(actor, definition, makerspace_id)
    subject = _authorize_subject(actor, makerspace_id, definition, report_filters)
    if not definition.previewable:
        # Export-only: the generic JSON analytics path must never become a second list.
        raise ReportNotFound()
    kwargs = dict(limit=_normalized_limit(limit), date_range=space_window(date_range, makerspace_id),
                  **(report_filters or {}))
    validate_report_window(date_range, report_key)
    if definition.passes_actor:
        kwargs["actor"] = actor
    if definition.passes_viewer:
        kwargs["viewer"] = actor
    if report_key in AUDIT_SESSION_REPORT_KEYS:
        kwargs["session"] = session
    if definition.summary and makerspace_id is None:
        kwargs["limit"] = None  # Totals must include every eligible tenant.
    if definition.grains:
        kwargs["grain"] = grain
    if definition.platform_only:
        kwargs["platform_context"] = platform_context
    if report_key == "organization-membership" and makerspace_id is None:
        kwargs["platform_context"] = platform_context
    result = project_report_output(definition, definition.builder()(makerspace_id, **kwargs))
    if subject is not None:
        from apps.audit.services import record
        from apps.core.lock_order import lock_makerspaces
        # Previews are GETs, but their disclosure audit is a tenant write.
        from apps.makerspaces.models import Makerspace
        # Subject adapters already enforce this route's tenant. Some subjects
        # (Booking) derive tenancy through a space rather than a direct field.
        space = Makerspace.objects.get(pk=makerspace_id)
        with tenant_write(space.pk):
            lock_makerspaces((space.pk,), role="write")
            record(actor, "report.previewed", makerspace=space, target=subject,
                   meta={"report_key": definition.key})
    if definition.summary and isinstance(result, dict):
        return result
    if definition.summary and makerspace_id is None and isinstance(result, ReportResult):
        # The builder keeps per-tenant rows at deployment scope; the summary API has
        # always answered with deployment totals, summed over every eligible tenant.
        return {
            field: sum(row.get(field) or 0 for row in result.records)
            for field in result.field_order if field != "makerspace_id"
        }
    if not isinstance(result, ReportResult):
        return {"rows": result, "typed_rows": typed_report_rows(report_key, result)}
    rows = _matrix(result, json=True)
    return {
        "report_key": report_key,
        "rows": rows,
        "typed_rows": typed_result_rows(result, json_value),
        "meta": {"source": "live", "grain": grain, "rollup_through": None, **result.meta},
    }


def report_rows(
    report_key, makerspace_id=None, *, limit=None, date_range=None,
    report_filters=None, grain="day", actor=None, platform_context=None, stream=False,
    session=None,
):
    definition = report_definition(report_key, for_export=True, platform_context=platform_context)
    if makerspace_id is None and not definition.deployment_aggregate:
        raise ReportNotFound()
    require_report_unit_scope(actor, definition, makerspace_id)
    _authorize_subject(actor, makerspace_id, definition, report_filters)
    kwargs = dict(limit=limit, date_range=space_window(date_range, makerspace_id), **(report_filters or {}))
    validate_report_window(date_range, report_key)
    if definition.passes_actor:
        kwargs["actor"] = actor
    if definition.passes_viewer:
        kwargs["viewer"] = actor
    if report_key in AUDIT_SESSION_REPORT_KEYS:
        kwargs["session"] = session
    if report_key == "audit-trail" and stream:
        kwargs["stream"] = True
    if definition.grains:
        kwargs["grain"] = grain
    if definition.platform_only:
        kwargs["platform_context"] = platform_context
    if report_key == "organization-membership" and makerspace_id is None:
        kwargs["platform_context"] = platform_context
    result = definition.builder()(makerspace_id, **kwargs)
    if stream:
        return iter_export_rows(definition, result)
    result = project_report_output(definition, result)
    if isinstance(result, ReportResult):
        return _export_matrix(result, grain)
    return result


def required_modules(report_key):
    return report_definition(report_key).required_modules


def _authorize_subject(actor, makerspace_id, definition, filters):
    from .report_subjects import authorize
    from apps.makerspaces.models import Makerspace
    from rest_framework.exceptions import PermissionDenied
    filters = filters or {}
    if (not definition.subject_kind and not definition.required_feature
            and not {"subject_kind", "subject_id"}.intersection(filters)):
        return
    if makerspace_id is None:
        if (definition.subject_kind or {"subject_kind", "subject_id"}.intersection(filters)
                or (definition.required_feature and not definition.aggregate_feature_by_space)):
            raise PermissionDenied(gettext("Subject reports are tenant-local."))
        return None
    space = Makerspace.objects.get(pk=makerspace_id)
    return authorize(actor, space, definition, filters)


def validate_report_key(report_key, *, for_export=False, deployment_aggregate=False, platform_context=None):
    return report_definition(
        report_key, for_export=for_export, deployment_aggregate=deployment_aggregate,
        platform_context=platform_context,
    )


def _normalized_limit(limit):
    if limit is None:
        limit = DEFAULT_REPORT_LIMIT
    return max(0, min(int(limit), MAX_REPORT_LIMIT))


def _matrix(result, *, json):
    convert = json_value if json else (lambda value: value)
    return [
        list(result.field_order),
        *[
            [convert(row.get(field)) for field in result.field_order]
            for row in result.records
        ],
    ]


def _export_matrix(result, grain):
    # Provenance (source / grain / rollup_through) stays in the JSON response `meta` and is
    # deliberately NOT appended as export columns. It is one value per REPORT, not per row,
    # so appending it repeats itself on every line, and the export header of each report is
    # pinned to the fields the report registry declares -- the registry is the single source
    # of truth for a report's shape. Adding provenance to the file is a real product decision
    # about five already-shipped exports, and belongs to the owner rather than to this phase.
    return _matrix(result, json=False)


def json_value(value):
    if isinstance(value, Decimal):
        return money_text(value)
    return value
