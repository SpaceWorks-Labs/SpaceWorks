from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import IntegrityError, connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.boxes.models import BoxScan
from apps.evidence import storage
from apps.evidence.storage import EvidenceValidationResult
from apps.hardware_requests import guest_lending, handover_workflow, workflow
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem, PublicToolLoan
from apps.hardware_requests.workflow_errors import (
    BoxUnavailable, EvidenceNotUploaded, InvalidTransition, RequestValidationError,
)
from apps.inventory.models import InventoryProduct
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from tests.hardware_requests.test_new_states import space_with, submit
from tests.return_helpers import (
    check_in_borrower, make_accepted_request, make_box, make_issue_evidence, make_member, make_product, make_space, make_user,
)

pytestmark = pytest.mark.django_db


def space_locked(queries):
    """True when the captured SQL took a row lock on the makerspace table."""
    return any('"makerspaces_makerspace"' in q["sql"] and "FOR UPDATE" in q["sql"] for q in queries)


def test_assign_box_locks_the_space_scans_and_audits_exact_meta():
    space = make_space("hmp-assign")
    staff = make_member("hmp-assign-sm", space)
    request = make_accepted_request(space, make_product(space), 1)
    box = make_box(space)
    with CaptureQueriesContext(connection) as captured:
        locked = workflow.assign_box(staff, request, box.code)
    assert space_locked(captured.captured_queries)
    assert locked.assigned_box_id == box.pk
    scan = BoxScan.objects.get(request=request, box=box, context=BoxScan.Context.ISSUE)
    assert scan.actor_id == staff.pk and scan.makerspace_id == space.pk
    assigned = AuditLog.objects.get(action="box.assigned", target_id=str(request.pk))
    assert assigned.meta == {"box_id": box.pk} and assigned.actor_id == staff.pk
    scanned = AuditLog.objects.get(action="box.scanned", target_id=str(scan.pk))
    assert scanned.meta == {"box_id": box.pk, "request_id": request.pk} and scanned.actor_id == staff.pk
    assert HardwareRequest.objects.get(pk=request.pk).status == HardwareRequest.Status.ACCEPTED


class Boom(Exception):
    pass


def issuable(slug, quantity=2, **product_fields):
    """An accepted request (stock reserved) with a scanned box and an issue photo, ready for issue_request."""
    space = space_with(slug)
    staff = make_member(f"{slug}-sm", space)
    product = make_product(space, total_quantity=10, available_quantity=10, **product_fields)
    request = workflow.accept_request(staff, submit(space, make_user(f"{slug}-m", access_status="active"), product, quantity))
    box = make_box(space)
    workflow.assign_box(staff, request, box.code)
    evidence = make_issue_evidence(space, staff)
    check_in_borrower(space, request.requester)  # the borrower stands at the desk (decision 2132)
    return space, staff, product, box, request, evidence


@pytest.fixture
def stored(monkeypatch):
    """Object storage says the photo is there and 123 bytes."""
    result = EvidenceValidationResult(size=123, content_type="image/png")
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda evidence, limit: result)
    return result


def test_issue_locks_the_space_attaches_the_evidence_and_audits_exact_meta(stored, django_capture_on_commit_callbacks):
    space, staff, product, box, request, evidence = issuable("hmp-issue")
    with patch("apps.hardware_requests.loan_payments.on_request_issued") as on_issued, \
            CaptureQueriesContext(connection) as captured:
        with django_capture_on_commit_callbacks(execute=True):
            issued = workflow.issue_request(staff, request, evidence.pk, "handed over")
    assert space_locked(captured.captured_queries)
    assert issued.status == HardwareRequest.Status.ISSUED and issued.issue_remark == "handed over"
    assert issued.issue_evidence_id == evidence.pk and issued.issued_by_id == staff.pk
    on_issued.assert_called_once_with(request.pk, staff)
    attached = AuditLog.objects.get(action="evidence.attached", target_id=str(evidence.pk))
    assert attached.meta == {"request_id": request.pk, "uploaded_by_id": evidence.uploaded_by_id}
    audit_issued = AuditLog.objects.get(action="request.issued", target_id=str(request.pk))
    assert audit_issued.meta == {"box_id": box.pk, "evidence_id": evidence.pk, "rejects": []}
    product = InventoryProduct.objects.get(pk=product.pk)
    assert (product.available_quantity, product.reserved_quantity, product.issued_quantity) == (8, 0, 2)


