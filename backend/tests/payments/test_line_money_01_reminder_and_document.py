from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.payments import area_reminder, document_snapshot
from apps.payments.models import Payment
from tests.l5_local.helpers import client, dues, setup


@pytest.mark.allow_unadmitted_write(reason="The test itself cancels the charge inside the request.")
@pytest.mark.django_db
def test_reminder_checks_charge_status_after_entering_write_boundary(monkeypatch):
    space, manager, payer = setup("line-money-reminder")
    payment = dues(space, payer)
    lock_makerspaces = area_reminder.lock_makerspaces

    def settle_before_lock(*args, **kwargs):
        Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.CANCELED)
        return lock_makerspaces(*args, **kwargs)

    monkeypatch.setattr(area_reminder, "lock_makerspaces", settle_before_lock)
    response = client(manager).post(reverse("payment-area-reminder", args=[space.pk, payment.pk]))

    assert (response.status_code, response.json()["code"]) == (409, "payment_terminal")
    assert not AuditLog.objects.filter(makerspace=space, action="payment.manual_reminder_sent").exists()


def test_document_navigation_preserves_an_unavailable_member_url(monkeypatch):
    payment = SimpleNamespace(via_makerspace=None, makerspace=object())
    monkeypatch.setattr(document_snapshot, "member_payment_return_url", lambda space: "")

    assert document_snapshot.payment_navigation(payment) == ""
