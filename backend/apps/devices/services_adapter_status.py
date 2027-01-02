"""Status reports and typed events from an adapter (idempotent, bounded, schema-validated)."""
from collections import Counter
from datetime import datetime, timedelta, timezone as dt_timezone
from uuid import UUID as OperationUUID

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.devices.adapter_access import (
    adapter_device, adapters_enabled, addressed_report_binding, declared, locked_report_binding, require_adapters,
    switch_for,
)
from apps.devices.adapters.caps import events as events_cap
from apps.devices.adapters.registry import CAPABILITIES, event_schema, status_schema
from apps.devices.adapters.schema import EPOCH, UUID, errors, obj, storage_errors
from apps.devices.adapter_event_handlers import handle
from apps.devices.models import AdapterBinding, AdapterEvent, AdapterProfile, AdapterStatus
from apps.devices import services_adapter_detect as detect
from apps.devices import services_adapter_history as history
from apps.devices.report_replay import binding_generation, intent_sha256, receipt_key_matches, scoped_receipt, target_audits, validation_before_lookup
from apps.devices.services_adapter_safety import track_idle, track_switched_on
from apps.devices.services_offline import record_activity_locked
from apps.devices.services_adapter_core import MAX_ITEMS, AdapterError, check, check_storage_envelope

MIN_INTERVAL_SECONDS = 5
MAX_FUTURE_SECONDS = 300
STATUS_BODY = obj({"items": {"type": "array", "maxItems": MAX_ITEMS, "items": {"type": "object"}}}, ["items"])
STATUS_STORAGE = obj({"items": {**STATUS_BODY["properties"]["items"], "items": status_schema(CAPABILITIES)}}, ["items"])
EVENT_VALUE = {"type": ["string", "number", "boolean", "object"], "maxLength": 512, "minimum": -1000000000,
               "maximum": 1000000000, "maxProperties": 20}
EVENT_ITEM = obj({"operation_id": UUID, "binding_id": UUID, "type": {"type": "string", "maxLength": 48},
                  "observed_at": EPOCH,
                  "data": {"type": "object", "maxProperties": 20, "additionalProperties": EVENT_VALUE}},
                 ["operation_id", "type", "observed_at", "data"])
EVENT_IDENTITY = obj({"operation_id": UUID, "binding_id": UUID, "type": EVENT_ITEM["properties"]["type"]},
                     ["operation_id", "type"], extra=True)
EVENTS_BODY = obj({"events": {"type": "array", "maxItems": MAX_ITEMS, "items": {"type": "object"}}}, ["events"])


def _moment(epoch, now):
    value = datetime.fromtimestamp(epoch, tz=dt_timezone.utc)
    if value > now + timedelta(seconds=MAX_FUTURE_SECONDS):
        raise AdapterError("observed_in_future", "The observation time is in the future.")
    return value


def _config_version(device):
    profile = AdapterProfile.objects.filter(device=device).first()
    return profile.config_version if profile else 0


def store_status(principal, body):
    """Return one result per item after validating the batch."""
    _check_status_storage(body)
    check(STATUS_BODY, body, label="status report")
    now = timezone.now()
    with transaction.atomic():
        device = adapter_device(principal, lock=True)
        prepared = []
        diagnostics_off = any("diagnostics" in item for item in body["items"]) and not adapters_enabled(
            device.makerspace_id, switch_for("diagnostics"))
        for item in body["items"]:
            try:
                binding = (None if diagnostics_off and "diagnostics" in item
                           else addressed_report_binding(device, None, item))
            except NotFound:
                binding = None
            observed = None
            if binding is not None:
                _check_status_item(binding.capabilities, item)
                observed = _moment(item["observed_at"], now)
            prepared.append((binding, item, observed))
        # Only a valid batch clears an offline edge and notifies recovery.
        record_activity_locked(device.makerspace, device, now=now)
        results = []
        for binding, item, observed in prepared:
            if binding is None:
                results.append({"binding_id": str(item.get("binding_id", "")), "result": "unknown_binding"})
            else:
                results.append({"binding_id": str(binding.pk), "result": _store_one(binding, item, now, observed)})
    return {"results": results, "config_version": _config_version(device), "server_time": int(now.timestamp())}


def _check_status_item(capabilities, item):
    check(status_schema(capabilities), item, label="status item")


def _check_status_storage(body):
    if not storage_errors(STATUS_STORAGE, body, limit=1, declared_lengths=False):
        return
    check_storage_envelope(STATUS_BODY, body, label="status report")
    for index, item in enumerate(body["items"]):
        if not errors(UUID, item.get("binding_id"), storage=False):
            _check_status_item(CAPABILITIES, item)
        else:
            check({}, item, label="status report", path=f"$.items[{index}]")


