"""Reviewed command families; neither status nor audit is learned from a response.

Status/input contracts are the named controllers' extend_schema declarations;
actions are pinned to their owning service and the audit presentation catalogue.
Discovery enrolls *mounts*, including aliases, rather than reverse(name) guesses.
"""
from dataclasses import dataclass
from functools import lru_cache

from tests.census.input_inventory_census_D09 import operations


@dataclass(frozen=True)
class Contract:
    family: str
    owner: str
    method: str
    status: int
    action: str
    target: str
    poison: str = ""
    code: str = "invalid"


def item(family, module, cls, method, status, action, target, poison="", code="invalid"):
    return Contract(family, "apps." + module + "." + cls, method, status, action, target, poison, code)


CONTRACTS = (
    item("machine_types", "admin_api.views_machine_types", "MachineTypeListCreateView", "POST", 201,
         "machine_type.created", "machine_type", "name"),
    item("machine_types", "admin_api.views_machine_types", "MachineTypeDetailView", "PATCH", 200,
         "machine_type.updated", "machine_type", "name"),
    item("assets", "admin_api.views_assets", "InventoryAssetDetailView", "PATCH", 200,
         "inventory.asset_updated", "asset", "asset_tag"),
    item("assets", "admin_api.views_assets", "InventoryAssetStatusActionView", "POST", 200,
         "inventory.asset_needs_fix_shelve", "asset", "action", "invalid_choice"),
    item("assets", "admin_api.views_assets", "InventoryAssetRetireView", "POST", 200,
         "inventory.asset_retired", "asset"),
    item("quantity", "admin_api.views_inventory_products", "InventoryQuantityAdjustmentView", "POST", 200,
         "inventory.quantity_adjusted", "product", "delta_available"),
    item("containers", "operations.views_containers", "ContainerListCreateView", "POST", 201,
         "container.created", "box", "label"),
    item("containers", "operations.views_containers", "ContainerMoveView", "POST", 200,
         "container.updated", "box", "label"),
    item("qr_batches", "operations.views_qr_batches", "QrPrintBatchListCreateView", "POST", 201,
         "qr_print_batch.created", "batch", "title"),
    item("qr_batches", "operations.views_qr_batches", "QrPrintBatchItemView", "POST", 201,
         "qr_print_batch.item_saved", "batch", "qr_code_id"),
    item("assets", "operations.views_qr_batches", "AssetGenerateView", "POST", 201,
         "asset_units.generated", "product", "count"),
    item("assets", "operations.views_qr_batches", "AssetQrView", "POST", 201,
         "qr.asset_created", "asset"),
    item("stocktakes", "operations.views_stocktake", "StocktakeListCreateView", "POST", 201,
         "stocktake.created", "stocktake", "notes"),
    item("stocktakes", "operations.views_stocktake", "StocktakeCountLineView", "POST", 201,
         "stocktake.line_counted", "stocktake", "counted_quantity"),
    item("stocktakes", "operations.views_stocktake", "StocktakeCompleteView", "POST", 200,
         "stocktake.completed", "stocktake"),
    item("stocktakes", "operations.views_stocktake", "StocktakeApproveView", "POST", 200,
         "stocktake.approved", "stocktake"),
    item("stocktakes", "operations.views_stocktake", "StocktakeApplyAdjustmentsView", "POST", 200,
         "stocktake.adjustments_applied", "stocktake"),
    item("transfers", "operations.views_transfers", "StockTransferListCreateView", "POST", 201,
         "stock_transfer.applied", "transfer", "reason"),
    item("units", "admin_api.views_member_units", "MemberUnitListView", "POST", 201,
         "member_unit.created", "unit", "name"),
    item("units", "admin_api.views_member_units", "MemberUnitDetailView", "PATCH", 200,
         "member_unit.updated", "unit", "name"),
    item("units", "admin_api.views_member_units", "MemberUnitMoveView", "POST", 200,
         "member_unit.moved", "unit", "parent_id"),
    item("units", "admin_api.views_member_units", "MemberUnitArchiveView", "POST", 200,
         "member_unit.archived", "unit"),
    item("units", "admin_api.views_member_units", "MemberUnitRestoreView", "POST", 200,
         "member_unit.restored", "unit"),
    item("units", "admin_api.views_member_units", "MemberUnitLevelsView", "PUT", 200,
         "member_unit.levels_updated", "unit_settings", "levels", "not_a_list"),
)
BY_OWNER = {(row.owner, row.method): row for row in CONTRACTS}
REVIEWED_MODULES = frozenset(row.owner.rsplit(".", 1)[0] for row in CONTRACTS)
# This unsafe preview has no domain write to audit. It remains a named gap, not
# an exemption or a fictitious success with an invented audit event.
FAMILY_GAPS = {
    ("apps.operations.views_stocktake.StocktakeResolveScanView", "POST"):
        "QR count-target preview returns facts without a domain mutation; needs an explicit nonmutating HTTP contract.",
}


@lru_cache(maxsize=1)
def mounted_cases():
    return tuple((op, BY_OWNER[(op.view_key, op.method)]) for op in operations()
                 if (op.view_key, op.method) in BY_OWNER)


def identity(operation):
    return operation.path.lstrip("/"), operation.name, operation.method, operation.view_key


def route_identity(route):
    return route.template.lstrip("^/"), route.name, route.method, route.owner


def covered_mounts():
    return {identity(operation) for operation, _contract in mounted_cases()}
