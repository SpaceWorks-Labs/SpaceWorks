"""Pin the complete changed-row footprint, including unchanged sibling rows."""
from tests.census.completion_effects_census_D11 import LABELS

# Exact owner -> (created rows per model, updated row subjects).
# Each update names one pre-existing world row; no table-wide allowance.
FOOTPRINTS = {
    "MachineTypeListCreateView": ({"machines.MachineType": 1}, ()),
    "MachineTypeDetailView": ({}, ("machine_type",)),
    "InventoryAssetDetailView": ({}, ("asset",)),
    "InventoryAssetStatusActionView": ({}, ("asset", "product")),
    "InventoryAssetRetireView": ({}, ("asset", "product", "asset_qr")),
    "InventoryQuantityAdjustmentView": ({"operations.InventoryAdjustment": 1}, ("product",)),
    "ContainerListCreateView": ({"boxes.Box": 1, "boxes.QrCode": 1}, ()),
    "ContainerMoveView": ({}, ("box",)),
    "QrPrintBatchListCreateView": ({"operations.QrPrintBatch": 1}, ()),
    "QrPrintBatchItemView": ({"operations.QrPrintBatchItem": 1}, ()),
    "AssetGenerateView": ({"inventory.InventoryAsset": 1, "boxes.QrCode": 2}, ("product",)),
    "AssetQrView": ({"boxes.QrCode": 1}, ()),
    "StocktakeListCreateView": ({"operations.StocktakeSession": 1}, ()),
    "StocktakeCountLineView": ({"operations.StocktakeLine": 1}, ()),
    "StocktakeCompleteView": ({}, ("stocktake",)),
    "StocktakeApproveView": ({}, ("stocktake",)),
    "StocktakeApplyAdjustmentsView": ({"operations.StocktakeLedgerEntry": 1,
                                      "operations.InventoryAdjustment": 1}, ("stocktake", "product")),
    "StockTransferListCreateView": ({"operations.StockTransfer": 1, "operations.StockTransferLine": 1,
                                     "operations.InventoryAdjustment": 1, "inventory.InventoryProduct": 1}, ("product",)),
    "MemberUnitListView": ({"makerspaces.MemberUnit": 1}, ()),
    "MemberUnitDetailView": ({}, ("unit",)),
    "MemberUnitMoveView": ({}, ("unit",)),
    "MemberUnitArchiveView": ({}, ("unit",)),
    "MemberUnitRestoreView": ({}, ("unit",)),
    "MemberUnitLevelsView": ({"makerspaces.MemberUnitSettings": 1}, ()),
}
FIELDS = {
    "MachineTypeDetailView": {"machine_type": {"name", "capability_config"}},
    "InventoryAssetDetailView": {"asset": {"asset_tag", "notes"}},
    "InventoryAssetStatusActionView": {"asset": {"status"}, "product": {"available_quantity", "needs_fix_quantity"}},
    "InventoryAssetRetireView": {"asset": {"status"}, "product": {"available_quantity", "total_quantity"},
                                 "asset_qr": {"status", "revoked_at"}},
    "InventoryQuantityAdjustmentView": {"product": {"available_quantity", "damaged_quantity", "total_quantity"}},
    "ContainerMoveView": {"box": {"label", "location"}},
    "AssetGenerateView": {"product": {"tracking_mode", "available_quantity", "total_quantity", "search_vector"}},
    "StocktakeCompleteView": {"stocktake": {"status", "completed_at", "approval_required"}},
    "StocktakeApproveView": {"stocktake": {"status", "approved_by_id", "approved_at"}},
    "StocktakeApplyAdjustmentsView": {"stocktake": {"status"}, "product": {"available_quantity", "total_quantity"}},
    "StockTransferListCreateView": {"product": {"available_quantity", "total_quantity"}},
    "MemberUnitDetailView": {"unit": {"name"}},
    "MemberUnitMoveView": {"unit": {"parent_id", "level", "path"}},
    "MemberUnitArchiveView": {"unit": {"archived_at"}},
    "MemberUnitRestoreView": {"unit": {"archived_at"}},
}


def assert_footprint(case, before, after):
    owner = case.contract.owner.rsplit(".", 1)[-1]
    additions, updates = FOOTPRINTS[owner]
    subjects = {(LABELS[key], case.world.objects[key].pk): key for key in updates}
    changed_subjects = set()
    assert before.keys() == after.keys()
    for label in before:
        old = {row["id"]: row for row in before[label]}
        current = {row["id"]: row for row in after[label]}
        assert old.keys() <= current.keys(), (case.operation.key, label, "Unexpected deletion")
        assert len(current.keys() - old.keys()) == additions.get(label, 0), (case.operation.key, label)
        for pk, original in old.items():
            if current[pk] == original:
                continue
            key = subjects.get((label, pk))
            assert key is not None, (case.operation.key, label, pk, "Unrelated row changed")
            changed_subjects.add(key)
            allowed = FIELDS[owner][key] | {"updated_at"}
            assert {field: value for field, value in current[pk].items() if field not in allowed} == {
                field: value for field, value in original.items() if field not in allowed}, (case.operation.key, label, pk)
    assert changed_subjects == set(updates), (case.operation.key, "Expected update did not persist")
