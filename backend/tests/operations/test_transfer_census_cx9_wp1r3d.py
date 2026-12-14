"""Transfer census: all mounted verbs, serialized targets and asset status pairs."""
import ast
import inspect
from functools import lru_cache
from itertools import product

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box
from apps.inventory.availability_assets import ASSET_QUANTITY_BUCKETS
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.capability_definitions import FEATURES
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.operations.models import InventoryAdjustment, StockTransfer
from apps.operations import services_transfers, services_transfer_splits
from apps.operations.serializers import StockTransferLineInputSerializer
from apps.operations.urls import urlpatterns
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import ROLES
from tests.modules.switch_matrix_helpers import _methods
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import authenticated_client, make_product, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_stock_transfers]
CASES = {("stock-transfers", "GET"): "list", ("stock-transfers", "POST"): "create",
         ("stock-transfer-detail", "GET"): "detail"}


@lru_cache(maxsize=1)
def operations():
    return tuple(sorted((entry.name, method) for entry in urlpatterns
        if "stock-transfers" in str(entry.pattern)
        for method in _methods(entry.callback)))


def test_transfer_resolver_targets_states_and_existing_role_matrix_cannot_drift():
    assert set(operations()) == set(CASES)
    assert {key for key, feature in FEATURES.items() if feature.parent_module == "stock_transfers"} == set()
    fields = StockTransferLineInputSerializer().fields
    assert {name for name in fields if name.endswith("_id")} == {"product_id", "asset_id"}
    assert set(fields["from_status"].choices) - {""} == set(InventoryAsset.Status.values)
    assert set(fields["to_status"].choices) - {""} == set(InventoryAsset.Status.values)
    assert set(InventoryAsset.Status.values) - set(ASSET_QUANTITY_BUCKETS) == {"retired"}
    assert set(ROLES) == {role.slug for role in ROLE_CATALOG}


def test_transfer_quota_census_cannot_outgrow_the_cx7_and_monthly_creator_proofs():
    keys = set()
    for module in (services_transfers, services_transfer_splits):
        for node in ast.walk(ast.parse(inspect.getsource(module))):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in {"check_quota", "check_extra_quota_locked"}:
                assert isinstance(node.args[1], ast.Constant), "A dynamic quota needs a proving case"
                keys.add(node.args[1].value)
    assert keys == {"products", "stock_transfers_monthly"}


@pytest.fixture
def transfer_world(native):
    space, client, rows = object_world(native)
    source = rows["box"]
    destination = Box.objects.create(makerspace=space, label="Target 🔧")
    item = make_product(space, name="أداة", box=source, total_quantity=5, available_quantity=5)
    body = {"source_container_id": source.pk, "destination_container_id": destination.pk,
            "reason": "نقل 🔧", "lines": [{"product_id": item.pk, "quantity": 2}]}
    return space, client, rows["transfer"], source, destination, item, body


