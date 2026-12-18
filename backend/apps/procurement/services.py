from django.utils.translation import gettext
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_related_makerspaces
from apps.admin_api.serializers_inventory import InventoryProductAdminCreateSerializer
from apps.admin_api.views_inventory import _assert_box_in_makerspace, _assert_category_in_makerspace
from apps.audit import services as audit
from apps.inventory import availability
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.inventory.models import InventoryProduct
from apps.inventory.tracking_conversion import MAX_CONVERSION_UNITS, add_units
from apps.makerspaces.folded_capabilities import require_capability, tobuy_key
from apps.procurement import access
from apps.procurement.models import ToBuyItem
from apps.procurement.services_drafts import create_hardware_draft, create_reorder_draft


class MoveMode:
    CREATE = "create"
    TOPUP = "topup"


class PrintingTarget:
    SPOOL = "spool"
    PRINTER = "printer"


def move_to_inventory(
    actor,
    item,
    *,
    mode,
    product_id=None,
    quantity,
    box_id=None,
    category_id=None,
    tracking_mode=None,
    is_public,
    public_availability_mode,
    show_public_count,
    public_self_checkout_enabled,
    name=None,
    description="",
):
    with transaction.atomic():
        locked = lock_related_makerspaces(
            ToBuyItem.objects.select_related('makerspace')
            .filter(pk=item.pk), role="write",
        ).select_for_update(of=('self',)).get()
        _assert_move_allowed(actor, locked, ToBuyItem.Kind.HARDWARE)
        quantity = _positive_quantity(quantity)

        if mode == MoveMode.CREATE:
            product = _create_inventory_product(
                locked,
                box_id=box_id,
                category_id=category_id,
                tracking_mode=tracking_mode,
                is_public=is_public,
                public_availability_mode=public_availability_mode,
                show_public_count=show_public_count,
                public_self_checkout_enabled=public_self_checkout_enabled,
                name=name,
                description=description,
            )
        elif mode == MoveMode.TOPUP:
            product = _topup_product(locked, product_id)
        else:
            raise ValidationError({"mode": gettext("Use create or topup.")})

        if product.tracking_mode == "individual":
            # Decision 1091: an individual item's stock is its units. Received hardware becomes units, never a bare
            # bucket credit that would leave stock without units to issue.
            product = lock_related_makerspaces(
                InventoryProduct.objects.select_related('makerspace')
                .filter(pk=product.pk), role="write",
            ).select_for_update(of=('self',)).get()
            if quantity > MAX_CONVERSION_UNITS:
                raise ValidationError({"detail": gettext("Too many individual units for one stock move."),
                                       "code": "conversion_unit_limit"})
            add_units(product, quantity)
        else:
            try:
                product = availability.adjust_quantities(
                    product,
                    delta_available=quantity,
                    delta_damaged=0,
                    delta_lost=0,
                    reason=f"Received from to-buy #{locked.id}",
                    actor=actor,
                )
            except availability.InsufficientStock as exc:
                raise ValidationError({"quantity": str(exc)}) from exc

        locked.moved_to_inventory_at = timezone.now()
        locked.resulting_product = product
        locked.save(update_fields=["moved_to_inventory_at", "resulting_product", "updated_at"])
        audit.record(
            actor,
            "procurement.moved_to_inventory",
            makerspace=locked.makerspace,
            target=locked,
            meta={
                "item_id": locked.id,
                "product_id": product.id,
                "quantity": quantity,
                "mode": mode,
            },
        )
        return product


