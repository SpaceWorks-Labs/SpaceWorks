"""Mutation pins (decision 457, MUT-A): return_items exact refusals, side effects and audit trail."""
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.boxes.models import BoxScan
from apps.evidence import storage
from apps.evidence.models import EvidencePhoto
from apps.evidence.storage import EvidenceValidationResult
from apps.hardware_requests import workflow
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan, ReturnEvent
from apps.hardware_requests.workflow_errors import EvidenceNotUploaded, InvalidTransition, ReturnValidationError
from apps.inventory.models import InventoryProduct
from tests.return_helpers import make_box, make_issued_request, make_member, make_product, make_return_evidence, make_space

pytestmark = pytest.mark.django_db


def space_locked(queries):
    return any('"makerspaces_makerspace"' in q["sql"] and "FOR UPDATE" in q["sql"] for q in queries)


@pytest.fixture
def stored(monkeypatch):
    result = EvidenceValidationResult(size=77, content_type="image/png")
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda evidence, limit: result)
    return result


def loan(slug, quantity=3):
    space = make_space(slug)
    staff = make_member(f"{slug}-sm", space)
    product = make_product(space, total_quantity=10, available_quantity=10)  # make_issued_request moves the stock
    request = make_issued_request(space, staff, [(product, quantity)])
    item = request.items.get()
    evidence = make_return_evidence(space, staff)
    return space, staff, product, request, item, evidence


def give_back(item, returned=0, damaged=0, missing=0):
    return [{"item_id": item.pk, "returned": returned, "damaged": damaged, "missing": missing}]


def test_a_full_return_audits_exact_meta_scans_the_box_and_closes_the_loan(stored, django_capture_on_commit_callbacks):
    space, staff, product, request, item, evidence = loan("rmp-full")
    with patch("apps.hardware_requests.loan_payments.on_request_closed") as closed, \
            CaptureQueriesContext(connection) as captured:
        with django_capture_on_commit_callbacks(execute=True):
            done = workflow.return_items(staff, request, evidence.pk, "  all there  ", request.assigned_box.code,
                                         give_back(item, returned=3))
    assert space_locked(captured.captured_queries)
    closed.assert_called_once_with(request.pk, staff)
    assert done.status == HardwareRequest.Status.RETURNED and done.closed_by_id == staff.pk
    box = request.assigned_box
    scan = BoxScan.objects.get(request=request, context=BoxScan.Context.RETURN)
    assert (scan.box_id, scan.actor_id, scan.makerspace_id) == (box.pk, staff.pk, space.pk)
    event = ReturnEvent.objects.get(request=request)
    assert (event.box_id, event.evidence_id, event.remark, event.actor_id, event.kit_checklist) == (
        box.pk, evidence.pk, "all there", staff.pk, [])
    assert AuditLog.objects.get(action="request.returned", target_id=str(request.pk)).meta == {
        "box_id": box.pk, "evidence_id": evidence.pk, "capture_source": "", "scan_id": scan.pk,
        "return_event_id": event.pk,
        "items": [{"item_id": item.pk, "product_id": product.pk, "returned": 3, "damaged": 0, "missing": 0}],
        "stock": [{"product_id": product.pk,
                   "before": {"total_quantity": 10, "available_quantity": 7, "reserved_quantity": 0,
                              "issued_quantity": 3, "damaged_quantity": 0, "lost_quantity": 0, "needs_fix_quantity": 0},
                   "after": {"total_quantity": 10, "available_quantity": 10, "reserved_quantity": 0,
                             "issued_quantity": 0, "damaged_quantity": 0, "lost_quantity": 0, "needs_fix_quantity": 0}}],
    }
    assert AuditLog.objects.get(action="evidence.attached", target_id=str(evidence.pk)).meta == {
        "request_id": request.pk, "uploaded_by_id": evidence.uploaded_by_id}
    assert AuditLog.objects.get(action="box.scanned", target_id=str(scan.pk)).meta == {
        "box_id": box.pk, "request_id": request.pk}
    product = InventoryProduct.objects.get(pk=product.pk)
    assert (product.available_quantity, product.issued_quantity) == (10, 0)
    evidence.refresh_from_db()
    assert evidence.consumption_state == "consumed"


