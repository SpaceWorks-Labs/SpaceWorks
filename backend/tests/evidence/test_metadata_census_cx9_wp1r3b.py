"""Model-field and production-consumer censuses for immutable evidence."""
import ast
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import pytest
from django.apps import apps
from django.db import DatabaseError, transaction
from django.db.models import PROTECT

from apps.evidence.consumption import mark_consumed
from apps.evidence.models import EvidencePhoto
from apps.evidence.retention_models import EvidenceAbandonedUploadReceipt, RECONCILIATION_FIELDS
from tests.return_helpers import make_issue_evidence, make_member, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_evidence_uploads]
APPS = Path(__file__).resolve().parents[2] / "apps"
FIELDS = tuple(EvidencePhoto._meta.concrete_fields)
CONSUMERS = {
    ("hardware_requests/handover_workflow.py", "issue_request"),
    ("hardware_requests/return_workflow.py", "return_items"),
    ("hardware_requests/direct_loan_workflow.py", "issue_direct_loan"),
    ("hardware_requests/direct_loan_returns.py", "return_direct_loan"),
    ("hardware_requests/self_checkout_issue.py", "checkout_tool"),
    ("hardware_requests/self_checkout_returns.py", "return_tool"),
    ("hardware_requests/problem_report_workflow.py", "triage_problem_report"),
    ("payments/ledger_api.py", "_attach_receipt"),
}


@lru_cache(maxsize=1)
def consumers():
    found = {}
    for path in APPS.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        text = path.read_text(encoding="utf-8-sig")
        if "charge_storage_once" not in text:
            continue
        tree = ast.parse(text)
        aliases = {"charge_storage_once"}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                aliases.update(alias.asname or alias.name for alias in node.names
                               if alias.name == "charge_storage_once")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                isinstance(call, ast.Call) and ast.unparse(call.func).split(".")[-1] in aliases
                for call in ast.walk(node)
            ):
                found[(path.relative_to(APPS).as_posix(), node.name)] = (tree, node)
    return found


def test_every_production_consumer_is_in_the_reviewed_attachment_census():
    assert set(consumers()) == CONSUMERS


def calls(node, name):
    return [call for call in ast.walk(node) if isinstance(call, ast.Call)
            and ast.unparse(call.func).split(".")[-1] == name]


@pytest.mark.parametrize("identity", sorted(CONSUMERS), ids=lambda value: "::".join(value))
def test_each_consumer_locks_then_charges_and_marks_in_the_attachment_transaction(identity):
    tree, function = consumers()[identity]
    lock, charge, consumed = (calls(function, name) for name in (
        "lock_evidence_for_attachment", "charge_storage_once", "mark_consumed"))
    if identity[0] in {"hardware_requests/self_checkout_issue.py", "hardware_requests/self_checkout_returns.py"}:
        lock = calls(function, "_lock_unused_evidence")
        wrapper_tree = ast.parse((APPS / "hardware_requests/self_checkout_evidence.py").read_text(encoding="utf-8"))
        wrapper = next(node for node in wrapper_tree.body if isinstance(node, ast.FunctionDef)
                       and node.name == "_lock_unused_evidence")
        assert len(calls(wrapper, "lock_evidence_for_attachment")) == 1
    assert len(lock) == len(charge) == len(consumed) == 1
    assert lock[0].lineno < charge[0].lineno < consumed[0].lineno
    if identity == ("payments/ledger_api.py", "_attach_receipt"):
        # The shared helper inherits _record's transaction and nested insert savepoint.
        record = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_record")
        assert [ast.unparse(node) for node in record.decorator_list] == ["transaction.atomic"]
        assert len(calls(record, "_attach_receipt")) == 1
        function = record
        charge = calls(record, "_attach_receipt")
    atomic = [node for node in ast.walk(function) if isinstance(node, ast.With)
              and any("transaction.atomic" in ast.unparse(item.context_expr) for item in node.items)]
    required = charge if identity[0] == "payments/ledger_api.py" else [*lock, *charge, *consumed]
    assert any(all(any(child is call for child in ast.walk(block)) for call in required) for block in atomic)


def test_photo_field_census_requires_a_reviewed_mutation_for_each_new_column():
    assert {field.name for field in FIELDS} == {
        "id", "makerspace", "evidence_type", "object_key", "content_type",
        "size_bytes", "uploaded_by", "consumption_state", "created_at"}


def photo():
    space = make_space("r3b-immutable")
    return make_issue_evidence(space, make_member("r3b-immutable-owner", space))


