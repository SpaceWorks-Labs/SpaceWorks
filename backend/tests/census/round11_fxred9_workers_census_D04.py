"""Time boundaries for worker heartbeats, purge receipts and shop recovery."""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import freeze_module
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def heartbeat(invoke, case, patch):
    from apps.integrations import worker_liveness as module

    monotonic, cache = Mock(), Mock()
    patch.setattr(module, "monotonic", monotonic)
    patch.setattr(module, "cache", cache)
    patch.setattr(module, "_next_record", 0)
    end = case.bounds[1]
    for seconds, at, writes in ((100, end - EDGE, 1), (129.999999, end, 1), (130, end + EDGE, 2)):
        monotonic.return_value = seconds
        freeze(patch, at)
        assert invoke() is None
        assert cache.set.call_count == writes
    assert cache.set.call_args_list == [
        (("deployment:celery_worker_heartbeat", end - EDGE), {"timeout": None}),
        (("deployment:celery_worker_heartbeat", end + EDGE), {"timeout": None}),
    ]


def liveness(invoke, case, patch):
    from django.conf import settings

    from apps.integrations import worker_liveness as module

    end = case.bounds[1]
    cache = Mock()
    cache.get.return_value = end - timedelta(minutes=2)
    patch.setattr(module, "cache", cache)
    patch.setattr(settings, "CELERY_TASK_ALWAYS_EAGER", False)
    patch.setattr(settings, "CELERY_BROKER_URL", "memory://")
    for at, state in ((end - EDGE, "live"), (end, "live"), (end + EDGE, "stale")):
        freeze(patch, at)
        assert invoke() == {"state": state, "last_seen_at": cache.get.return_value}


def purge_receipts(invoke, case, patch, *, single):
    from django.conf import settings

    from apps.backup.models import DeploymentRecoveryState
    from apps.makerspaces import purge_object_receipts as module
    from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
    from tests.return_helpers import make_space

    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal", "active_restore": None})
    end = case.bounds[1]
    client = Mock()
    delete = Mock(return_value=NS(absence_confirmed=True))
    patch.setattr(module.storage, "_client", lambda: client)
    patch.setattr(module, "delete_all_versions", delete)
    space = make_space(f"d04-purge-{case.name}-{'row' if single else 'sweep'}")

    def receipt(label):
        return TenantPurgeObjectReceipt.objects.create(source_makerspace_id_snapshot=space.pk,
            storage_endpoint=settings.AWS_S3_ENDPOINT_URL or "", bucket="test",
            object_key=f"proof/{space.pk}/{label}", next_reconcile_at=end)

    row = receipt("at-boundary")
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        if at > end:
            row = receipt("after-boundary")
        delete.reset_mock()
        freeze(patch, at)
        if single:
            assert invoke(row.pk, at, held=False) is due  # no living row names the file
        else:
            assert invoke(makerspace_id=space.pk) == int(due)
        row.refresh_from_db()
        if due:
            delete.assert_called_once_with(client, bucket="test", key=row.object_key)
            assert (row.last_reconciled_at, row.next_reconcile_at) == (at, at + timedelta(hours=6))
        else:
            delete.assert_not_called()
            assert (row.last_reconciled_at, row.next_reconcile_at) == (None, end)

    delete.reset_mock()
    delete.return_value = NS(absence_confirmed=False)
    row = receipt("unconfirmed")
    freeze(patch, end)
    if single:
        assert invoke(row.pk, end, held=False) is False
    else:
        assert invoke(makerspace_id=space.pk) == 0
    delete.assert_called_once_with(client, bucket="test", key=row.object_key)
    row.refresh_from_db()
    assert (row.last_reconciled_at, row.next_reconcile_at) == (None, end + timedelta(hours=1))


def shop_costs(invoke, case, patch):
    from apps.audit import services as audit
    from apps.machines.models_tracking import ConsumableCostRecord
    from apps.shop.models import ShopStockMovement
    from tests.shop.helpers import line, shop_manager, shop_space
    from tests.shop.test_consumable_costs import _linked
    from tests.shop.test_pos import _sale

    end = case.bounds[1]
    space = shop_space(f"d04-cost-{case.name}", "shop.consumable_link", "inventory.consumables")
    seller = shop_manager(space)
    _, variant = _linked(space, seller, unit_cost="2.50")
    failed_at = end - timedelta(minutes=15)
    with patch.context() as sale_patch:
        freeze(sale_patch, failed_at)
        freeze_module(sale_patch, audit, failed_at)
        sale_patch.setattr("apps.machines.consumable_costs.record_cost", Mock(side_effect=RuntimeError("temporary")))
        response = _sale(space, seller, [line(variant, 2)])
    assert (response.status_code, response.json().get("code")) == (201, None)
    move = ShopStockMovement.objects.get(order_id=response.json()["id"], kind="sale")
    rows = ConsumableCostRecord.objects.filter(source_kind="shop_sale", source_id=move.pk)
    for at, expected in ((end - EDGE, []), (end, [(500, "INR")]), (end + EDGE, [(500, "INR")])):
        freeze(patch, at)
        assert invoke(limit=10) is None
        assert list(rows.values_list("cost_total_minor", "currency")) == expected


def shop_sweep_failure(invoke, case, patch):
    from apps.audit import services as audit
    from apps.shop.models import ShopOrder
    from tests.shop.helpers import line, product, shop_manager, shop_space
    from tests.shop.test_pos import _sale

    end = case.bounds[1]
    space = shop_space(f"d04-sweep-{case.name}")
    seller = shop_manager(space)
    _, variant = product(space, seller, price="80.00", stock=2)
    response = _sale(space, seller, [line(variant)])
    assert (response.status_code, response.json().get("code")) == (201, None)
    row = ShopOrder.objects.get(pk=response.json()["id"])
    freeze_module(patch, audit, end - timedelta(minutes=30))
    audit.record(None, "shop.sweep_failed", makerspace=space, target=row, meta={"stage": "lapse"})
    query = ShopOrder.objects.filter(pk=row.pk)
    for at, expected in ((end - EDGE, []), (end, [row.pk]), (end + EDGE, [row.pk])):
        freeze(patch, at)
        assert list(invoke(query, "lapse").values_list("pk", flat=True)) == expected
        assert list(invoke(query, "remind").values_list("pk", flat=True)) == [row.pk]


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("integrations.worker_liveness", "record_heartbeat", heartbeat),
        ("integrations.worker_liveness", "worker_liveness", liveness),
        ("makerspaces.purge_object_receipts", "reconcile_purge_objects",
         lambda invoke, case, patch: purge_receipts(invoke, case, patch, single=False)),
        ("makerspaces.purge_object_receipts", "_reconcile_one",
         lambda invoke, case, patch: purge_receipts(invoke, case, patch, single=True)),
        ("shop.consumable_costs", "sweep_sale_costs", shop_costs),
        ("shop.tasks", "_without_recent_failure", shop_sweep_failure),
    )
}
# The sale HTTP requests must start after the catalogue writes release the source-gate locks.
TRANSACTIONAL_CASES = {key("shop.consumable_costs", "sweep_sale_costs"), key("shop.tasks", "_without_recent_failure")}
DATABASE_CASES = {operation for operation in CASES if "worker_liveness" not in operation} - TRANSACTIONAL_CASES