def test_issue_charges_the_storage_once_for_the_finalized_size(stored):
    space, staff, product, box, request, evidence = issuable("hmp-charge")
    with patch("apps.hardware_requests.handover_workflow.charge_storage_once") as charge:
        workflow.issue_request(staff, request, evidence.pk, "ok")
    charge.assert_called_once()
    assert charge.call_args.args[0].pk == evidence.pk and charge.call_args.args[1] == 123


def test_issue_maps_a_missing_object_a_bad_object_and_no_result_to_their_own_errors(monkeypatch):
    space, staff, product, box, request, evidence = issuable("hmp-finalize")

    def raising(code):
        def finalize(photo, limit):
            raise storage.EvidenceObjectValidationError(code, f"storage said {code}")
        return finalize

    monkeypatch.setattr("apps.evidence.storage.finalize_upload", raising("missing"))
    with pytest.raises(EvidenceNotUploaded, match="Issue evidence has not been uploaded."):
        workflow.issue_request(staff, request, evidence.pk, "ok")
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", raising("too_large"))
    with pytest.raises(RequestValidationError, match="Issue evidence is invalid or exceeds the size limit.") as caught:
        workflow.issue_request(staff, request, evidence.pk, "ok")
    assert not isinstance(caught.value, EvidenceNotUploaded)
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda photo, limit: None)
    with pytest.raises(EvidenceNotUploaded, match="Issue evidence has not been uploaded."):
        workflow.issue_request(staff, request, evidence.pk, "ok")
    assert HardwareRequest.objects.get(pk=request.pk).status == HardwareRequest.Status.ACCEPTED


def test_issue_runs_the_guest_gate_with_the_request_and_the_actor(stored):
    space, staff, product, box, request, evidence = issuable("hmp-guest")
    with patch("apps.hardware_requests.guest_lending.guest_issue_gate", side_effect=Boom) as gate:
        with pytest.raises(Boom):
            workflow.issue_request(staff, request, evidence.pk, "ok")
    gate.assert_called_once_with(request, staff)
    assert HardwareRequest.objects.get(pk=request.pk).status == HardwareRequest.Status.ACCEPTED


@pytest.mark.parametrize("entry", [{"item_id": 987654, "broken": 0}, {"item_id": 987654}])
def test_a_reject_entry_with_no_broken_units_is_ignored_not_validated(stored, entry):
    space, staff, product, box, request, evidence = issuable("hmp-reject-zero")
    issued = workflow.issue_request(staff, request, evidence.pk, "ok", rejects=[entry])
    assert issued.status == HardwareRequest.Status.ISSUED


def test_broken_rejects_are_validated_before_stock_moves(stored):
    space, staff, product, box, request, evidence = issuable("hmp-reject-over")
    item = request.items.get()
    with pytest.raises(RequestValidationError, match="Cannot reject more units as broken than were accepted."):
        workflow.issue_request(staff, request, evidence.pk, "ok", rejects=[{"item_id": item.pk, "broken": 3}])
    assert HardwareRequest.objects.get(pk=request.pk).status == HardwareRequest.Status.ACCEPTED


def test_issue_enforces_the_borrow_limit_on_the_units_actually_handed_over(stored):
    space, staff, product, box, request, evidence = issuable("hmp-limit", quantity=2)
    space.enabled_features = sorted(set(space.enabled_features) | {"loans.limits"})
    space.save(update_fields=["enabled_features"])
    policy = MakerspaceLoanPolicy.for_makerspace(space)
    policy.loan_max_items = 1
    policy.save()
    with pytest.raises(ValidationError) as caught:
        workflow.issue_request(staff, request, evidence.pk, "ok")
    assert str(caught.value.detail["code"]) == "item_limit"
    assert HardwareRequest.objects.get(pk=request.pk).status == HardwareRequest.Status.ACCEPTED


def test_the_default_due_date_follows_the_loan_days_of_the_items_actually_issued(stored):
    space, staff, product, box, request, evidence = issuable("hmp-due", quantity=1, loan_days=2)
    other = make_product(space, "Skipped", total_quantity=5, available_quantity=5, loan_days=1)
    HardwareRequestItem.objects.create(request=request, product=other, requested_quantity=1, accepted_quantity=0)
    issued = workflow.issue_request(staff, request, evidence.pk, "ok")
    # One issued unit still counts toward the period; the unaccepted line (1 day) does not.
    assert issued.return_due_at - issued.issued_at == timedelta(days=2)


