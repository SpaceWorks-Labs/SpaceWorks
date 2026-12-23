"""persona-fx-lending-r3 F3 (decision 2177): staff take back a self-checkout loan through the direct-loan return.

Same rules as a direct handout: a staff-uploaded RETURN photo and a remark, RETURN_REQUEST in the loan's space and
the borrower's unit scope, and the request's return audit row names the staff actor.
"""

import pytest
from django.test import override_settings

from apps.audit.constants import REQUEST_RETURNED_ACTION
from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan, ReturnEvent
from tests.return_helpers import make_return_evidence
from tests.test_admin_direct_loans import (
    _public_issue_evidence, allow_uploaded, authed, eligible_member, make_admin, make_product, make_qr, make_space,
    return_body,
)

pytestmark = pytest.mark.django_db


def _self_checkout(slug, monkeypatch):
    space = make_space(slug)
    staff = make_admin(space)
    member = eligible_member(space, "borrower-a", "Borrower A")
    product = make_product(space, public_self_checkout_enabled=True)
    qr = make_qr(space, product)
    allow_uploaded(monkeypatch)
    checkout = authed(member).post(f"/api/v1/public/{space.slug}/tools/checkout",
                                   {"payload": qr.payload, "evidence_id": _public_issue_evidence(space, member).id},
                                   format="json")
    assert checkout.status_code == 201
    return space, staff, qr, PublicToolLoan.objects.get(source=PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT)


def _return(user, loan, body):
    return authed(user).post(f"/api/v1/admin/direct-loans/{loan.id}/return", body, format="json")


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_staff_return_a_self_checkout_loan_with_photo_and_remark(monkeypatch):
    space, staff, qr, loan = _self_checkout("fxlr3-staff-return", monkeypatch)
    evidence = make_return_evidence(space, staff)
    response = _return(staff, loan, return_body(evidence, notes="Brought back by a friend.", qr_payload=qr.payload,
                                                loan=loan))
    assert response.status_code == 200, response.data
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.RETURNED
    assert loan.return_evidence_id == evidence.id and loan.return_notes.startswith("Brought back by a friend.")
    assert HardwareRequest.objects.get(pk=loan.request_id).status == HardwareRequest.Status.RETURNED
    assert ReturnEvent.objects.filter(request_id=loan.request_id, evidence=evidence, actor=staff).exists()
    assert AuditLog.objects.filter(action=REQUEST_RETURNED_ACTION, actor=staff, target_id=str(loan.request_id)).exists()


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_missing_remark_is_refused_and_nothing_changes(monkeypatch):
    space, staff, qr, loan = _self_checkout("fxlr3-no-remark", monkeypatch)
    response = _return(staff, loan, return_body(make_return_evidence(space, staff), notes="", qr_payload=qr.payload,
                                                loan=loan))
    assert response.status_code == 400
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT
    assert not ReturnEvent.objects.filter(request_id=loan.request_id).exists()


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_staff_of_another_space_and_a_member_without_return_request_are_refused(monkeypatch):
    space, staff, qr, loan = _self_checkout("fxlr3-scope", monkeypatch)
    other = make_space("fxlr3-scope-other")
    outsider = make_admin(other)
    body = return_body(make_return_evidence(space, staff), qr_payload=qr.payload, loan=loan)
    assert _return(outsider, loan, body).status_code == 404
    bystander = eligible_member(space, "member-b", "Member B")
    assert _return(bystander, loan, body).status_code in (403, 404)
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_the_handout_deep_link_resolves_a_checked_out_self_checkout_loan_for_staff_only(monkeypatch):
    space, staff, _qr, loan = _self_checkout("fxlr3-deep-link", monkeypatch)
    url = f"/api/v1/admin/makerspace/{space.id}/direct-loans"
    one = authed(staff).get(f"{url}?id={loan.id}")
    assert one.status_code == 200
    assert [row["id"] for row in one.data["results"]] == [loan.id]
    assert one.data["results"][0]["source"] == PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT
    # The plain list stays direct handouts only.
    listed = authed(staff).get(f"{url}?status=checked_out")
    assert loan.id not in [row["id"] for row in listed.data["results"]]
    outsider = make_admin(make_space("fxlr3-deep-link-other"))
    assert authed(outsider).get(f"{url}?id={loan.id}").status_code in (403, 404)
