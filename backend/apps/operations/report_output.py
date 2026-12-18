"""One disclosure projection for previews, downloads and scheduled artifacts."""

import logging
from datetime import date, datetime
from decimal import Decimal

from .report_types import ReportResult

logger = logging.getLogger(__name__)
# Provenance/measurement explanations are not row data. Keep their schema explicit
# so arbitrary builder metadata cannot become a second disclosure channel.
META_FIELDS = frozenset({
    "source", "grain", "rollup_through", "definition", "limitations", "history",
    "observed_at", "money_dates", "legacy_dates", "owed", "calendar", "tax",
    "basis", "row_cap", "arrival_counts_available",
    "context_dimensions_available", "scope", "scope_note", "period_start", "period_end",
})
# The one non-scalar meta key: makerspace ids a platform report may drill into (ids only, never names).
ID_LIST_META_FIELDS = frozenset({"space_ids"})


def _meta_value_allowed(key, value):
    if key in ID_LIST_META_FIELDS:
        return isinstance(value, list) and all(type(item) is int for item in value)
    if key not in META_FIELDS:
        return False
    if key == "context_dimensions_available":
        return type(value) is bool
    return isinstance(value, (str, int, float, bool, date, datetime, Decimal, type(None)))


def _warn(definition, unknown):
    if unknown:
        # Never log values: the dropped data may itself contain credentials/PII.
        logger.warning("report_output_fields_dropped", extra={
            "report_key": definition.key, "dropped_fields": sorted(map(str, unknown)),
        })


def iter_export_rows(definition, result):
    """Project file rows incrementally, using the same declared column allowlist."""
    allowed = set(definition.fields)
    if isinstance(result, ReportResult):
        header = result.field_order
        fields = [field for field in header if field in allowed]
        _warn(definition, set(header) - allowed)
        yield fields
        for row in result.records:
            yield [row.get(field) for field in fields]
        return
    if isinstance(result, dict):
        fields = [field for field in result if field in allowed]
        _warn(definition, set(result) - allowed)
        yield fields
        yield [result[field] for field in fields]
        return
    source = iter(result)
    header = next(source, None)
    if header is None:
        return
    _warn(definition, set(header) - allowed)
    indexes = [index for index, field in enumerate(header) if field in allowed]
    yield [header[index] for index in indexes]
    for row in source:
        yield [row[index] for index in indexes]


def project_report_output(definition, result):
    """Preserve builder column order, retaining only explicitly declared fields.

    Organization aggregation intentionally calls this AFTER combination: private
    denominator fields are calculation inputs, never public columns.
    """
    allowed = set(definition.fields)
    if isinstance(result, ReportResult):
        unknown = set(result.field_order) - allowed
        for record in result.records:
            unknown.update(set(record) - allowed)
        _warn(definition, unknown)
        fields = tuple(field for field in result.field_order if field in allowed)
        meta = {key: value for key, value in result.meta.items() if _meta_value_allowed(key, value)}
        _warn(definition, set(result.meta) - meta.keys())
        return ReportResult(fields, [{field: row.get(field) for field in fields} for row in result.records],
                            meta)
    if isinstance(result, dict):
        _warn(definition, set(result) - allowed)
        return {key: value for key, value in result.items() if key in allowed}
    if not result:
        return result
    header, *records = result
    _warn(definition, set(header) - allowed)
    indexes = [index for index, field in enumerate(header) if field in allowed]
    return [[header[index] for index in indexes], *[
        [row[index] for index in indexes] for row in records
    ]]