def _store_one(binding, item, now, observed):
    current = AdapterStatus.objects.select_for_update().filter(binding=binding).first()
    if current is not None and observed <= current.observed_at:
        return "stale"
    if current is not None and now - current.received_at < timedelta(seconds=MIN_INTERVAL_SECONDS):
        return "throttled"
    payload = {key: value for key, value in item.items() if key not in ("binding_id", "observed_at", "state")}
    stamps = {"idle_since": track_idle(current, item["state"], observed, item.get("power")),  # server-kept
              "switched_on_at": track_switched_on(current, observed, item.get("power"))}
    payload.update({name: stamp for name, stamp in stamps.items() if stamp is not None})
    if current is not None and "area_clear" not in payload and "area_clear" in current.payload:
        payload["area_clear"] = current.payload["area_clear"]  # the confirmation survives ordinary status reports
    AdapterStatus.objects.update_or_create(binding=binding, defaults={
        "makerspace_id": binding.makerspace_id, "state": item["state"], "payload": payload,
        "observed_at": observed, "received_at": now})
    history.record_status(binding, payload, observed)
    if isinstance(payload.get("diagnostics"), dict):
        detect.record_health(binding.device, payload["diagnostics"])
    return "stored"


def ingest_events(principal, body):
    """Append typed events; a repeated ``operation_id`` is a no-op (``duplicate``), an unknown type is refused."""
    check_storage_envelope(EVENTS_BODY, body, label="events body")
    types = _event_types(body)
    events_cap.check_event_input(EVENTS_BODY, EVENT_ITEM, body, types)  # body only: unstorable text answers alike
    require_adapters(principal.makerspace_id)
    check(EVENTS_BODY, body, label="events body")
    now = timezone.now()
    with transaction.atomic():
        device = adapter_device(principal, lock=True)
        claims = AdapterEvent.objects.filter(makerspace_id=device.makerspace_id, device=device)
        names = sorted(declared(device) | {events_cap.CAPABILITY.name})
        results, fresh = _prepare_events(device, claims, names, body["events"], now)

        seen = set()
        for _index, event in fresh:
            if event.operation_id in seen or claims.filter(operation_id=event.operation_id).exists():
                raise NotFound()
            seen.add(event.operation_id)

        stored = []
        for index, event in fresh:
            item = body["events"][index]
            try:
                with transaction.atomic():
                    event.save(force_insert=True)
            except IntegrityError as exc:
                if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "adapter_event_once":
                    raise
                events_cap.check_event_input(EVENTS_BODY, EVENT_ITEM, body, types)
                prior = _event_receipt(claims, event, rechecking=True)
                if prior is None:
                    _validate_event(item, event, event_schema(names, event.event_type)[1])
                    raise NotFound() from exc
                results[index]["result"] = _replay_event(prior, item)
            else:
                stored.append(event)
        for event in stored:
            _apply_event(device, event)
    return {"results": results}


def _event_types(body):
    items = body.get("events") if isinstance(body, dict) else None
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        return {}
    return {item["type"]: event_schema(CAPABILITIES, item["type"]) for item in items
            if isinstance(item, dict) and isinstance(item.get("type"), str)}


def _prepare_events(device, claims, names, items, now):
    results, fresh, planned = [], [], {}
    pending_detections = Counter()
    for index, item in enumerate(items):
        kind = item.get("type")
        capability, schema = event_schema(names, kind) if isinstance(kind, str) else (None, None)
        def validate():
            events_cap.check_event(EVENT_ITEM, item, lambda _name: (capability, schema))

        with validation_before_lookup(validate) as require_valid:
            if schema is None or errors(EVENT_IDENTITY, item, limit=1, storage=False):
                require_valid()
            if switch := switch_for(capability):
                require_adapters(device.makerspace_id, switch)
            try:
                binding = _event_binding(device, item, capability)
            except NotFound as exc:
                require_valid()
                if errors(UUID, item.get("binding_id")):
                    raise
                raise AdapterError("binding_unknown", gettext("That binding does not serve this capability."),
                                   status_code=404) from exc
        event = AdapterEvent(makerspace_id=device.makerspace_id, device=device, binding=binding,
                             operation_id=OperationUUID(item["operation_id"]), event_type=item["type"],
                             capability=capability, received_at=now)
        key = (event.binding_id, event.capability, event.operation_id)
        has_receipt_scope = binding is not None or capability != "detection.report"
        prior = (planned.get(key) or _event_receipt(claims, event)) if has_receipt_scope else None
        if prior is not None:
            result = _replay_event(prior, item)
        else:
            _validate_event(item, event, schema, pending_detections[event.binding_id])
            # Consumers of bound calibration events read the stored pose payload directly.
            if event.event_type != "calibration.position" or binding is None:
                event.data[AdapterEvent.RECEIPT_FIELD] = {
                    **_event_scope(event), "intent_sha256": _event_intent(item), "outcome": "stored",
                    "binding_generation": binding_generation(binding, device.key_version) if binding else None}
            if event.event_type == "detection.reported":
                pending_detections[event.binding_id] += 1
            fresh.append((index, event))
            planned[key] = event
            result = "stored"
        results.append({"operation_id": item["operation_id"], "result": result})
    return results, fresh


