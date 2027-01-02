"""Unknown Twilio acceptance stays held; the worker cannot resend private content."""
import logging

import pytest

from apps.integrations import notification_wa_twilio_http as transport
from apps.integrations.notification_delivery import send
from tests.census.completion_notification_flow_D06 import assert_failed_attempt, queue, snapshot
from tests.census.faults_census_D06 import assert_sanitized, urllib_fault
from tests.p2_wa_twilio.conftest import http, wa  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_whatsapp]


def test_twilio_worker_holds_unknown_acceptance_without_domain_change(wa, monkeypatch, caplog, settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    row = queue(wa.space, wa.user, wa.config, wa.endpoint, "wa.test")
    before = snapshot()
    selected, _reply = urllib_fault(monkeypatch, transport.request, "timeout", opener=True)
    caplog.set_level(logging.WARNING)
    send(row.pk)
    selected.assert_called_once()
    assert_failed_attempt(row, state="held", code="timeout", ambiguous=True, retryable=False, before=before)
    assert [r.__dict__.get("error_code") for r in caplog.records if r.name == transport.__name__] == ["timeout"]
    send(row.pk)
    selected.assert_called_once()  # A held addressed message has no replay authority.
    assert_sanitized(caplog.records)
