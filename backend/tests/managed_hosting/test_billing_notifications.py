from datetime import date, datetime, timezone as dt_timezone
from types import SimpleNamespace
import pytest
from django.utils import timezone
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog
from apps.integrations.delivery_content import content
from apps.managed_hosting import billing, online
from apps.managed_hosting.billing_notices import SOURCE, ACTION, prepare, sweep
from apps.managed_hosting.models import HostingInvoiceReceipt
from apps.managed_hosting.models_hosting_type import SpaceHostingType
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_staff

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


@pytest.fixture
def billing_world(settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = True
    monkeypatch.setattr("apps.managed_hosting.hosting_type.hosting_active", lambda: True)
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *args: None)
    operator = User.objects.create_superuser("billing-operator", "platform@example.test", "secure123",
        account_kind="platform", role="superadmin", email_verified_at=timezone.now())
    space = Makerspace.objects.create(name="Hosted", slug="hosted-notice", timezone="Asia/Kolkata")
    SpaceHostingType.objects.create(makerspace=space, hosting_type="hosted")
    manager = make_staff(space, username="billing-manager", email="manager@example.test", email_verified_at=timezone.now())
    row = billing.create_invoice(operator, {"makerspace_id": space.pk, "description": "Monthly hosting",
        "amount_minor": 12345, "currency": "INR", "due_on": date(2026, 11, 16)})
    return SimpleNamespace(operator=operator, space=space, manager=manager, invoice=row)


@pytest.mark.parametrize("provider", [False, True])
def test_invoice_offline_and_provider_settlement_share_one_receipt_notice(billing_world, provider):
    b = billing_world
    assert set(EmailLog.objects.filter(source_kind=SOURCE, event="hosting_invoice_issued").values_list(
        "recipient_id", flat=True)) == {b.manager.pk, b.operator.pk}
    event = {"invoice_id": b.invoice.pk, "method": "online_stripe", "reference": "pi-notice",
        "amount_minor": 12345, "currency": "INR"}
    if provider:
        assert online.settle(event) is True
    else:
        billing.record_payment(b.operator, b.invoice.pk, method="cash", reference="CASH-1", received_on=date(2026, 11, 15))
    assert online.settle(event) is False
    assert HostingInvoiceReceipt.objects.filter(invoice=b.invoice).count() == 1
    logs = EmailLog.objects.filter(source_kind=SOURCE, event="hosting_invoice_paid")
    assert set(logs.values_list("recipient_id", flat=True)) == {b.manager.pk, b.operator.pk}
    assert logs.count() == 2
    log = logs.get(recipient=b.manager)
    assert prepare(log) is True
    assert content(log).to_email == b.manager.email
    assert "123.45 INR" in content(log).text_body
    assert AuditLog.objects.filter(action=ACTION, target_id=str(b.invoice.pk), meta__kind="paid").count() == 1


def test_reminder_local_date_boundaries_and_four_weekly_followups(billing_world):
    b = billing_world
    # 18:30 UTC is midnight at the space, so "tomorrow" changes on this boundary.
    sweep(datetime(2026, 11, 14, 18, 29, tzinfo=dt_timezone.utc))
    assert AuditLog.objects.filter(action=ACTION, meta__kind="due_soon").count() == 0
    sweep(datetime(2026, 11, 14, 18, 30, tzinfo=dt_timezone.utc))
    sweep(datetime(2026, 11, 14, 18, 30, tzinfo=dt_timezone.utc))
    assert AuditLog.objects.filter(action=ACTION, meta__kind="due_soon").count() == 1
    from datetime import timedelta
    for offset in (1, 8, 15, 22, 29, 36):
        when = datetime(2026, 11, 16, tzinfo=dt_timezone.utc) + timedelta(days=offset)
        sweep(when)
    assert AuditLog.objects.filter(action=ACTION, meta__kind="overdue").count() == 5


def test_limiter_off_never_queries(settings, django_assert_num_queries):
    settings.MANAGED_PLANS_ENABLED = False
    with django_assert_num_queries(0):
        assert sweep() == 0


def test_own_space_has_no_reminders_and_revoked_manager_cannot_read_notice(billing_world):
    from apps.makerspaces.models import MakerspaceMembership
    b = billing_world
    log = EmailLog.objects.get(source_kind=SOURCE, event="hosting_invoice_issued", recipient=b.manager)
    MakerspaceMembership.staff_tracks.filter(makerspace=b.space, user=b.manager).update(status="revoked")
    assert prepare(log) is False
    SpaceHostingType.objects.filter(makerspace=b.space).update(hosting_type="own")
    before = AuditLog.objects.filter(action=ACTION).count()
    sweep(datetime(2026, 11, 15, tzinfo=dt_timezone.utc))
    assert AuditLog.objects.filter(action=ACTION).count() == before
