"""Atomic service-request consumption debit authority."""

from decimal import Decimal, InvalidOperation

from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.ascii_int import MAX_BIGINT, ascii_int
from apps.inventory import availability
from apps.inventory.availability import InsufficientStock
from apps.inventory.restock_mark import rearm
from apps.machines.models import MachineConsumable, ServiceRequestConsumption
from apps.machines.service_errors import (
    ServiceConsumptionInvalid,
    ServiceInsufficientStock,
)
from apps.machines.services_consumables import lock_count_product

MAX_CONSUMPTION = Decimal("9999999999.99")


def debit_consumptions(service_request, actor, consumptions, *, outcome):
    """Debit submitted actual use while the caller holds the request row lock."""
    if outcome not in ServiceRequestConsumption.Outcome.values:
        raise ServiceConsumptionInvalid("Consumption outcome is invalid.")
    if not isinstance(consumptions, list):
        raise ServiceConsumptionInvalid("Consumptions must be a list.")
    if not service_request.assigned_machine_id:
        raise ServiceConsumptionInvalid("A machine must be assigned before consumption.")

    parsed = [_parse(row) for row in consumptions]
    ids = [row[0] for row in parsed]
    if len(ids) != len(set(ids)):
        raise ServiceConsumptionInvalid("A consumable may appear only once.")
    if not ids:
        return []

    rows = list(
        MachineConsumable.objects.select_for_update(of=("self",))
        .filter(pk__in=ids, machine_id=service_request.assigned_machine_id)
        .order_by("id")
    )
    by_id = {row.pk: row for row in rows}
    if len(by_id) != len(ids):
        raise ServiceConsumptionInvalid("Consumable is not linked to the assigned machine.")
    if ServiceRequestConsumption.objects.filter(
        service_request=service_request, machine_consumable_id__in=ids
    ).exists():
        raise ServiceConsumptionInvalid("Consumption has already been recorded for this request.")

    created = []
    quantities = dict(parsed)
    for row in rows:
        quantity = quantities[row.pk]
        if row.measurement == MachineConsumable.Measurement.COUNT:
            product = _debit_count(service_request, actor, row, quantity)
            snapshot = ServiceRequestConsumption.objects.create(
                service_request=service_request,
                machine_consumable=row,
                measurement=ServiceRequestConsumption.Measurement.COUNT,
                product=product,
                # Snapshot the product name so the report's product_label (read from
                # `label`) isn't blank for count-based consumption rows.
                label=product.name,
                quantity=quantity,
                created_by=actor,
                outcome=outcome,
            )
        else:
            _debit_grams(row, quantity)
            snapshot = ServiceRequestConsumption.objects.create(
                service_request=service_request,
                machine_consumable=row,
                measurement=ServiceRequestConsumption.Measurement.GRAMS,
                label=row.label,
                quantity=quantity,
                created_by=actor,
                outcome=outcome,
            )
        if row.measurement == MachineConsumable.Measurement.COUNT:
            from .consumable_costs import record_cost
            record_cost(makerspace=service_request.makerspace, source_kind="non_pool_consumption",
                        source_id=snapshot.pk, quantity=quantity, measurement_unit=snapshot.measurement,
                        price_source=product, actor=actor)
        created.append(snapshot)

    audit.record(
        actor,
        "machine_service.consumption_recorded",
        makerspace=service_request.makerspace,
        target=service_request,
        meta={
            "request_id": service_request.pk,
            "status": service_request.status,
            "outcome": outcome,
            "consumptions": [
                {"machine_consumable_id": row.machine_consumable_id, "quantity": str(row.quantity)}
                for row in created
            ],
        },
    )
    return created


def _parse(value):
    if not isinstance(value, dict):
        raise ServiceConsumptionInvalid("Each consumption must be an object.")
    consumable_id = value.get("machine_consumable_id")
    if isinstance(consumable_id, str):
        consumable_id = ascii_int(consumable_id)
    if type(consumable_id) is not int or not 0 < consumable_id <= MAX_BIGINT:
        raise ServiceConsumptionInvalid("machine_consumable_id is required.")
    try:
        quantity = Decimal(str(value.get("quantity")))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ServiceConsumptionInvalid("Consumption quantity must be numeric.") from exc
    if not quantity.is_finite() or quantity <= 0:
        raise ServiceConsumptionInvalid("Consumption quantity must be positive.")
    if quantity > MAX_CONSUMPTION:
        raise ServiceConsumptionInvalid(gettext("Enter a valid quantity."))
    quantity = quantity.quantize(Decimal("0.01"))
    if quantity <= 0:
        raise ServiceConsumptionInvalid("Consumption quantity must be at least 0.01.")
    return consumable_id, quantity


def _debit_count(service_request, actor, row, quantity):
    if quantity != quantity.to_integral_value():
        raise ServiceConsumptionInvalid("Count consumption must be a whole number.")
    product = lock_count_product(row.product_id, service_request.makerspace_id)
    try:
        return availability.consume_available(
            product,
            int(quantity),
            reason=f"Machine service request {service_request.pk} consumption",
            actor=actor,
        )
    except InsufficientStock as exc:
        raise ServiceInsufficientStock(str(exc)) from exc


def _debit_grams(row, quantity):
    if row.remaining < quantity:
        raise ServiceInsufficientStock(f"Only {row.remaining} grams remain.")
    row.remaining -= quantity
    row.save(update_fields=["remaining"])
    rearm(row, row.remaining + quantity, row.remaining, row.low_threshold)
