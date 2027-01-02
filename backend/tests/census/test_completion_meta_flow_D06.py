"""Unknown Meta acceptance stays held with the original private endpoint binding."""
import logging

import pytest
from django.utils import timezone

from apps.integrations import notification_wa_meta_http as transport
from apps.integrations.notification_delivery import send
from tests.census.completion_notification_flow_D06 import assert_failed_attempt, queue, snapshot
from tests.census.faults_census_D06 import assert_sanitized, requests_fault
from tests.p2_wa_meta.conftest import wa  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_whatsapp]


def test_meta_worker_holds_unknown_acceptance_without_domain_change(wa, monkeypatch, caplog, settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    endpoint = wa.endpoint(last_inbound_at=timezone.now())
    row = queue(wa.space, wa.user, wa.config, endpoint, "meta.test")
    before = snapshot()
    selected, _reply = requests_fault(monkeypatch, transport.requests, "request", "timeout")
    caplog.set_level(logging.WARNING)
    send(row.pk)
    selected.assert_called_once()
    assert_failed_attempt(row, state="held", code="timeout", ambiguous=True, retryable=False, before=before)
    assert [r.__dict__.get("error_code") for r in caplog.records if r.name == transport.__name__] == ["timeout"]
    send(row.pk)
    selected.assert_called_once()
    assert_sanitized(caplog.records)
