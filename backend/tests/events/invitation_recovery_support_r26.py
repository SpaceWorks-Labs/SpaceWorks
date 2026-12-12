"""One original named-seat intent, retained by real paused settlement."""
from django.db import transaction

from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog
from apps.payments.models import ManualSettlement
from tests.events.orders_helpers import settle_offline
from tests.events.test_paid_order_paused_settlement_r23_cx11a import suspend
from tests.events.test_settlement_invitation_delivery_r25_cx11a import named_order


def held_invitation(kind):
    world = named_order(kind)
    seat = world.order.seats.order_by("pk").first()
    world.order.seats.exclude(pk=seat.pk).update(attendee_email="")
    seat.attendee_email = "r26-attendee@example.org"
    seat.save(update_fields=["attendee_email"])
    with transaction.atomic():
        transaction.on_commit(lambda: suspend(world))
        settle_offline(world.payment, world.staff)
    log = EmailLog.objects.get(makerspace=world.space, event="ticket_claim_invite")
    assert (log.status, log.error, log.attempts, log.source_metadata["quota_admission"]) == (
        "failed", "space_suspended", 0, "held")
    world.space.lifecycle_state = "active"
    world.space.save(update_fields=["lifecycle_state"])
    world.seat, world.log = seat, log
    return world


def frozen(world):
    world.seat.refresh_from_db()
    return (world.seat.claim_token_digest, world.seat.invited_at, world.seat.reminded_at,
        list(ManualSettlement.objects.filter(payment=world.payment).values()),
        list(type(world.payment).objects.filter(pk=world.payment.pk).values()),
        list(AuditLog.objects.filter(makerspace=world.space, action="event.seat_invited").values()))


def original_intent(world, before):
    world.log.refresh_from_db()
    assert (world.log.text_body, world.log.html_body) == ("", "")
    assert frozen(world) == before
    assert EmailLog.objects.filter(makerspace=world.space, event="ticket_claim_invite").count() == 1


def confirm_not_accepted(receipt, monkeypatch):
    """Release an UNCERTAIN allowance the only way the product allows: supervised provider evidence.

    ``budget.settle`` is monotonic (only a *reserved* row changes), and ``reconciliation.reconcile`` is the one door
    that turns an uncertain send into ``released``; it needs an operator and an exact-attempt provider receipt.
    """
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.integrations.mail_providers import reconciliation
    operator = User.objects.create_superuser(username=f"reconciler-{receipt.pk}", password=None)
    monkeypatch.setattr(reconciliation, "require_operator", lambda actor: actor)
    return reconciliation.reconcile(reservation_id=receipt.pk, actor=operator, evidence={
        "version": 1, "reservation_id": receipt.pk, "outcome": "confirmed_not_accepted", "source": "provider_support",
        "reference": "case-r30", "observed_at": timezone.now().isoformat(), "attempt_key": receipt.attempt_key})
