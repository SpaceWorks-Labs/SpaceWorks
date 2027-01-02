"""Refuse a safety save made from a page that was left open while a colleague changed the same values.

Both safety PUTs replace the whole stored set, so an old page would put back what a colleague changed. The caller says
which version it read; the check holds the space's lock, which the save that follows in the same transaction also takes.
"""
from django.utils.translation import gettext

from apps.devices.adapter_access import scoped_binding
from apps.devices.services_adapter_core import AdapterError
from apps.devices.services_adapter_profile import get_profile
from apps.devices.services_adapter_safety import own_config
from apps.devices.services_locks import lock_tenant


def _stale():
    return AdapterError("stale_version", gettext("Someone changed these safety settings while you were editing. "
                                                 "Check the latest values, then save again."), status_code=409)


def require_profile_unchanged(actor, makerspace_id, machine_type_id, expected_updated_at):
    """``expected_updated_at`` is None when the reader saw a type without a stored profile."""
    lock_tenant(makerspace_id)
    if get_profile(actor, makerspace_id, machine_type_id)["updated_at"] != expected_updated_at:
        raise _stale()


def require_config_unchanged(actor, binding_id, expected_config):
    """A binding keeps no time of change, so the caller sends the overrides it read."""
    binding = scoped_binding(actor, binding_id)
    lock_tenant(binding.makerspace_id)
    binding.refresh_from_db(fields=["config"])
    if own_config(binding) != expected_config:
        raise _stale()
