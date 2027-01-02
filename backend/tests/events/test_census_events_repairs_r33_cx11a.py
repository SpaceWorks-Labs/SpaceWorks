"""Additional regression coverage for the four owned census product defects."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventBadgePrint, EventOrder
from apps.events.orders_refunds import policy_share
from apps.payments.models import MakerspacePaymentSettings, RefundPolicy
from apps.payments.services import create_payment
from tests.parity_0120.e_b2.helpers import FEATURES, live_event, register
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("field", ["registration_id", "method", "stock", "role", "printed_at"])
@pytest.mark.parametrize("intra_batch", [False, True], ids=["saved-receipt", "same-batch"])
def test_badge_changed_intent_refuses_atomically_without_any_write(native, field, intra_batch, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space, event, actor = live_event("r33-badge-" + uuid4().hex[:8])
    _, holder = register(space, event, "r33-badge-first")
    _, other = register(space, event, "r33-badge-second")
    from apps.events.credentials.preparation import prepare_event_credentials
    from tests.events.admitted_setup_r41_cx11a import admitted
    with admitted(event, actor, command="badge_prints.record_receipts", permission="check_in"), prepare_event_credentials([event.pk]):
        pass
    client, url = client_for(actor, space, native), f"/api/v1/admin/events/{event.pk}/badges/print-receipts"
    when = timezone.now()
    item = {"operation_id": str(uuid4()), "registration_id": holder.pk, "method": "desk",
            "stock": "a6-portrait", "role": "attendee", "printed_at": when.isoformat()}
    alternative = {"registration_id": other.pk, "method": "offline", "stock": "a5-landscape",
                   "role": "speaker", "printed_at": (when + timedelta(seconds=1)).isoformat()}
    changed = {**item, field: alternative[field]}
    if not intra_batch:
        first = client.post(url, {"receipts": [item]}, format="json")
        assert response_pair(first) == (200, None) and first.data == {"recorded": 1, "duplicates": 0}
    before = (list(EventBadgePrint.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values()))
    with no_writes(http=True):
        denied = client.post(url, {"receipts": [item, changed] if intra_batch else [changed]}, format="json")
    assert response_pair(denied) == (409, "operation_conflict")
    assert (list(EventBadgePrint.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values())) == before
    restored = client.post(url, {"receipts": [item, item]}, format="json")
    assert response_pair(restored) == (200, None)
    assert restored.data == {"recorded": int(intra_batch), "duplicates": 1 if intra_batch else 2}
    assert EventBadgePrint.objects.filter(event=event).count() == 1
    assert AuditLog.objects.filter(makerspace=space, actor=actor, action="event_badge.printed").count() == 1
    kept = (list(EventBadgePrint.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values()))
    with no_writes(http=True):
        replay = client.post(url, {"receipts": [item]}, format="json")
    assert response_pair(replay) == (200, None) and replay.data == {"recorded": 0, "duplicates": 1}
    assert (list(EventBadgePrint.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values())) == kept


@pytest.mark.parametrize("currency,fee,due", [("usd", "3.00", "7.00"), ("jpy", "0", "10")])
def test_order_refund_facts_keep_the_fee_currency_and_applied_amount(currency, fee, due, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space, event, actor = live_event("r33-refund-" + uuid4().hex[:8])
    buyer, _ = register(space, event, "r33-refund-buyer")
    payment_settings = MakerspacePaymentSettings.for_makerspace(space)
    payment_settings.default_currency = "usd"
    payment_settings.save()
    order = EventOrder.objects.create(makerspace=space, event=event, buyer=buyer,
        currency=currency, total=10, subtotal=10, pricing_snapshot={})
    create_payment(makerspace=space, subject_type="event_order", subject_id=order.pk, member=buyer,
                   amount=Decimal(10), currency=currency, created_by=actor)
    RefundPolicy.objects.create(makerspace=space, area="events", cancellation_fee=Decimal(3), full_before_minutes=60)
    before = list(AuditLog.objects.order_by("pk").values())
    with no_writes():
        amount, facts = policy_share(order, Decimal(10), cancelled_at=event.starts_at - timedelta(hours=2))
    assert amount == Decimal(due)
    # Decision 268: MoneyDecimalField trims database padding on reads.
    assert facts == {"rule": "policy", "band": "full", "minutes_before_start": 120, "share": "10",
                     "partial_percent": 0,  # r2 F8: the percentage is recorded on every band
                     "cancellation_fee": "3.00", "fee_currency": "usd", "fee_applied": fee}
    assert list(AuditLog.objects.order_by("pk").values()) == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_signatory_initial_false_is_audited_but_repeat_is_inert_and_only_enabling_notifies(native, settings, monkeypatch):
    from apps.events.certificates import signatory_commands
    from apps.events.certificates.models import EventCertificatePublicationPolicy
    settings.PII_ENCRYPTION_ENABLED = False
    space, event, actor = live_event("r33-signatory-" + uuid4().hex[:8],
        features=(*FEATURES, "events.certificate_designer"))
    client = client_for(actor, space, native)
    from django.urls import reverse
    # Use the actual mounted policy route, independently of the census adapter.
    url = reverse("events-programme-admin-certificate-signatory-policy", kwargs={"pk": event.pk})
    notified = []
    monkeypatch.setattr(signatory_commands, "request_approvals", lambda event_id: notified.append(event_id))
    assert EventCertificatePublicationPolicy.objects.filter(event=event).count() == 0
    first = client.post(url, {"required": False}, format="json")
    assert response_pair(first) == (200, None)
    assert EventCertificatePublicationPolicy.objects.get(event=event).signatory_approval_required is False
    action = "event.certificate_signatory_approval_policy_changed"
    assert list(AuditLog.objects.filter(makerspace=space, action=action).values_list("meta", flat=True)) == [{"required": False}]
    before = list(AuditLog.objects.order_by("pk").values())
    with no_writes(http=True):
        repeated = client.post(url, {"required": False}, format="json")
    assert response_pair(repeated) == (200, None) and repeated.data == first.data
    assert list(AuditLog.objects.order_by("pk").values()) == before and notified == []
    enabled = client.post(url, {"required": True}, format="json")
    assert response_pair(enabled) == (200, None)
    assert notified == [event.pk]
    assert list(AuditLog.objects.filter(makerspace=space, action=action).order_by("pk").values_list("meta", flat=True)) == [
        {"required": False}, {"required": True}]