@pytest.mark.parametrize("native", [False, True])
def test_every_transfer_operation_switch_retains_all_domain_rows(transfer_world):
    space, client, retained, _, destination, item, body = transfer_world
    for operation in operations():
        name, method = operation
        kwargs = {"pk": retained.pk} if CASES[operation] == "detail" else {"makerspace_id": space.pk}
        url = reverse(name, kwargs=kwargs)
        before = snapshot()
        original = switch(space, "stock_transfers")
        with no_domain_writes():
            response = getattr(client, method.lower())(url, body, format="json")
        assert response_pair(response) == (404, "module_disabled")
        assert response.data["module"] == "stock_transfers"
        assert snapshot() == before
        switch(space, "stock_transfers", original=original)
        assert snapshot() == before
        with rolled_back():
            ids = set(AuditLog.objects.values_list("pk", flat=True))
            response = getattr(client, method.lower())(url, body, format="json")
            assert response_pair(response) == (201 if method == "POST" else 200, None)
            if method == "GET":
                data = response.data["results"] if CASES[operation] == "list" else [response.data]
                assert [row["id"] for row in data] == [retained.pk]
                assert snapshot() == before
            else:
                item.refresh_from_db()
                assert (item.total_quantity, item.available_quantity) == (3, 3)
                assert list(InventoryProduct.objects.filter(box=destination).values_list(
                    "total_quantity", "available_quantity")) == [(2, 2)]
            assert list(AuditLog.objects.exclude(pk__in=ids).values_list("action", flat=True)) == (
                ["stock_transfer.applied"] if method == "POST" else [])


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("mode", ["split", "merge", "whole_row"])
def test_quantity_branches_conserve_all_buckets_lines_and_exact_audit(transfer_world, mode):
    space, client, _, _, destination, item, body = transfer_world
    if mode == "merge":
        make_product(space, name=item.name, box=destination, total_quantity=3, available_quantity=3)
    quantity = 5 if mode == "whole_row" else 2
    body["lines"][0]["quantity"] = quantity
    before_count = InventoryProduct.objects.filter(makerspace=space).count()
    ids = set(AuditLog.objects.values_list("pk", flat=True))
    response = client.post(reverse("stock-transfers", args=[space.pk]), body, format="json")
    assert response_pair(response) == (201, None)
    transfer = StockTransfer.objects.get(pk=response.data["id"])
    assert list(transfer.lines.values_list("product_id", "asset_id", "quantity")) == [(item.pk, None, quantity)]
    item.refresh_from_db()
    target = InventoryProduct.objects.get(makerspace=space, box=destination)
    assert (item.total_quantity, item.available_quantity) == ((5, 5) if mode == "whole_row" else (3, 3))
    assert (target.total_quantity, target.available_quantity) == ((5, 5) if mode in {"merge", "whole_row"} else (2, 2))
    assert InventoryProduct.objects.filter(makerspace=space).count() == before_count + (mode == "split")
    assert list(InventoryAdjustment.objects.filter(transfer=transfer).values_list("product_id", flat=True)) == [target.pk]
    assert list(AuditLog.objects.exclude(pk__in=ids).values_list("action", flat=True)) == ["stock_transfer.applied"]


@pytest.mark.parametrize("native", [False, True])
def test_every_serialized_asset_status_pair_uses_availability_buckets(transfer_world):
    space, client, _, source, destination, _, body = transfer_world
    choices = set(StockTransferLineInputSerializer().fields["to_status"].choices) - {""}
    assert choices == set(InventoryAsset.Status.values)
    for old, new in product(sorted(choices), repeat=2):
        with rolled_back():
            buckets = {field: int(status == old) for status, field in ASSET_QUANTITY_BUCKETS.items()}
            total = int(old != "retired")
            item = make_product(space, name="Serialized", tracking_mode="individual", total_quantity=total, **buckets)
            asset = InventoryAsset.objects.create(makerspace=space, product=item, box=source, asset_tag="R3D", status=old)
            ids = set(AuditLog.objects.values_list("pk", flat=True))
            body["lines"] = [{"asset_id": asset.pk, "quantity": 1, "from_status": old, "to_status": new}]
            before = snapshot()
            response = client.post(reverse("stock-transfers", args=[space.pk]), body, format="json")
            if old in {"issued", "reserved"}:
                assert response_pair(response) == (400, "asset_on_loan")
                assert snapshot() == before
                continue
            if old != new and "retired" in {old, new}:
                # availability_assets.move_asset_status has no retired quantity bucket.
                assert response_pair(response) == (400, None)
                assert response.data == {"to_status": "Asset status transition is not backed by inventory quantity buckets."}
                assert response.data["to_status"].code == "invalid"
                assert snapshot() == before
                continue
            if old != new and {old, new} & {"issued", "reserved"}:
                # FLOW-LEND: leaving or entering a loan-owned status is the loan workflow's job (evidence, scans, request
                # state); a transfer line refuses it with a typed 409 and changes nothing.
                assert response_pair(response) == (409, "asset_status_owned_by_loans"), (old, new, response.data)
                assert snapshot() == before
                continue
            if old != new and new == "lost":
                assert response_pair(response) == (400, "invalid_transfer_status")
                assert snapshot() == before
                continue
            assert response_pair(response) == (201, None), (old, new, response.data)
            asset.refresh_from_db()
            item.refresh_from_db()
            assert (asset.status, asset.box_id, item.total_quantity) == (new, destination.pk, total)
            assert {field: getattr(item, field) for field in buckets} == {
                field: int(status == new) for status, field in ASSET_QUANTITY_BUCKETS.items()}
            transfer = StockTransfer.objects.get(pk=response.data["id"])
            assert list(transfer.lines.values_list("asset_id", "from_status", "to_status")) == [(asset.pk, old, new)]
            assert list(AuditLog.objects.exclude(pk__in=ids).values_list("action", flat=True)) == ["stock_transfer.applied"]


