"""Audited, row-locked mutations for machine consumables."""
from django.utils.translation import gettext
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import DecimalValidator
from django.db import IntegrityError, transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.core.lock_order import lock_related_makerspaces
from apps.audit.command_retry import mutation_retry, repeated
from apps.audit.services import record
from apps.inventory import availability
from apps.inventory.models import InventoryProduct, TrackingMode
from apps.inventory.restock_mark import rearm
from apps.machines import access
from apps.machines.models import Machine, MachineConsumable
from apps.machines.service_errors import ConsumableProductUnavailable


def count_product_usable(product):
    return product is not None and not product.is_archived and product.tracking_mode == TrackingMode.QUANTITY


def lock_count_product(product_id, makerspace_id):
    product = InventoryProduct.objects.select_for_update().filter(
        pk=product_id, makerspace_id=makerspace_id,
    ).first()
    if not count_product_usable(product):
        raise ConsumableProductUnavailable()
    return product


def _audit(machine, actor, action, meta):
    record(
        actor,
        action,
        makerspace=machine.makerspace,
        target=machine,
        target_type="machine",
        meta=meta,
    )


def _active(machine):
    if not machine.is_active:
        from apps.machines.service_errors import MachineRetired  # decision 1136
        raise MachineRetired()


def _decimal(value, field):
    try:
        value = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({field: gettext("Enter a valid quantity.")}) from None
    if not value.is_finite():
        raise ValidationError({field: gettext("Enter a finite quantity.")})
    storage_field = MachineConsumable._meta.get_field("remaining")
    try:
        DecimalValidator(storage_field.max_digits, storage_field.decimal_places)(value)
    except DjangoValidationError as exc:
        raise ValidationError({field: exc.messages}, code=exc.code) from exc
    return value


@transaction.atomic
def link_consumable(
    machine,
    actor,
    *,
    measurement,
    product=None,
    label="",
    remaining=Decimal("0"),
    low_threshold=None,
    note="",
):
    if not access.can_manage_machine(actor, machine):
        raise PermissionDenied()
    machine = lock_related_makerspaces(
        Machine.objects.select_related('makerspace')
        .filter(pk=machine.pk), role="write",
    ).select_for_update(of=('self',)).get()
    _active(machine)
    if measurement not in MachineConsumable.Measurement.values:
        raise ValidationError({"measurement": gettext("Invalid measurement.")})

    label = label.strip()
    if measurement == MachineConsumable.Measurement.COUNT:
        if product is None:
            raise ValidationError({"product_id": gettext("A product is required for count mode.")})
        product = InventoryProduct.objects.select_for_update().filter(pk=product.pk).first()
        if product is None or product.makerspace_id != machine.makerspace_id:
            raise NotFound()  # 733/1085: foreign and missing ids answer identically
        if product.is_archived:
            raise ValidationError({"product_id": gettext("Archived products cannot be linked.")})
        if product.tracking_mode != TrackingMode.QUANTITY:
            raise ValidationError({"product_id": gettext("Only quantity-tracked products can be linked.")})
        label = ""
        remaining = Decimal("0")
    else:
        if product is not None:
            raise ValidationError({"product_id": gettext("Gram consumables are not inventory products.")})
        if not label:
            raise ValidationError({"label": gettext("A label is required for grams mode.")})
        remaining = _decimal(remaining, "remaining")
        if remaining < 0:
            raise ValidationError({"remaining": gettext("Remaining grams cannot be negative.")})

    if low_threshold is not None:
        low_threshold = _decimal(low_threshold, "low_threshold")
    if low_threshold is not None and low_threshold < 0:
        raise ValidationError({"low_threshold": gettext("Low threshold cannot be negative.")})
    try:
        row = MachineConsumable.objects.create(
            machine=machine,
            measurement=measurement,
            product=product,
            label=label,
            remaining=remaining,
            low_threshold=low_threshold,
            note=note.strip(),
            created_by=actor,
        )
    except IntegrityError:
        raise ValidationError({"product_id": gettext("This product is already linked.")}) from None
    _audit(
        machine,
        actor,
        "machine.consumable_linked",
        {
            "consumable_id": row.pk,
            "measurement": measurement,
            "product_id": row.product_id,
            "label": row.label,
        },
    )
    return row


