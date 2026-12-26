"""persona-fx-events F9: a cancellation that opens a refund case tells the payer, without an amount.

The DB-free tests pin the routing (which reasons reach the payer, one notice per case, no amount in the
subject or the default wording). The PostgreSQL test drives the real producer seam (`open_due_case`).
"""

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.payments import notifications_refund_cases as notices
from apps.payments import services_refund_cases

EVENT = "refund_case_opened_member"


def _case(reason_code="event_cancelled", **extra):
    payment = SimpleNamespace(pk=7, currency="usd", member_id=3, makerspace_id=1, subject_type="event_registration",
                              subject_id=11, subject_label="Laser induction")
    return SimpleNamespace(pk=5, reason_code=reason_code, status="open", payment=payment, due_amount=Decimal("19.50"),
                           approved_amount=None, decided_at=None, refund_id=None, requested_by_id=None, **extra)


@pytest.mark.parametrize("reason", ["event_cancelled", "registration_cancelled"])
def test_a_cancellation_case_tells_the_payer(monkeypatch, reason):
    sent = []
    monkeypatch.setattr(notices, "notify_refund_case", lambda case, event: sent.append(event))
    notices.notify_member_case_opened(_case(reason))
    assert sent == [EVENT]


@pytest.mark.parametrize("reason", ["staff_cancelled", "member_request", "capture_flagged", "fee_waived", "price_drop"])
def test_other_reasons_stay_staff_only(monkeypatch, reason):
    sent = []
    monkeypatch.setattr(notices, "notify_refund_case", lambda case, event: sent.append(event))
    notices.notify_member_case_opened(_case(reason))
    assert sent == []


def test_opening_a_due_case_sends_the_staff_notice_and_then_the_payer_notice(monkeypatch):
    sent = []
    monkeypatch.setattr(notices, "notify_refund_case", lambda case, event: sent.append(event))
    services_refund_cases._notify(_case(), "refund_due_opened")
    assert sent == ["refund_due_opened", EVENT]
    sent.clear()
    services_refund_cases._notify(_case(), "refund_request_received")
    assert sent == ["refund_request_received"]


def test_a_cancellation_that_joins_a_price_drop_case_tells_the_payer(monkeypatch):
    sent = []
    monkeypatch.setattr(notices, "notify_refund_case", lambda case, event: sent.append(event))
    services_refund_cases._notify(_case("price_drop"), "refund_due_opened", "registration_cancelled")
    assert sent == ["refund_due_opened", EVENT]


def test_the_payer_notice_is_a_member_event_with_one_revision_per_case():
    assert EVENT in notices.MEMBER_EVENTS and EVENT not in notices.STAFF_EVENTS
    case = _case()
    first = notices.case_revision(case, EVENT)
    case.due_amount = Decimal("39.00")  # a second share grows the case: not new news for the payer
    assert notices.case_revision(case, EVENT) == first


def test_the_payer_subject_names_the_charge_and_carries_no_amount():
    subject = {key: value for key, value in vars(notices._subject(_case(), "requester", EVENT)).items()
               if not key.startswith("_")}
    assert subject["name"] == "Laser induction"
    assert "amount" not in subject and "currency" not in subject
    assert "19.50" not in json.dumps(subject, default=str)
    # Every other payer notice keeps its amount.
    assert vars(notices._subject(_case(), "requester", "refund_request_declined"))["amount"] == "19.50"


def test_default_wording_promises_review_but_states_no_amount():
    from apps.integrations.email_templates_registry_research import REQUESTER_EVENTS, REQUESTER_EVENT_TEXT, build_entries
    assert EVENT in REQUESTER_EVENTS["payments"]
    entry = build_entries()[("payments", "requester", EVENT)]
    assert entry.default_text == REQUESTER_EVENT_TEXT[("payments", EVENT)]
    assert "will be reviewed for a refund" in entry.default_text and "staff will confirm the amount" in entry.default_text
    assert "amount }}" not in entry.default_text and "currency" not in entry.default_text
    assert {field["name"] for field in entry.fields} >= {"subject.name", "makerspace.name"}


@pytest.mark.django_db
def test_cancelling_a_paid_event_tells_each_payer_once_and_never_states_the_amount(settings, monkeypatch):
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.payments.models import RefundCase
    from apps.payments.services_refund_cases import open_due_case
    from tests.payments.notice_proofs_d15_pay_helpers import CASE_SOURCE, envelopes, member_rows
    from tests.payments.refund_case_helpers import charge, member, paid_event, registration, space_with_currency
    from tests.return_helpers import make_member

    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda envelope_id: None)
    space = space_with_currency("fx-f9")
    make_member("fx-f9-sm", space)
    event = paid_event(space)
    payers = [member(f"fx-f9-p{n}", space) for n in range(2)]
    cases = [open_due_case(charge(space, user, subject_id=registration(event, user).pk, status="paid_offline"),
                           reason_code="event_cancelled", actor=None) for user in payers]
    expected = sorted(row for case, user in zip(cases, payers) for row in member_rows(CASE_SOURCE, case, user))
    assert envelopes(space, "refund_case_opened_member") == expected
    # A repeated assessment opens nothing and tells nobody again.
    assert open_due_case(cases[0].payment, reason_code="event_cancelled", actor=None) is None
    assert envelopes(space, "refund_case_opened_member") == expected
    for row in NotificationEnvelope.objects.filter(event="refund_case_opened_member"):
        text = json.loads(row.message_body)["text"]
        assert "will be reviewed for a refund" in text
        assert str(cases[0].due_amount) not in text
    # A staff-raised reason stays staff-only.
    other = member("fx-f9-other", space)
    staff_case = open_due_case(charge(space, other, subject_id=registration(event, other).pk, status="paid_offline"),
                               reason_code=RefundCase.ReasonCode.STAFF_CANCELLED, actor=None)
    assert staff_case is None or not NotificationEnvelope.objects.filter(
        event="refund_case_opened_member", source_id=str(staff_case.pk)).exists()
