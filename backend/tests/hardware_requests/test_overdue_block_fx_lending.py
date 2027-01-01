"""persona-fx-lending F4 (decision 2130): a loan overdue by N days pauses new loans in that space only."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import EmailVerificationChallenge
from apps.accounts.services_registration import _digest
from apps.boxes.models import QrCode
from apps.evidence.storage import EvidenceValidationResult
from apps.hardware_requests import workflow
from apps.hardware_requests.contact_identity import confirm_contact
from apps.hardware_requests.contact_verification import email_key
from apps.hardware_requests.loan_eligibility import OverdueLoanBlock, require_loan_eligible, require_no_overdue_block
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.hardware_requests.self_checkout_issue import checkout_tool
from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.hardware_requests.test_handover_mutation_pins_0120 import issuable
from tests.return_helpers import make_issue_evidence, make_issued_request, make_product, make_space, make_user

pytestmark = pytest.mark.django_db


def _overdue(space, days):
    staff = make_user(f"staff-{space.slug}")
    request = make_issued_request(space, staff, [(make_product(space), 1)])
    request.return_due_at = timezone.now() - timedelta(days=days)
    request.save(update_fields=["return_due_at"])
    return request.requester


def test_a_loan_fifteen_days_overdue_blocks_new_loans_when_the_limit_is_fourteen():
    space = make_space("overdue-block")
    borrower = _overdue(space, 15)
    MakerspaceLoanPolicy.objects.create(makerspace=space, block_new_loans_after_overdue_days=14)
    with pytest.raises(OverdueLoanBlock) as refused:
        require_loan_eligible(borrower, space)
    assert refused.value.detail["code"] == "overdue_block"


def test_off_by_default_and_for_new_rows():
    space = make_space("overdue-off")
    borrower = _overdue(space, 400)
    require_loan_eligible(borrower, space)  # no policy row: legacy behaviour
    assert MakerspaceLoanPolicy.objects.create(makerspace=space).block_new_loans_after_overdue_days == 0
    require_loan_eligible(borrower, space)


def test_another_space_is_unaffected():
    home, other = make_space("overdue-home"), make_space("overdue-other")
    borrower = _overdue(home, 30)
    MakerspaceLoanPolicy.objects.create(makerspace=other, block_new_loans_after_overdue_days=14)
    require_loan_eligible(borrower, other)


def test_less_overdue_than_the_limit_is_allowed():
    space = make_space("overdue-short")
    borrower = _overdue(space, 3)
    MakerspaceLoanPolicy.objects.create(makerspace=space, block_new_loans_after_overdue_days=14)
    require_loan_eligible(borrower, space)


def _contact_world(monkeypatch, days_overdue=30):
    """A space without member accounts where `a@example.org` already holds a long-overdue self-checkout."""
    space, _, _, product, issue, _ = handout_world(False, monkeypatch)
    space.enabled_modules = [key for key in space.enabled_modules if key not in {"membership", "member_accounts"}]
    space.save(update_fields=["enabled_modules"])
    MakerspaceLoanPolicy.objects.update_or_create(makerspace=space, defaults={"block_new_loans_after_overdue_days": 14})
    principal = get_or_create_anonymous_requester(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    loan = checkout_tool(space, principal, qr.payload, evidence_id=make_issue_evidence(space, principal).pk,
                         contact=_identity(space, "a@example.org"))
    past = timezone.now() - timedelta(days=days_overdue)
    PublicToolLoan.objects.filter(pk=loan.pk).update(due_at=past)
    HardwareRequest.objects.filter(pk=loan.request_id).update(return_due_at=past)
    return space, principal, product


def _code(space, email):
    EmailVerificationChallenge.objects.create(
        user=get_or_create_anonymous_requester(space), email=email_key(space, email), code_digest=_digest("123456"),
        expires_at=timezone.now() + timedelta(minutes=5), last_sent_at=timezone.now())
    return {"contact_email": email, "email_code": "123456", "contact_name": "Borrower",
            "contact_phone": "+15550101010"}


def _identity(space, email):
    return confirm_contact(space, _code(space, email))


def test_an_account_less_borrower_with_an_overdue_loan_cannot_take_a_second_tool(monkeypatch):
    """B19 F2: matched on the confirmed email's key, never on the shared anonymous account."""
    space, principal, _ = _contact_world(monkeypatch)
    second = make_product(space, name="Second tool", public_self_checkout_enabled=True)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=second.pk)
    with pytest.raises(OverdueLoanBlock):
        checkout_tool(space, principal, qr.payload, evidence_id=make_issue_evidence(space, principal).pk,
                      contact=_identity(space, "a@example.org"))
    second.refresh_from_db()
    assert second.issued_quantity == 0
    require_no_overdue_block(principal, space)  # the shared principal is nobody in particular
    loan = checkout_tool(space, principal, qr.payload, evidence_id=make_issue_evidence(space, principal).pk,
                         contact=_identity(space, "b@example.org"))
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT


