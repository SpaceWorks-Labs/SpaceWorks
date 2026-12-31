"""Core reminders and a real detached cancellation survive optional domain removal."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.models import NotificationPreference
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_timing import NotificationTimingPolicy
from apps.integrations.notification_resolution import resolve as targets
from apps.operations.models_reminders import ReminderSchedule
from apps.payments.event_payouts import obligation_workflow
from apps.payments.event_payouts.reminders import discover, resolve, SOURCE_KEY
from tests.payments.event_payouts.conftest import finance_bundle, request_for  # noqa: F401
from tests.payments.event_payouts.test_cancel_unpaid import detach, cancel_data

pytestmark = pytest.mark.django_db(transaction=True)


def test_configured_core_reminder_and_detached_cancellation_keep_private_email_without_domain_or_inbox(finance_bundle, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    b = finance_bundle
    b.owner.email_verified_at = timezone.now()
    b.owner.save(update_fields=["email_verified_at"])
    b.space.enabled_modules = ["email", "staff_admin"]
    b.space.save(update_fields=["enabled_modules"])
    NotificationPreference.objects.create(makerspace=b.space, feature="payments", channel="email", enabled=True)
    policy = NotificationTimingPolicy.objects.create(makerspace=b.space,
        event_options={"event_payout.details_reminder": {"offsets": [3600]}})
    now = b.obligation.created_at + timedelta(seconds=3600)
    assert list(discover(b.space, now - timedelta(microseconds=1), 10, timezone.get_current_timezone())) == []
    subjects = list(discover(b.space, now, 10, timezone.get_current_timezone()))
    assert len(subjects) == 1
    assert subjects[0].offsets == (3600,)
    old = ReminderSchedule.objects.create(makerspace=b.space, source=SOURCE_KEY, subject=subjects[0].subject,
        kind=subjects[0].kind, offset_seconds=3600, due_at=subjects[0].due_at, remind_at=now)
    assert resolve(b.space, old, now).pk == b.obligation.pk
    policy.event_options = {"event_payout.details_reminder": {"offsets": []}}
    policy.save(update_fields=["event_options"])
    assert resolve(b.space, old, now) is None
    assert list(discover(b.space, now, 10, timezone.get_current_timezone())) == []
    detach(b)  # production retained-liability purge boundary, not a simulated module predicate
    data = cancel_data(b.obligation)
    request = request_for(b.actor, data)
    obligation_workflow.cancel_unpaid(request=request, obligation_id=b.obligation.pk, data=data)
    obligation_workflow.cancel_unpaid(request=request, obligation_id=b.obligation.pk, data=data)
    envelopes = NotificationEnvelope.objects.filter(source_kind="finance.event_payout",
        source_id=str(b.obligation.pk), event="event_payout.cancelled")
    assert envelopes.count() == 1
    envelope = envelopes.get()
    assert envelope.recipient_id == b.owner.pk
    assert [target.channel for target in targets(envelope)] == ["email"]
    assert envelope.deliveries.filter(channel="in_app").count() == 0
    assert "Private owner" not in envelope.message_body
    assert "private receipt" not in str(envelope.context)
    envelope.source_kind = "migration.history"
    envelope.save(update_fields=["source_kind"])
    assert targets(envelope) == []


def test_real_tombstone_boot_keeps_core_private_mail_and_refuses_imported_history(finance_bundle, settings):
    import json
    import os
    from pathlib import Path
    import subprocess
    import sys
    from django.db import connection, transaction
    from apps.payments.event_payouts.notices import enqueue_locked
    b = finance_bundle
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    b.owner.email_verified_at = timezone.now()
    b.owner.save(update_fields=["email_verified_at"])
    b.space.enabled_modules = ["email", "notifications", "events", "event_reimbursements", "staff_admin"]
    b.space.save(update_fields=["enabled_modules"])
    NotificationPreference.objects.create(makerspace=b.space, feature="payments", channel="email", enabled=True)
    with transaction.atomic():
        envelope = enqueue_locked(b.obligation, "approved")
    code = """
import json, os
from django.conf import settings
settings.DATABASES = {"default": json.loads(os.environ["NOTICE_TEST_DATABASE"])}
settings.PII_ENCRYPTION_ENABLED = False
import django
django.setup()
from apps.separability.registry import runtime_active
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_resolution import resolve
assert runtime_active("events") is False
assert runtime_active("notifications") is False
row = NotificationEnvelope.objects.get(pk=int(os.environ["NOTICE_ENVELOPE_ID"]))
assert [target.channel for target in resolve(row)] == ["email"]
assert row.deliveries.filter(channel="in_app").count() == 0
row.source_kind = "migration.history"
row.save(update_fields=["source_kind"])
assert resolve(row) == []
print("core-mail-only; history-inert")
"""
    env = {**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings", "TOMBSTONED_APPS": "events,notifications",
           "NOTICE_TEST_DATABASE": json.dumps(connection.settings_dict, default=str), "NOTICE_ENVELOPE_ID": str(envelope.pk)}
    result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[2],
                            env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().endswith("core-mail-only; history-inert")
