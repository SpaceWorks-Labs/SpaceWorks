"""Row-locked accounting authority for pooled machine consumables."""

from django.utils.translation import gettext
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.audit.command_retry import mutation_retry, repeated
from apps.core.lock_order import lock_makerspaces
from apps.inventory.restock_mark import rearm
from apps.machines.consumable_scope import pool_serves_machine
from apps.machines.models import (
    Machine,
    MachineConsumableAdjustment,
    MachineConsumablePool,
    MachineServiceRequest,
    MachineType,
)
from apps.machines.printer_capabilities import is_printer_type, validate_pool
from apps.machines.service_errors import ConsumablePoolRetired


def _grams(value, field):
    try:
        parsed = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({field: gettext("Enter a valid gram amount.")}) from exc
    if not parsed.is_finite() or parsed < 0:
        raise ValidationError({field: gettext("Enter a non-negative gram amount.")})
    return parsed


def _audit(actor, action, pool, *, target=None, **meta):
    audit.record(actor, action, makerspace=pool.makerspace, target=target or pool, meta=meta)


def _validate_pool(machine, pool, payload=None):
    try:
        validate_pool(machine, pool, payload)
    except DjangoValidationError as exc:
        raise ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages) from exc


@transaction.atomic
def create_pool(makerspace, actor, *, material, initial_grams, machine=None, machine_type=None, color="", color_hex="", brand="", lot_code="", low_threshold_grams=None, is_public=True):
    initial = _grams(initial_grams, "initial_grams")
    if not str(material).strip():
        raise ValidationError({"material": gettext("Material is required.")})
    color_hex = str(color_hex).strip().lower()
    if color_hex and (len(color_hex) != 7 or color_hex[0] != "#" or any(char not in "0123456789abcdef" for char in color_hex[1:])):
        raise ValidationError({"color_hex": gettext("Enter a colour in #RRGGBB format.")})
    if machine is not None and machine_type is not None:
        raise ValidationError({"machine_type": gettext("Choose either machine or machine_type, not both.")})
    lock_makerspaces((makerspace.pk,), role="write")
    if machine is not None:
        machine = Machine.objects.select_for_update().get(pk=machine.pk)
        if machine.makerspace_id != makerspace.pk:
            raise ValidationError({"machine": gettext("Machine must belong to this makerspace.")})
    if machine_type is not None:
        machine_type = MachineType.objects.select_for_update().get(pk=machine_type.pk)
        local_type = machine_type.makerspace_id == makerspace.pk
        global_builtin = machine_type.makerspace_id is None and machine_type.is_builtin
        if not (local_type or global_builtin):
            raise ValidationError({
                "machine_type": gettext("Machine type must be global or belong to this makerspace.")
            })
    threshold = None if low_threshold_grams is None else _grams(low_threshold_grams, "low_threshold_grams")
    pool = MachineConsumablePool.objects.create(
        makerspace=makerspace, machine=machine, machine_type=machine_type,
        material=str(material).strip(), color=str(color).strip(), color_hex=color_hex,
        brand=str(brand).strip(), lot_code=str(lot_code).strip(), initial_grams=initial,
        remaining_grams=initial, low_threshold_grams=threshold, is_public=is_public,
        created_by=actor,
    )
    if machine is not None:
        _validate_pool(machine, pool)
    scope = "machine" if machine is not None else "machine_type" if machine_type is not None else "makerspace"
    _audit(
        actor,
        "machine_consumable_pool.created",
        pool,
        pool_id=pool.pk,
        initial_grams=str(initial),
        scope=scope,
        machine_id=getattr(machine, "pk", None),
        machine_type_id=getattr(machine_type, "pk", None),
        is_public=is_public,
    )
    return pool


def _locked_pool(pool):
    lock_makerspaces((pool.makerspace_id,), role="write", serialize=True)
    return MachineConsumablePool.objects.select_for_update(of=("self",)).select_related("makerspace", "machine").get(pk=pool.pk)


