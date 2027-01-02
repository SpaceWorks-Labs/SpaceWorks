"""Lane B shard 02 (decision 922): staff operations mounts (QR print batch items)."""
from tests.census.generated_service_effects_census_D09 import Effect, register

_ITEM = "operations.QrPrintBatchItem"


def batch_with_qr(world):
    from apps.boxes.models import QrCode
    from apps.operations.models import QrPrintBatch

    batch = QrPrintBatch.objects.create(makerspace=world.space, title="Census batch", created_by=world.actor)
    world.census_qr = QrCode.objects.create(
        makerspace=world.space, target_type=QrCode.TargetType.PRODUCT, target_id=1, created_by=world.actor).pk
    return {"pk": batch.pk}


register("apps.operations.views_qr_batches.QrPrintBatchItemView", "POST", Effect(
    audit=("qr_print_batch.item_saved",), tables=(_ITEM,), rows={_ITEM: {"label_text": "label_text"}},
    values={"qr_code_id": lambda world: world.census_qr, "label_text": "Census label"}, status=201, idempotent=True,
    actions=("manage_qr",), gates=("qr_print_batches",), setup=batch_with_qr,
    outsider={"browser": (404, "not_found"), "native": (403, "permission_denied")},
))
