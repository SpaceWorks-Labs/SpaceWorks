"""An undeclared audit id is reported by a check, never first by a refused export (backend-B08 F1)."""

import pytest
from django.core.checks import registry

from apps.tenant_migration import audit_reference_guards, export_registry_checks as checks, reference_guards
from apps.tenant_migration.audit_references import AUDIT_META_REFERENCES, AuditReferenceDisposition as D


@pytest.mark.parametrize("edge,disposition,model", [
    (("event.submission_stage.shortlist_promoted", "fee_refunded_submission_ids"), D.REMAP,
     "events.HackathonSubmission"),
    (("event.ticket_personal_data_cleared", "registration_id"), D.REMAP, "events.EventRegistration"),
    (("item.missing", "accountability_id"), D.REMAP, "hardware_requests.RequesterAccountability"),
    (("stocktake.line_removed", "line_id"), D.SOURCE_LOCAL_SNAPSHOT, "operations.StocktakeLine"),
])
def test_each_audit_id_says_what_it_points_to(edge, disposition, model):
    declared = AUDIT_META_REFERENCES[edge]
    assert (declared.disposition, declared.target_model_label) == (disposition, model)


def test_no_audit_call_in_the_tree_is_undeclared():
    assert checks.check_export_audit_declarations() == []


def test_start_up_runs_the_cheap_half_and_ci_the_source_scan():
    assert checks.check_export_reference_registry in registry.registry.registered_checks
    assert checks.check_export_audit_declarations in registry.registry.deployment_checks
    assert checks.check_export_reference_registry() == []


def test_a_missing_declaration_becomes_a_check_error(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise reference_guards.ReferenceRegistryError("audit meta ID paths drifted")

    monkeypatch.setattr(audit_reference_guards, "validate_audit_meta_references", refuse)
    monkeypatch.setattr(reference_guards, "validate_payment_subject_references", refuse)
    assert [item.id for item in checks.check_export_audit_declarations()] == ["tenant_migration.E015"]
    assert [item.id for item in checks.check_export_reference_registry()] == ["tenant_migration.E014"]
