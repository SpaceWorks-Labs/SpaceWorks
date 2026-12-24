"""One report as the report catalogue lists it."""
from apps.operations.org_report_strategies import STRATEGIES
from apps.operations.report_condition_metrics import condition_metrics
from config.locale_resolution import display

from .report_groups import catalog_group_fields
from .report_retired import newly_schedulable


def _catalog_entry(definition, *, available, reason):
    return {
        "key": definition.key, "title": display(definition.title) or definition.key.replace("-", " ").title(),
        "fields": list(definition.fields), "exportable": definition.exportable, "export_estimate": definition.exportable,
        "summary": definition.summary, "required_modules": list(definition.required_modules),
        "available": available, "unavailable_reason": reason,
        "grains": list(definition.grains or ("day",)), "chart_hint": definition.chart_hint,
        "chart_spec": definition.chart_spec, "identity_bearing": definition.identity_bearing,
        "aggregate_supported": definition.key in STRATEGIES,
        "allowed_formats": list(definition.allowed_formats),
        "schedulable": newly_schedulable(definition), "previewable": definition.previewable,
        "condition_metrics": list(condition_metrics(definition)),
        **catalog_group_fields(definition),
    }
