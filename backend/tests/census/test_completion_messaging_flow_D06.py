"""Canonical notification SMS holds an unknown provider result after a real claim."""
import logging

import pytest
from django.utils import timezone

from apps.integrations.messaging import transport
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.models_cutover import NotificationCutover
from apps.integrations.notification_delivery import send
from apps.integrations.notification_sources import NotificationSource, SOURCES
from apps.makerspaces.models import MakerspaceMembership
from apps.notifications.models_preferences import NotificationPreference
from tests.census.completion_notification_flow_D06 import assert_failed_attempt, snapshot
from tests.census.faults_census_D06 import assert_sanitized, urllib_fault
from tests.messaging.conftest import member, messaging_configuration, space  # noqa: F401
from tests.messaging.test_delivery_rechecks_m1h import bound_leg, ready  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_sms]


def test_addressed_sms_worker_holds_timeout_without_domain_change(ready, monkeypatch, settings, caplog):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    NotificationCutover.objects.update_or_create(pk=1, defaults={
        "route": "canonical", "sending_enabled": True, "activated_at": timezone.now()})
    NotificationPreference.objects.update_or_create(makerspace=ready.space, user=ready.member,
        category="hardware_requests", defaults={"channels": ["sms"], "email_fallback": False})
    # The test source reloads its seeded owner/tie instead of granting authority
    # from a retained rendered message. All production policy rechecks still run.
    monkeypatch.setitem(SOURCES, "messaging.test", NotificationSource(lambda envelope:
        envelope.recipient_id == ready.member.pk and envelope.makerspace_id == ready.space.pk
        and MakerspaceMembership.objects.filter(user_id=envelope.recipient_id,
            makerspace_id=envelope.makerspace_id, status="active").exists()))
    row = bound_leg(ready, "d06-timeout")
    NotificationDelivery.objects.filter(pk=row.pk).update(attempt_count=0)
    row.refresh_from_db()
    before = snapshot()
    selected, _reply = urllib_fault(monkeypatch, transport.request, "timeout", opener=True)
    caplog.set_level(logging.WARNING)
    send(row.pk)
    selected.assert_called_once()
    assert_failed_attempt(row, state="held", code="ambiguous_timeout", ambiguous=True, retryable=False, before=before)
    assert [r.__dict__.get("error_code") for r in caplog.records if r.name == transport.__name__] == ["ambiguous_timeout"]
    send(row.pk)
    selected.assert_called_once()
    assert_sanitized(caplog.records)
