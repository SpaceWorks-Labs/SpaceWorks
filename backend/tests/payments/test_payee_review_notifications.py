from uuid import uuid4
import pytest
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_sources import source_eligible
from apps.payments.event_payouts import payee_workflow
from tests.payments.event_payouts.conftest import finance_bundle, request_for  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_payee_submission_reaches_exact_live_finance_reviewers_once(finance_bundle, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    settings.EVENT_PAYOUT_TENANT_POLICIES = {str(finance_bundle.space.pk): {"templates": [("IN", "cash", "cash", 1)]}}
    b = finance_bundle
    data = {"operation_id": uuid4(), "expected_version": b.obligation.version, "expected_payee_version": None,
        "country": "IN", "method": "cash", "template_key": "cash", "template_version": 1,
        "details": {"holder_name": "Private name"}, "disclosure_version": 1}
    request = request_for(b.owner, data)
    one = payee_workflow.put(request=request, obligation_id=b.obligation.pk, data=data)
    two = payee_workflow.put(request=request, obligation_id=b.obligation.pk, data=data)
    assert one == two
    rows = NotificationEnvelope.objects.filter(source_kind="finance.event_payout.review")
    assert list(rows.values_list("recipient_id", "event")) == [(b.actor.pk, "event_payout.payee_review_required")]
    row = rows.get()
    assert source_eligible(row) is True
    assert "Private name" not in row.message_body
    assert b.owner.pk != row.recipient_id
    b.actor.is_active = False
    b.actor.save(update_fields=["is_active"])
    assert source_eligible(row) is False
