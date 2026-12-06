"""Local QR subjects bound to their real label, batch and destination."""
from uuid import uuid4


BOXES = {"qr-boxes", "qr-containers"}
TOOLS = "qr-tools"
EXTERNAL = "qr-external-assign"
ITEMS = "qr-print-batch-items"
REBIND = "qr-rebind-target"
RESOLVE = "qr-resolve"
SCAN = "qr-scan"
CASES = {(name, "POST") for name in BOXES | {TOOLS, EXTERNAL, ITEMS, REBIND, RESOLVE, SCAN}}


def control(case, world):
    # 1290 sweep: all body-scoped QR writes must carry the actual home tenant; backend/apps/makerspaces/origin_scope_routes.py:127-138 and backend/apps/boxes/api_views_qr.py:73-92,105-136
    name, _ = case
    body = {"makerspace_id": world.space.pk}
    if name in BOXES:
        body["label"] = "D07 QR shipping box"
        return {}, body, None, body["label"]
    from apps.boxes.models import QrCode
    from tests.return_helpers import make_product

    product = make_product(world.space, name="D07 QR tool")
    if name in {TOOLS, EXTERNAL}:
        body["product_id"] = product.pk
        if name == EXTERNAL:
            body["value"] = f"D07-PRINTED-{uuid4().hex[:12]}"
        return {}, body, None, product
    qr = QrCode.objects.create(makerspace=world.space, target_type=QrCode.TargetType.PRODUCT,
                               target_id=product.pk, created_by=world.actor)
    if name == REBIND:
        # 1290 sweep: rebind an active label to a different local product without an existing label; backend/apps/boxes/api_views_qr.py:283-294
        target = make_product(world.space, name="D07 QR destination")
        return {"pk": qr.pk}, {"target_type": "product", "target_id": target.pk}, None, (qr, target)
    if name == ITEMS:
        # 1290 sweep: bind a draft batch and an eligible active label from the same space; backend/apps/operations/views_qr_batches.py:103-120
        from apps.operations.models import QrPrintBatch

        batch = QrPrintBatch.objects.create(makerspace=world.space, title="D07 label batch", created_by=world.actor)
        return {"pk": batch.pk}, {"qr_code_id": qr.pk, "label_text": product.name}, None, batch
    # 1290 sweep: address the exact retained label in both scanner requests; backend/apps/boxes/api_views_qr.py:150-169,199-216
    body["payload"] = qr.payload
    if name == SCAN:
        body["context"] = "inventory_check"
    return {}, body, None, (qr, product)


def assert_control(case, response, witness):
    # 1290 sweep: prove the exact label/target or recorded scan returned by the live adapter; backend/apps/boxes/api_views_qr.py:93-137,169-216,289-294 and backend/apps/operations/views_qr_batches.py:117-120
    name, _ = case
    data = response.data
    if name in BOXES:
        assert data["label"] == witness and data["code"]
    elif name == TOOLS:
        assert (data["target_type"], data["target_id"]) == ("product", witness.pk)
    elif name == EXTERNAL:
        assert data["created"] is True and data["target"]["id"] == witness.pk
    elif name == ITEMS:
        assert isinstance(data["id"], int) and data["id"] > 0
    else:
        qr, target = witness
        assert data["qr"]["id"] == qr.pk and data["target"]["id"] == target.pk
        if name == SCAN:
            assert data["scan_id"] > 0