@pytest.mark.parametrize("native", [False, True])
def test_each_line_target_rolls_back_an_earlier_successful_line(transfer_world):
    space, client, _, _, _, _, body = transfer_world
    foreign = make_space("r3d-foreign-line")
    item = make_product(foreign)
    asset = InventoryAsset.objects.create(makerspace=foreign, product=item, asset_tag="Foreign")
    targets = {name for name in StockTransferLineInputSerializer().fields if name.endswith("_id")}
    assert targets == {"product_id", "asset_id"}
    for target in sorted(targets):
        body["lines"] = [body["lines"][0], {target: asset.pk if target == "asset_id" else item.pk, "quantity": 1}]
        before = snapshot()
        response = client.post(reverse("stock-transfers", args=[space.pk]), body, format="json")
        assert response_pair(response) == (400, None)
        assert response.data == {target: "Select an item in this makerspace."}
        assert snapshot() == before


@pytest.mark.parametrize("native", [False])
@pytest.mark.parametrize("disabled", ["stock_transfers", "loans.enabled"])
def test_cross_space_creator_requires_destination_switch_before_stock_or_audit(transfer_world, disabled):
    space, _, _, _, _, _, body = transfer_world
    destination = make_space("r3d-disabled-destination")
    body["destination_makerspace_id"] = destination.pk
    body.pop("destination_container_id")
    switch(destination, disabled)
    client = authenticated_client(superadmin("r3d-transfer-platform"))
    before = snapshot()
    response = client.post(reverse("stock-transfers", args=[space.pk]), body, format="json")
    assert response_pair(response) == (404, "module_disabled")
    assert response.data["module"] == "stock_transfers"
    assert snapshot() == before


