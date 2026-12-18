from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.admin_api.permissions import require_action
from apps.inventory.models import InventoryAsset
from apps.makerspaces.guards import require_module
from apps.makerspaces.folded_capabilities import INVENTORY_WARRANTY, MACHINES_WARRANTY, require_capability
from apps.machines import access as machine_access
from apps.machines.models import Machine
from apps.warranty.models import Warranty, WarrantyDocument


def resolve_asset_host(user, asset_pk):
    return get_object_or_404(
        rbac.scope_by_visibility_or_action(
            user,
            rbac.Action.EDIT_INVENTORY,
            InventoryAsset.objects.select_related("makerspace"),
        ),
        pk=asset_pk,
    )



def resolve_machine_host(user, machine_pk):
    return get_object_or_404(
        rbac.scope_by_makerspace(
            user,
            Machine.objects.select_related("makerspace", "machine_type"),
        ),
        pk=machine_pk,
    )


def resolve_warranty(user, warranty_pk):
    return get_object_or_404(
        rbac.scope_by_visibility_or_action(
            user,
            rbac.Action.EDIT_INVENTORY,
            Warranty.objects.select_related("makerspace", "asset", "machine").filter(
                Q(asset__makerspace_id=F("makerspace_id")) | Q(machine__makerspace_id=F("makerspace_id")),
            ),
            field="makerspace_id",
        ),
        pk=warranty_pk,
    )


def resolve_document(user, doc_pk):
    return get_object_or_404(
        rbac.scope_by_visibility_or_action(
            user,
            rbac.Action.EDIT_INVENTORY,
            WarrantyDocument.objects.select_related(
                "warranty",
                "warranty__asset",
                "warranty__machine",
                "warranty__machine__machine_type",
            ).filter(
                Q(warranty__asset__makerspace_id=F("warranty__makerspace_id"))
                | Q(warranty__machine__makerspace_id=F("warranty__makerspace_id")),
            ),
            field="warranty__makerspace_id",
        ),
        pk=doc_pk,
    )


def action_and_module_for_warranty(warranty):
    if warranty.asset_id:
        return rbac.Action.EDIT_INVENTORY, "staff_admin"
    return rbac.Action.MANAGE_PRINTING, "machine_service"


def enforce(user, warranty):
    if warranty.machine_id:
        if not machine_access.can_manage_machine(user, warranty.machine):
            raise PermissionDenied()
        require_capability(warranty.makerspace_id, MACHINES_WARRANTY)
        return
    action, module = action_and_module_for_warranty(warranty)
    require_action(user, action, warranty.makerspace_id)
    require_module(warranty.makerspace_id, module)
    require_capability(warranty.makerspace_id, INVENTORY_WARRANTY)
