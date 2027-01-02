"""persona-fx-lending F3 (decision 2129): declare a tool lost without a fake return photo."""
from decimal import Decimal

import pytest

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.hardware_requests.models import (
    HardwareRequest, HardwareRequestItemAsset, PublicToolLoan, RequesterAccountability,
)
from apps.inventory.models import InventoryAsset
from apps.payments.models import Payment
from tests.audit_explorer_helpers import custom_role_member
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_loan_payments import quiet_storage_and_stripe  # noqa: F401
from tests.payments.pricing.helpers import client, pricing_space
from tests.return_helpers import make_issue_evidence, make_issued_request, make_product

pytestmark = pytest.mark.django_db


def _declare(staff, request, **body):
    return client(staff).post(f"/api/v1/admin/requests/{request.pk}/declare-lost",
                              {"reason": "not_returned", "remark": "Three calls, no answer.", **body}, format="json")


def _charge(staff, space, request, row, amount="20.00"):
    return client(staff).post(f"/api/v1/admin/makerspace/{space.pk}/requests/{request.pk}/accountability/{row.pk}/charge",
                              {"amount": amount}, format="json")


@pytest.fixture
def lost_loan():
    space, _ = pricing_space("lost")
    staff = staff_account(space, "lost-staff", "space_manager")
    product = make_product(space, unit_cost=Decimal("20"))
    request = make_issued_request(space, staff, [(product, 1)])
    request.issue_evidence = make_issue_evidence(space, staff)
    request.save(update_fields=["issue_evidence"])
    return space, staff, product, request


def test_declared_lost_closes_with_issue_and_a_lost_charge_cites_the_issue_photo(lost_loan, django_capture_on_commit_callbacks):
    space, staff, product, request = lost_loan
    with django_capture_on_commit_callbacks(execute=True):
        response = _declare(staff, request)
    assert response.status_code == 200, response.data
    request.refresh_from_db(); product.refresh_from_db()
    assert request.status == HardwareRequest.Status.CLOSED_WITH_ISSUE
    assert (product.lost_quantity, product.issued_quantity) == (1, 0)
    row = RequesterAccountability.objects.get(request=request)
    assert (row.issue_type, row.quantity, row.evidence_photo_id) == ("missing", 1, request.issue_evidence_id)
    audit = AuditLog.objects.get(action="request.closed_with_issue", target_id=str(request.pk))
    assert audit.meta["declared_lost"] is True and audit.meta["reason"] == "not_returned"
    charged = _charge(staff, space, request, row)
    assert charged.status_code == 200, charged.data
    payment = Payment.objects.get(subject_type="loan_lost", subject_id=row.pk)
    assert payment.pricing_snapshot["lines"][0]["detail"]["evidence_id"] == request.issue_evidence_id


def test_a_damage_row_still_needs_the_return_photo(lost_loan):
    space, staff, _product, request = lost_loan
    row = RequesterAccountability.objects.create(
        requester=request.requester, request=request, request_item=request.items.get(), makerspace=space,
        issue_type="damaged", evidence_photo=request.issue_evidence, quantity=1, created_by=staff)
    refused = _charge(staff, space, request, row, "5.00")
    assert refused.status_code == 409 and refused.data["code"] == "return_photo_required"


@pytest.mark.parametrize("body,field", [({"remark": ""}, "remark"), ({"reason": "forgot"}, "reason")])
def test_reason_and_remark_are_required(lost_loan, body, field):
    _space, staff, product, request = lost_loan
    response = _declare(staff, request, **body)
    assert response.status_code == 400 and field in response.data
    request.refresh_from_db(); product.refresh_from_db()
    assert request.status == HardwareRequest.Status.ISSUED and product.lost_quantity == 0


def test_a_returned_loan_cannot_be_declared_lost(lost_loan):
    _space, staff, _product, request = lost_loan
    HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.RETURNED)
    response = _declare(staff, request)
    assert response.status_code == 409 and response.data["code"] == "invalid_transition"


def _unchanged(request, product):
    request.refresh_from_db(); product.refresh_from_db()
    assert request.status == HardwareRequest.Status.ISSUED
    assert (product.lost_quantity, product.issued_quantity) == (0, 1)
    assert not RequesterAccountability.objects.filter(request=request).exists()


# persona-fx-lending-r2 F4: a self-checkout or direct-handout loan is closed only through its own return; declaring it
# lost here closed the request but left the PublicToolLoan "checked_out" for ever (QR on loan, reminders, overdue block).
def test_a_self_checkout_loan_is_refused_and_left_on_loan(lost_loan):
    space, staff, product, request = lost_loan
    loan = PublicToolLoan.objects.create(makerspace=space, request=request, requester=request.requester,
                                         target_type="product", target_id=product.pk, target_label=product.name)
    response = _declare(staff, request)
    assert response.status_code == 409 and response.data["code"] == "invalid_transition"
    assert "Direct handouts" in str(response.data["detail"])
    _unchanged(request, product)
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT


def test_staff_of_another_space_get_404_and_nothing_changes(lost_loan):
    _space, _staff, product, request = lost_loan
    other_space, _ = pricing_space("lost-other")
    outsider = staff_account(other_space, "lost-outsider", "space_manager")
    assert _declare(outsider, request).status_code == 404
    _unchanged(request, product)


def test_a_role_without_return_request_cannot_declare_lost(lost_loan):
    space, _staff, product, request = lost_loan
    viewer = custom_role_member(space, "lost-viewer", [rbac.Action.MANAGE_EVENTS, rbac.Action.MANAGE_MACHINES])
    assert not rbac.can(viewer, rbac.Action.RETURN_REQUEST, space.pk)  # every fixed role that accepts also takes back
    assert _declare(viewer, request).status_code in (403, 404)
    _unchanged(request, product)


def test_an_individually_tracked_unit_becomes_lost(lost_loan):
    space, staff, _product, _request = lost_loan
    unit_product = make_product(space, name="Laser meter", tracking_mode="individual", unit_cost=Decimal("20"))
    request = make_issued_request(space, staff, [(unit_product, 1)])
    asset = InventoryAsset.objects.create(makerspace=space, product=unit_product, asset_tag="LM-1",
                                          status=InventoryAsset.Status.ISSUED)
    link = HardwareRequestItemAsset.objects.create(request_item=request.items.get(), asset=asset)
    response = _declare(staff, request)
    assert response.status_code == 200, response.data
    asset.refresh_from_db(); link.refresh_from_db()
    assert asset.status == InventoryAsset.Status.LOST
    assert link.outcome == HardwareRequestItemAsset.Outcome.LOST
    assert AuditLog.objects.filter(action="asset.lost", target_id=str(asset.pk)).exists()
