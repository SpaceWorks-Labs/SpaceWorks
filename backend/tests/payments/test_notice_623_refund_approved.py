"""Decision 623: `refund_request_approved` is sent only after the money is really on its way.

An online refund waits for the provider: a refusal sends the payer nothing (staff get
`refund_approval_failed`), an unknown outcome stays silent until the provider's webhook settles it,
and every settlement replay or retried approval of the same refund is idempotent.
"""

import pytest

from apps.payments.models import Refund, RefundCase
from apps.payments.services_refunds import settle_refund
from tests.payments.notice_proofs_d15_pay_helpers import (  # noqa: F401
    CASE_SOURCE, envelopes, inline_notices, member_rows, second_staff, staff_rows,
)
from tests.payments.test_notice_proofs_d15_refunds import approve, due_case
from tests.payments.test_refunds import stripe_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def online_case(slug, monkeypatch, responses):
    space, staff = stripe_space(slug, monkeypatch, responses)
    second = second_staff(space, slug)
    case = due_case(space, slug, status="paid_online", provider="stripe", stripe_payment_intent_id=f"pi_{slug}")
    return space, staff, second, case


def test_a_provider_refusal_sends_no_approved_notice_and_the_accepted_retry_sends_exactly_one(
        monkeypatch, django_capture_on_commit_callbacks):
    space, staff, second, case = online_case(
        "n623-refuse", monkeypatch, [RuntimeError("card network down"), {"id": "re_ok", "status": "succeeded"}])
    with django_capture_on_commit_callbacks(execute=True):
        assert approve(staff, case, {}).status_code == 200
    assert RefundCase.objects.get(pk=case.pk).status == "approval_failed"
    assert envelopes(space, "refund_request_approved") == []
    failed = staff_rows(CASE_SOURCE, case, staff, second)
    assert envelopes(space, "refund_approval_failed") == failed
    with django_capture_on_commit_callbacks(execute=True):
        assert approve(staff, case, {"amount": "20.00"}).status_code == 200
    assert RefundCase.objects.get(pk=case.pk).status == "approved"
    expected = member_rows(CASE_SOURCE, case, case.payment.member)
    assert envelopes(space, "refund_request_approved") == expected
    assert envelopes(space, "refund_approval_failed") == failed
    refund = RefundCase.objects.get(pk=case.pk).refund
    assert refund.status == Refund.Status.SUCCEEDED
    with django_capture_on_commit_callbacks(execute=True):
        settle_refund(refund, external_refund_id="re_ok", status=Refund.Status.SUCCEEDED, actor=None)  # webhook replay
        again = approve(staff, case, {"amount": "20.00"})  # a closed case refuses a second approval
    assert again.status_code == 409 and again.data["code"] == "refund_case_closed"
    assert envelopes(space, "refund_request_approved") == expected


def test_an_unknown_provider_outcome_stays_silent_until_the_webhook_settles_and_a_replay_adds_none(
        monkeypatch, django_capture_on_commit_callbacks):
    space, staff, _second, case = online_case("n623-unknown", monkeypatch, [TimeoutError("read timed out")])
    with django_capture_on_commit_callbacks(execute=True):
        assert approve(staff, case, {}).status_code == 200
    refund = RefundCase.objects.get(pk=case.pk).refund
    assert refund.status == Refund.Status.PENDING
    assert envelopes(space, "refund_request_approved") == []
    assert envelopes(space, "refund_approval_failed") == []
    with django_capture_on_commit_callbacks(execute=True):
        settle_refund(refund, external_refund_id="re_late", status=Refund.Status.SUCCEEDED, actor=None)
    expected = member_rows(CASE_SOURCE, case, case.payment.member)
    assert envelopes(space, "refund_request_approved") == expected
    with django_capture_on_commit_callbacks(execute=True):
        settle_refund(refund, external_refund_id="re_late", status=Refund.Status.SUCCEEDED, actor=None)
    assert envelopes(space, "refund_request_approved") == expected


def test_a_webhook_refusal_after_an_unknown_outcome_sends_staff_the_failure_and_the_payer_nothing(
        monkeypatch, django_capture_on_commit_callbacks):
    space, staff, second, case = online_case("n623-late-fail", monkeypatch, [TimeoutError("read timed out")])
    with django_capture_on_commit_callbacks(execute=True):
        assert approve(staff, case, {}).status_code == 200
    refund = RefundCase.objects.get(pk=case.pk).refund
    with django_capture_on_commit_callbacks(execute=True):
        settle_refund(refund, external_refund_id=None, status=Refund.Status.FAILED, actor=None)
    assert RefundCase.objects.get(pk=case.pk).status == "approval_failed"
    assert envelopes(space, "refund_request_approved") == []
    assert envelopes(space, "refund_approval_failed") == staff_rows(CASE_SOURCE, case, staff, second)
