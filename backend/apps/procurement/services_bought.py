"""Mark a To-Buy item bought (#94): what was paid, to whom, how, and the receipt.

One transaction records the purchase in the finance ledger (`ledger_api.record_expense`,
idempotent per item, `source_kind="procurement.to_buy"`), marks the item received, and,
when the item came from a consumable, puts the stock back up the only ways stock moves:
`inventory/availability.py` for an item, the consumable ledger for a machine consumable.
Money never moves here: it records that staff already paid.

Who may record it (#94): inventory rows the Space Manager or the Inventory Manager;
machine rows the Machine Manager for that machine type or the Space Manager. That is the
shared finance answer `finance_view(...).may_record(domain, machine_type_id)` plus the
procurement stream authority. No approval threshold. Staff limited to one unit: only items
their unit added (`access.require_own_unit`).
"""

from django.utils.translation import gettext
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.lock_order import lock_related_makerspaces
from apps.audit import services as audit
from apps.makerspaces.folded_capabilities import require_capability, tobuy_key
from apps.payments.money import quantize_money
from apps.procurement import access
from apps.procurement.models import ToBuyItem, Vendor

OPEN = (ToBuyItem.Status.REQUESTED, ToBuyItem.Status.APPROVED, ToBuyItem.Status.ORDERED)
SOURCE_KIND = "procurement.to_buy"


def purchase_entries():
    from apps.payments.models_ledger_entries import LedgerEntry

    return LedgerEntry.objects.filter(kind=LedgerEntry.Kind.EXPENSE, source_kind=SOURCE_KIND, voided_at__isnull=True)


def purchase_recorded(item, *, lock=False):
    rows = purchase_entries().filter(makerspace_id=item.makerspace_id, source_id=str(item.pk))
    return rows.select_for_update().exists() if lock else rows.exists()


def cost_currencies(item, values):
    from apps.payments.models import MakerspacePaymentSettings

    changed = {}
    for cost, currency in (("estimated_unit_cost", "estimated_currency"), ("actual_unit_cost", "actual_currency")):
        if cost in values:
            changed[currency] = ((getattr(item, currency, "") or
                                  MakerspacePaymentSettings.for_makerspace(item.makerspace).default_currency)
                                 if values[cost] is not None else "")
    return changed


def ledger_scope(item):
    """(domain, machine_type_id) the purchase is recorded under (#100 visibility)."""
    if item.kind == ToBuyItem.Kind.PRINTING:
        return "machines", access.provenance_machine_type_id(item) or item.machine_type_id
    return "inventory", None


def _vendor(item, vendor_id):
    if vendor_id is None:
        return None
    vendor = Vendor.objects.filter(pk=vendor_id, makerspace_id=item.makerspace_id, is_archived=False).first()
    if vendor is None:
        raise ValidationError({"vendor_id": gettext("Choose a vendor of this makerspace.")})
    return vendor


def _restock(actor, item, refill_amount):
    """Credit the origin, if any. Returns (kind, id) of what was credited."""
    if item.source_product_id:
        from apps.inventory.models import InventoryProduct
        from apps.inventory.tracking_conversion import MAX_CONVERSION_UNITS
        from apps.procurement.services import MoveMode, move_to_inventory

        origin = InventoryProduct.objects.select_for_update().filter(
            pk=item.source_product_id, makerspace_id=item.makerspace_id,
        ).first()
        if origin is None or origin.is_archived:
            audit.record(actor, "procurement.restock_skipped", makerspace=item.makerspace, target=item,
                         meta={"reason": "product_unavailable", "quantity": item.quantity})
            return None, None
        if origin.tracking_mode == "individual" and item.quantity > MAX_CONVERSION_UNITS:
            audit.record(actor, "procurement.restock_skipped", makerspace=item.makerspace, target=item,
                         meta={"reason": "conversion_unit_limit", "quantity": item.quantity})
            return None, None
        product = move_to_inventory(
            actor, item, mode=MoveMode.TOPUP, quantity=item.quantity, is_public=False,
            public_availability_mode="status_only", show_public_count=False,
            public_self_checkout_enabled=False)
        return "product", product.pk
    if item.source_shop_variant_id:
        # Release 2 L22: a shop restock goes back on the shop shelf, exactly once.
        from apps.shop.restock import restock_from_to_buy
        variant = restock_from_to_buy(actor, item)
        return ("shop_variant", variant.pk) if variant is not None else (None, None)
    if item.source_consumable_id:
        if refill_amount is None:
            raise ValidationError({"refill_amount": gettext("Say how much material arrived for this machine consumable.")})
        from apps.procurement.services_refill import refill_consumable
        row = refill_consumable(actor, item, refill_amount)
        return "consumable", row.pk
    return None, None


