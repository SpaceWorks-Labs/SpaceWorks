"""The shop sweep (one beat task, bounded passes; registered in the cloud-jobs catalogue).

* lapsed: an unpaid online order past its window is cancelled and its hold released (a
  charge that did settle is sold instead);
* missed settlements: an open order whose charge settled is sold (the post-commit hook
  failed or a worker restarted);
* uncollected reminders (Q-S17): a paid order not yet collected gets a reminder at the
  space's first and second reminder days (3 and 7 by default).
Only spaces with the `shop` module on are touched; with it off nothing runs (#95).
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import Case, CharField, DurationField, Exists, ExpressionWrapper, OuterRef, Subquery, When
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone

from apps.operations.cloud_jobs import bounded

from .models import ShopOrder, ShopSettings
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES

logger = logging.getLogger(__name__)


def _live(queryset):
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import servable_queryset

    from apps.makerspaces.scheduled_scope import live_space_ids
    spaces = servable_queryset(Makerspace.objects.filter(pk__in=live_space_ids("shop"))).values("pk")
    return queryset.filter(makerspace_id__in=spaces)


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

    days = Case(When(reminders_sent=0, then=saved("first_reminder_days")), default=saved("second_reminder_days"))
    delay = ExpressionWrapper(days * timedelta(days=1), output_field=DurationField())
    rows = _live(ShopOrder.objects.filter(status__in=ShopOrder.PAID_STATUSES, reminders_sent__lt=2,
                                          paid_at__lte=timezone.now() - delay))
    return list(_without_recent_failure(rows, "remind").order_by("paid_at", "pk").values_list("pk", flat=True)[:limit])


@transaction.atomic
def remind(order_id):
    from apps.core.lock_order import lock_related_makerspaces

    from .notices import buyer_notice

    rows = _live(ShopOrder.objects.select_related("makerspace").filter(
        pk=order_id, status__in=ShopOrder.PAID_STATUSES, paid_at__isnull=False, reminders_sent__lt=2,
    ))
    order = lock_related_makerspaces(rows, role="write").select_for_update(of=("self",)).first()
    if order is None:
        return False
    row = ShopSettings.for_makerspace(order.makerspace)
    days = (row.first_reminder_days, row.second_reminder_days)[order.reminders_sent]
    if timezone.now() < order.paid_at + timedelta(days=days):
        return False
    order.reminders_sent += 1
    order.save(update_fields=["reminders_sent"])
    buyer_notice(order, "shop_order_reminder", marker=f"reminder-{order.reminders_sent}")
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
