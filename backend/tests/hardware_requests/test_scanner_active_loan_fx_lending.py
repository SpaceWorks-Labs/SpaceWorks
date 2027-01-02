"""persona-fx-lending F5: scanning a box on loan tells return-capable staff who holds it."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import rbac
from apps.boxes.models import QrCode
from apps.hardware_requests.models import PublicToolLoan
from apps.organizations.models import OrganizationMembership
from tests.audit_explorer_helpers import org_auditor
from tests.return_helpers import authenticated_client, make_issued_request, make_member, make_product, make_space

pytestmark = pytest.mark.django_db
RESOLVE = "/api/v1/admin/qr/resolve"


def _organization_member(space, username, actions):
    """Exactly these actions: every built-in space role that reads inventory may also take returns."""
    actor = org_auditor(space, username)
    OrganizationMembership.objects.filter(user=actor).update(granted_actions=actions)
    return actor


def _loan_box_qr(space, staff):
    request = make_issued_request(space, staff, [(make_product(space), 1)])
    request.return_due_at = timezone.now() + timedelta(days=3)
    request.save(update_fields=["return_due_at"])
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.BOX, target_id=request.assigned_box_id)
    return request, qr


def test_scanning_a_box_on_loan_names_the_loan_for_staff_who_take_returns():
    space = make_space("scan-loan")
    staff = make_member("scan-loan-manager", space)
    request, qr = _loan_box_qr(space, staff)
    response = authenticated_client(staff).post(RESOLVE, {"payload": qr.payload}, format="json")
    assert response.status_code == 200, response.data
    loan = response.data["active_loan"]
    assert loan["request_id"] == request.pk
    assert loan["borrower_display"]
    assert loan["due_at"] is not None


def test_staff_who_cannot_take_returns_get_no_loan():
    space = make_space("scan-loan-viewer")
    staff = make_member("scan-loan-viewer-manager", space)
    _, qr = _loan_box_qr(space, staff)
    viewer = _organization_member(space, "scan-loan-viewer-only", [rbac.Action.VIEW_INVENTORY])
    response = authenticated_client(viewer).post(RESOLVE, {"payload": qr.payload}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["active_loan"] is None


# persona-fx-lending-r2 F5: a self-checked-out or handed-out tool is tracked by its PublicToolLoan QR, not by a box or a
# unit link, so the scan used to show nobody for exactly the "who has this drill?" case.
def _tool_loan(space, staff, source, slug):
    space.enabled_features = sorted({*space.enabled_features, "inventory.self_checkout"})
    space.save(update_fields=["enabled_features"])
    product = make_product(space, name=f"Drill {slug}")
    request = make_issued_request(space, staff, [(product, 1)])
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    loan = PublicToolLoan.objects.create(makerspace=space, request=request, requester=request.requester, qr_code=qr,
                                         qr_ids=[qr.pk], target_type="product", target_id=product.pk,
                                         target_label=product.name, source=source,
                                         due_at=timezone.now() + timedelta(days=2))
    return loan, qr


def test_a_self_checked_out_tool_names_its_loan():
    space = make_space("scan-self")
    staff = make_member("scan-self-manager", space)
    loan, qr = _tool_loan(space, staff, PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT, "self")
    response = authenticated_client(staff).post(RESOLVE, {"payload": qr.payload}, format="json")
    assert response.status_code == 200, response.data
    active = response.data["active_loan"]
    assert active["request_id"] == loan.request_id and active["loan_id"] == loan.pk
    assert active["source"] == "self_checkout"
    assert active["due_at"] is not None


def test_a_direct_handout_of_a_secondary_qr_names_its_loan():
    space = make_space("scan-direct")
    staff = make_member("scan-direct-manager", space)
    loan, first = _tool_loan(space, staff, PublicToolLoan.Source.ADMIN_DIRECT, "direct")
    other = make_product(space, name="Drill bits")  # one bundle holds several tools; a tool has one active label
    second = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=other.pk)
    PublicToolLoan.objects.filter(pk=loan.pk).update(qr_ids=[first.pk, second.pk])
    response = authenticated_client(staff).post(RESOLVE, {"payload": second.payload}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["active_loan"]["source"] == "direct"
    assert response.data["active_loan"]["loan_id"] == loan.pk


def test_a_returner_without_the_loan_source_action_gets_no_tool_loan():
    space = make_space("scan-self-narrow")
    staff = make_member("scan-self-narrow-manager", space)
    _loan, qr = _tool_loan(space, staff, PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT, "narrow")
    # May take returns, but holds neither issue_request (self-checkout source) nor issue_direct_loan.
    returner = _organization_member(space, "scan-self-returner", [rbac.Action.VIEW_INVENTORY, rbac.Action.RETURN_REQUEST])
    response = authenticated_client(returner).post(RESOLVE, {"payload": qr.payload}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["active_loan"] is None