@transaction.atomic
def unlink_consumable(machine, actor, consumable):
    if not access.can_manage_machine(actor, machine):
        raise PermissionDenied()
    machine = lock_related_makerspaces(
        Machine.objects.select_related('makerspace')
        .filter(pk=machine.pk), role="write",
    ).select_for_update(of=('self',)).get()
    row = MachineConsumable.objects.select_for_update(of=("self",)).filter(
        pk=consumable.pk, machine=machine
    ).first()
    if row is None:
        raise ValidationError(gettext("Consumable is not linked to this machine."))
    from apps.separability.registry import runtime_active
    if runtime_active("procurement"):
        from apps.procurement.services_refill import has_unresolved_item
        if has_unresolved_item(row):
            raise ValidationError(gettext("A restock for this consumable is still open; resolve it first."))
    meta = {
        "consumable_id": row.pk,
        "measurement": row.measurement,
        "product_id": row.product_id,
        "label": row.label,
    }
    row.delete()
    _audit(machine, actor, "machine.consumable_unlinked", meta)


@transaction.atomic
def log_consumption(machine, actor, consumable, quantity, *, idempotency_key=""):
    if not access.can_operate_machine(actor, machine):
        raise PermissionDenied()
    machine = lock_related_makerspaces(
        Machine.objects.select_related('makerspace')
        .filter(pk=machine.pk), role="write",
    ).select_for_update(of=('self',)).get()
    row = (
        MachineConsumable.objects.select_for_update(of=("self",))
        .filter(pk=consumable.pk, machine=machine)
        .first()
    )
    quantity = _decimal(quantity, "quantity")
    # Before the retired check: a repeat of a saved use is answered as saved, whatever happened to the machine since.
    prior, retry_meta = mutation_retry(
        machine, actor=actor, key=idempotency_key, actions=("machine.consumption_logged",),
        payload=[consumable.pk, str(quantity.quantize(Decimal("0.01")))], area="machine-consumption",
    )
    if prior is not None and row is not None:
        return repeated(row, prior.created_at)
    _active(machine)
    if row is None:
        raise ValidationError(gettext("Consumable is not linked to this machine."))
    if quantity <= 0:
        raise ValidationError({"quantity": gettext("Quantity must be greater than zero.")})

    if row.measurement == MachineConsumable.Measurement.COUNT:
        if quantity != quantity.to_integral_value():
            raise ValidationError({"quantity": gettext("Count consumption must be a whole number.")})
        row.product = availability.consume_available(
            lock_count_product(row.product_id, machine.makerspace_id),
            int(quantity),
            reason=f"Consumed by machine {machine.pk}: {machine.name}",
            actor=actor,
        )
    else:
        if row.remaining < quantity:
            raise ValidationError({"quantity": gettext('Only {remaining} grams remain.').format(remaining=row.remaining)})
        row.remaining -= quantity
        row.save(update_fields=["remaining"])
        rearm(row, row.remaining + quantity, row.remaining, row.low_threshold)
        from apps.separability.registry import runtime_active
        if runtime_active("procurement"):
            from apps.procurement.auto_drafts import schedule_consumable
            schedule_consumable(row.pk)

    meta = {"measurement": row.measurement, "quantity": str(quantity)}
    if retry_meta:
        meta["retry_key"] = retry_meta["retry_key"]
        meta["retry_digest"] = retry_meta["retry_digest"]
    if row.product_id:
        meta["product_id"] = row.product_id
    else:
        meta["label"] = row.label
    _audit(machine, actor, "machine.consumption_logged", meta)
    return row
