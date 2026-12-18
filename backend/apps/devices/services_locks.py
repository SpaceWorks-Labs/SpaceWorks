"""Device admission locks in makerspace -> device -> target order.

``lock_tenant`` is called first inside the mutation's ``transaction.atomic()``. It
holds the tenant source-gate lock and, for mapped writes, the shared PII fence.
It then takes the same Makerspace row lock that
``module_install`` uninstall/purge take (so a disable and a device write serialize with
unambiguous winners), and re-checks canonical servability under that lock because
``module_enabled`` deliberately answers capability for an archived tenant.
"""

from contextlib import contextmanager

from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac
from apps.core.lock_order import lock_makerspace_rows, lock_makerspaces
from apps.devices.models import Device
from apps.encryption.write_fence import assert_mapped_write_allowed
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import is_servable
from apps.tenant_migration.gate_runtime import assert_write_allowed

MODULE_KEY = "devices"


def lock_tenant(makerspace_id, *, mapped_write=False, no_key=True):
    assert_write_allowed(makerspace_id)
    if mapped_write:
        assert_mapped_write_allowed(makerspace_id)
    makerspace = lock_makerspace_rows((makerspace_id,), role="write", no_key=no_key).get()
    require_module(makerspace, MODULE_KEY)
    if not is_servable(makerspace):
        raise PermissionDenied(gettext("This makerspace is not available."))
    return makerspace


def require_staff_device_management(actor, makerspace_id):
    require_module(makerspace_id, MODULE_KEY)
    if not rbac.can(actor, rbac.Action.MANAGE_DEVICES, makerspace_id):
        raise PermissionDenied()


@contextmanager
def signed_read_admission(principal, *, gate, kinds=(Device.Kind.ADAPTER,), source_guard=False,
                          conceal_revoked=False, writes=False):
    """Keep authority current without taking the PII fence, even for audited reads."""
    space_id = principal.makerspace_id
    queue = kinds == (Device.Kind.PRINTER,)
    with transaction.atomic():
        if source_guard:
            assert_write_allowed(space_id)
        try:
            lock_makerspaces((space_id,), role="write" if writes else "lock_only", pii_tenants=())
        except NotFound as exc:
            if source_guard:
                raise PermissionDenied(gettext("This makerspace is not available.")) from exc
            raise
        space = Makerspace.objects.filter(pk=space_id).first()
        if space is None or not is_servable(space):
            if source_guard:
                # Preserve the source gate's typed pause refusal if suspension won the row lock.
                assert_write_allowed(space_id)
                raise PermissionDenied(gettext("This makerspace is not available."))
            if queue:
                raise PermissionDenied(gettext("Device authorization is no longer active."))
            raise NotFound()
        gate(space_id)
        device = Device.objects.select_for_update(no_key=True).filter(pk=principal.device_id, makerspace=space).first()
        if device is None:
            if queue:
                raise PermissionDenied(gettext("Device authorization is no longer active."))
            raise NotFound()
        if device.kind != principal.kind or device.kind not in kinds:
            raise NotFound()
        if device.status != Device.Status.ACTIVE or device.key_version != principal.key_version:
            if conceal_revoked or (queue and device.status == Device.Status.ACTIVE):
                raise NotFound()
            raise PermissionDenied(gettext("Device authorization is no longer active."))
        device.makerspace = space
        yield device
        # Switch writers can take NO KEY UPDATE alongside KEY SHARE.
        gate(space_id)
