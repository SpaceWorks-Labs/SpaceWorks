from ..capability import Capability
from ..schema import CODE, obj, storage_errors, text

CAPABILITY = Capability(
    "events", "Typed, append-only events, idempotent by operation id.",
    events={
        "adapter.note": obj({"message": text(200)}, ["message"]),
        "adapter.error": obj({"code": CODE, "detail": text(200)}, ["code"]),
    },
    routes=("POST events",),
)


def typed_item(envelope, schema):
    data = {**envelope["properties"]["data"], **schema}
    return {**envelope, "properties": {**envelope["properties"], "data": data}}


def check_event(envelope, item, types):
    from apps.devices.services_adapter_core import AdapterError, check, check_storage_envelope

    check_storage_envelope(envelope, item, label="event")
    capability, schema = types(item["type"])
    if schema is None:
        event_type = item["type"][:48].replace("\x00", "\\u0000").encode("utf-8", "backslashreplace").decode("utf-8")
        problems = storage_errors(envelope, item, declared_lengths=False)
        raise AdapterError("event_not_declared", "This event type is not served by a declared capability.",
                           event_type=event_type, **({"errors": problems} if problems else {}))
    check(schema, item["data"], label="event data")
    return capability


def check_event_input(envelope, item_schema, body, types):
    from apps.devices.services_adapter_core import check_storage_envelope

    items = body.get("events") if isinstance(body, dict) else None

    def contract(item):
        event_type = item.get("type") if isinstance(item, dict) else None
        schema = types.get(event_type, (None, None))[1] if isinstance(event_type, str) else None
        return typed_item(item_schema, schema) if schema is not None else item_schema

    batch = envelope["properties"]["events"]
    storage = obj({"events": {**batch, "prefixItems": [contract(item) for item in items or ()]
                               if isinstance(items, list) and len(items) <= batch["maxItems"] else ()}}, ["events"])
    if storage_errors(storage, body, limit=1):
        check_storage_envelope(envelope, body, label="events body")
        for item in items:
            check_event(item_schema, item, lambda event_type: types.get(event_type, (None, None)))