def test_set_return_due_locks_the_space_and_audits_the_new_instant():
    space = make_space("hmp-due-update")
    staff = make_member("hmp-due-update-sm", space)
    request = make_accepted_request(space, make_product(space), 1)
    later = request.created_at + timedelta(days=9)
    with CaptureQueriesContext(connection) as captured:
        updated = workflow.set_return_due(staff, request, later)
    assert space_locked(captured.captured_queries)
    assert updated.return_due_at == later and updated.return_reminder_sent_at is None
    assert AuditLog.objects.get(action="request.return_due_updated", target_id=str(request.pk)).meta == {
        "old_due_at": None, "return_due_at": later.isoformat()}


# ---- set_return_due ----------------------------------------------------------------------------------------


def test_set_return_due_moves_the_linked_checked_out_loan_and_caps_as_staff_entered():
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.loan_policy_helpers import setup_loan
    space, _member, _membership, _product, request, _policy, _client = setup_loan("hmp-due-linked")
    staff = staff_account(space, "hmp-due-linked-sm", "space_manager")
    linked = PublicToolLoan.objects.get(request=request)
    assert linked.status == PublicToolLoan.Status.CHECKED_OUT
    request.return_reminder_sent_at = timezone.now()
    request.save(update_fields=["return_reminder_sent_at"])
    later = request.return_due_at + timedelta(days=5)
    with patch("apps.hardware_requests.guest_lending.cap_due", wraps=guest_lending.cap_due) as cap:
        updated = workflow.set_return_due(staff, request, later)
    cap.assert_called_once()
    assert cap.call_args.args[2] == later and cap.call_args.kwargs == {"staff_entered": True}
    assert updated.return_due_at == later and updated.return_reminder_sent_at is None
    assert PublicToolLoan.objects.get(pk=linked.pk).due_at == later


def test_set_return_due_leaves_a_returned_linked_loan_alone():
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.loan_policy_helpers import setup_loan
    space, _member, _membership, _product, request, _policy, _client = setup_loan("hmp-due-returned")
    staff = staff_account(space, "hmp-due-returned-sm", "space_manager")
    linked = PublicToolLoan.objects.get(request=request)
    original = linked.due_at
    PublicToolLoan.objects.filter(pk=linked.pk).update(status=PublicToolLoan.Status.RETURNED)
    workflow.set_return_due(staff, request, request.return_due_at + timedelta(days=5))
    assert PublicToolLoan.objects.get(pk=linked.pk).due_at == original


def test_set_return_due_audits_a_cleared_due_time_as_null_and_refuses_closed_requests():
    space = make_space("hmp-due-clear")
    staff = make_member("hmp-due-clear-sm", space)
    request = make_accepted_request(space, make_product(space), 1)
    previous = timezone.now() + timedelta(days=1)
    HardwareRequest.objects.filter(pk=request.pk).update(return_due_at=previous)
    updated = workflow.set_return_due(staff, request, None)
    assert updated.return_due_at is None
    log = AuditLog.objects.get(action="request.return_due_updated", target_id=str(request.pk))
    assert log.meta == {"old_due_at": previous.isoformat(), "return_due_at": None}
    assert log.actor_id == staff.pk and log.makerspace_id == space.pk
    HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.RETURNED)
    with pytest.raises(InvalidTransition, match="Cannot set return due time for hardware request with status returned."):
        workflow.set_return_due(staff, request, timezone.now())


# ---- the issue conflict mapper -----------------------------------------------------------------------------


@pytest.mark.parametrize("constraint, error, message", [
    ("uniq_active_loan_per_box", BoxUnavailable, "Box is already out on another loan."),
    ("hardware_request_issue_evidence_key", RequestValidationError, "Evidence already used."),
    ("some_other_constraint", InvalidTransition, "Could not issue request due to a conflict."),
    ("", InvalidTransition, "Could not issue request due to a conflict."),
])
def test_an_integrity_error_on_issue_maps_to_the_error_that_names_the_conflict(constraint, error, message):
    with patch("apps.hardware_requests.handover_workflow.constraint_name", return_value=constraint):
        with pytest.raises(Exception) as caught:
            handover_workflow._raise_issue_conflict(IntegrityError("boom"))
    assert type(caught.value) is error and str(caught.value) == message


def test_issue_turns_a_unique_box_violation_on_save_into_box_unavailable(stored):
    space, staff, product, box, request, evidence = issuable("hmp-conflict")
    with patch("apps.hardware_requests.models.HardwareRequest.save", side_effect=IntegrityError("duplicate key")), \
            patch("apps.hardware_requests.handover_workflow.constraint_name", return_value="uniq_active_loan_per_box"):
        with pytest.raises(BoxUnavailable, match="Box is already out on another loan."):
            workflow.issue_request(staff, request, evidence.pk, "ok")
