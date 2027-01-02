"""GAP-LEND2 (decisions 1150/1169): public-tool-return when the loan was already closed with an issue by staff.

The staff direct return closes the request `closed_with_issue` and the loan `returned`. The borrower's own return of the
same QR then has nothing to return: the exact 409 `invalid_transition`, with the return evidence left unconsumed and no
stock, loan, scan or audit change.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import QrScanEvent
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan, ReturnEvent
from tests.test_admin_direct_loans import (
    allow_uploaded, authed, direct_payload, direct_url, eligible_member, make_admin, make_qr, make_space, return_body,
)
from tests.return_helpers import make_product, make_return_evidence

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending, pytest.mark.area_evidence_uploads]


def test_a_loan_closed_with_issue_by_staff_cannot_be_returned_again_through_the_public_route(monkeypatch):
    space = make_space("gl2-pubret")
    admin = make_admin(space)
    borrower = eligible_member(space)
    product = make_product(space, name="Lathe tool", total_quantity=3, available_quantity=3)
    qr = make_qr(space, product)
    issued = authed(admin).post(direct_url(space), direct_payload(borrower=borrower, qr_payloads=[qr.payload]), format="json")
    assert issued.status_code == 201
    loan = PublicToolLoan.objects.get()
    item = loan.request.items.get()
    allow_uploaded(monkeypatch)
    closed = authed(admin).post(
        f"/api/v1/admin/direct-loans/{loan.id}/return",
        return_body(make_return_evidence(space, admin), qr_payload=qr.payload,
                    resolutions=[{"item_id": item.id, "returned": 0, "damaged": 1}]), format="json")
    assert closed.status_code == 200, closed.data
    loan.refresh_from_db()
    loan.request.refresh_from_db()
    assert (loan.status, loan.request.status) == ("returned", HardwareRequest.Status.CLOSED_WITH_ISSUE)
    product.refresh_from_db()
    counts = (product.available_quantity, product.issued_quantity, product.damaged_quantity)
    assert counts == (2, 0, 1)

    again = make_return_evidence(space, borrower)
    state_before = again.consumption_state
    scans, events, audits = QrScanEvent.objects.count(), ReturnEvent.objects.count(), AuditLog.objects.count()
    response = authed(borrower).post(
        reverse("hardware_requests:public-tool-return", kwargs={"makerspace_slug": space.slug}),
        {"payload": qr.payload, "evidence_id": again.pk, "remark": "Bringing it back"}, format="json")
    assert (response.status_code, response.data["code"]) == (409, "invalid_transition"), response.data
    product.refresh_from_db()
    loan.refresh_from_db()
    loan.request.refresh_from_db()
    again.refresh_from_db()
    assert (product.available_quantity, product.issued_quantity, product.damaged_quantity) == counts
    assert (loan.status, loan.request.status) == ("returned", HardwareRequest.Status.CLOSED_WITH_ISSUE)
    assert again.consumption_state == state_before
    assert (QrScanEvent.objects.count(), ReturnEvent.objects.count(), AuditLog.objects.count()) == (scans, events, audits)
