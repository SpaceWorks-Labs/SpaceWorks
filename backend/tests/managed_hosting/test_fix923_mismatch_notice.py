"""FIX-923: a hosting payment mismatch reaches superadmins once per provider reference, and never breaks the audit."""
import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.managed_hosting import online, mismatch_notice
from apps.managed_hosting.models import HostingInvoice
from apps.notifications.models_inbox import NotificationInboxRow
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


@pytest.fixture
def invoice():
    space = make_space("fix923-mismatch")
    return HostingInvoice.objects.create(
        number="F923-1", makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name,
        description="Hosting", amount_minor=100, currency="INR", due_on=timezone.localdate())


def _event(ref):
    return {"invoice_id": None, "amount_minor": 999, "currency": "INR", "reference": ref, "method": "online_stripe"}


def test_superadmins_notified_once_per_reference(invoice):
    admin = User.objects.create_superuser(username="root923", email="r@example.com", password="x" * 14)
    online._flag_mismatch(invoice, _event("pay_1"))
    online._flag_mismatch(invoice, _event("pay_1"))  # webhook retry
    assert NotificationInboxRow.objects.filter(user=admin, event=mismatch_notice.EVENT).count() == 1
    online._flag_mismatch(invoice, _event("pay_2"))
    assert NotificationInboxRow.objects.filter(user=admin, event=mismatch_notice.EVENT).count() == 2


def test_notice_failure_never_breaks_the_audit(invoice, monkeypatch):
    from apps.audit.models import AuditLog
    monkeypatch.setattr(NotificationInboxRow.objects, "get_or_create", lambda **k: 1 / 0, raising=False)
    User.objects.create_superuser(username="root923b", email="r2@example.com", password="x" * 14)
    online._flag_mismatch(invoice, _event("pay_3"))
    assert AuditLog.objects.filter(action="managed_hosting.invoice_payment_mismatch").count() == 1