@pytest.mark.parametrize("field", FIELDS, ids=lambda field: field.name)
def test_every_metadata_column_rejects_sql_mutation_with_the_immutable_trigger(field):
    row = photo()
    before = EvidencePhoto.objects.filter(pk=row.pk).values().get()
    value = getattr(row, field.attname)
    if field.name == "created_at":
        changed = value + timedelta(seconds=1)
    elif field.name == "consumption_state":
        changed = "unconsumed"
    elif field.is_relation or field.primary_key or field.name == "size_bytes":
        changed = (value or 0) + 1
    else:
        changed = "return" if field.name == "evidence_type" else "changed"
    with pytest.raises(DatabaseError, match="append-only/immutable table: UPDATE not allowed") as failure:
        with transaction.atomic():
            EvidencePhoto.objects.filter(pk=row.pk).update(**{field.attname: changed})
    cause = failure.value.__cause__
    assert (getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)) == "P0001"
    assert EvidencePhoto.objects.filter(pk=row.pk).values().get() == before


def test_every_inbound_evidence_relation_protects_the_durable_photo_row():
    inbound = {(model._meta.label, field.name): field
               for model in apps.get_models() for field in model._meta.concrete_fields
               if field.is_relation and field.remote_field.model is EvidencePhoto}
    assert set(inbound) == {
        ("hardware_requests.HardwareRequest", "issue_evidence"),
        ("hardware_requests.ReturnEvent", "evidence"),
        ("hardware_requests.RequesterAccountability", "evidence_photo"),
        ("hardware_requests.PublicToolLoan", "return_evidence"),
        ("hardware_requests.ReplayCommand", "evidence"),
        ("payments.LedgerEntry", "receipt"),
        ("evidence.EvidenceUploadFinalization", "evidence"),
        ("evidence.EvidenceObjectRetentionState", "evidence"),
    }
    for identity, field in inbound.items():
        assert field.remote_field.on_delete is PROTECT, identity


@pytest.mark.parametrize("start", EvidencePhoto.ConsumptionState.values)
def test_every_consumption_state_has_an_exact_idempotent_result(start):
    space = make_space("r3b-consumption")
    actor = make_member("r3b-consumption-owner", space)
    row = EvidencePhoto.objects.create(makerspace=space, evidence_type="issue",
        object_key="evidence/r3b/consume", uploaded_by=actor, consumption_state=start)
    identity = EvidencePhoto.objects.filter(pk=row.pk).values().get()
    assert mark_consumed(row) is (start != "consumed")
    assert mark_consumed(row) is False
    assert EvidencePhoto.objects.filter(pk=row.pk).values().get() == {**identity, "consumption_state": "consumed"}


def test_legacy_photo_cannot_be_deleted_without_the_exact_receipt_authorization():
    row = photo()
    before = EvidencePhoto.objects.filter(pk=row.pk).values().get()
    with pytest.raises(DatabaseError, match="append-only/immutable table: DELETE not allowed") as failure:
        with transaction.atomic():
            EvidencePhoto.objects.filter(pk=row.pk)._raw_delete("default")
    cause = failure.value.__cause__
    assert (getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)) == "P0001"
    assert EvidencePhoto.objects.filter(pk=row.pk).values().get() == before


RECEIPT_FIELDS = tuple(EvidenceAbandonedUploadReceipt._meta.concrete_fields)


def test_receipt_census_has_no_foreign_key_and_only_four_mutable_schedule_fields():
    assert RECONCILIATION_FIELDS == {"next_reconcile_at", "last_reconciled_at", "last_error", "updated_at"}
    assert all(not field.is_relation for field in RECEIPT_FIELDS)
    assert {field.name for field in RECEIPT_FIELDS} == {
        "id", "source_makerspace_id_snapshot", "evidence_id_snapshot", "object_key", "storage_identity",
        "next_reconcile_at", "last_reconciled_at", "last_error", "created_at", "updated_at"}


@pytest.mark.parametrize("field", RECEIPT_FIELDS, ids=lambda field: field.name)
def test_every_receipt_column_has_its_exact_database_mutability_contract(field):
    from django.db import connection
    from django.utils import timezone
    from tests.evidence.test_abandoned_upload_cleanup import _receipt, space
    row = _receipt(space("r3b-receipt", opt_in=False))
    before = EvidenceAbandonedUploadReceipt.objects.filter(pk=row.pk).values().get()
    value = before[field.attname]
    changed = ((value or 0) + 1 if field.get_internal_type() in {"BigAutoField", "AutoField", "PositiveBigIntegerField"}
               else timezone.now() + timedelta(days=1) if field.get_internal_type() == "DateTimeField" else "changed")
    sql = "UPDATE evidence_evidenceabandoneduploadreceipt SET " + connection.ops.quote_name(field.column) + "=%s WHERE id=%s"
    if field.name in RECONCILIATION_FIELDS:
        with connection.cursor() as cursor:
            cursor.execute(sql, [changed, row.pk])
        assert EvidenceAbandonedUploadReceipt.objects.filter(pk=row.pk).values().get() == {**before, field.attname: changed}
    else:
        with pytest.raises(DatabaseError, match="abandoned-upload receipt identity is immutable") as failure:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql, [changed, row.pk])
        cause = failure.value.__cause__
        assert (getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)) == "P0001"
        assert EvidenceAbandonedUploadReceipt.objects.filter(pk=row.pk).values().get() == before
