"""D15 notice proofs, refund-case side: staff hear about new cases, the payer hears the decision.

One test per catalogue event key. Each drives the real producer seam (service or admin route),
then asserts the exact envelope rows and that a refused or replayed transition adds none.
"""

import pytest

from apps.payments.exceptions_refunds import RefundCaseConflict, RefundNotAllowed
from apps.payments.models import RefundCase
from apps.payments.services_refund_cases import open_due_case, request_refund
from tests.payments.notice_proofs_d15_pay_helpers import (  # noqa: F401
    CASE_SOURCE, envelopes, inline_notices, member_rows, second_staff, staff_rows,
)
from tests.payments.refund_case_helpers import (
    base, charge, member, paid_event, receipt_payload, registration, space_with_currency,
)
from tests.payments.test_refunds import stripe_space
from tests.return_helpers import authenticated_client, make_member

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def due_case(space, slug, status="paid_offline", **extra):
    user = member(f"{slug}-m", space)
    payment = charge(space, user, subject_id=registration(paid_event(space), user).pk, status=status, **extra)
    return open_due_case(payment, reason_code="event_cancelled", actor=None)


def approve(actor, case, body):
    return authenticated_client(actor).post(f"{base(case.payment.makerspace)}/refund-cases/{case.pk}/approve",
                                            body, format="json")


def decline(actor, case, note="Refund by bank transfer later"):
    return authenticated_client(actor).post(f"{base(case.payment.makerspace)}/refund-cases/{case.pk}/decline",
                                            {"note": note}, format="json")


def test_refund_due_opened_reaches_exact_staff_once_and_a_repeated_assessment_none():
    space = space_with_currency("npd-due")
    staff = make_member("npd-due-sm", space)
    second = second_staff(space, "npd-due")
    case = due_case(space, "npd-due")
    expected = staff_rows(CASE_SOURCE, case, staff, second)
    assert envelopes(space, "refund_due_opened") == expected
    assert open_due_case(case.payment, reason_code="event_cancelled", actor=None) is None
    assert RefundCase.objects.count() == 1
    assert envelopes(space, "refund_due_opened") == expected
    assert envelopes(space, "refund_request_received") == []


def test_refund_request_received_reaches_exact_staff_once_and_a_refused_request_none():
    space = space_with_currency("npd-ask")
    staff = make_member("npd-ask-sm", space)
    second = second_staff(space, "npd-ask")
    payer, stranger = member("npd-ask-payer", space), member("npd-ask-other", space)
    payment = charge(space, payer, subject_id=registration(paid_event(space), payer).pk)
    case = request_refund(payment, member=payer, reason="Cannot come")
    expected = staff_rows(CASE_SOURCE, case, staff, second)
    assert envelopes(space, "refund_request_received") == expected
    with pytest.raises(RefundCaseConflict) as again:
        request_refund(payment, member=payer, reason="Still cannot come")
    assert again.value.detail["code"] == "refund_request_exists"
    with pytest.raises(RefundNotAllowed) as foreign:
        request_refund(payment, member=stranger, reason="Not my charge")
    assert foreign.value.detail["code"] == "refund_request_not_allowed"
    assert RefundCase.objects.count() == 1
    assert envelopes(space, "refund_request_received") == expected
    assert envelopes(space, "refund_due_opened") == []


def test_refund_request_approved_tells_only_the_payer_once_and_a_second_decision_none():
    space = space_with_currency("npd-ok")
    staff = make_member("npd-ok-sm", space)
    second_staff(space, "npd-ok")
    case = due_case(space, "npd-ok")
    payer = case.payment.member
    done = approve(staff, case, {"amount": "12.00", "note": "Event off", "receipt": receipt_payload()})
    assert done.status_code == 200, done.data
    expected = member_rows(CASE_SOURCE, case, payer)
    assert envelopes(space, "refund_request_approved") == expected
    assert envelopes(space, "refund_request_declined") == []
    again = approve(staff, case, {"receipt": receipt_payload()})
    assert again.status_code == 409 and again.data["code"] == "refund_case_closed"
    flipped = decline(staff, case)
    assert flipped.status_code == 409 and flipped.data["code"] == "refund_case_closed"
    assert envelopes(space, "refund_request_approved") == expected
    assert envelopes(space, "refund_request_declined") == []


def test_refund_request_declined_tells_only_the_payer_once_and_a_second_decision_none():
    space = space_with_currency("npd-no")
    staff = make_member("npd-no-sm", space)
    second_staff(space, "npd-no")
    case = due_case(space, "npd-no")
    payer = case.payment.member
    done = decline(staff, case)
    assert done.status_code == 200 and done.data["status"] == "declined"
    expected = member_rows(CASE_SOURCE, case, payer)
    assert envelopes(space, "refund_request_declined") == expected
    assert envelopes(space, "refund_request_approved") == []
    again = decline(staff, case, note="Second try")
    assert again.status_code == 409 and again.data["code"] == "refund_case_closed"
    flipped = approve(staff, case, {"receipt": receipt_payload()})
    assert flipped.status_code == 409 and flipped.data["code"] == "refund_case_closed"
    assert envelopes(space, "refund_request_declined") == expected
    assert envelopes(space, "refund_request_approved") == []


def test_refund_approval_failed_reaches_exact_staff_once_and_the_successful_retry_none(
        monkeypatch, django_capture_on_commit_callbacks):
    space, staff = stripe_space("npd-fail", monkeypatch, [RuntimeError("card network down"),
                                                        {"id": "re_ok", "status": "succeeded"}])
    second = second_staff(space, "npd-fail")
    case = due_case(space, "npd-fail", status="paid_online", provider="stripe", stripe_payment_intent_id="pi_npd")
    assert envelopes(space, "refund_approval_failed") == []
    with django_capture_on_commit_callbacks(execute=True):
        assert approve(staff, case, {}).status_code == 200
    assert RefundCase.objects.get(pk=case.pk).status == "approval_failed"
    expected = staff_rows(CASE_SOURCE, case, staff, second)
    assert envelopes(space, "refund_approval_failed") == expected
    with django_capture_on_commit_callbacks(execute=True):
        assert approve(staff, case, {"amount": "20.00"}).status_code == 200
    assert RefundCase.objects.get(pk=case.pk).status == "approved"
    assert envelopes(space, "refund_approval_failed") == expected