def test_the_contact_submit_refuses_only_after_the_code_is_confirmed(monkeypatch):
    space, _, product = _contact_world(monkeypatch)
    url = f"/api/v1/public/{space.slug}/requests"
    body = {"items": [{"product_id": product.pk, "quantity": 1}], "requested_for": "A project",
            **_code(space, "a@example.org")}
    wrong = APIClient().post(url, {**body, "email_code": "000000"}, format="json")
    assert wrong.status_code == 400, wrong.data  # an unverified address learns nothing about its loans
    refused = APIClient().post(url, body, format="json")
    assert refused.status_code == 403, refused.data
    assert refused.data["code"] == "overdue_block"
    assert HardwareRequest.objects.filter(makerspace=space).count() == 1


def test_an_accepted_request_is_not_issued_to_a_borrower_who_is_now_overdue(monkeypatch):
    """B19 F3: the block is re-checked at issue; status and stock stay put."""
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda photo, limit: EvidenceValidationResult(size=77, content_type="image/png"))
    space, staff, product, box, request, evidence = issuable("overdue-at-issue")
    MakerspaceLoanPolicy.objects.update_or_create(makerspace=space, defaults={"block_new_loans_after_overdue_days": 14})
    older = make_issued_request(space, staff, [(make_product(space, name="Old loan"), 1)])
    HardwareRequest.objects.filter(pk=older.pk).update(
        requester=request.requester, return_due_at=timezone.now() - timedelta(days=15))
    product.refresh_from_db()
    before = (product.available_quantity, product.reserved_quantity, product.issued_quantity)
    with pytest.raises(OverdueLoanBlock):
        workflow.issue_request(staff, request, evidence.pk, "ok")
    request.refresh_from_db()
    product.refresh_from_db()
    assert request.status == HardwareRequest.Status.ACCEPTED
    assert (product.available_quantity, product.reserved_quantity, product.issued_quantity) == before
    HardwareRequest.objects.filter(pk=older.pk).update(return_due_at=timezone.now() + timedelta(days=1))
    workflow.issue_request(staff, request, evidence.pk, "ok")  # nothing but the overdue loan stood in the way
    request.refresh_from_db()
    assert request.status == HardwareRequest.Status.ISSUED


def test_staff_cannot_hand_a_tool_directly_to_a_borrower_who_is_overdue(monkeypatch):
    space, client, borrower, product, evidence, _ = handout_world(False, monkeypatch)
    MakerspaceLoanPolicy.objects.update_or_create(makerspace=space, defaults={"block_new_loans_after_overdue_days": 14})
    older = make_issued_request(space, borrower, [(make_product(space, name="Old loan"), 1)])
    HardwareRequest.objects.filter(pk=older.pk).update(
        requester=borrower, return_due_at=timezone.now() - timedelta(days=15))

    def hand_out():
        return client.post(reverse("hardware_requests:direct-loans", args=[space.pk]), {
            "borrower_id": borrower.pk, "evidence_id": evidence.pk,
            "items": [{"product_id": product.pk, "quantity": 1}]}, format="json")

    refused = hand_out()
    assert (refused.status_code, refused.data["code"]) == (403, "overdue_block"), refused.data
    product.refresh_from_db()
    assert product.issued_quantity == 0 and not PublicToolLoan.objects.filter(makerspace=space).exists()
    HardwareRequest.objects.filter(pk=older.pk).update(return_due_at=timezone.now() + timedelta(days=1))
    allowed = hand_out()  # nothing but the overdue loan stood in the way
    assert allowed.status_code == 201, allowed.data
