"""Typed manual usage logging, split out of service_consumable_pools (file ceiling).

When a ``service_request`` is linked, this joins the shared machine-service lock order
(C1): write fence -> request -> machine -> pool, the same order cancel/start/complete
and the device printer adapter use, and re-validates request/machine compatibility
under those locks. Unlinked usage keeps machine -> pool. Ledger arithmetic is unchanged.
"""

from django.utils.translation import gettext
from decimal import Decimal

from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError

from apps.machines.usage_attribution import lock_attributed_member, validate_attribution
from apps.core.lock_order import lock_makerspaces
from apps.audit import services as audit
from apps.audit.command_retry import booked_before, intent
from apps.machines.consumable_scope import pool_serves_machine
from apps.machines.metering import MeteringUnit, metering_unit_for_pool
from apps.machines.models import Machine, MachineConsumableAdjustment, MachineServiceRequest, MachineUsageEntry
from apps.machines.service_errors import ConsumablePoolRetired
from apps.machines.services import _retired
from apps.payments.money import trim_money


def _locked_link(service_request, machine, member=None):
    from apps.encryption.write_fence import assert_mapped_write_allowed
    makerspace_id = MachineServiceRequest.objects.filter(pk=service_request.pk).values_list("makerspace_id", flat=True).first()
    if makerspace_id is None:
        raise ValidationError({"service_request": gettext("Service request was not found.")})
    lock_makerspaces((makerspace_id, machine.makerspace_id), role="write", serialize=True)
    assert_mapped_write_allowed(makerspace_id)
    lock_attributed_member(member)
    request = MachineServiceRequest.objects.select_for_update(no_key=True, of=("self",)).select_related(
        "queue", "bucket").get(pk=service_request.pk)
    locked = Machine.objects.select_for_update(no_key=True, of=("self",)).select_related("makerspace").get(pk=machine.pk)
    if request.makerspace_id != locked.makerspace_id:
        raise ValidationError({"service_request": gettext("Service request must belong to this makerspace.")})
    compatible = (
        request.assigned_machine_id == locked.pk
        or (request.assigned_machine_id is None and request.bucket_id and request.bucket.machine_id == locked.pk)
        or (request.assigned_machine_id is None and request.queue_id
            and request.queue.machine_type_id == locked.machine_type_id)
    )
    if not compatible:
        raise ValidationError({"service_request": gettext("Service request is not compatible with this machine.")})
    return request, locked


def _usage_price(machine, member, price, *, pool, minutes, quantity, unit):
    if price is None and pool is None:
        from apps.payments.availability import charge_tracking_enabled
        from apps.payments.pricing import quote

        if charge_tracking_enabled(machine.makerspace, "machines"):
            priced = quote(machine.makerspace, "machines", member=member, params={
                "machine": machine, "minutes": minutes,
                "quantity": 0 if unit == MeteringUnit.MINUTES else quantity,
            })
            if priced.lines:
                price = priced.total
    if price is None:
        return None
    try:
        field = MachineUsageEntry._meta.get_field("price")
        parsed = field.to_python(price)
        field.run_validators(parsed)
    except DjangoValidationError as exc:
        raise ValidationError({"price": exc.messages}) from exc
    return trim_money(parsed)


@transaction.atomic
def log_typed_manual_usage(machine, actor, *, duration_minutes, outcome, percent_complete, reason="",
                           grams=0, quantity=None, metering_unit=None, pool=None, service_request=None,
                           note="", member=None, started_at=None, price=None, idempotency_key=""):
    from apps.machines.service_consumable_pools import _apply, _grams, _locked_pool, _validate_pool
    if service_request is not None:
        service_request, machine = _locked_link(service_request, machine, member)
    else:
        lock_makerspaces((machine.makerspace_id,), role="write", serialize=True)
        lock_attributed_member(member)
        machine = Machine.objects.select_for_update(no_key=True, of=("self",)).select_related("makerspace").get(pk=machine.pk)
    prior, retry = booked_before(
        MachineUsageEntry.objects, machine, actor=actor, key=idempotency_key, area="machine-usage",
        actions=("machine.typed_usage_logged",), lookup={"meta__machine_id": machine.pk}, payload=intent({
            "duration_minutes": duration_minutes, "outcome": outcome, "percent_complete": percent_complete,
            "reason": reason, "grams": grams, "quantity": quantity, "metering_unit": metering_unit, "pool": pool,
            "service_request": service_request, "note": note, "member": member, "started_at": started_at, "price": price}))
    if prior is not None:
        return prior
    _retired(machine)
    if outcome not in {"success", "failed"}:
        raise ValidationError({"outcome": gettext("Outcome must be success or failed.")})
    if type(duration_minutes) is not int or not 0 <= duration_minutes <= 2**31 - 1:
        raise ValidationError({"duration_minutes": gettext("Duration must be a whole number from 0 to 2147483647.")})
    if type(percent_complete) is not int or not 0 <= percent_complete <= 100:
        raise ValidationError({"percent_complete": gettext("Percent must be between 0 and 100.")})
    if outcome == "failed" and not str(reason).strip():
        raise ValidationError({"reason": gettext("A failure reason is required.")})
    grams = _grams(grams, "grams")
    quantity = grams if quantity is None else _grams(quantity, "quantity")
    if pool is not None:
        pool = _locked_pool(pool)
        if not pool_serves_machine(pool, machine):
            raise ValidationError({"consumable_pool": gettext("Consumable pool is incompatible with this machine.")})
        if not pool.is_active:
            raise ConsumablePoolRetired()
        _validate_pool(machine, pool)
    configured_unit = (machine.machine_type.capability_config or {}).get("metering_unit")
    usage_unit = metering_unit or (metering_unit_for_pool(pool.unit) if pool else configured_unit) or MeteringUnit.WEIGHT
    if usage_unit not in MeteringUnit.values:
        raise ValidationError({"metering_unit": gettext("Unsupported metering unit.")})
    if pool is not None and metering_unit_for_pool(pool.unit) != usage_unit:
        raise ValidationError({"metering_unit": gettext("Consumable pool unit is incompatible with this metering unit.")})
    member = validate_attribution(machine, member, started_at)
    minutes = Decimal(duration_minutes) * percent_complete / 100
    price = _usage_price(machine, member, price, pool=pool, minutes=minutes, quantity=quantity, unit=usage_unit)
    entry = MachineUsageEntry.objects.create(
        member=member, started_at=started_at,
        machine=machine, hours=(minutes / 60).quantize(Decimal("0.01")),
        source=MachineUsageEntry.Source.TYPED_MANUAL, service_request=service_request, consumable_pool=pool,
        duration_minutes=duration_minutes, outcome=outcome, percent_complete=percent_complete,
        reason=str(reason).strip(), consumed_grams=grams, note=str(note).strip(), logged_by=actor,
        metering_unit=usage_unit, consumed_quantity=quantity, price=price,
    )
    if pool is not None and quantity:
        _apply(pool, actor, kind=MachineConsumableAdjustment.Kind.MANUAL, delta=-quantity, usage_entry=entry, service_request=service_request, reason=reason, metering_unit=usage_unit)
    audit.record(actor, "machine.typed_usage_logged", makerspace=machine.makerspace, target=entry, meta={
        "machine_id": machine.pk, "usage_entry_id": entry.pk, "duration_minutes": duration_minutes,
        "outcome": outcome, "grams": str(grams), "quantity": str(quantity), "metering_unit": usage_unit,
        "price": str(price) if price is not None else None,
        "retry_key": retry.get("retry_key"), "retry_digest": retry.get("retry_digest")})
    return entry
