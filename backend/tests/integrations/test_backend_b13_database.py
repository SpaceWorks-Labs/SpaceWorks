"""B13 F4 and F7 (PostgreSQL)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.admin_destinations import NotificationDestinationAdminForm
from apps.integrations.health_status import _email_section
from apps.integrations.models import EmailLog
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def test_deliberately_deferred_mail_is_not_reported_as_stalled():
    space = make_space("b13-health")

    def pending(**fields):
        row = EmailLog.objects.create(makerspace=space, to_email="to@example.org", subject="s", **fields)
        EmailLog.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(hours=1))

    pending(error=f"deferred:digest:{timezone.now().isoformat()}")
    pending(email_retry_at=timezone.now() + timedelta(hours=1))
    assert _email_section(space)["stalled"] == 0
    assert _email_section(space)["status"] == "ok"
    pending()
    assert _email_section(space)["stalled"] == 1


def test_a_webhook_destination_made_in_control_gets_a_signing_secret(monkeypatch):
    from apps.integrations import admin_destinations

    monkeypatch.setattr(admin_destinations, "resolve_webhook_target", lambda url: None)
    space = make_space("b13-webhook")
    form = NotificationDestinationAdminForm(data={
        "makerspace": space.pk, "channel": "webhook", "label": "ERP", "is_active": True,
        "payload_version": 1, "new_webhook_url": "https://hooks.example.org/in",
    })
    assert form.is_valid(), form.errors
    assert form.save().get_signing_secret().startswith("whsec_")
