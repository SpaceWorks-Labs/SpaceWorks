"""Fail-safe automatic To-Buy drafts for consumables at their reorder point (MI-40).

Two origins, one rule: at most one open item per origin, written by the system (no
actor), audited `procurement.auto_tobuy_created`, and announced to staff with the stock
`to_buy_created` event. A failure here never aborts the stock change that triggered it,
which is why both hooks run after commit and swallow every error.

- An inventory consumable (`InventoryProduct.is_consumable`) whose available quantity
  falls to or below `reorder_point`. Quantity math already happened in the availability
  module; this only reads the committed counts.
- A per-machine GRAMS `MachineConsumable` whose `remaining` falls to `low_threshold`.
  Every machine-origin row is a machines row (`kind=printing`, `machines.tobuy`).
A draft staff cancelled does not return until its stock was above the point again
(`restock_declined`, decision 2234).
Kernel consumable pools keep their own hook (`machines/low_stock.py`).
"""

import logging
from datetime import timedelta

from django.db import DatabaseError, transaction
from django.db.models import CharField, Exists, F, OuterRef
from django.db.models.functions import Cast
from django.utils import timezone

from apps.audit import services as audit
from apps.makerspaces.folded_capabilities import INVENTORY_TOBUY, MACHINES_TOBUY
from apps.procurement.models import ToBuyItem

logger = logging.getLogger(__name__)
OPEN = (ToBuyItem.Status.REQUESTED, ToBuyItem.Status.APPROVED, ToBuyItem.Status.ORDERED,
        ToBuyItem.Status.RECEIVED)


def _procurement_live(makerspace_id, key):
    """The space locked, or None while the origin's To-Buy switch is off (#128 C-9).

    Item origins feed `inventory.tobuy`, machine origins `machines.tobuy`; each switch
    only ever hides its own rows.
    """
    from apps.makerspaces.folded_capabilities import capability_on, require_capability_locked
    from apps.makerspaces.models import Makerspace
    from apps.separability.registry import runtime_active
    if not runtime_active("procurement"):
        return None
    space = Makerspace.objects.get(pk=makerspace_id)
    if not capability_on(space, key):
        return None
    # Lock order matches create_reorder_draft: makerspace first, then the origin row.
    return require_capability_locked(space, key)


def _open(**origin):
    return ToBuyItem.objects.filter(status__in=OPEN, moved_to_inventory_at__isnull=True, **origin).exists()


def _announce(item):
    from apps.machines.notifications_p2_stock import notify
    transaction.on_commit(lambda: notify(item, "to_buy_created"), robust=True)
    return item


def schedule_product(product_id):
    transaction.on_commit(lambda: draft_for_product(product_id), robust=True)


def _failed(origin_model, pk, *, machine_source=False):
    logger.exception("Automatic To-Buy failed", extra={"origin": origin_model._meta.label_lower, "origin_id": pk})
    relation = "machine__makerspace" if machine_source else "makerspace"
    try:
        row = origin_model.objects.select_related(relation).filter(pk=pk).first()
        if row is not None:
            space = row.machine.makerspace if machine_source else row.makerspace
            audit.record(None, "procurement.auto_tobuy_failed", makerspace=space, target=row)
    except DatabaseError:
        logger.exception("Automatic To-Buy failure audit unavailable", extra={"origin_id": pk})