@pytest.mark.parametrize("native", [False])
@pytest.mark.parametrize("branch", ["new", "merge", "archived", "source_individual", "destination_individual", "too_many", "asset"])
def test_cross_space_line_branches_have_exact_stock_adjustments_and_audits(transfer_world, branch):
    space, _, _, source, _, item, body = transfer_world
    destination = make_space("r3d-cross-destination")
    box = Box.objects.create(makerspace=destination, label="Cross destination")
    body.update(destination_makerspace_id=destination.pk, destination_container_id=box.pk)
    target = None
    if branch in {"merge", "archived", "destination_individual"}:
        target = make_product(destination, name=item.name, box=box, total_quantity=3, available_quantity=3,
            is_archived=branch == "archived", tracking_mode="individual" if branch == "destination_individual" else "quantity")
    if branch == "source_individual":
        item.tracking_mode = "individual"
        item.save(update_fields=["tracking_mode"])
    if branch == "too_many":
        body["lines"][0]["quantity"] = 6
    if branch == "asset":
        asset = InventoryAsset.objects.create(makerspace=space, product=item, box=source, asset_tag="R3D-CROSS")
        body["lines"] = [{"asset_id": asset.pk, "quantity": 1}]
    client = authenticated_client(superadmin("r3d-cross-root"))
    ids = set(AuditLog.objects.values_list("pk", flat=True))
    before = snapshot()
    response = client.post(reverse("stock-transfers", args=[space.pk]), body, format="json")
    errors = {
        "source_individual": {"product_id": "Individual-tracked products cannot be moved across makerspaces yet."},
        "destination_individual": {"product_id": "Destination already has an individual-tracked product with this name."},
        "too_many": {"quantity": "Cannot transfer more than the available stock."},
        "asset": {"asset_id": "Individual asset units cannot be moved across makerspaces; transfer quantity stock instead."},
    }
    if branch in errors:
        assert response_pair(response) == (400, None)
        assert response.data == errors[branch]
        assert snapshot() == before
        return
    assert response_pair(response) == (201, None)
    item.refresh_from_db()
    assert (item.total_quantity, item.available_quantity) == (3, 3)
    received = InventoryProduct.objects.get(makerspace=destination, is_archived=False)
    assert (received.total_quantity, received.available_quantity) == ((5, 5) if branch == "merge" else (2, 2))
    if branch != "merge":
        assert received.is_public is False
    if branch == "archived":
        target.refresh_from_db()
        assert (target.total_quantity, target.available_quantity, target.is_archived) == (3, 3, True)
    transfer = StockTransfer.objects.get(pk=response.data["id"])
    assert list(transfer.lines.values_list("product_id", "asset_id", "quantity")) == [(item.pk, None, 2)]
    assert list(InventoryAdjustment.objects.filter(transfer=transfer).order_by("pk").values_list(
        "makerspace_id", "product_id", "delta_available")) == [(space.pk, item.pk, -2), (destination.pk, received.pk, 2)]
    assert list(AuditLog.objects.exclude(pk__in=ids).order_by("pk").values_list("makerspace_id", "action")) == [
        (space.pk, "stock_transfer.applied"), (destination.pk, "stock_transfer.received")]


@pytest.mark.parametrize("native", [False, True])
def test_every_historical_transfer_state_is_a_stable_repeated_read(transfer_world):
    _, client, retained, _, _, _, _ = transfer_world
    assert set(StockTransfer.Status.values) == {"applied", "cancelled"}, "New lifecycle needs a history case"
    for state in StockTransfer.Status.values:
        StockTransfer.objects.filter(pk=retained.pk).update(status=state)
        before = snapshot()
        for _ in range(2):
            response = client.get(reverse("stock-transfer-detail", args=[retained.pk]))
            assert response_pair(response) == (200, None)
            assert (response.data["id"], response.data["status"], response.data["reason"], response.data["lines"]) == (
                retained.pk, state, "Retained transfer", [])
            assert snapshot() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("quota", ["products", "stock_transfers_monthly"])
def test_zero_quota_on_each_serialized_target_is_exact_and_atomic(transfer_world, quota, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, client, _, source, destination, _, body = transfer_world
    unit_product = make_product(space, name="Quota unit", tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=unit_product, box=source, asset_tag="R3D-ZERO")
    space.resource_limit_overrides = {quota: 0}
    space.save(update_fields=["resource_limit_overrides"])
    for target in sorted(name for name in StockTransferLineInputSerializer().fields if name.endswith("_id")):
        with rolled_back():
            if target == "asset_id":
                body["lines"] = [{"asset_id": asset.pk, "quantity": 1}]
            else:
                body["lines"] = [{"product_id": transfer_world[5].pk, "quantity": 1}]
            before = snapshot()
            response = client.post(reverse("stock-transfers", args=[space.pk]), body, format="json")
            if quota == "products" and target == "asset_id":
                assert response_pair(response) == (201, None)
                asset.refresh_from_db()
                assert asset.box_id == destination.pk
                assert InventoryProduct.objects.filter(makerspace=space).count() == 2
            else:
                expected = (400, "limit_reached") if quota == "products" else (409, "stock_transfers_monthly_quota_reached")
                assert response_pair(response) == expected
                assert snapshot() == before
