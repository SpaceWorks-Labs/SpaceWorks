"""Consume the non-FK reference registries during final-row construction."""

import json
import re
import uuid

from django.apps import apps

from .audit_references import AuditReferenceDisposition, SOURCE_ID_PREFIX
from .audit_references_targets import UNRESOLVED_SOURCE_ID
from .insertion_errors import PrimaryKeyMapUnavailable
from .references import (
    AUDIT_META_REFERENCES,
    AUDIT_TARGET_DISPOSITIONS,
    DISCRIMINATOR_REFERENCES,
    NOTIFICATION_URL_ROUTES,
    PAYMENT_SUBJECT_REFERENCES,
    normalize_audit_target_type,
)
from apps.audit.imported import KEY as ACTOR_NOT_CARRIED

from .soft_references import is_absent, map_reference, mapper, named, optional_reference, remap_plain


def remap_semantic_references(label, source, row, pk_map, references):
    map_id = mapper(label, pk_map, references)
    remap_plain(label, row, map_id)
    from .semantic_events_programme import remap_programme
    remap_programme(label, source, row, map_id)
    from .semantic_reimbursements import remap as remap_reimbursement
    remap_reimbursement(label, source, row, map_id)
    from .semantic_equipment_proposals import remap as remap_equipment
    remap_equipment(label, source, row, map_id)
    if label == "makerspaces.GuestPass":
        from apps.data_export.classification_guest_passes import INTENT_REFERENCE_MODELS, intent_user_edges
        intent_user_edges(row)  # Validate typed IDs before resolving any target identity.
        intent = dict(row.get("issuing_intent", {}))
        for field, target in INTENT_REFERENCE_MODELS.items():
            if intent.get(field) is not None:
                with named(label, f"issuing_intent.{field}"):
                    intent[field] = map_id(target, intent[field])
        row["issuing_intent"] = intent
    if label in {edge[0] for edge in DISCRIMINATOR_REFERENCES}:
        _remap_discriminator(label, source, row, pk_map, references)
    if label in {"payments.Payment", "payments.LedgerEntry"}:
        from .semantic_finance import remap_event_snapshot
        remap_event_snapshot(row, pk_map)
    if label == "payments.Payment":
        from .purged_payment_subjects import inert_subject_id, is_purged
        if is_purged(source, references):
            row["subject_id"] = inert_subject_id(source, pk_map, references)
        else:
            # The exporter marks every payment whose subject was deleted: without the mark the archive is faulty.
            subject = apps.get_model(PAYMENT_SUBJECT_REFERENCES[row["subject_type"]])
            try:
                row["subject_id"] = pk_map.lookup(subject, row["subject_id"])
            except PrimaryKeyMapUnavailable as error:
                raise PrimaryKeyMapUnavailable(
                    f"Payment {source.get('id')} is for a {subject._meta.verbose_name} that the archive does not hold. "
                    "The archive is incomplete: export it again on the old server."
                ) from error
    elif label == "machines.ConsumableCostRecord":
        from .tracking_references import COST_SOURCE_MODELS
        row["source_id"] = map_id(COST_SOURCE_MODELS[row["source_kind"]], row["source_id"])
    elif label == "payments.LedgerEntry":
        from .semantic_finance import remap_ledger_source
        remap_ledger_source(row, pk_map)
    elif label == "payments.RefundCase":
        from .semantic_finance import remap_refund_snapshot
        row["policy_snapshot"] = remap_refund_snapshot(row["policy_snapshot"], pk_map)
    elif label == "audit.AuditLog":
        references.unresolved_audit_meta_ids += _remap_audit(row, pk_map, references)
        if source.get("actor_id") and isinstance(row["meta"], dict):
            row["meta"] = {**row["meta"], ACTOR_NOT_CARRIED: True}  # `apps.audit.imported`
        if not row["target_id"] and "id" in source:
            _preserve_deleted_audit_target(row, references.get(label, source["id"], "target_type+target_id"))
    elif label == "forms_quiz.FormVersion":
        row["form_key"] = remap_quiz_form_key(row["form_key"], pk_map)
    elif label == "notifications.Notification":
        row["url_path"] = _remap_notification_url(row["url_path"], pk_map, references)
    elif label == "hardware_requests.PublicToolLoan":
        row["asset_ids"] = _remap_list("inventory.InventoryAsset", row["asset_ids"], map_id)
        row["qr_ids"] = _remap_list("boxes.QrCode", row["qr_ids"], map_id)
    elif label == "machines.ServiceRequestFile" and row["owner_user_id"] is not None:
        with named(label, "owner_user_id"):
            row["owner_user_id"] = map_id("accounts.User", row["owner_user_id"])
    elif label == "tenant_migration.ExternalTenantReference" and row["target_object_id"]:
        target = apps.get_model(row["target_model_label"])
        row["target_object_id"] = str(pk_map.lookup(target, row["target_object_id"]))
    return True


def _remap_discriminator(label, source, row, pk_map, references):
    if references.get(label, source["id"], "target_type+target_id"):
        return
    declarations = DISCRIMINATOR_REFERENCES[(label, "target_type", "target_id")]
    target_label = declarations[row["target_type"]]
    row["target_id"] = map_reference(label, target_label, row["target_id"], pk_map, references)


def _remap_list(label, values, map_id):
    return [map_id(label, value) for value in (values or [])]


