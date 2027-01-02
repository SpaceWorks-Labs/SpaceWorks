"""Money whose subject was purged moves with the space, marked as purged (decision 2214)."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db.models import Count, Sum
from django.utils import timezone

from apps.events.models import Event, EventRegistration, EventVenueFee
from apps.makerspaces.models import Makerspace
from apps.payments.models import ManualSettlement, Payment, PaymentPayLink, Refund
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.models import ExternalTenantReference
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import portable_import_case


def _totals(space):
    """Every money total a treasurer compares after a move."""
    return {
        "payments": list(Payment.objects.filter(makerspace=space).order_by("subject_type", "status", "currency")
                         .values_list("subject_type", "status", "currency").annotate(Count("pk"), Sum("amount"))),
        "settlements": ManualSettlement.objects.filter(payment__makerspace=space).aggregate(Count("pk"), Sum("amount")),
        "refunds": Refund.objects.filter(payment__makerspace=space).aggregate(Count("pk"), Sum("amount")),
    }


@pytest.mark.django_db(transaction=True)
def test_exported_orphan_venue_debt_and_a_settled_orphan_receipt_travel_with_equal_totals():
    now = timezone.now()
    with enabled_encryption():
        actor = make_user("venue-orphan-export-owner")
        space = make_space("venue-orphan-export-space")

        def seed(maker, user, _request):
            start = now + timedelta(days=2)
            event = Event.objects.create(makerspace=maker, title="Venue", starts_at=start,
                                         ends_at=start + timedelta(hours=1))
            fee = EventVenueFee.objects.create(makerspace=maker, event=event, payer=user,
                                               mode="custom", basis="flat", amount="10.00")
            registration = EventRegistration.objects.create(
                event=event, name="Removed", email="removed@example.test", phone="2", member=user)
            debt, paid = Payment.objects.bulk_create([
                Payment(makerspace=maker, subject_type="event_venue_fee", subject_id=fee.pk, member=user,
                        created_by=user, amount=Decimal("10.00"), currency="usd", provider="unclaimed"),
                Payment(makerspace=maker, subject_type="event_registration", subject_id=registration.pk,
                        subject_label="Workshop seat", member=user, created_by=user, amount=Decimal("25.00"),
                        currency="usd", provider="unclaimed", status=Payment.Status.PAID_OFFLINE),
            ])
            ManualSettlement.objects.bulk_create([ManualSettlement(
                payment=paid, method="cash", received_at=now, amount=paid.amount, currency="usd", recorded_by=user)])
            Refund.objects.bulk_create([Refund(
                payment=paid, amount=Decimal("5.00"), currency="usd", status="succeeded", provider="manual",
                method="cash", refunded_at=now, settled_at=now, created_by=user)])
            PaymentPayLink.objects.create(payment=debt, makerspace=maker, token_digest="p" * 64, created_by=user,
                                          expires_at=now + timedelta(days=1))
            fee.delete()  # Payment's retained ledger subject is intentionally not a foreign key.
            registration.delete()
            return {"debt": debt.pk, "paid": paid.pk}

        with portable_import_case(space, actor, prepare_source=seed) as case:
            case.decide_walk_in(actor)
            before = _totals(space)
            materialize_tenant(case.root, case.job, case.carried, target_identity={"slug": "venue-orphan-target"})

    target = Makerspace.objects.get(slug="venue-orphan-target")
    assert _totals(target) == before
    imported = {row.subject_type: row for row in Payment.objects.filter(makerspace=target)}
    assert not EventVenueFee.objects.filter(pk=imported["event_venue_fee"].subject_id).exists()
    assert not EventRegistration.objects.filter(pk=imported["event_registration"].subject_id).exists()
    markers = {row.source_object_id: row for row in ExternalTenantReference.objects.filter(
        makerspace=target, source_model_label="payments.Payment", field_name="subject_id")}
    assert set(markers) == {str(value) for value in case.source_data.values()}
    receipt = markers[str(case.source_data["paid"])]
    assert receipt.target_object_id == str(imported["event_registration"].pk)
    assert (receipt.snapshot["state"], receipt.snapshot["label"]) == ("purged", "Workshop seat")
    # A pay link is a live secret: it never travels, so staff share a new one.
    assert not PaymentPayLink.objects.filter(makerspace=target).exists()
