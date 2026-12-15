"""Exact persisted effects, children and audit targets for reviewed commands."""
from django.apps import apps


LABELS = {
    "machine_type": "machines.MachineType", "asset": "inventory.InventoryAsset",
    "product": "inventory.InventoryProduct", "box": "boxes.Box",
    "batch": "operations.QrPrintBatch", "stocktake": "operations.StocktakeSession", "asset_qr": "boxes.QrCode",
    "transfer": "operations.StockTransfer", "unit": "makerspaces.MemberUnit",
    "unit_settings": "makerspaces.MemberUnitSettings",
}
CHILDREN = ("boxes.QrCode", "operations.QrPrintBatchItem", "operations.StocktakeLine",
            "operations.StocktakeLedgerEntry", "operations.InventoryAdjustment", "operations.StockTransferLine")


def rows():
    return {label: list(apps.get_model(label)._base_manager.order_by("pk").values())
            for label in set(LABELS.values()) | set(CHILDREN)}


def added(before, label):
    model = apps.get_model(label)
    prior = {row[model._meta.pk.attname] for row in before[label]}
    return model._base_manager.exclude(pk__in=prior).order_by("pk")


def assert_effect(case, before, response):
    world, prepared, contract = case.world, case.prepared, case.contract
    owner = contract.owner.rsplit(".", 1)[-1]
    objects, data = world.objects, prepared.body or {}
    label = LABELS[contract.target]
    model = apps.get_model(label)
    creations = {"MachineTypeListCreateView", "ContainerListCreateView", "QrPrintBatchListCreateView",
                 "StocktakeListCreateView", "StockTransferListCreateView", "MemberUnitListView"}
    if owner in creations:
        created = added(before, label)
        assert created.count() == 1
        row = created.get()
        assert row.pk == response.data["id"]
    elif owner == "MemberUnitLevelsView":
        row = model.objects.get(makerspace=world.space)
    else:
        row = model.objects.get(pk=objects[contract.target].pk)
    assert row.makerspace_id == world.space.pk
    if owner not in {"AssetGenerateView", "AssetQrView", "QrPrintBatchItemView",
                     "StocktakeCountLineView", "MemberUnitLevelsView"}:
        assert response.data["id"] == row.pk

    if contract.family == "machine_types":
        assert (row.name, row.capability_config, row.is_builtin, row.managing_action) == (
            data["name"], data["capability_config"], False, "")
        if "slug" in data:
            assert row.slug == data["slug"]
        # audit.record's model target takes precedence over explicit target_type.
        target_type = row._meta.label_lower
    elif contract.family == "units":
        from apps.makerspaces import member_units
        if owner == "MemberUnitLevelsView":
            assert row.level_names == data["levels"]
            assert response.data == {"levels": data["levels"]}
        elif owner == "MemberUnitMoveView":
            parent = objects["parent_unit"]
            assert (row.parent_id, row.level, row.path) == (parent.pk, 1, parent.path + row.code + "/")
        elif owner == "MemberUnitArchiveView":
            assert row.archived_at is not None
            assert response.data["archived"] is True
        elif owner == "MemberUnitRestoreView":
            assert row.archived_at is None
            assert response.data["archived"] is False
        else:
            assert row.name == data["name"]
            if owner == "MemberUnitListView":
                assert (row.code, row.path, row.level, row.parent_id) == ("NEW", "/NEW/", 0, None)
        if owner != "MemberUnitLevelsView":
            projected = next(item for item in member_units.tree(world.space, include_archived=True)
                             if item["id"] == row.pk)
            assert {key: response.data[key] for key in projected} == projected
        target_type = row._meta.label_lower
    elif contract.family == "containers":
        assert (row.label, row.location) == (data["label"], data["location"])
        if owner == "ContainerListCreateView":
            qr = added(before, "boxes.QrCode").get()
            assert (qr.makerspace_id, qr.target_type, qr.target_id, qr.status, qr.payload, qr.created_by_id) == (
                world.space.pk, "box", row.pk, "active", row.code, world.actor.pk)
            assert response.data["qr_code_id"] == qr.pk
        target_type = row._meta.label_lower
    elif contract.family == "quantity":
        assert (row.available_quantity, row.total_quantity, row.damaged_quantity, row.lost_quantity) == (12, 13, 1, 0)
        adjustment = added(before, "operations.InventoryAdjustment").get()
        assert (adjustment.product_id, adjustment.delta_available, adjustment.delta_damaged,
                adjustment.delta_lost, adjustment.reason, adjustment.created_by_id) == (
                    row.pk, 2, 1, 0, "D11 adjustment", world.actor.pk)
        target_type = row._meta.label_lower
    elif contract.family == "qr_batches":
        assert (row.status, row.created_by_id) == ("draft", world.actor.pk)
        if owner == "QrPrintBatchListCreateView":
            assert row.title == data["title"]
        else:
            item = added(before, "operations.QrPrintBatchItem").get()
            assert (item.pk, item.batch_id, item.qr_code_id, item.label_text, item.sort_order) == (
                response.data["id"], row.pk, data["qr_code_id"], "D11 caption", 3)
            assert (item.target_type, item.target_id) == ("product", objects["product"].pk)
        target_type = row._meta.label_lower
    elif contract.family == "assets":
        if owner == "AssetGenerateView":
            # One seeded asset lacks a QR; generation labels it before adding one.
            assert len(response.data["assets"]) == 2
            assert response.data["print_batch_id"] is None
            assert added(before, "inventory.InventoryAsset").count() == 1
            assert added(before, "boxes.QrCode").count() == 2
            assert (row.tracking_mode, row.available_quantity, row.total_quantity) == ("individual", 2, 2)
            # Migration 0010 indexes tracking_mode, so its change rebuilds the
            # vector as well. Check its complete independently weighted value.
            from django.contrib.postgres.search import SearchVector
            vector = (SearchVector("name", weight="A", config="simple")
                      + SearchVector("storage_location", weight="B", config="simple")
                      + SearchVector("tracking_mode", weight="C", config="simple")
                      + SearchVector("description", weight="D", config="simple"))
            expected_vector = model.objects.filter(pk=row.pk).annotate(expected_vector=vector).values_list(
                "expected_vector", flat=True).get()
            assert row.search_vector == expected_vector
            for result in response.data["assets"]:
                asset = apps.get_model("inventory.InventoryAsset").objects.get(pk=result["id"])
                qr = apps.get_model("boxes.QrCode").objects.get(pk=result["qr"]["id"])
                assert (asset.product_id, asset.makerspace_id, asset.status, asset.asset_tag) == (
                    row.pk, world.space.pk, "available", result["asset_tag"])
                assert (qr.target_type, qr.target_id, qr.status, qr.created_by_id) == (
                    "asset", asset.pk, "active", world.actor.pk)
        elif owner == "AssetQrView":
            row = added(before, "boxes.QrCode").get()
            assert (row.pk, row.makerspace_id, row.target_type, row.target_id, row.status, row.created_by_id) == (
                response.data["id"], world.space.pk, "asset", objects["asset"].pk, "active", world.actor.pk)
        elif owner == "InventoryAssetDetailView":
            assert (row.asset_tag, row.notes, row.status) == (data["asset_tag"], "D11 edited", "available")
        elif owner == "InventoryAssetRetireView":
            product = type(objects["product"]).objects.get(pk=row.product_id)
            qr = objects["asset_qr"]
            qr.refresh_from_db()
            assert (row.status, response.data["status"], qr.status) == ("retired", "retired", "revoked")
            assert qr.revoked_at is not None
            assert (product.available_quantity, product.total_quantity) == (0, 0)
        else:
            assert row.status == "maintenance"
            product = type(objects["product"]).objects.get(pk=row.product_id)
            assert (product.available_quantity, product.needs_fix_quantity, product.total_quantity) == (0, 1, 1)
        target_type = row._meta.label_lower
    elif contract.family == "stocktakes":
        destinations = {"StocktakeListCreateView": "counting", "StocktakeCountLineView": "counting",
                        "StocktakeCompleteView": "completed", "StocktakeApproveView": "approved",
                        "StocktakeApplyAdjustmentsView": "applied"}
        assert row.status == destinations[owner]
        assert row.variance_threshold == 0
        if owner == "StocktakeListCreateView":
            assert (row.notes, row.blind, row.started_by_id) == ("New count", False, world.actor.pk)
        else:
            assert list(row.lines.values_list("product_id", "expected_quantity", "counted_quantity",
                                               "variance_quantity")) == [(objects["product"].pk, 10, 8, -2)]
            if owner == "StocktakeCountLineView":
                assert response.data["id"] == row.lines.get().pk
            if owner != "StocktakeCountLineView":
                assert row.completed_at is not None
            if owner in {"StocktakeApproveView", "StocktakeApplyAdjustmentsView"}:
                assert (row.approved_by_id, row.approval_required) == (world.actor.pk, True)
                assert row.approved_at is not None
            if owner == "StocktakeApplyAdjustmentsView":
                product = type(objects["product"]).objects.get(pk=objects["product"].pk)
                assert (product.total_quantity, product.available_quantity) == (8, 8)
                ledger = added(before, "operations.StocktakeLedgerEntry").get()
                assert (ledger.stocktake_id, ledger.product_id, ledger.bucket, ledger.delta) == (
                    row.pk, product.pk, "available", -2)
                adjustment = added(before, "operations.InventoryAdjustment").get()
                assert (adjustment.stocktake_id, adjustment.product_id, adjustment.delta_available) == (row.pk, product.pk, -2)
        target_type = row._meta.label_lower
    elif contract.family == "transfers":
        source = type(objects["product"]).objects.get(pk=objects["product"].pk)
        destination = added(before, "inventory.InventoryProduct").get()
        assert (row.status, row.source_makerspace_id, row.destination_makerspace_id, row.created_by_id,
                row.source_container_id, row.destination_container_id) == (
                    "applied", world.space.pk, world.space.pk, world.actor.pk, None, objects["box"].pk)
        assert (source.available_quantity, destination.available_quantity, destination.box_id) == (8, 2, objects["box"].pk)
        assert list(row.lines.values_list("product_id", "quantity")) == [(source.pk, 2)]
        adjustment = added(before, "operations.InventoryAdjustment").get()
        # The relocation receipt points to the split destination. Bucket deltas
        # are zero: this move changes location, not the space's total stock.
        assert (adjustment.transfer_id, adjustment.product_id, adjustment.delta_available,
                adjustment.delta_damaged, adjustment.delta_lost) == (row.pk, destination.pk, 0, 0, 0)
        target_type = row._meta.label_lower
    else:
        raise AssertionError((contract, "Missing persisted-effect oracle"))
    return target_type, str(row.pk)