def stamp_progress(item, actor, previous_status=None):
    """Date an item that was just ordered or received, on creation as on a later change.

    A row received without a date (older data) is dated before it leaves that status: the date is
    what keeps a cancelled purchase and its receipts (``ever_received``).
    """
    if previous_status == item.status:
        return
    updates, now = [], timezone.now()
    if item.status == ToBuyItem.Status.ORDERED and item.ordered_at is None:
        item.ordered_at, item.purchaser = now, actor
        updates.extend(["ordered_at", "purchaser"])
    if ToBuyItem.Status.RECEIVED in (item.status, previous_status) and item.received_at is None:
        item.received_at = now
        updates.append("received_at")
        if item.purchaser_id is None:
            item.purchaser = actor
            updates.append("purchaser")
    if updates:
        item.save(update_fields=[*updates, "updated_at"])


@transaction.atomic
def mark_bought(actor, item, *, amount, currency, method, reference="", receipt_id=None, vendor_id=None,
                vendor_name="", refill_amount=None, entry_date=None):
    from apps.payments import ledger_api
    from apps.payments.finance_scope import finance_view
    from apps.machines.service_errors import MachineRetired


    locked = lock_related_makerspaces(
        ToBuyItem.objects.select_related('makerspace')
        .filter(pk=item.pk), role="write",
    ).select_for_update(of=('self',)).get()
    require_capability(locked.makerspace, tobuy_key(locked.kind))
    if locked.status not in OPEN:
        raise ValidationError({"status": gettext("Only an open To-Buy item can be marked bought.")})
    if not access.can_manage_kind(actor, locked.makerspace_id, locked.kind):
        raise PermissionDenied()
    access.require_own_unit(actor, locked)
    domain, machine_type_id = ledger_scope(locked)
    if not finance_view(actor, locked.makerspace_id).may_record(domain, machine_type_id):
        raise PermissionDenied(gettext("You cannot record spending in this area."))
    try:
        amount = Decimal(amount)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({"amount": gettext("Enter what was paid.")}) from exc
    if not amount.is_finite() or amount <= 0:
        raise ValidationError({"amount": gettext("Enter what was paid.")})
    vendor = _vendor(locked, vendor_id)
    supplier = (vendor.name if vendor else str(vendor_name or "").strip() or locked.vendor_name)[:200]
    entry = ledger_api.record_expense(
        locked.makerspace, domain, machine_type_id, amount, currency, method, reference, receipt_id,
        SOURCE_KIND, locked.pk, actor, category="to_buy", description=f"To-Buy: {locked.name}"[:300],
        entry_date=entry_date, counterparty=supplier[:150])
    previous_status = locked.status
    now = timezone.now()
    locked.status, locked.received_at, locked.purchaser = ToBuyItem.Status.RECEIVED, now, actor
    locked.ordered_at = locked.ordered_at or now
    locked.vendor, locked.vendor_name = vendor, supplier
    locked.actual_unit_cost = quantize_money(entry.amount / max(locked.quantity, 1), entry.currency)
    locked.actual_currency = entry.currency
    locked.save(update_fields=["status", "received_at", "ordered_at", "purchaser", "vendor", "vendor_name",
                               "actual_unit_cost", "actual_currency", "updated_at"])
    try:
        credited, credited_id = _restock(actor, locked, refill_amount)
    except MachineRetired:
        audit.record(actor, "procurement.restock_skipped", makerspace=locked.makerspace, target=locked,
                     meta={"reason": "machine_retired", "quantity": locked.quantity})
        credited, credited_id = None, None
    audit.record(actor, "procurement.bought", makerspace=locked.makerspace, target=locked, meta={
        "item_id": locked.pk, "ledger_entry_id": entry.pk, "vendor_id": getattr(vendor, "pk", None),
        "domain": domain, "machine_type_id": machine_type_id, "quantity": locked.quantity,
        "amount": str(entry.amount), "currency": entry.currency, "previous_status": previous_status,
        "status": locked.status, "actual_unit_cost": str(locked.actual_unit_cost),
        "credited_product_id": credited_id if credited == "product" else None,
        "credited_consumable_id": credited_id if credited == "consumable" else None,
        "credited_shop_variant_id": credited_id if credited == "shop_variant" else None,
    })
    return locked
