"""Decision 2220: an e-mailed borrowing code is used up only when the loan or request goes through."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounts.models import EmailVerificationChallenge
from apps.boxes.models import QrCode
from apps.hardware_requests import contact_identity
from apps.hardware_requests.contact_identity import confirm_contact
from apps.hardware_requests.contact_verification import spend_code
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.hardware_requests.self_checkout_issue import checkout_tool
from apps.hardware_requests.self_checkout_returns import return_tool
from apps.hardware_requests.workflow_errors import InvalidTransition
from tests.hardware_requests.test_overdue_block_fx_lending import _code, _contact_world, _identity
from tests.return_helpers import make_issue_evidence, make_product, make_return_evidence

pytestmark = pytest.mark.django_db

EMAIL = "c@example.org"


def _qr(space, name):
    product = make_product(space, name=name, public_self_checkout_enabled=True)
    return QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)


def _take(space, principal, qr, identity):
    return checkout_tool(space, principal, qr.payload,
                         evidence_id=make_issue_evidence(space, principal).pk, contact=identity)


def test_a_refused_checkout_leaves_the_code_valid_and_a_loan_uses_it_up(monkeypatch):
    space, principal, _ = _contact_world(monkeypatch)
    taken, free, third = _qr(space, "Taken"), _qr(space, "Free"), _qr(space, "Third")
    _take(space, principal, taken, _identity(space, "b@example.org"))
    identity = _identity(space, EMAIL)
    proof = {"contact_email": EMAIL, "email_code": "123456", "contact_name": "Borrower",
             "contact_phone": "+15550101010"}
    with pytest.raises(InvalidTransition):
        _take(space, principal, taken, identity)

    assert _take(space, principal, free, confirm_contact(space, proof)).status == PublicToolLoan.Status.CHECKED_OUT

    with pytest.raises(ValidationError):
        confirm_contact(space, proof)
    with pytest.raises(ValidationError):  # an identity checked before the spend cannot spend it again
        _take(space, principal, third, identity)
    assert not PublicToolLoan.objects.filter(qr_code=third).exists()


def test_wrong_codes_still_end_a_code_that_a_refusal_left_valid(monkeypatch):
    space, principal, _ = _contact_world(monkeypatch)
    taken = _qr(space, "Taken")
    _take(space, principal, taken, _identity(space, "b@example.org"))
    proof = _code(space, EMAIL)
    with pytest.raises(InvalidTransition):
        _take(space, principal, taken, confirm_contact(space, proof))
    for _ in range(5):
        with pytest.raises(ValidationError):
            confirm_contact(space, {**proof, "email_code": "000000"})

    with pytest.raises(ValidationError):
        confirm_contact(space, proof)


def test_a_refused_return_leaves_the_code_valid(monkeypatch):
    space, principal, _ = _contact_world(monkeypatch)
    out, never_lent = _qr(space, "Out"), _qr(space, "Never lent")
    _take(space, principal, out, _identity(space, EMAIL))
    identity = _identity(space, EMAIL)

    def give_back(qr):
        return return_tool(space, principal, qr.payload, remark="Back", contact=identity,
                           evidence_id=make_return_evidence(space, principal).pk)

    with pytest.raises(InvalidTransition):
        give_back(never_lent)
    assert EmailVerificationChallenge.objects.get(pk=identity.challenge_id).consumed_at is None
    assert give_back(out).status == PublicToolLoan.Status.RETURNED
    assert EmailVerificationChallenge.objects.get(pk=identity.challenge_id).consumed_at is not None


def test_a_refused_request_leaves_the_code_valid(monkeypatch):
    space, _, product = _contact_world(monkeypatch)
    url = f"/api/v1/public/{space.slug}/requests"
    body = {"items": [{"product_id": product.pk, "quantity": 1}], "requested_for": "A project",
            **_code(space, "a@example.org")}

    overdue = APIClient().post(url, body, format="json")  # refused after the code was found right

    assert overdue.status_code == 403, overdue.data
    assert EmailVerificationChallenge.objects.order_by("-pk").first().consumed_at is None

    body = {**body, **_code(space, EMAIL)}
    first = APIClient().post(url, body, format="json")
    again = APIClient().post(url, body, format="json")

    assert first.status_code == 201, first.data
    assert again.status_code == 400 and "email_code" in again.data
    assert HardwareRequest.objects.filter(makerspace=space, requested_for="A project").count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_uses_of_one_code_give_one_loan(monkeypatch):
    space, principal, _ = _contact_world(monkeypatch)
    proof = _code(space, EMAIL)
    attempts = [(_qr(space, name), confirm_contact(space, proof), make_issue_evidence(space, principal).pk)
                for name in ("First", "Second")]

    def attempt(row):
        qr, identity, evidence_id = row
        try:
            checkout_tool(space, principal, qr.payload, evidence_id=evidence_id, contact=identity)
            return True
        except ValidationError:
            return False
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(attempt, attempts))

    assert results == [False, True]
    assert PublicToolLoan.objects.filter(makerspace=space, qr_code__in=[qr for qr, _, _ in attempts]).count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_submits_with_one_code_give_201_and_400(monkeypatch):
    space, _, product = _contact_world(monkeypatch)
    url = f"/api/v1/public/{space.slug}/requests"
    body = {"items": [{"product_id": product.pk, "quantity": 1}], "requested_for": "A double click",
            **_code(space, EMAIL)}
    both_checked = Barrier(2, timeout=30)
    real = contact_identity.check_code

    def check_then_wait(*args):
        challenge = real(*args)
        both_checked.wait()  # both have passed the check before either spends
        return challenge

    monkeypatch.setattr(contact_identity, "check_code", check_then_wait)

    def submit(_):
        try:
            return APIClient().post(url, body, format="json").status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(submit, range(2)))

    assert statuses == [201, 400]
    assert HardwareRequest.objects.filter(makerspace=space, requested_for="A double click").count() == 1


def test_spending_an_unknown_code_is_refused():
    with pytest.raises(ValidationError):
        spend_code(0)
