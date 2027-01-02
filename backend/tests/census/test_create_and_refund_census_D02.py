"""Event drafts and provider refunds keep one durable result per keyed intent."""
import json
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.audit.models import AuditLog
from apps.events.models import Event
from apps.payments.models import Payment, Refund
from apps.payments.models_documents import PaymentDocument
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_replay import world_for
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import live_space
from tests.payments.test_refunds import FakeStripe, paid_deposit, refund_url, stripe_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract, pytest.mark.area_audit]
CASES = (
    "apps.events.views_admin_event_list.EventListCreateView:POST",
    "apps.payments.views_refunds.PaymentRefundView:POST",
)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_event_draft_replay_keeps_the_first_draft_and_refuses_changed_title(transport):
    space = live_space("d02-event-draft", {"events", "member_accounts"})
    actor = staff_account(space, "d02-draft-organizer", "event_manager")
    world = world_for(space, actor)
    start = (timezone.now() + timedelta(days=2)).replace(microsecond=0)
    path = reverse("admin-event-list-create", args=[space.pk])
    draft = request(world, path, transport=transport, values={
        "title": "D02 workshop", "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=1)).isoformat(), "is_public": False,
    })
    changed = draft.changed({"title": "D02 different workshop"})
    key = draft.headers["HTTP_IDEMPOTENCY_KEY"]
    assert changed.headers == draft.headers
    drafts = Event.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="event.created")
    assert drafts.count() == audits.count() == 0

    first = draft.send()
    assert answer(first) == (201, None), first.data
    event = drafts.get()
    assert (first.data["id"], first.data["title"], first.data["status"]) == (event.pk, "D02 workshop", "draft")
    assert (event.created_by_id, event.starts_at, event.ends_at, event.is_public) == (
        actor.pk, start, start + timedelta(hours=1), False)
    receipt = audits.get()
    encoded = json.dumps(draft.body, sort_keys=True, separators=(",", ":"))
    assert (receipt.target_type, receipt.target_id, receipt.meta) == (
        Event._meta.label_lower, str(event.pk), {
            "draft_key_digest": salted_hmac("events.draft.key", f"{space.pk}:{actor.pk}:{key}",
                                            algorithm="sha256").hexdigest(),
            "draft_payload_digest": salted_hmac("events.draft.payload", encoded, algorithm="sha256").hexdigest(),
        })

    before = draft.effects()
    replay = draft.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert drafts.count() == audits.count() == 1
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_online_refund_replay_keeps_one_provider_refund_and_refuses_changed_amount(transport, monkeypatch):
    space, actor = stripe_space("d02-online-refund", monkeypatch, [{"id": "re_d02", "status": "succeeded"}])
    space.enabled_features = sorted({*space.enabled_features, "billing.documents"})
    space.save(update_fields=["enabled_features"])
    payment = paid_deposit(space, actor)
    world = world_for(space, actor, payment=payment)
    refund_command = request(world, refund_url(payment), transport=transport,
                             values={"amount": "4.00", "reason": "Returned early"})
    changed = refund_command.changed({"amount": "4.01"})
    assert changed.headers == refund_command.headers
    key = refund_command.headers["HTTP_IDEMPOTENCY_KEY"]
    payments = Payment.objects.filter(pk=payment.pk)
    original_payment = payments.values().get()
    refunds = Refund.objects.filter(payment=payment)
    documents = PaymentDocument.objects.filter(payment=payment, kind="credit_note")
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="payment.refunded",
                                    target_id=str(payment.pk))
    assert refunds.count() == audits.count() == documents.count() == 0

    first = refund_command.send()
    assert answer(first) == (200, None), first.data
    refund = refunds.get()
    assert (first.data["id"], Decimal(first.data["refunded_amount"])) == (payment.pk, Decimal("4.00"))
    assert [(row["id"], row["status"]) for row in first.data["refunds"]] == [(refund.pk, "succeeded")]
    assert (refund.amount, refund.reason, refund.created_by_id, refund.external_refund_id,
            refund.status, refund.request_key_hash) == (
        Decimal("4.00"), "Returned early", actor.pk, "re_d02", "succeeded", sha256(key.encode()).hexdigest())
    assert audits.get().meta == {"payment_id": payment.pk, "refund_id": refund.pk, "amount": "4.00", "currency": "usd"}
    credit_note = documents.get()
    assert (credit_note.refund_id, credit_note.amount) == (refund.pk, refund.amount)
    assert payments.values().get() == original_payment
    (params, options), = FakeStripe.calls
    assert (params["payment_intent"], params["amount"], options["idempotency_key"]) == (
        payment.stripe_payment_intent_id, 400, f"payment-refund-{refund.pk}")

    before = refund_command.effects()
    replay = refund_command.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert refunds.count() == audits.count() == documents.count() == len(FakeStripe.calls) == 1
    unchanged(before)
