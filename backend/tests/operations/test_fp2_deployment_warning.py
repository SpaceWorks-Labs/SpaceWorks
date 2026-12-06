from datetime import datetime, timedelta, timezone

import pytest

from apps.operations.deployment_projection import deployment_projection
from apps.operations.models import CloudTaskState
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
NOW = datetime(2026, 11, 1, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize("mode,age,warning", [
    ("managed", 30, False),
    ("managed", 3600, True),
    ("managed", None, True),
    ("host", None, False),
])
def test_tenant_deployment_warning_only_reports_managed_scheduler_staleness(settings, monkeypatch, mode, age, warning):
    settings.SPACEWORKS_DEPLOYMENT_MODE = mode
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)
    if age is not None:
        CloudTaskState.objects.create(key="presence-expiry", status="completed", last_completed_at=NOW - timedelta(seconds=age))
    result = deployment_projection(makerspace=make_space("fp2-deployment"))
    assert result["scope"] == "tenant"
    assert result["deployment_warning"] is warning
    assert set(result) == {"mode", "profile", "scanner", "media_validation_available", "scope", "deployment_warning"}
