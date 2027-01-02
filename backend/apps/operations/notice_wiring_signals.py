"""COMP-1 (decision 976): the model signals that raise the operational notice events.

Each notice is a consequence of a row appearing or changing, and the rows have several writers (the workflow services,
admin actions, imports), so the producer sits on the row's own `post_save` instead of inside every writer. Receivers run
inside the writer's transaction and call the fail-safe adapters of `notice_wiring` (savepointed, id-only, never raising),
so a notice can neither undo nor block the write. Raw fixture loads are ignored.

* `MachineConsumablePool` -- raised on the save that CROSSES the low-stock level (the previous balance is read only while
  the new one is low); a pool saved while already low raises nothing more.
* `StockTransfer` -- an applied transfer, when it is first written.
* `WorkOrder` -- a new assignee, whether set at creation or by reassignment.
* `MachineDowntime` -- an opened period (tag-out has its own `safety.tagout` alert).
* `SupervisedParticipant` -- a supervisee added or re-added after removal.
* `GuestPass` -- a day pass sold from a product (free walk-in passes carry none).
"""
from django.db.models.signals import post_save, pre_save


def _skip(kwargs):
    return kwargs.get("raw", False)


def _previous(model, instance, *fields):
    if not instance.pk:
        return None
    return model.objects.filter(pk=instance.pk).values(*fields).first()


def register():
    from apps.machines.models import MachineConsumablePool, MachineDowntime, SupervisedParticipant
    from apps.maintenance.models import WorkOrder
    from apps.makerspaces.models import GuestPass
    from apps.operations.models import StockTransfer
    from . import notice_wiring as wiring

    def pool_before(sender, instance, **kwargs):
        instance._comp1_crossed = False
        if _skip(kwargs) or not wiring._pool_low(instance):
            return
        old = _previous(MachineConsumablePool, instance, "remaining_grams", "low_threshold_grams", "is_active")
        was_low = bool(old and old["is_active"] and old["low_threshold_grams"]
                       and 0 < old["low_threshold_grams"] and old["remaining_grams"] <= old["low_threshold_grams"])
        instance._comp1_crossed = not was_low

    def pool_after(sender, instance, **kwargs):
        if not _skip(kwargs) and getattr(instance, "_comp1_crossed", False):
            wiring.notify_consumable_low(instance)

    def transfer_after(sender, instance, created, **kwargs):
        if created and not _skip(kwargs) and instance.status == StockTransfer.Status.APPLIED:
            wiring.notify_stock_transfer(instance)

    def order_before(sender, instance, **kwargs):
        instance._comp1_new_assignee = False
        if _skip(kwargs) or not instance.assignee_id:
            return
        old = _previous(WorkOrder, instance, "assignee_id")
        changed = old is None or old["assignee_id"] != instance.assignee_id
        # Someone who opens an order already assigned to themselves is not told about their own act.
        self_made = old is None and instance.assignee_id == instance.created_by_id
        instance._comp1_new_assignee = bool(changed and not self_made)

    def order_after(sender, instance, **kwargs):
        if getattr(instance, "_comp1_new_assignee", False):
            wiring.notify_work_order_assigned(instance)

    def downtime_after(sender, instance, created, **kwargs):
        if created and not _skip(kwargs) and instance.ended_at is None and instance.kind != MachineDowntime.Kind.TAGOUT:
            wiring.notify_machine_downtime(instance)

    def participant_before(sender, instance, **kwargs):
        instance._comp1_added = False
        if _skip(kwargs) or instance.removed_at is not None:
            return
        old = _previous(SupervisedParticipant, instance, "removed_at")
        instance._comp1_added = old is None or old["removed_at"] is not None

    def participant_after(sender, instance, **kwargs):
        if getattr(instance, "_comp1_added", False):
            wiring.notify_supervised_session(instance)

    def pass_after(sender, instance, created, **kwargs):
        if created and not _skip(kwargs) and instance.kind == GuestPass.Kind.DAY and instance.product_id:
            wiring.notify_day_pass_sold(instance)

    for model, signal, handler in (
            (MachineConsumablePool, pre_save, pool_before), (MachineConsumablePool, post_save, pool_after),
            (StockTransfer, post_save, transfer_after), (WorkOrder, pre_save, order_before),
            (WorkOrder, post_save, order_after), (MachineDowntime, post_save, downtime_after),
            (SupervisedParticipant, pre_save, participant_before), (SupervisedParticipant, post_save, participant_after),
            (GuestPass, post_save, pass_after)):
        signal.connect(handler, sender=model, weak=False, dispatch_uid=f"comp1.{model.__name__}.{handler.__name__}")
