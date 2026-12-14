from collections import Counter

from django.utils.translation import gettext

from apps.admin_api import bulk_import_qr
from apps.admin_api.bulk_import_rows import (
    _default_mapping,
    _existing_names,
    _normalize_row,
    _row_action,
    initial_stock_problem,
    QUANTITY_BUCKET_FIELDS,
)
from apps.operations.cloud_jobs import bounded


def import_name_counts(rows, mapping):
    return Counter(
        name for row in rows if isinstance((name := row.get(mapping.get("name"))), str) and name
    )


def preview_import(makerspace, rows, mapping, progress_callback=None, actor=None, *, name_counts=None):
    mapping = mapping or _default_mapping(rows)
    mapped = []
    planned_creates = set()
    errors = []
    warnings = []
    existing_names = _existing_names(makerspace, rows, mapping)
    names_in_file = import_name_counts(rows, mapping) if name_counts is None else name_counts
    for offset, row in enumerate(rows, start=1):
        bounded.check()
        index = offset + 1
        normalized, row_errors, row_warnings = _normalize_row(makerspace, row, mapping)
        name = normalized.get("name")
        action = "update" if name in planned_creates else _row_action(normalized, existing_names)
        code = "invalid_row"
        matches = existing_names.get(name, [])
        if len(matches) > 1 and not row_errors:
            code = "ambiguous_item_name"
            row_errors["name"] = gettext("Multiple items have this name. Rename one before importing this row.")
        elif action == "create" and not row_errors:
            code, row_errors = initial_stock_problem(makerspace, normalized)
        if names_in_file[name] > 1:
            row_warnings["name"] = gettext("This item name appears more than once in the file.")
        if any(matches):
            row_warnings["is_archived"] = gettext("This row matches an archived item.")
        if action == "update" and (normalized.keys() & QUANTITY_BUCKET_FIELDS):
            row_warnings["total_quantity"] = gettext("Quantity columns are ignored when updating existing items.")
        if row_errors:
            errors.append({"row": index, "code": code, "errors": row_errors})
        if row_warnings:
            warnings.append({"row": index, "warnings": row_warnings})
        if progress_callback:
            progress_callback(offset, len(rows))
        if row_errors:
            action = "error"
        elif action == "create":
            planned_creates.add(name)
        mapped.append({
            "row": index,
            "action": action,
            "data": normalized,
            "warnings": row_warnings,
        })
    bulk_import_qr.check_rows(makerspace, mapped, errors, actor)
    return {
        "mapping": mapping,
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "rows": mapped,
        "summary": {
            "create": sum(1 for item in mapped if item["action"] == "create"),
            "update": sum(1 for item in mapped if item["action"] == "update"),
            "errors": len(errors),
            "warnings": len(warnings),
            "total": len(mapped),
        },
    }
