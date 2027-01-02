"""Whether a queued adapter command can still be fetched: one rule for the fetch route and for the tag-out.

A row that reads ``queued`` may be one nobody will ever fetch: expired rows are only closed when the adapter next
asks, and a revoked adapter, a disabled binding or a changed key never fetch it at all.
"""
from datetime import timedelta

from apps.devices.adapter_access import adapters_enabled, switch_for
from apps.devices.models import AdapterCommand, Device
from apps.devices.services_adapter_hello import POLL_SECONDS


def fetch_rows(device, now):
    """The commands ``lease`` may still hand to this adapter: its current key, a binding that is on, not expired."""
    return AdapterCommand.objects.filter(
        device=device, device_key_version=device.key_version, binding__enabled=True, expires_at__gt=now)


def reachable(binding, capability):
    """Whether the server would answer this adapter at all for this capability."""
    if not binding.enabled or binding.device.status != Device.Status.ACTIVE:
        return False
    return adapters_enabled(binding.makerspace_id, switch_for(capability))


def still_fetchable(binding, row, now):
    """A waiting command the adapter holds under a live lease, or would still be handed with time left to ask."""
    if not reachable(binding, row.capability) or not fetch_rows(binding.device, now).filter(pk=row.pk).exists():
        return False
    if row.status == AdapterCommand.Status.LEASED and row.lease_expires_at > now:
        return True
    if row.expires_at <= now + timedelta(seconds=POLL_SECONDS):
        return False  # it may run out before the adapter asks again
    from apps.devices.services_adapter_commands import _undeliverable
    return not _undeliverable(binding.device, row)
