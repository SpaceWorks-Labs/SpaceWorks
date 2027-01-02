"""Walk the declared audit metadata paths in a PORTABLE export."""

import json
from collections import defaultdict

from .deleted_audit_targets import unavailable_audit_meta_ids


def prepare_meta_provenance(writer, rows):
    candidates = defaultdict(set)
    by_row = {}
    for row in rows:
        row_candidates = by_row[row.pk] = set()

        def collect(rule, value):
            if rule.disposition is writer._audit_disposition.REMAP:
                for source_id in _candidate_ids(value, writer._source_id_prefix, writer._unresolved_key):
                    candidates[rule.target_model_label].add(source_id)
                    row_candidates.add((rule.target_model_label, source_id))
            return value

        project_meta_dict(writer, row.action, row.meta, "", collect)
    missing = unavailable_audit_meta_ids(writer.makerspace_id, candidates)
    for row in rows:
        references = [
            {"target_model_label": model, "source_target_id": source_id}
            for model, source_id in sorted(missing & by_row[row.pk])
        ]
        if references:
            writer._write(row, "meta", "audit_unresolved_meta_ids", {"references": references})
    return missing


def _candidate_ids(value, source_prefix, unresolved_key):
    if isinstance(value, list):
        for item in value:
            yield from _candidate_ids(item, source_prefix, unresolved_key)
    elif type(value) in (int, str) and not str(value).startswith((source_prefix, f'{{"{unresolved_key}":')):
        yield str(value)


def project_meta_dict(writer, action, value, prefix, project_id):
    if isinstance(value, list):
        return [project_meta_dict(writer, action, item, f"{prefix}[]", project_id) for item in value]
    if not isinstance(value, dict):
        return value
    projected = {}
    key_rule = writer._audit_meta.get((action, f"{prefix}.<keys>")) if prefix else None
    for key, child in value.items():
        output_key = key
        if key_rule is not None:
            output_key = project_id(key_rule, key)
            if isinstance(output_key, dict):
                output_key = json.dumps(output_key, separators=(",", ":"))
        elif not isinstance(key, str) or key.isdigit():
            output_key = writer._source_namespace(key)
        name = str(key)
        path = f"{prefix}.{name}" if prefix else name
        rule = writer._audit_meta.get((action, path))
        if rule is not None:
            projected[output_key] = project_id(rule, child)
        elif isinstance(child, dict):
            projected[output_key] = project_meta_dict(writer, action, child, path, project_id)
        elif writer._runtime_id_name(name):
            projected[output_key] = writer._source_namespace_value(child)
        else:
            projected[output_key] = project_meta_dict(writer, action, child, path, project_id)
    return projected
