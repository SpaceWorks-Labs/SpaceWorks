"""persona-fx-lending-r4 (decision 2177): staff reach and return a self-checkout loan, and never twice.

F3: the Direct handouts `?id=` link resolves a checked-out self-checkout loan staff may return even after the space
turned `inventory.self_checkout` off, as the return route does; the plain list keeps its feature refusal.
Suspicion: a staff return of a loan the borrower already returned is a 409 that writes nothing.
"""

import pytest
from django.test import override_settings

from apps.audit.models import AuditLog
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.models import PublicToolLoan, ReturnEvent
from tests.return_helpers import make_return_evidence
from tests.test_admin_direct_loans import (
    _public_issue_evidence, allow_uploaded, authed, eligible_member, make_admin, make_product, make_qr, make_space,
    return_body,
)

pytestmark = pytest.mark.django_db


def _self_checkout(slug, monkeypatch):
    space = make_space(slug)
    staff = make_admin(space)
    member = eligible_member(space, "borrower-r4", "Borrower R4")
    product = make_product(space, public_self_checkout_enabled=True)
    qr = make_qr(space, product)
    allow_uploaded(monkeypatch)
    checkout = authed(member).post(f"/api/v1/public/{space.slug}/tools/checkout",
                                   {"payload": qr.payload, "evidence_id": _public_issue_evidence(space, member).id},
                                   format="json")
    assert checkout.status_code == 201, checkout.data
    return space, staff, member, qr, PublicToolLoan.objects.get(source=PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT)


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_the_deep_link_resolves_a_self_checkout_loan_with_self_checkout_off(monkeypatch):
    space, staff, _member, _qr, loan = _self_checkout("fxlr4-deep-link-off", monkeypatch)
    space.enabled_features = [key for key in space.enabled_features if key != "inventory.self_checkout"]
    space.save(update_fields=["enabled_features"])
    url = f"/api/v1/admin/makerspace/{space.id}/direct-loans"
    one = authed(staff).get(f"{url}?id={loan.id}")
    assert one.status_code == 200, one.data
    assert [row["id"] for row in one.data["results"]] == [loan.id]
    # The plain list keeps the feature refusal: no checked-out direct handout is in scope.
    assert authed(staff).get(f"{url}?status=checked_out").status_code in (403, 404)
    outsider = make_admin(make_space("fxlr4-deep-link-off-other"))
    assert authed(outsider).get(f"{url}?id={loan.id}").status_code in (403, 404)


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_staff_return_of_a_loan_the_borrower_already_returned_is_409_and_writes_nothing(monkeypatch):
    space, staff, member, qr, loan = _self_checkout("fxlr4-already-returned", monkeypatch)
    staff_evidence = make_return_evidence(space, staff)
    # Built while the loan is out, so the resolutions name its units and the body passes validation.
    body = return_body(staff_evidence, notes="Brought back by a friend.", qr_payload=qr.payload, loan=loan)
    borrower = authed(member).post(f"/api/v1/public/{space.slug}/tools/return",
                                   {"payload": qr.payload, "evidence_id": make_return_evidence(space, member).id,
                                    "remark": "Returned at the desk."}, format="json")
    assert borrower.status_code == 200, borrower.data
    loan.refresh_from_db()
    returned = (loan.status, loan.return_evidence_id, loan.return_notes, loan.returned_at)
    events, audits = ReturnEvent.objects.count(), AuditLog.objects.count()
    staff_photo = EvidencePhoto.objects.values().get(pk=staff_evidence.pk)

    response = authed(staff).post(f"/api/v1/admin/direct-loans/{loan.id}/return", body, format="json")

    assert response.status_code == 409, response.data
    loan.refresh_from_db()
    assert (loan.status, loan.return_evidence_id, loan.return_notes, loan.returned_at) == returned
    assert ReturnEvent.objects.count() == events
    assert AuditLog.objects.count() == audits
    assert EvidencePhoto.objects.values().get(pk=staff_evidence.pk) == staff_photo