def move_to_printing(actor, item, *, target, data):
    with transaction.atomic():
        # `machine_type` is deliberately NOT select_related here: it is nullable, so
        # Django emits a LEFT OUTER JOIN and Postgres refuses outright --
        # "FOR UPDATE cannot be applied to the nullable side of an outer join". The
        # attribute is read a few lines down and lazy-loads in one extra query, which is
        # free next to the writes this transaction already performs. `makerspace` is
        # non-nullable, so its INNER JOIN is fine to lock against.
        locked = lock_related_makerspaces(
            ToBuyItem.objects.select_related('makerspace')
            .filter(pk=item.pk), role="write",
        ).select_for_update(of=('self',)).get()
        _assert_move_allowed(actor, locked, ToBuyItem.Kind.PRINTING)
        from apps.machines.procurement import move_received_printing
        result = move_received_printing(
            locked.makerspace,
            actor,
            target=target,
            data=data,
            machine_type=locked.machine_type,
            source_pool=locked.source_pool,
        )
        if target == PrintingTarget.SPOOL:
            locked.resulting_pool = result
            update_fields = ["moved_to_inventory_at", "resulting_pool", "updated_at"]
        elif target == PrintingTarget.PRINTER:
            locked.resulting_machine = result
            update_fields = ["moved_to_inventory_at", "resulting_machine", "updated_at"]
        else:
            raise ValidationError({"target": gettext("Use spool or printer.")})
        locked.moved_to_inventory_at = timezone.now()
        locked.save(update_fields=update_fields)
        audit.record(actor, "procurement.moved_to_printing", makerspace=locked.makerspace, target=locked, meta={"item_id": locked.id, "target": target, "result_id": result.id, "kernel": True})
        return result

def _assert_move_allowed(actor, item, expected_kind):
    from apps.accounts.bare_lookup import get_or_bare_404

    require_capability(item.makerspace, tobuy_key(item.kind))
    get_or_bare_404(access.scope_items(ToBuyItem.objects.all(), actor, item.makerspace_id), pk=item.pk)
    if item.source_shop_variant_id or item.source_consumable_id:
        raise ValidationError({"detail": gettext("Use the purchase's own stock workflow."),
                               "code": "procurement_origin_move_forbidden"})
    if item.kind != expected_kind:
        raise ValidationError({"kind": gettext('Item must be {expected_kind}.').format(expected_kind=expected_kind)})
    if item.status != ToBuyItem.Status.RECEIVED:
        raise ValidationError({"status": gettext("Item must be received before it can be moved.")})
    if item.moved_to_inventory_at is not None:
        raise ValidationError({"detail": gettext("Already moved to inventory.")})


def _positive_quantity(value):
    try:
        quantity = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"quantity": gettext("Quantity must be a positive integer.")}) from exc
    if quantity < 1:
        raise ValidationError({"quantity": gettext("Quantity must be at least 1.")})
    if quantity > MAX_STOCK_QUANTITY:
        raise ValidationError({"detail": gettext("Receipt quantity is out of range."), "code": "quantity_out_of_range"})
    return quantity


def _create_inventory_product(
    item,
    *,
    box_id,
    category_id,
    tracking_mode,
    is_public,
    public_availability_mode,
    show_public_count,
    public_self_checkout_enabled,
    name,
    description,
):
    payload = {
        "name": (name or "").strip(),
        "description": description or "",
        "box": box_id,
        "category": category_id,
        "tracking_mode": tracking_mode,
        "is_public": is_public,
        "public_availability_mode": public_availability_mode,
        "show_public_count": show_public_count,
        "public_self_checkout_enabled": public_self_checkout_enabled,
    }
    serializer = InventoryProductAdminCreateSerializer(data=payload)
    serializer.is_valid(raise_exception=True)
    _assert_box_in_makerspace(serializer.validated_data.get("box"), item.makerspace_id)
    _assert_category_in_makerspace(serializer.validated_data.get("category"), item.makerspace_id)
    return serializer.save(makerspace=item.makerspace)


def _topup_product(item, product_id):
    # A reorder or auto To-Buy refills its origin product (MI-40): the origin is the
    # default target and no other product may be credited with it.
    if item.source_product_id:
        if product_id and int(product_id) != item.source_product_id:
            raise ValidationError({"product_id": gettext("This item restocks its source product.")})
        product_id = item.source_product_id
    if not product_id:
        raise ValidationError({"product_id": gettext("This field is required for topup.")})
    try:
        product = InventoryProduct.objects.select_related("makerspace").select_for_update(of=("self",)).get(
            pk=product_id,
            makerspace_id=item.makerspace_id,
        )
    except InventoryProduct.DoesNotExist as exc:
        raise Http404() from exc
    if product.is_archived:
        # Stock credited to an archived item would sit invisible; restore the item first.
        raise ValidationError({"product_id": gettext("This item is archived; restore it before receiving stock into it.")})
    return product