def test_a_partial_and_a_damaged_return_pick_their_own_audit_action(stored):
    space, staff, product, request, item, evidence = loan("rmp-partial")
    workflow.return_items(staff, request, evidence.pk, "some", request.assigned_box.code, give_back(item, returned=1))
    assert HardwareRequest.objects.get(pk=request.pk).status == HardwareRequest.Status.PARTIALLY_RETURNED
    assert AuditLog.objects.filter(action="request.partially_returned", target_id=str(request.pk)).count() == 1
    second = make_return_evidence(space, staff)
    workflow.return_items(staff, request, second.pk, "rest", request.assigned_box.code,
                          give_back(item, returned=1, damaged=1))
    assert HardwareRequest.objects.get(pk=request.pk).status == HardwareRequest.Status.CLOSED_WITH_ISSUE
    assert AuditLog.objects.filter(action="request.closed_with_issue", target_id=str(request.pk)).count() == 1


def test_a_return_needs_a_non_blank_remark_before_anything_is_read(stored):
    space, staff, product, request, item, evidence = loan("rmp-remark")
    for remark in ("", "   ", None):
        with pytest.raises(ReturnValidationError, match="Return remark is required."):
            workflow.return_items(staff, request, evidence.pk, remark, request.assigned_box.code,
                                  give_back(item, returned=1))
    assert not ReturnEvent.objects.exists()


def test_a_return_needs_return_typed_evidence_of_this_space_and_an_issued_loan(stored):
    space, staff, product, request, item, evidence = loan("rmp-guards")
    issue_photo = EvidencePhoto.objects.create(makerspace=space, evidence_type=EvidencePhoto.EvidenceType.ISSUE,
                                               object_key=f"evidence/{space.pk}/issue/x", uploaded_by=staff)
    other_space = make_space("rmp-guards-other")
    foreign = make_return_evidence(other_space, make_member("rmp-guards-other-sm", other_space))
    for bad in (issue_photo.pk, foreign.pk, 987654):
        with pytest.raises(ReturnValidationError, match="Invalid return evidence."):
            workflow.return_items(staff, request, bad, "ok", request.assigned_box.code, give_back(item, returned=1))
    HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.ACCEPTED)
    request.refresh_from_db()
    with pytest.raises(InvalidTransition, match="Cannot return hardware request with status accepted."):
        workflow.return_items(staff, request, evidence.pk, "ok", request.assigned_box.code, give_back(item, returned=1))
    HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.PARTIALLY_RETURNED)
    request.refresh_from_db()
    assert workflow.return_items(staff, request, evidence.pk, "ok", request.assigned_box.code,
                                 give_back(item, returned=1)).status == HardwareRequest.Status.PARTIALLY_RETURNED


def test_a_return_maps_a_missing_object_a_bad_object_and_no_result_to_their_own_errors(monkeypatch):
    space, staff, product, request, item, evidence = loan("rmp-finalize")

    def raising(code):
        def finalize(photo, limit):
            raise storage.EvidenceObjectValidationError(code, f"storage said {code}")
        return finalize

    args = (staff, request, evidence.pk, "ok", request.assigned_box.code, give_back(item, returned=1))
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", raising("missing"))
    with pytest.raises(EvidenceNotUploaded, match="Return evidence has not been uploaded."):
        workflow.return_items(*args)
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", raising("too_large"))
    with pytest.raises(ReturnValidationError, match="Return evidence is invalid or exceeds the size limit.") as caught:
        workflow.return_items(*args)
    assert not isinstance(caught.value, EvidenceNotUploaded)
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda photo, limit: None)
    with pytest.raises(EvidenceNotUploaded, match="Return evidence has not been uploaded."):
        workflow.return_items(*args)
    assert not ReturnEvent.objects.exists()