def _apply(pool, actor, *, kind, delta, service_request=None, usage_entry=None, reason=""):
    delta = Decimal(delta).quantize(Decimal("0.01"))
    after = pool.remaining_grams + delta
    if after < 0:
        raise ValidationError({"grams": gettext('Only {remaining_grams} grams remain.').format(remaining_grams=pool.remaining_grams)})
    if after > pool.initial_grams:
        raise ValidationError({"grams": gettext("Adjustment would exceed initial grams.")})
    row = MachineConsumableAdjustment.objects.create(
        consumable_pool=pool, makerspace=pool.makerspace, kind=kind, quantity_delta=delta,
        service_request=service_request, usage_entry=usage_entry, reason=str(reason).strip(), created_by=actor,
    )
    pool.remaining_grams = after
    pool.save(update_fields=["remaining_grams", "updated_at"])
    rearm(pool, after - delta, after, pool.low_threshold_grams)
    _audit(actor, f"machine_consumable_pool.{kind}", pool, target=row, pool_id=pool.pk,
           adjustment_id=row.pk, quantity_delta=str(delta), remaining_grams=str(after),
           request_id=getattr(service_request, "pk", None), usage_entry_id=getattr(usage_entry, "pk", None))
    if delta < 0:
        from apps.machines.low_stock import maybe_flag_low_stock
        maybe_flag_low_stock(actor, pool)
    return row


@transaction.atomic
def reserve_for_request(service_request, actor, *, pool, planned_grams, machine):
    lock_makerspaces((service_request.makerspace_id, pool.makerspace_id), role="write", serialize=True)
    request = MachineServiceRequest.objects.select_for_update(of=("self",)).select_related("queue__makerspace", "bucket__machine__makerspace").get(pk=service_request.pk)
    locked = _locked_pool(pool)
    planned = _grams(planned_grams, "planned_grams")
    if not planned:
        raise ValidationError({"planned_grams": gettext("Planned grams must be greater than zero.")})
    if not locked.is_active:
        raise ValidationError({"consumable_pool": gettext("Consumable pool is retired.")})
    # `pool_serves_machine` ties the pool to the MACHINE's tenant; the check it replaced tied it to
    # the REQUEST's. Neither implies the other here -- nothing in this function validates the
    # machine against the request -- so both are asserted rather than trading one for the other.
    if locked.makerspace_id != request.makerspace_id or not pool_serves_machine(locked, machine):
        raise ValidationError({"consumable_pool": gettext("Consumable pool is incompatible with this machine service request.")})
    _validate_pool(machine, locked, request.capability_payload if is_printer_type(machine.machine_type) else None)
    if request.reserved_grams:
        raise ValidationError({"planned_grams": gettext("Consumable grams are already reserved.")})
    _apply(locked, actor, kind=MachineConsumableAdjustment.Kind.RESERVE, delta=-planned, service_request=request)
    request.run_consumable_pool = locked
    request.planned_grams = planned
    request.reserved_grams = planned
    request.save(update_fields=["run_consumable_pool", "planned_grams", "reserved_grams", "updated_at"])
    return request


@transaction.atomic
def reconcile_request(service_request, actor, *, actual_grams, reason=""):
    lock_makerspaces((service_request.makerspace_id,), role="write", serialize=True)
    request = MachineServiceRequest.objects.select_for_update(of=("self",)).select_related("run_consumable_pool", "queue__makerspace", "bucket__machine__makerspace").get(pk=service_request.pk)
    if request.run_consumable_pool_id is None or not request.reserved_grams:
        return request
    actual = _grams(actual_grams, "actual_grams")
    pool = _locked_pool(request.run_consumable_pool)
    from apps.machines.service_metering import clamp_reconcile_delta
    delta = clamp_reconcile_delta(pool, actor, request.reserved_grams - actual, service_request=request)
    if delta:
        _apply(pool, actor, kind=MachineConsumableAdjustment.Kind.RECONCILE, delta=delta, service_request=request, reason=reason)
    request.actual_consumed_grams = actual
    request.reserved_grams = Decimal("0")
    request.save(update_fields=["actual_consumed_grams", "reserved_grams", "updated_at"])
    return request


@transaction.atomic
def correct_pool(pool, actor, *, quantity_delta, reason, idempotency_key=""):
    if not str(reason).strip():
        raise ValidationError({"reason": gettext("A correction reason is required.")})
    signed = _signed_grams(quantity_delta, "quantity_delta")
    locked = _locked_pool(pool)
    # Before the retired check: a repeat of a saved correction is answered as saved, whatever happened to the pool since.
    prior, retry_meta = mutation_retry(
        locked, actor=actor, key=idempotency_key, actions=("machine_consumable_pool.correction",),
        payload=[str(signed), str(reason).strip()], area="machine-pool",
        lookup={"target_type": MachineConsumableAdjustment._meta.label_lower, "meta__pool_id": locked.pk},
    )
    if prior is not None:
        return repeated(locked, prior.created_at)
    if not locked.is_active:
        raise ConsumablePoolRetired()
    delta = abs(signed)
    if signed < 0:
        delta = -delta
    if not delta:
        raise ValidationError({"quantity_delta": gettext("Adjustment cannot be zero.")})
    _apply(locked, actor, kind=MachineConsumableAdjustment.Kind.CORRECTION, delta=delta, reason=reason,
           retry_meta=retry_meta)
    return locked