def audit_target(row, pk_map, references):
    """``(None, its number here)`` for an audit row's target, or ``(its model, "")`` when it gets no row here.

    History travels whole, also about records that stay behind: an open application, an API client, whatever
    the next one is. So no list of them is kept: what counts is that the archive does not hold the record, or
    that the import left it out. Held, not left out and without a number is a fault of the import: it stops.
    """
    target_id = row["target_id"]
    disposition = AUDIT_TARGET_DISPOSITIONS.get(normalize_audit_target_type(row["target_type"]))
    if not target_id or not disposition or disposition.disposition is not AuditReferenceDisposition.REMAP:
        return None, target_id
    label = disposition.target_model_label
    if str(target_id) not in getattr(references, "left_out", {}).get(label, ()):
        try:
            return None, str(pk_map.lookup(apps.get_model(label), target_id))
        except PrimaryKeyMapUnavailable:
            if not is_absent(label, target_id, references):
                raise
    references.absent_references.add(("audit.AuditLog", label, str(target_id)))  # the report counts it
    return label, ""


def _remap_audit(row, pk_map, references=None):
    # Importing source actor IDs as live target actors would forge immutable audit
    # attribution. The source username column remains archive evidence only.
    row["actor_id"] = None
    old_id = row["target_id"]
    gone, row["target_id"] = audit_target(row, pk_map, references)
    unresolved = 0

    def count_unresolved():
        nonlocal unresolved
        unresolved += 1

    row["meta"] = _remap_audit_dict(row["action"], row["meta"], pk_map, "", count_unresolved)
    if gone:
        _keep_target_provenance(row, gone, str(old_id))
    return unresolved


def _preserve_deleted_audit_target(row, reference):
    if not reference or reference["kind"] not in {
        "audit_deleted_or_out_of_scope_target", "audit_deleted_destination_target",
    }:
        return
    detail = reference["detail"]
    label = detail.get("target_model_label")
    source_id = detail.get("source_target_id")
    if not isinstance(source_id, str) or not 1 <= len(source_id) <= 100:
        return
    target_type = normalize_audit_target_type(detail.get("source_target_type", ""))
    disposition = AUDIT_TARGET_DISPOSITIONS.get(target_type)
    if disposition is None or disposition.target_model_label != label:
        return
    _keep_target_provenance(row, label, source_id)


def _keep_target_provenance(row, label, source_id):
    if isinstance(row["meta"], dict):
        row["meta"]["source_target_provenance"] = {
            "id": f"{SOURCE_ID_PREFIX}{source_id}", "model": label,
        }


def _remap_audit_dict(action, value, pk_map, prefix, count_unresolved=lambda: None):
    if isinstance(value, list):
        return [_remap_audit_dict(action, child, pk_map, f"{prefix}[]", count_unresolved) for child in value]
    if not isinstance(value, dict):
        return value
    output = {}
    key_rule = AUDIT_META_REFERENCES.get((action, f"{prefix}.<keys>")) if prefix else None
    for key, child in value.items():
        output_key = key
        if key_rule:
            if isinstance(key, str) and key.startswith(f'{{"{UNRESOLVED_SOURCE_ID}":'):
                count_unresolved()
            else:
                output_key = _remap_audit_value(key_rule, key, pk_map, count_unresolved)
                if isinstance(output_key, dict):
                    output_key = json.dumps(output_key, separators=(",", ":"))
        path = f"{prefix}.{key}" if prefix else str(key)
        rule = AUDIT_META_REFERENCES.get((action, path))
        if rule:
            child = _remap_audit_value(rule, child, pk_map, count_unresolved)
        elif isinstance(child, (dict, list)):
            child = _remap_audit_dict(action, child, pk_map, path, count_unresolved)
        output[str(output_key)] = child
    return output


def _remap_audit_value(rule, value, pk_map, count_unresolved=lambda: None):
    if rule.disposition is not AuditReferenceDisposition.REMAP or value is None:
        return value
    if (rule.accepts_legacy_source_id and isinstance(value, str)
            and re.fullmatch(rf"{SOURCE_ID_PREFIX}[0-9]+", value)):
        return value
    model = apps.get_model(rule.target_model_label)
    if isinstance(value, list):
        return [_remap_audit_value(rule, item, pk_map, count_unresolved) for item in value]
    if isinstance(value, dict) and set(value) == {UNRESOLVED_SOURCE_ID}:
        count_unresolved()
        return value
    try:
        return _json_pk(pk_map.lookup(model, value))
    except PrimaryKeyMapUnavailable:
        count_unresolved()
        return {UNRESOLVED_SOURCE_ID: value}


def _json_pk(value):
    """A remapped pk as JSONB can hold it: UUIDs become strings, integers stay integers.

    `AuditLog.meta` is JSONB, and the first UUID-pk model with audit-meta references
    (`devices.Device`) otherwise crashed the whole import with "Object of type UUID is
    not JSON serializable".
    """
    return str(value) if isinstance(value, uuid.UUID) else value


def remap_quiz_form_key(value, pk_map):
    match = re.fullmatch(r"quiz:([1-9][0-9]*)", value)
    if not match:
        return value
    try:
        quiz_id = pk_map.lookup(apps.get_model("forms_quiz.Quiz"), match[1])
    except PrimaryKeyMapUnavailable:
        # A version may outlive its deleted quiz. Preserve the history without
        # letting its source id match a different quiz on the target.
        return f"source:{value}"
    return f"quiz:{quiz_id}"


def _remap_notification_url(value, pk_map, references):
    for route in NOTIFICATION_URL_ROUTES:
        match = re.fullmatch(route.pattern, value or "")
        if match:
            target = optional_reference("notifications.Notification", route.target_model_label,
                                        match.group("object_id"), pk_map, references)
            if target is None:
                return ""
            return value[: match.start("object_id")] + str(target) + value[match.end("object_id") :]
    return ""
