"""CX9 C6 cell 224 (data_export): every field classified, and the private exclusions are exact.

* Field-level drift guard: the export registry's own validator (model AND field coverage) is the
  census; its failure-detection is cited so a weakened guard turns this red.
* Exact exclusions, asserted on the live registry: evidence upload coordination (abandoned-upload
  receipts, finalization sidecars) is never tenant data; the exported evidence photo columns carry no
  staging key, no retention claim token and no private object URL; every credential-named column
  (provider keys, webhook/signing secrets, bearer link secrets) is Omitted at every fidelity unless
  reviewed as non-credential; scoped PII travels only through the encrypted mapping (cited).
* Source money: terminal and pending payments travel with every live provider handle cleared (cited).
"""
import pytest

from apps.data_export.classification import EXPORTED_MODEL_FIELDS, MODELS
from apps.data_export.types import Exported
from tests.census.cited_proofs_cx9_recon import assert_cited

pytestmark = [pytest.mark.area_data_export]
NEVER_TENANT_DATA = ("evidence.EvidenceAbandonedUploadReceipt", "evidence.EvidenceUploadFinalization")
EVIDENCE_COLUMNS = {"id", "makerspace", "evidence_type", "object_key", "content_type", "size_bytes",
                    "uploaded_by", "consumption_state", "created_at"}
CITED = (
    ("tests/data_export/test_registry_guards.py::test_complete_registry_is_valid", ()),
    ("tests/data_export/test_registry_guards.py::test_field_disposition_guard_detects_missing_field", ("field dispositions",)),
    ("tests/data_export/test_registry_guards.py::test_phase11_consumption_state_exports_and_the_receipt_is_omitted_coordination", ()),
    ("tests/data_export/test_portable_pii.py::test_portable_archive_keeps_every_mapped_value_encrypted_and_records_aad", ()),
    ("tests/data_export/test_portable_pii.py::test_portable_export_rejects_plaintext_source_columns", ()),
    ("tests/data_export/test_registry_behavior.py::test_each_dataset_predicate_excludes_foreign_tenant_rows", ()),
    ("tests/data_export/test_portable_audit_references.py::test_missing_evidence_target_without_cleanup_proof_fails_closed", ()),
    ("tests/data_export/test_subject_access.py::test_expired_job_cannot_get_signed_download", ()),
    ("tests/tenant_migration/test_tenant_dump_cross_tenant_d6.py::test_terminal_payment_preserves_history_and_clears_every_live_handle", ()),
    ("tests/tenant_migration/test_tenant_dump_cross_tenant_d6.py::test_a_pending_payment_also_clears_every_live_handle", ()),
)


def _exported_fields(label):
    assert isinstance(MODELS[label], Exported), label
    return set(EXPORTED_MODEL_FIELDS[label].split())


def test_upload_coordination_is_never_tenant_export_data():
    for label in NEVER_TENANT_DATA:
        assert label in MODELS and not isinstance(MODELS[label], Exported), label


def test_exported_evidence_columns_are_exactly_the_reviewed_metadata():
    assert _exported_fields("evidence.EvidencePhoto") == EVIDENCE_COLUMNS


def test_every_credential_named_column_is_omitted_at_every_fidelity():
    from apps.data_export.fields import FIELDS
    from apps.data_export.guards_credentials import CREDENTIAL_NAME, REVIEWED_NON_CREDENTIAL
    from apps.data_export.types import Omitted
    checked, offenders = 0, []
    for (fidelity, label, name), disposition in FIELDS.items():
        if CREDENTIAL_NAME.search(name) and (label, name) not in REVIEWED_NON_CREDENTIAL:
            checked += 1
            if not isinstance(disposition, Omitted):
                offenders.append((str(fidelity), label, name))
    assert checked > 20 and offenders == [], offenders


def test_registry_guards_and_exclusion_proofs_are_cited():
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)
