"""One answer to "does this device write reach machines of every unit?" (decisions 2296, 2311 and 2325).

A machine type's safety profile and printer connection, and a working adapter's key, bindings, configuration and
webhook, are shared by every unit, and so are a printer that is bound to a machine and the saved positions of a shelf
pointer. Staff limited to one unit change none of them, through whatever route. They keep a new device that serves
nobody yet, a label printer, and binding a machine their unit added that nothing drives. A new staff write route takes
one of these steps, or a reason in `tests/devices/test_shared_write_routes.py`.
"""
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.devices.adapter_access import scoped_adapter
from apps.devices.models import AdapterBinding, Device, PrinterDeviceBinding
from apps.devices.services_locks import lock_tenant
from apps.makerspaces.member_unit_scope import require_space_wide


def require_whole_space(actor, makerspace_id):
    require_space_wide(actor, makerspace_id, rbac.Action.MANAGE_DEVICES)


def serves_every_unit(device):
    """Whoever holds this device's key can lease the jobs and files of every unit.

    A new adapter that nothing is bound to yet, and a printer without a binding, serve nobody.
    """
    if device.kind == Device.Kind.PRINTER:
        return getattr(device, "printer_binding", None) is not None  # select_related answers a list without a query
    return device.kind == Device.Kind.ADAPTER and (
        device.status != Device.Status.PENDING or AdapterBinding.objects.filter(device=device).exists())


def require_device_authority(actor, device):
    """The key, configuration or webhook of a device that every unit uses needs whole-space authority."""
    if actor is not None and serves_every_unit(device):
        require_whole_space(actor, device.makerspace_id)


def adapter_to_change(actor, device_id):
    """The adapter whose configuration or webhook the actor may change."""
    device = scoped_adapter(actor, device_id, whole=True)
    require_device_authority(actor, device)
    return device


def lock_adapter_to_change(actor, device_id):
    """(space, adapter) under the tenant lock, asked again there: the first bind or key may have just landed."""
    makerspace = lock_tenant(adapter_to_change(actor, device_id).makerspace_id)
    return makerspace, adapter_to_change(actor, device_id)


def require_bind_in_unit(actor, makerspace_id, machine):
    """A machine belongs to the unit of the limited staff who added it; every other one has no unit."""
    from apps.makerspaces.staff_limits import added_by_unit, unit_staff_since

    people = unit_staff_since(actor, makerspace_id, rbac.Action.MANAGE_DEVICES)
    if people is None:
        return
    if machine is None or not added_by_unit(people, machine) or _driven(machine):
        error = PermissionDenied()
        error.detail = {"code": "unit_scope_forbids", "detail": gettext(
            "You can only bind a machine that your unit added and that no working adapter serves.")}
        raise error


def _driven(machine):
    working = {"machine": machine, "device__status": Device.Status.ACTIVE}
    return AdapterBinding.objects.filter(**working).exists() or PrinterDeviceBinding.objects.filter(**working).exists()
