from django.db import migrations, models
from django.utils import timezone


SETTLED = ("paid_online", "paid_offline")


def reconcile_pending_passes(apps, schema_editor):
    alias = schema_editor.connection.alias
    orders = apps.get_model("events", "EventOrder").objects.using(alias)
    payments = apps.get_model("payments", "Payment").objects.using(alias)
    holds = apps.get_model("events", "EventCheckoutHold").objects.using(alias)
    seats = apps.get_model("events", "EventOrderSeat").objects.using(alias)
    pending = orders.filter(kind="pass", status="pending")
    # Prevent a new duplicate between reconciliation and creation of the unique index.
    schema_editor.execute("LOCK TABLE events_eventorder IN SHARE ROW EXCLUSIVE MODE")
    groups = (pending.order_by().values("series_id", "buyer_id")
              .annotate(duplicates=models.Count("pk")).filter(duplicates__gt=1))
    now = timezone.now()
    for group in groups.iterator():
        rows = list(pending.filter(series_id=group["series_id"], buyer_id=group["buyer_id"]).order_by("pk"))
        charges = {
            (payment.makerspace_id, payment.subject_id): payment
            for payment in payments.select_for_update().filter(
                subject_type="event_order", subject_id__in=[order.pk for order in rows],
            ).order_by("pk")
        }

        def priority(order):
            payment = charges.get((order.makerspace_id, order.pk))
            if payment and payment.status in (*SETTLED, "waived"):
                return 0, order.pk
            if payment and payment.status == "pending" and (
                payment.stripe_checkout_session_id or payment.stripe_payment_intent_id or payment.external_order_id
            ):
                return 1, order.pk
            return 2, order.pk

        for order in sorted(rows, key=priority)[1:]:
            payment = charges.get((order.makerspace_id, order.pk))
            paid = payment is not None and payment.status in SETTLED
            if payment is not None and payment.status == "pending":
                # Keep the provider handles. Any money collected by an old link
                # goes through normal late-capture settlement and staff refund review.
                payments.filter(pk=payment.pk).update(status="canceled", updated_at=now)
            orders.filter(pk=order.pk).update(status="unfulfilled" if paid else "cancelled", closed_at=now)
            holds.filter(order_id=order.pk, released_at__isnull=True).update(
                released_at=now, release_reason="cancelled",
            )
            seats.filter(order_id=order.pk, status="unclaimed").update(status="void", voided_at=now)
            if paid:
                record_unfulfilled_due(apps, alias, order, payment, now)


def record_unfulfilled_due(apps, alias, order, payment, now):
    flags = apps.get_model("payments", "PaymentCaptureFlag").objects.using(alias)
    if flags.filter(payment_id=payment.pk, kind="late").filter(
        models.Q(refund_case__isnull=False) | ~models.Q(resolution="issue_received"),
    ).exists():
        # Separate-capture cases already account for late money on a cancelled charge.
        return
    refunds = apps.get_model("payments", "Refund").objects.using(alias)
    cases = apps.get_model("payments", "RefundCase").objects.using(alias).filter(
        payment_id=payment.pk, separate_capture=False,
    )
    reserved = refunds.filter(
        payment_id=payment.pk, capture_payment_key="", amended_by__isnull=True, status__in=("pending", "succeeded"),
    ).aggregate(total=models.Sum("amount"))["total"] or 0
    owed = payment.amount - reserved
    if owed <= 0:
        return
    fact = {"rule": "explicit_share", "reason_code": "order_unfulfilled", "order_id": order.pk, "share": str(owed)}
    case = cases.filter(status__in=("open", "approval_failed")).first()
    if case:
        snapshot = case.policy_snapshot or {}
        case.policy_snapshot = {**snapshot, "shares": [*snapshot.get("shares", ()), fact]}
        case.due_amount = owed
        case.updated_at = now
        case.save(update_fields=["due_amount", "policy_snapshot", "updated_at"])
    else:
        case = cases.create(
            payment_id=payment.pk, area="events", kind="request" if cases.filter(kind="due").exists() else "due",
            reason_code="order_unfulfilled", due_amount=owed, policy_snapshot={"shares": [fact]},
        )
    apps.get_model("events", "EventOrderDue").objects.using(alias).create(
        makerspace_id=order.makerspace_id, order_id=order.pk, kind="unfulfilled", amount=owed, refund_case_id=case.pk,
    )


class Migration(migrations.Migration):
    dependencies = [("events", "0103_help_action_assignees"), ("payments", "0053_capture_refund_balances")]

    operations = [
        migrations.RunPython(reconcile_pending_passes, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="eventorder",
            constraint=models.UniqueConstraint(
                fields=("series", "buyer"),
                condition=models.Q(kind="pass", status="pending"),
                name="event_one_pending_series_pass",
            ),
        ),
    ]