@transaction.atomic
def set_pool_visibility(pool, actor, *, is_public):
    locked = _locked_pool(pool)
    if locked.is_public == is_public:
        return locked
    previous = locked.is_public
    locked.is_public = is_public
    locked.save(update_fields=["is_public", "updated_at"])
    _audit(
        actor, "machine_consumable_pool.visibility_changed", locked, pool_id=locked.pk,
        **{"from": previous, "to": is_public},
    )
    return locked


def _signed_grams(value, field):
    try:
        parsed = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({field: gettext("Enter a valid gram amount.")}) from exc
    if not parsed.is_finite():
        raise ValidationError({field: gettext("Enter a finite gram amount.")})
    return parsed


@transaction.atomic
def retire_pool(pool, actor, *, reason):
    if not str(reason).strip():
        raise ValidationError({"reason": gettext("A retirement reason is required.")})
    locked = _locked_pool(pool)
    if not locked.is_active:
        return locked
    if locked.remaining_grams:
        _apply(locked, actor, kind=MachineConsumableAdjustment.Kind.RETIRE, delta=-locked.remaining_grams, reason=reason)
    locked.is_active = False
    locked.save(update_fields=["is_active", "updated_at"])
    _audit(actor, "machine_consumable_pool.retired", locked, pool_id=locked.pk)
    return locked


from apps.machines.metering import MeteringUnit, metering_unit_for_pool
from apps.machines.service_metering import _apply as _metered_apply
from apps.machines.service_metering import reconcile_request as _metered_reconcile
from apps.machines.service_metering import reserve_for_request as _metered_reserve

_legacy_reconcile_request = reconcile_request
from apps.machines.service_manual_usage import log_typed_manual_usage  # noqa: E402,F401 - re-export
_legacy_reserve_for_request = reserve_for_request


def _apply(*args, **kwargs):
    return _metered_apply(*args, **kwargs)


def reserve_for_request(service_request, actor, *, pool, planned_grams=None, planned_quantity=None, machine):
    return _metered_reserve(_legacy_reserve_for_request, service_request, actor, pool=pool, planned_grams=planned_grams, planned_quantity=planned_quantity, machine=machine)


def reconcile_request(service_request, actor, *, actual_grams=None, actual_quantity=None, reason=""):
    return _metered_reconcile(_legacy_reconcile_request, service_request, actor, actual_grams=actual_grams, actual_quantity=actual_quantity, reason=reason)
_legacy_create_pool = create_pool


@transaction.atomic
def create_pool(makerspace, actor, *, material, initial_grams=None, quantity=None, machine=None, machine_type=None, color="", color_hex="", brand="", lot_code="", low_threshold_grams=None, unit="grams", is_public=True, unit_cost=None, cost_currency="", cost_unit=""):
    from apps.machines.metering import ConsumablePoolUnit
    if unit not in ConsumablePoolUnit.values:
        raise ValidationError({"unit": gettext("Unsupported consumable pool unit.")})
    if initial_grams is None:
        initial_grams = quantity
    elif quantity is not None:
        raise ValidationError({"quantity": gettext("Provide quantity or initial_grams, not both.")})
    if initial_grams is None:
        raise ValidationError({"quantity": gettext("A starting quantity is required.")})
    scoped_type = machine.machine_type if machine is not None else machine_type
    if is_printer_type(scoped_type) and unit != ConsumablePoolUnit.GRAMS:
        raise ValidationError({"unit": gettext("Printer consumable pools use grams.")})
    from .consumable_costs import validate_price
    validate_price(unit_cost, cost_currency, cost_unit, unit)
    pool = _legacy_create_pool(makerspace, actor, material=material, initial_grams=initial_grams,
                               machine=machine, machine_type=machine_type, color=color, color_hex=color_hex, brand=brand,
                               lot_code=lot_code, low_threshold_grams=low_threshold_grams,
                               is_public=is_public)
    pool.unit, pool.unit_cost = unit, unit_cost
    pool.cost_currency, pool.cost_unit = cost_currency, cost_unit
    pool.save(update_fields=["unit", "unit_cost", "cost_currency", "cost_unit", "updated_at"])
    return pool
