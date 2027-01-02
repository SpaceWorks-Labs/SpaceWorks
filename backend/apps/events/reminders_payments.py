"""Order checkout sweeps (release 2 L6, G28/G33).

One beat task with bounded passes:

* expired holds: a checkout that lapsed releases its seats, voids the pending charge
  (expiring the hosted page) and tells the buyer (abandoned checkout). If the money had
  in fact arrived, the order is settled instead;
* missed settlements: a pending order whose charge is settled is seated (the post-commit
  hook failed or the worker restarted);
* payment reminders: an order with no hold (`events.seat_holds` off) still unpaid after a
  day gets ONE reminder -- only where L5's `billing.reminders` is off, so nobody hears twice.
* empty places: a paid place the buyer could not be put on is tried again (`orders_seating`);
* registration payment windows: release approved places whose payment window expired.
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.audit.services import record
from apps.operations.cloud_jobs import bounded, rotation

from .models import EventCheckoutHold, EventOrder
from .services_write_boundary import event_write
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
REMINDER_AFTER = timedelta(hours=24)


def _target(order):
    return order.series if order.series_id else order.event


def expire(order_id):
    order = EventOrder.objects.select_related("event", "series").filter(pk=order_id).first()
    if order is None:
        return None
    rail = _close_expired_rail(order)
    if order.series_id:
        return _expire_series(order.series, actor=None, order_id=order_id, rail=rail)
    return _expire_event(order.event, actor=None, order_id=order_id, rail=rail)


def _close_expired_rail(order):
    """Expire the hosted page or intent BEFORE the event lock: provider I/O never runs under it."""
    from apps.payments.models import Payment
    from apps.payments.reconciliation_rail import close_rail_unlocked
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    from .orders_settlement import order_payment
    if order.status != EventOrder.Status.PENDING or not EventCheckoutHold.objects.filter(
            order=order, released_at__isnull=True, expires_at__lte=timezone.now()).exists():
        return None
    payment = order_payment(order)
    if payment is None or payment.status != Payment.Status.PENDING:
        return None
    assert_write_allowed(order.makerspace_id)
    return close_rail_unlocked(payment)


def _expire_locked(order_id, actor, rail):
    from apps.payments.reconciliation import cancel_pending
    from .notices_r2_l6 import order_notice
    from .orders_settlement import order_payment, release_hold, settle_locked
    order = EventOrder.objects.select_for_update().get(pk=order_id)
    if order.status != EventOrder.Status.PENDING:
        return order
    payment = order_payment(order, locked=True)
    if payment is not None and payment.status in PAID_OR_WAIVED_PAYMENT_STATUSES:
        return settle_locked(order, actor=actor)
    hold = EventCheckoutHold.objects.select_for_update().filter(
        order=order, released_at__isnull=True, expires_at__lte=timezone.now(),
    ).first()
    if hold is None:
        return order
    if payment is not None and payment.status not in PAID_OR_WAIVED_PAYMENT_STATUSES:
        # A charge or rail that appeared after the unlocked close waits for the next sweep.
        if payment.status == "pending" and (rail is None or not rail.covers(payment)):
            return order
        payment = cancel_pending(makerspace=order.makerspace, subject_type="event_order",
                                 subject_id=order.pk, actor=actor, rail=rail)
    if payment is not None and payment.status in PAID_OR_WAIVED_PAYMENT_STATUSES:
        return settle_locked(order, actor=actor)
    release_hold(hold, EventCheckoutHold.Reason.EXPIRED)
    order.status, order.closed_at = EventOrder.Status.EXPIRED, timezone.now()
    order.save(update_fields=["status", "closed_at"])
    from .orders_codes import release_order_uses
    release_order_uses(order, actor)
    record(actor, "event.order_expired", makerspace=order.makerspace, target=order, meta={"order_id": order.pk})
    order_notice(order, "order_abandoned")
    return order


@event_write
def _expire_event(event, *, actor, order_id, rail=None):
    return _expire_locked(order_id, actor, rail)


@event_write
def _expire_series(series, *, actor, order_id, rail=None):
    return _expire_locked(order_id, actor, rail)


def due_expiries(limit):
    from apps.makerspaces.scheduled_scope import live_space_ids
    # Closed spaces stay in: `expire` still closes their payment page. In turn, because their holds stay due.
    return rotation.take(EventCheckoutHold.objects.filter(
        released_at__isnull=True, expires_at__lte=timezone.now(), order__status=EventOrder.Status.PENDING,
        order__makerspace_id__in=live_space_ids("events.orders"),
    ), "event-order-expiry", limit, field="order_id")


def missed_settlements(limit):
    # Not switch-gated (#183B money-in-flight exemption): the payer has already paid,
    # so the order settles even if the space switched ticket orders off since.
    from apps.payments.models import Payment
    paid = Payment.objects.filter(subject_type="event_order", status__in=PAID_OR_WAIVED_PAYMENT_STATUSES,
                                  subject_id=OuterRef("pk"), makerspace_id=OuterRef("makerspace_id"))
    # Circular, so orders that keep failing never hold back a paid one behind them (decision 2265).
    from .tasks_sweeps import take_ids
    return take_ids("order-settle", EventOrder.objects.filter(status=EventOrder.Status.PENDING).filter(Exists(paid)),
                    limit=limit)


def due_reminders(limit):
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.makerspaces.servability import servable_q
    cutoff = timezone.now() - REMINDER_AFTER
    return rotation.take(EventOrder.objects.filter(
        servable_q("makerspace"), status=EventOrder.Status.PENDING, hold__isnull=True,
        makerspace_id__in=live_space_ids("events.orders"), reminded_at__isnull=True, created_at__lte=cutoff,
    ), "event-order-reminder", limit)


def remind(order_id):
    from apps.core.lock_order import lock_makerspaces
    from apps.makerspaces.platform import feature_enabled
    from .notice_admission import run_admitted
    from .notices_r2_l6 import order_notice
    order = EventOrder.objects.select_related("makerspace", "event", "series").filter(pk=order_id).first()
    if order is None:
        return False

    def stamp_and_emit():
        with transaction.atomic():
            lock_makerspaces((order.makerspace_id,), role="write", for_pii=True)
            order.makerspace.refresh_from_db()
            if not feature_enabled(order.makerspace, "events.orders"):
                return False
            stamped = EventOrder.objects.filter(
                pk=order.pk, status=EventOrder.Status.PENDING, hold__isnull=True, reminded_at__isnull=True,
            ).update(reminded_at=timezone.now())
            if stamped and not feature_enabled(order.makerspace, "billing.reminders"):
                order_notice(order, "order_payment_reminder", revision="reminder")
            return bool(stamped)

    return bool(run_admitted(_target(order), stamp_and_emit))


@shared_task
def sweep_order_checkouts_task(limit=50):
    from .orders_settlement import settle_paid_order
    from . import orders_seating
    from . import pay_window  # parity E-B5 (C22): a place whose 24-hour payment window ran out is released
    done = 0
    for label, ids, run in (("expire", due_expiries, expire), ("settle", missed_settlements, settle_paid_order),
                            ("seat", orders_seating.due_seats, orders_seating.retry_seat),
                            ("remind", due_reminders, remind), ("pay_window", pay_window.due, pay_window.expire)):
        for order_id in bounded.items(ids(bounded.rows(limit))):
            try:
                run(order_id)
                done += 1
            except Exception as exc:
                note_failure("events.sweep_order_checkouts_task", exc)
                logger.warning("event_order_sweep_failed", extra={"order_id": order_id, "pass": label})
    return done