def test_return_charges_the_storage_once_and_refuses_expired_or_reused_evidence(stored):
    space, staff, product, request, item, evidence = loan("rmp-evidence")
    args = (staff, request, evidence.pk, "ok", request.assigned_box.code, give_back(item, returned=1))
    with patch("apps.hardware_requests.return_workflow.lock_evidence_for_attachment", return_value=False, autospec=True):
        with pytest.raises(ReturnValidationError, match="Evidence has expired under the retention policy."):
            workflow.return_items(*args)
    PublicToolLoan.objects.create(makerspace=space, request=request, requester=request.requester,
                                  target_type="direct", target_id=request.pk, target_label="x",
                                  source="admin_direct", due_at=timezone.now(), return_evidence=evidence)
    with pytest.raises(ReturnValidationError, match="Return evidence has already been used."):
        workflow.return_items(*args)
    fresh = make_return_evidence(space, staff)
    with patch("apps.hardware_requests.return_workflow.charge_storage_once") as charge:
        workflow.return_items(staff, request, fresh.pk, "ok", request.assigned_box.code, give_back(item, returned=1))
    charge.assert_called_once()
    assert charge.call_args.args[0].pk == fresh.pk and charge.call_args.args[1] == 77


def test_the_scanned_box_must_be_the_one_assigned_to_this_loan(stored):
    space, staff, product, request, item, evidence = loan("rmp-box")
    other_box = make_box(space)
    for code in (other_box.code, "NOT-A-BOX"):
        with pytest.raises(ReturnValidationError, match="Scanned box does not match this loan."):
            workflow.return_items(staff, request, evidence.pk, "ok", code, give_back(item, returned=1))
    assert not ReturnEvent.objects.exists()
    assert not BoxScan.objects.filter(request=request, context=BoxScan.Context.RETURN).exists()


def test_reusing_a_return_photo_on_a_second_return_is_refused(stored):
    space, staff, product, request, item, evidence = loan("rmp-reuse")
    workflow.return_items(staff, request, evidence.pk, "first", request.assigned_box.code, give_back(item, returned=1))
    with pytest.raises(ReturnValidationError):
        workflow.return_items(staff, request, evidence.pk, "again", request.assigned_box.code,
                              give_back(item, returned=1))
    assert ReturnEvent.objects.filter(request=request).count() == 1


def test_a_stale_returnable_status_is_rechecked_under_the_row_lock(stored):
    space, staff, product, request, item, evidence = loan("rmp-stale")
    HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.ACCEPTED)  # `request` still says issued
    with pytest.raises(InvalidTransition, match="Cannot return hardware request with status accepted."):
        workflow.return_items(staff, request, evidence.pk, "ok", request.assigned_box.code, give_back(item, returned=1))
    assert not ReturnEvent.objects.exists()


def test_a_non_returnable_request_is_refused_before_storage_is_touched(monkeypatch):
    space, staff, product, request, item, evidence = loan("rmp-early")
    request.status = HardwareRequest.Status.ACCEPTED
    touched = []
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda photo, limit: touched.append(photo))
    with pytest.raises(InvalidTransition, match="Cannot return hardware request with status accepted."):
        workflow.return_items(staff, request, evidence.pk, "ok", request.assigned_box.code, give_back(item, returned=1))
    assert touched == []


def test_a_unique_violation_creating_the_return_event_is_reported_as_reused_evidence(stored):
    from django.db import IntegrityError
    space, staff, product, request, item, evidence = loan("rmp-event-conflict")
    with patch("apps.hardware_requests.return_workflow.ReturnEvent") as event_model:
        event_model.objects.create.side_effect = IntegrityError("duplicate key")
        with pytest.raises(ReturnValidationError) as caught:
            workflow.return_items(staff, request, evidence.pk, "ok", request.assigned_box.code,
                                  give_back(item, returned=1))
    assert str(caught.value) == "Evidence already used."
