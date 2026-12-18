"""Adapter hello and bindings: the capability declaration and the targets the adapter serves."""
from collections import Counter

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.devices.adapter_access import adapter_device, require_adapters
from apps.devices.adapters.hello import HELLO
from apps.devices.adapters.registry import CAPABILITIES, PROTOCOL_VERSION
from apps.devices.models import AdapterBinding, AdapterProfile
from apps.devices.services_adapter_core import audit_adapter, cache_keys, check
from apps.devices.services_locks import signed_read_admission

POLL_SECONDS = 15


def binding_payload(binding):
    return {
        "id": str(binding.pk), "target_type": binding.target_type,
        "machine_id": binding.machine_id, "target_id": binding.target_id,
        "external_ref": binding.external_ref, "capabilities": list(binding.capabilities),
    }


def bindings_for(device, *, lock=False):
    rows = AdapterBinding.objects.filter(device=device, makerspace_id=device.makerspace_id, enabled=True)
    if lock:
        from apps.machines.models import Machine

        machines = Machine.objects.select_for_update(no_key=True).filter(
            pk__in=rows.filter(target_type="machine").values("machine_id"),
            makerspace_id=device.makerspace_id, is_active=True,
        ).order_by("pk")
        live = list(machines.values_list("pk", flat=True))
        rows = rows.select_for_update().filter(~Q(target_type="machine") | Q(machine_id__in=live))
    else:
        rows = rows.filter(~Q(target_type="machine") | Q(machine__is_active=True, machine__makerspace_id=device.makerspace_id))
    return [binding_payload(row) for row in rows]


def active_bindings(principal):
    with signed_read_admission(principal, gate=require_adapters, conceal_revoked=True) as device:
        return bindings_for(device, lock=True)


def hello(principal, data):
    """Record what the adapter says it can do. Unknown capability names are reported back, never fatal."""
    check(HELLO, data, label="hello")
    now = timezone.now()
    with transaction.atomic():
        device = adapter_device(principal, lock=True)
        declared = [row for row in data["capabilities"] if row["name"] in CAPABILITIES]
        unknown = sorted({row["name"] for row in data["capabilities"] if row["name"] not in CAPABILITIES})
        profile = AdapterProfile.objects.select_for_update().filter(device=device).first()
        names = sorted(row["name"] for row in declared)
        changed = (
            profile is None
            or Counter((row["name"], row.get("version")) for row in profile.capabilities)
            != Counter((row["name"], row.get("version")) for row in declared)
            or profile.adapter_kind != data["adapter_kind"]
        )
        profile, _created = AdapterProfile.objects.update_or_create(device=device, defaults={
            "makerspace_id": device.makerspace_id, "protocol_version": data["protocol_version"],
            "adapter_kind": data["adapter_kind"], "vendor": data.get("vendor", ""),
            "software_version": data.get("software_version", ""), "capabilities": declared, "hello_at": now,
            "firmware": data.get("firmware", ""), "health": data.get("health", ""), "health_at": now,
            **({"config_version": (profile.config_version + 1) if profile else 1} if changed else {})})
        if changed:
            audit_adapter(device.makerspace, device, "devices.adapter_hello",
                          meta={"adapter_kind": data["adapter_kind"], "capabilities": names})
        bindings = bindings_for(device)
    return {
        "device_id": str(device.pk), "protocol_version": PROTOCOL_VERSION, "server_time": int(now.timestamp()),
        "config_version": profile.config_version, "poll_seconds": POLL_SECONDS,
        "capabilities": declared, "unknown_capabilities": unknown, "bindings": bindings,
        "cache_keys": cache_keys(),
    }


def bump_config(device):
    """Staff changed what the adapter serves: its next status/hello response shows a new config_version."""
    profile = AdapterProfile.objects.select_for_update().filter(device=device).first()
    if profile is not None:
        profile.config_version += 1
        profile.save(update_fields=["config_version"])
        from apps.devices.services_adapter_webhook import wake
        wake(device, "config.changed")