def _event_binding(device, item, capability):
    binding_id = item.get("binding_id")
    if errors(UUID, binding_id):
        if capability == "maintenance.report" and "binding_id" not in item:
            raise NotFound()
        return None
    return locked_report_binding(device, None if capability == "events" else capability, binding_id=binding_id)


def _event_scope(event):
    return {"binding_id": str(event.binding_id) if event.binding_id is not None else None,
            "key_version": event.device.key_version}


def _event_intent(item):
    return intent_sha256({key: value for key, value in item.items() if key not in ("binding_id", "operation_id")})


def _event_receipt(claims, event, *, rechecking=False):
    rows = claims.filter(operation_id=event.operation_id, binding_id=event.binding_id,
                         event_type__in=CAPABILITIES[event.capability].events)
    prior = scoped_receipt(rows, rechecking)
    if prior is None:
        return None
    provenance = prior.data.get(AdapterEvent.RECEIPT_FIELD)
    if provenance is not None:
        if not all(provenance.get(key) == value and key in provenance for key, value in _event_scope(event).items()):
            return None
        generation = provenance.get("binding_generation")
        if event.binding is None or generation == binding_generation(event.binding, event.device.key_version):
            return prior
        if generation is None and prior.received_at >= event.binding.created_at:
            return prior
    elif receipt_key_matches(event.device, recorded_at=prior.received_at):
        if event.binding is not None:
            if prior.received_at >= event.binding.created_at:
                return prior
        elif _legacy_event_could_not_have_binding(event.device, prior.received_at, CAPABILITIES[event.capability]):
            return prior
    return None


def _legacy_event_could_not_have_binding(device, received_at, capability):
    retained = device.adapter_bindings.filter(makerspace_id=device.makerspace_id, created_at__lte=received_at)
    candidates, excluded = set(), {str(pk) for pk in retained.values_list("pk", flat=True)}
    history = target_audits(device).filter(action__in=("devices.adapter_bound", "devices.adapter_unbound"))
    for action, at, meta in history.values_list("action", "created_at", "meta").iterator():
        target, names = meta.get("target_type"), meta.get("capabilities")
        # Generic events could address any binding. An unbind audit may record only the target.
        compatible = capability.name == events_cap.CAPABILITY.name or (
            (target not in AdapterBinding.TargetType.values or target in capability.targets)
            and (not isinstance(names, list) or capability.name in names)
        )
        could_overlap = at <= received_at if action == "devices.adapter_bound" else at >= received_at
        (candidates if compatible and could_overlap else excluded).add(meta.get("binding_id"))
    return not (candidates - (excluded - {None}))


def _replay_event(prior, item):
    provenance = prior.data.get(AdapterEvent.RECEIPT_FIELD)
    original = provenance["intent_sha256"] if provenance is not None else _event_intent({
        "type": prior.event_type, "observed_at": int(prior.observed_at.timestamp()), "data": prior.data,
    })
    if original != _event_intent(item):
        raise AdapterError("operation_conflict", gettext("This operation ID was already used."), status_code=409)
    return "duplicate"


def _validate_event(item, event, schema, pending_detections=0):
    events_cap.check_event(EVENT_ITEM, item, lambda _name: (event.capability, schema))
    event.observed_at = _moment(item["observed_at"], event.received_at)
    event.data = dict(item["data"])
    if event.event_type == "detection.reported":
        detect.validate_target(event.binding, event.data)
        detect.check_rate(event.binding, adding=pending_detections + 1)


def _apply_event(device, event):
    if event.event_type == "detection.reported":
        detect.record_rate(event.binding)
    handle(device, event.binding, event)
    if event.event_type == "sensor.reading":
        history.record_sensor(event.binding, event.reported_data, event.observed_at)
