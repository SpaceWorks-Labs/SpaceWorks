"""Each hosting invoice reminder reaches its notice, once: before the due day and after it."""
from datetime import datetime, timezone as dt_timezone

import pytest

from apps.integrations.models import EmailLog
from apps.managed_hosting.billing_notices import SOURCE, sweep

from .test_billing_notifications import billing_world  # noqa: F401 -- the hosted space with one open invoice

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


def told(event):
    return sorted(EmailLog.objects.filter(source_kind=SOURCE, event=event).values_list("recipient_id", flat=True))


def test_the_due_soon_reminder_tells_the_manager_and_the_operator_once(billing_world):  # noqa: F811
    b = billing_world
    sweep(datetime(2026, 11, 14, 18, 29, tzinfo=dt_timezone.utc))
    assert told("hosting_invoice_due_soon") == []
    for _ in range(2):
        sweep(datetime(2026, 11, 14, 18, 30, tzinfo=dt_timezone.utc))
    assert told("hosting_invoice_due_soon") == sorted([b.manager.pk, b.operator.pk])


def test_the_overdue_reminder_tells_the_manager_and_the_operator_once(billing_world):  # noqa: F811
    b = billing_world
    sweep(datetime(2026, 11, 16, tzinfo=dt_timezone.utc))
    assert told("hosting_invoice_overdue") == []
    for _ in range(2):
        sweep(datetime(2026, 11, 17, tzinfo=dt_timezone.utc))
    assert told("hosting_invoice_overdue") == sorted([b.manager.pk, b.operator.pk])
