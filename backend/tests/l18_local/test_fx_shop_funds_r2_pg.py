"""persona-fx-shop-funds round 2, on PostgreSQL: a gift's month, a real refund and a date range."""
import csv
import io
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.payments.reconciliation import amend_settlement
from apps.payments.services_refunds_offline import record_offline_refund
from tests.l18_local.helpers import admin, charge_for, client, gift, setup

pytestmark = pytest.mark.django_db


def _receive(manager, donation, when, capture):
    payment = charge_for(donation)
    with capture(execute=True):
        response = client(manager).post(
            f"/api/v1/admin/makerspace/{payment.makerspace_id}/payments/{payment.pk}/mark-offline",
            {"settlement": {"method": "cash", "reference": "DESK-1", "received_at": when.isoformat()}},
            format="json")
    assert response.status_code == 200, response.content
    donation.refresh_from_db()
    return payment


def _export(manager, space, query=""):
    body = client(manager).get(admin(space, "/export.csv") + query).content.decode("utf-8-sig")
    return {int(row["id"]): row for row in csv.DictReader(io.StringIO(body))}


def test_a_gift_counts_on_the_day_it_was_received(django_capture_on_commit_callbacks):
    space, manager, donor = setup("fx-r2-day")
    old, today = gift(space, donor, amount="100")[0], gift(space, donor, amount="50")[0]
    past = timezone.now() - timedelta(days=40)
    payment = _receive(manager, old, past, django_capture_on_commit_callbacks)
    _receive(manager, today, timezone.now(), django_capture_on_commit_callbacks)
    assert old.paid_at == past
    window = f"?from={(past - timedelta(days=1)).date()}&to={(past + timedelta(days=1)).date()}"
    assert list(_export(manager, space, window)) == [old.pk]

    corrected = past - timedelta(days=20)
    amend_settlement(actor=manager, makerspace_id=space.pk, payment_id=payment.pk,
                     settlement={"method": "cash", "reference": "DESK-1", "received_at": corrected})
    old.refresh_from_db()
    assert old.paid_at == corrected


def test_a_refund_shows_on_the_gift_and_in_the_export(django_capture_on_commit_callbacks):
    space, manager, donor = setup("fx-r2-back")
    full, part = gift(space, donor, amount="100")[0], gift(space, donor, amount="80")[0]
    for donation, back in ((full, "100"), (part, "30")):
        payment = _receive(manager, donation, timezone.now(), django_capture_on_commit_callbacks)
        record_offline_refund(payment, amount=back, reason="asked", actor=manager,
                              receipt={"method": "cash", "refunded_at": timezone.now().isoformat()})
    listed = {row["id"]: Decimal(row["returned_amount"]) for row in client(manager).get(admin(space)).json()}
    assert listed == {full.pk: Decimal("100"), part.pk: Decimal("30")}
    rows = _export(manager, space)
    assert sum(Decimal(row["amount"]) - Decimal(row["returned_amount"]) for row in rows.values()) == Decimal("50")
