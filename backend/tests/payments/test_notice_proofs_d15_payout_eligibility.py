"""D15 (decision 620): the payee hears when their payout is held, released or re-evaluated, once per change."""
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.integrations.models import NotificationPreference
from apps.integrations.models_contract import NotificationEnvelope
from apps.payments.event_payouts import eligibility_workflow
from apps.payments.event_payouts.errors import PayoutError
from apps.payments.event_payouts.obligation_models import EventPayoutObligation
from apps.payments.event_payouts.worker_boundary import locked_obligation
from tests.payments.event_payouts.conftest import finance_bundle, request_for  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications]


def notices(b, event):
    return NotificationEnvelope.objects.filter(
        makerspace=b.space, source_kind="finance.event_payout", source_id=str(b.obligation.pk), event=event)


def test_payout_hold_and_eligibility_publication_notify_the_payee_once_and_a_refused_change_none(finance_bundle, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    b = finance_bundle
    b.owner.email_verified_at = timezone.now()
    b.owner.save(update_fields=["email_verified_at"])
    b.space.enabled_modules = ["email", "staff_admin"]
    b.space.save(update_fields=["enabled_modules"])
    NotificationPreference.objects.create(makerspace=b.space, feature="payments", channel="email", enabled=True)
    row = EventPayoutObligation.objects.get(pk=b.obligation.pk)
    data = {"operation_id": uuid4(), "expected_version": row.version, "eligibility_revision": row.eligibility_revision,
            "kind": "retention", "reason_code": "legal_review", "hold_until": timezone.now() + timedelta(days=30),
            "evidence_refs": []}
    eligibility_workflow.hold(request=request_for(b.actor, data), obligation_id=row.pk, data=data)
    assert notices(b, "event_payout.held").count() == 1
    assert list(notices(b, "event_payout.held").values_list("recipient_id", flat=True)) == [b.owner.pk]
    # A replay of the same command and a stale-version command are no-ops that notify nobody.
    eligibility_workflow.hold(request=request_for(b.actor, data), obligation_id=row.pk, data=data)
    stale = {**data, "operation_id": uuid4()}
    with pytest.raises(PayoutError):
        eligibility_workflow.hold(request=request_for(b.actor, stale), obligation_id=row.pk, data=stale)
    assert notices(b, "event_payout.held").count() == 1
    # Evidence turns the payout ineligible: it ENTERS a hold, so the payee is told once ...
    b.facts = replace(b.facts, attendance_eligible=False)
    with locked_obligation(b.obligation.pk) as locked:
        revision = locked.eligibility_revision + 1
        eligibility_workflow.publish_locked(locked, evidence_revision=revision, evidence=b.facts.as_dict(),
            eligible=False, reason_code="attendance_corrected", actor=b.actor)
    assert notices(b, "event_payout.held").count() == 2
    # ... a replay of the same evidence revision changes nothing and notifies nobody ...
    with locked_obligation(b.obligation.pk) as locked:
        eligibility_workflow.publish_locked(locked, evidence_revision=revision, evidence=b.facts.as_dict(),
            eligible=False, reason_code="attendance_corrected", actor=b.actor)
    assert notices(b, "event_payout.held").count() == 2
    assert notices(b, "event_payout.hold_released").count() == 0
    # ... and fresh eligible evidence LEAVES the hold, which the payee is told about once.
    b.facts = replace(b.facts, attendance_eligible=True)
    with locked_obligation(b.obligation.pk) as locked:
        eligibility_workflow.publish_locked(locked, evidence_revision=locked.eligibility_revision + 1,
            evidence=b.facts.as_dict(), eligible=True, reason_code="fresh_venue_scan", actor=b.actor)
    assert notices(b, "event_payout.hold_released").count() == 1
    assert notices(b, "event_payout.held").count() == 2