def draft_for_product(product_id):
    from apps.inventory.models import InventoryProduct
    try:
        with transaction.atomic():
            makerspace_id = InventoryProduct.objects.values_list("makerspace_id", flat=True).get(pk=product_id)
            space = _procurement_live(makerspace_id, INVENTORY_TOBUY)
            if space is None:
                return None
            product = InventoryProduct.objects.select_for_update().get(pk=product_id)
            point = product.reorder_point
            if (not product.is_consumable or product.is_archived or point <= 0
                    or product.restock_declined or product.available_quantity > point or _open(source_product=product)):
                return None
            item = ToBuyItem.objects.create(
                makerspace=space, kind=ToBuyItem.Kind.HARDWARE, status=ToBuyItem.Status.REQUESTED,
                name=f"Restock: {product.name}"[:200], quantity=product.reorder_quantity or point,
                vendor_name=product.supplier, source_product=product,
            )
            audit.record(None, "procurement.auto_tobuy_created", makerspace=space, target=item, meta={
                "to_buy_item_id": item.pk, "product_id": product.pk,
                "available": product.available_quantity, "reorder_point": point})
            return _announce(item)
    except Exception:
        _failed(InventoryProduct, product_id)
        return None


def schedule_consumable(consumable_id):
    transaction.on_commit(lambda: draft_for_consumable(consumable_id), robust=True)


def draft_for_consumable(consumable_id):
    from apps.machines.models import MachineConsumable
    try:
        with transaction.atomic():
            row = MachineConsumable.objects.select_related("machine__machine_type").get(pk=consumable_id)
            space = _procurement_live(row.machine.makerspace_id, MACHINES_TOBUY)
            if space is None:
                return None
            row = MachineConsumable.objects.select_for_update(of=("self",)).select_related(
                "machine__machine_type").get(pk=consumable_id)
            threshold = row.low_threshold
            if (row.measurement != MachineConsumable.Measurement.GRAMS or threshold is None
                    or threshold <= 0 or row.restock_declined or row.remaining > threshold or not row.machine.is_active
                    or _open(source_consumable=row)):
                return None
            item = ToBuyItem.objects.create(
                makerspace=space, kind=ToBuyItem.Kind.PRINTING, status=ToBuyItem.Status.REQUESTED,
                name=f"Restock: {row.label} ({row.machine.name})"[:200], quantity=1,
                machine_type_id=row.machine.machine_type_id, source_consumable=row,
            )
            audit.record(None, "procurement.auto_tobuy_created", makerspace=space, target=item, meta={
                "to_buy_item_id": item.pk, "consumable_id": row.pk,
                "remaining": str(row.remaining), "threshold": str(threshold)})
            return _announce(item)
    except Exception:
        _failed(MachineConsumable, consumable_id, machine_source=True)
        return None


def sweep_auto_drafts(space, *, limit):
    from apps.audit.models import AuditLog
    from apps.inventory.models import InventoryProduct
    from apps.machines.models import MachineConsumable
    from apps.makerspaces.folded_capabilities import capability_on
    from apps.operations.cloud_jobs import bounded

    variants = (
        (INVENTORY_TOBUY, InventoryProduct.objects.filter(
            makerspace=space, is_consumable=True, is_archived=False, reorder_point__gt=0, restock_declined=False,
            available_quantity__lte=F("reorder_point")), "source_product_id", draft_for_product),
        (MACHINES_TOBUY, MachineConsumable.objects.filter(
            machine__makerspace=space, machine__is_active=True, measurement=MachineConsumable.Measurement.GRAMS,
            low_threshold__gt=0, restock_declined=False, remaining__lte=F("low_threshold")), "source_consumable_id", draft_for_consumable),
    )
    cutoff = timezone.now() - timedelta(minutes=15)
    for key, rows, origin, run in variants:
        if not capability_on(space, key):
            continue
        existing = ToBuyItem.objects.filter(makerspace=space, status__in=OPEN, moved_to_inventory_at__isnull=True,
                                            **{origin: OuterRef("pk")})
        failure = AuditLog.objects.filter(makerspace=space, action="procurement.auto_tobuy_failed",
            target_type=rows.model._meta.label_lower, target_id=Cast(OuterRef("pk"), CharField()), created_at__gt=cutoff)
        candidates = rows.exclude(Exists(existing)).exclude(Exists(failure)).order_by("pk").values_list("pk", flat=True)
        for pk in bounded.page(candidates[:limit], f"procurement-auto:{key}:{space.pk}"):
            run(pk)
