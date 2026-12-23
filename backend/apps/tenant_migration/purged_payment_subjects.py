"""Money whose subject was purged at the source travels, and stays marked as purged (decision 2214).

A payment names what it was for by a plain id, so a purged booking or machine job leaves a real
receipt that points at nothing. The importer keeps the payment with its receipts, refunds and
documents, gives the missing subject an id reserved from that model's own sequence (so no live or
future row can ever be mistaken for it), and stores an ``ExternalTenantReference`` that says so.
"""

from django.apps import apps

from .insertion_errors import ImportVerificationError
from .references import PAYMENT_SUBJECT_REFERENCES
from .schemas import PURGED_SUBJECT_STATE

PAYMENT = "payments.Payment"
FIELD = "subject_id"


def is_purged(source, references):
    return bool(references.get(PAYMENT, source["id"], FIELD))


def inert_subject_id(source, pk_map, references):
    """The same purged subject keeps one id, so its charge generations stay together."""
    target_label = PAYMENT_SUBJECT_REFERENCES[source["subject_type"]]
    key = (target_label, str(source["subject_id"]))
    if key not in references.purged_payment_subjects:
        references.purged_payment_subjects[key] = pk_map.reserve_inert(apps.get_model(target_label))
    return references.purged_payment_subjects[key]


def verify_inert(source, actual, pk_map, references):
    model = apps.get_model(PAYMENT_SUBJECT_REFERENCES[source["subject_type"]])
    if (
        actual["subject_id"] != inert_subject_id(source, pk_map, references)
        or model._base_manager.filter(pk=actual["subject_id"]).exists()
    ):
        raise ImportVerificationError("A payment for a purged subject points at a live record.")


def marker_records(archive):
    """The external-reference records that mark each payment whose subject was purged."""
    for record in archive.json_lines("migration/reference_provenance.jsonl"):
        if record["source_model_label"] == PAYMENT and record["field_name"] == FIELD:
            detail = record.get("detail") or {}
            yield {
                "source_model_label": PAYMENT,
                "source_object_id": str(record["source_object_id"]),
                "field_name": FIELD,
                "target_model_label": PAYMENT,
                "target_object_id": str(record["source_object_id"]),
                "snapshot": {
                    "source_id": int(detail.get("source_target_id") or 0),
                    "target_model_label": str(detail.get("target_model_label") or ""),
                    "state": PURGED_SUBJECT_STATE,
                    "label": str(detail.get("subject_label") or ""),
                },
            }
