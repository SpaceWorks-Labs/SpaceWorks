"""The shop sweep (one beat task, bounded passes; registered in the cloud-jobs catalogue).

* lapsed: an unpaid online order past its window is cancelled and its hold released (a
  charge that did settle is sold instead);
* missed settlements: an open order whose charge settled is sold (the post-commit hook
  failed or a worker restarted);
* uncollected reminders (Q-S17): a paid order not yet collected gets a reminder at the
  space's first and second reminder days (3 and 7 by default). A reminder goes out only within
  three days of becoming due, so nothing old is mailed after a pause, and never two of one order
  closer than the gap between those days.
Only spaces with the `shop` module on are touched; with it off nothing runs (#95).
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import (CharField, DateTimeField, DurationField, Exists, ExpressionWrapper, OuterRef, Q,
                              Subquery, Value)
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone

from apps.operations.cloud_jobs import bounded

from .models import ShopOrder, ShopSettings
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES

logger = logging.getLogger(__name__)

# How long after becoming due a reminder is still worth sending.
TIMELY = timedelta(days=3)


def _live(queryset):
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import servable_queryset

    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    spaces = servable_queryset(Makerspace.objects.filter(pk__in=live_space_ids("shop"))).values("pk")
    # A space frozen for a move refuses every order, also the note that would let the others go first. It stays
    # frozen until a person switches over or reopens it; its orders are due again right after that.
    frozen = SourceMigrationGate.objects.exclude(state=SourceMigrationGate.State.OPEN).values("makerspace_id")
    return queryset.filter(makerspace_id__in=spaces).exclude(makerspace_id__in=frozen)


def _without_recent_failure(rows, stage):
    from apps.audit.models import AuditLog

    failed = AuditLog.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), target_type=ShopOrder._meta.label_lower,
        target_id=Cast(OuterRef("pk"), CharField()), action="shop.sweep_failed", meta__stage=stage,
        created_at__gt=timezone.now() - timedelta(minutes=30),
    )
    return rows.exclude(Exists(failed))


def due_lapses(limit):
    rows = _live(ShopOrder.objects.filter(status__in=ShopOrder.OPEN_STATUSES, channel=ShopOrder.Channel.ONLINE,
                                          expires_at__lte=timezone.now()))
    return list(_without_recent_failure(rows, "lapse").order_by("expires_at").values_list("pk", flat=True)[:limit])


def missed_settlements(limit):
    from apps.payments.models import Payment


    paid = Payment.objects.filter(subject_type="shop_order", status__in=PAID_OR_WAIVED_PAYMENT_STATUSES).values("subject_id")
    rows = _live(ShopOrder.objects.filter(status__in=ShopOrder.OPEN_STATUSES, pk__in=paid))
    return list(_without_recent_failure(rows, "settle").order_by("pk").values_list("pk", flat=True)[:limit])


def due_reminders(limit):
    defaults = ShopSettings()

    def saved(field):
        # A subquery, not a join: a filter turns a joined settings row into an inner join, so a space that
        # never saved its shop settings would get no reminder.
        row = ShopSettings.objects.filter(makerspace_id=OuterRef("makerspace_id")).values(field)[:1]
        return Coalesce(Subquery(row), getattr(defaults, field))

    def days(value):
        return ExpressionWrapper(value * timedelta(days=1), output_field=DurationField())

    now = timezone.now()
    first, second = saved("first_reminder_days"), saved("second_reminder_days")
    first_at, second_at = days(first), days(second)
    # The latest step that is due, and only while it is timely.
    due = (Q(paid_at__lte=now - second_at, paid_at__gt=now - TIMELY - second_at)
           | Q(reminders_sent=0, paid_at__lte=now - first_at, paid_at__gt=now - TIMELY - first_at)
           & Q(paid_at__gt=now - second_at))
    rows = _live(ShopOrder.objects.filter(due, status__in=ShopOrder.PAID_STATUSES, reminders_sent__lt=2))
    # A first reminder that went out late holds the second one back, without taking a batch place.
    before = ExpressionWrapper(Value(now, output_field=DateTimeField()) - OuterRef("gap"), output_field=DateTimeField())
    rows = rows.annotate(gap=days(second - first)).exclude(Exists(_sent_reminders().filter(created_at__gt=before)))
    return list(_without_recent_failure(rows, "remind").order_by("paid_at", "pk").values_list("pk", flat=True)[:limit])


def _sent_reminders():
    from apps.audit.models import AuditLog

    return AuditLog.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), target_type=ShopOrder._meta.label_lower,
        target_id=Cast(OuterRef("pk"), CharField()), action="shop.reminder_sent")


def _reminded_since(order, moment):
    return ShopOrder.objects.filter(pk=order.pk).filter(
        Exists(_sent_reminders().filter(created_at__gt=moment))).exists()


@transaction.atomic
def remind(order_id):
    from apps.audit.services import record
    from apps.core.lock_order import lock_related_makerspaces

    from .notices import buyer_notice

    rows = _live(ShopOrder.objects.select_related("makerspace").filter(
        pk=order_id, status__in=ShopOrder.PAID_STATUSES, paid_at__isnull=False, reminders_sent__lt=2,
    ))
    order = lock_related_makerspaces(rows, role="write").select_for_update(of=("self",)).first()
    if order is None:
        return False
    row = ShopSettings.for_makerspace(order.makerspace)
    now, days = timezone.now(), (row.first_reminder_days, row.second_reminder_days)
    step = 2 if now >= order.paid_at + timedelta(days=days[1]) else 1
    due_at = order.paid_at + timedelta(days=days[step - 1])
    if step <= order.reminders_sent or not due_at <= now < due_at + TIMELY or _reminded_since(
            order, now - timedelta(days=days[1] - days[0])):
        return False
    order.reminders_sent = step
    order.save(update_fields=["reminders_sent"])
    record(None, "shop.reminder_sent", makerspace=order.makerspace, target=order, meta={"step": step})
    buyer_notice(order, "shop_order_reminder", marker=f"reminder-{step}")
    return True


@shared_task
def sweep_shop_task(limit=50):
    from .services_orders import lapse
    from .settlement import settle_paid_order

    done = 0
    for label, ids, run in (("lapse", due_lapses, lapse), ("settle", missed_settlements, settle_paid_order),
                            ("remind", due_reminders, remind)):
        for order_id in bounded.items(ids(bounded.rows(limit))):
            try:
                run(order_id)
                done += 1
            except Exception as exc:  # noqa: BLE001 - one order never stops the sweep
                _record_sweep_failure(order_id, label, exc)
    from .consumable_costs import sweep_sale_costs
    sweep_sale_costs(limit=bounded.rows(limit))
    return done


def _record_sweep_failure(order_id, stage, error):
    from apps.audit.services import record
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    logger.warning("shop_sweep_failed", extra={"order_id": order_id, "pass": stage})
    order = ShopOrder.objects.select_related("makerspace").filter(pk=order_id).first()
    if order is not None:
        with fanout_tenant_write(order.makerspace_id, operation="shop_sweep_failure", counts={}) as allowed:
            if allowed:
                record(None, "shop.sweep_failed", makerspace=order.makerspace, target=order,
                       meta={"stage": stage, "failure_type": type(error).__name__})
